"""
media_inspector.py - FFprobe Metadata, strict LOG vs Rec.709 Detection & Shared LUTs Registry.
Only flags footage as LOG when true LOG metadata/naming is detected; Rec.709 footage NEVER gets a LUT.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".mxf"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac"}

LUT_FILENAMES = {
    "Sony S-Log3": "Sony_SLog3_to_Rec709.cube",
    "Apple Log": "Apple_Log_to_Rec709.cube",
    "DJI D-Log M": "DJI_DLogM_to_Rec709.cube",
}

PRE_LUT_MAP = {
    "Sony S-Log3": "PRELUT_SONY_SLOG3_TO_REC709",
    "Apple Log": "PRELUT_APPLE_LOG_TO_REC709",
    "DJI D-Log M": "PRELUT_DJI_DLOGM_TO_REC709",
}


def find_binary(name: str) -> Optional[str]:
    """Locate ffmpeg/ffprobe across bundled CAedit bin/, PATH, and standard macOS/Windows locations."""
    exe_name = f"{name}.exe" if os.name == "nt" and not name.lower().endswith(".exe") else name
    # 1. Bundled All-in-One binary inside CAedit app (macOS Contents/Resources/bin or Windows CAedit/bin)
    bundled_bin = Path(__file__).resolve().parent.parent / "bin" / exe_name
    if bundled_bin.is_file():
        return str(bundled_bin)
    # 2. System PATH
    found = shutil.which(exe_name) or shutil.which(name)
    if found:
        return found
    # 3. Standard macOS / Unix fallback prefixes
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        candidate = os.path.join(prefix, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


@dataclass
class MediaMetadata:
    path: str
    filename: str
    media_type: str  # "video" | "audio"
    duration_ms: int
    fps: float
    width: int
    height: int
    rotation: int
    orientation: str  # "portrait" | "landscape" | "audio"
    creation_time: str
    camera_model: str
    color_transfer: str
    color_space: str  # "Rec.709" | "LOG"
    log_profile: Optional[str]
    pre_lut_id: Optional[str]
    lut_file_path: Optional[str]
    lut_missing: bool
    has_audio: bool

    def to_dict(self) -> dict:
        return asdict(self)


def _extract_rotation(v_stream: Optional[dict]) -> int:
    """Extract display rotation (0, 90, 180, 270) from FFprobe stream tags or side_data_list."""
    if not v_stream:
        return 0
    tags = v_stream.get("tags") or {}
    raw_rot = tags.get("rotate")
    if raw_rot is not None:
        try:
            return int(round(float(raw_rot))) % 360
        except (ValueError, TypeError):
            pass
    for sd in v_stream.get("side_data_list") or []:
        if isinstance(sd, dict) and sd.get("rotation") is not None:
            try:
                return int(round(float(sd["rotation"]))) % 360
            except (ValueError, TypeError):
                pass
    return 0


def _detect_sony_embedded_log(file_path: Path) -> Tuple[Optional[str], Optional[str]]:
    """
    Sony XAVC-S / XAVC-HS MP4 files leave ffprobe's color_transfer as None/empty
    and store the true gamma inside embedded NonRealTimeMeta XML (usually in the
    last 256KB or first 128KB of the MP4) or in a sidecar CxxxxM01.XML file:
        <Item name="CaptureGammaEquation" value="s-log3-cine"/>
        <Item name="CaptureColorPrimaries" value="s-gamut3-cine"/>
    Reads at most ~384KB in memory (< 1ms, zero disk writes).
    Returns (log_profile, detected_gamma_tag) or (None, None).
    """
    if file_path.suffix.lower() not in VIDEO_EXTENSIONS:
        return None, None
    try:
        chunks = []
        size = file_path.stat().st_size
        with open(file_path, "rb") as f:
            head_len = min(size, 131072)
            chunks.append(f.read(head_len))
            if size > head_len:
                tail_start = max(head_len, size - 262144)
                f.seek(tail_start)
                chunks.append(f.read())
        blob = b"".join(chunks).lower()

        # Also check Sony sidecar XML (e.g., C6462M01.XML) if present
        sidecar = file_path.with_name(f"{file_path.stem}M01.XML")
        if sidecar.exists() and sidecar.is_file():
            try:
                blob += sidecar.read_bytes()[:65536].lower()
            except Exception:
                pass

        # Strictly match CaptureGammaEquation value so we never false-positive on Rec.709
        marker = b'name="capturegammaequation"'
        idx = blob.find(marker)
        if idx != -1:
            snippet = blob[idx : idx + 120]
            if b"s-log3" in snippet or b"slog3" in snippet:
                return "Sony S-Log3", "s-log3-cine" if b"s-log3-cine" in snippet else "s-log3"
            # Explicit non-LOG Sony gamma (e.g., rec709, s-cinetone, standard, itu709) -> NOT LOG
            return None, None

        # Fallback: direct s-log3-cine / s-gamut3-cine XML tags inside Sony NonRealTimeMeta
        if b'value="s-log3-cine"' in blob or b'value="s-log3"' in blob:
            return "Sony S-Log3", "s-log3-cine"
    except Exception:
        pass
    return None, None


def detect_log_profile(
    color_transfer: str,
    camera_model: str,
    filename: str,
    file_path: Optional[Path] = None,
) -> Tuple[str, Optional[str]]:
    """
    Strictly distinguish LOG vs Rec.709.
    Returns (color_space, log_profile). Rec.709 (bt709) always returns ("Rec.709", None).
    """
    ct = (color_transfer or "").lower().strip()
    model = (camera_model or "").lower()
    fname = (filename or "").lower()

    # Explicit standard Rec.709 is NEVER treated as LOG unless filename explicitly says slog/dlog/applelog
    explicit_log_name = any(tok in fname for tok in ("slog", "s-log", "dlog", "d-log", "applelog", "apple_log"))
    if ct in ("bt709", "bt.709", "smpte170m", "iec61966-2-1") and not explicit_log_name:
        return "Rec.709", None

    if "s-log" in ct or "slog" in fname or ("sony" in model and "log" in ct):
        return "LOG", "Sony S-Log3"
    if "apple log" in ct or "apple_log" in fname or "applelog" in fname or ("iphone" in model and "log" in ct):
        return "LOG", "Apple Log"
    if "d-log" in ct or "dlog" in fname or ("dji" in model and "log" in ct):
        return "LOG", "DJI D-Log M"

    # Sony XAVC-S / XAVC-HS stores S-Log3 in embedded NonRealTimeMeta XML (ffprobe transfer is None/unknown)
    if file_path is not None:
        sony_profile, _ = _detect_sony_embedded_log(file_path)
        if sony_profile:
            return "LOG", sony_profile

    return "Rec.709", None


def is_sony_slog3_file(file_path: Path) -> bool:
    """Fast (<1ms) check whether a video file is Sony S-Log3 (filename or embedded Sony XML)."""
    if not file_path or not file_path.exists() or file_path.suffix.lower() not in VIDEO_EXTENSIONS:
        return False
    fname = file_path.name.lower()
    if "slog3" in fname or "s-log3" in fname or "slog" in fname:
        return True
    sony_profile, _ = _detect_sony_embedded_log(file_path)
    return sony_profile == "Sony S-Log3"


def resolve_lut_asset(log_profile: Optional[str], luts_dir: Optional[Path]) -> Tuple[Optional[str], Optional[str], bool]:
    """
    For LOG footage only, check whether the required .cube LUT exists in ~/Documents/CAedit_Data/Shared_Assets/LUTS/
    or the provided luts_dir / bundled Workspace/Shared_Assets/LUTS/.
    Returns (pre_lut_id, lut_file_path, lut_missing).
    """
    if not log_profile:
        return None, None, False

    pre_lut_id = PRE_LUT_MAP.get(log_profile)
    expected_name = LUT_FILENAMES.get(log_profile)
    if expected_name:
        search_dirs: List[Path] = []
        if luts_dir:
            search_dirs.append(luts_dir)
        try:
            from platform_compat import get_luts_dir
            shared_luts = get_luts_dir()
            if shared_luts not in search_dirs:
                search_dirs.append(shared_luts)
        except Exception:
            pass
        bundle_luts = Path(__file__).resolve().parent.parent / "Workspace" / "Shared_Assets" / "LUTS"
        if bundle_luts not in search_dirs:
            search_dirs.append(bundle_luts)
        for d in search_dirs:
            candidate = d / expected_name
            if candidate.exists() and candidate.is_file():
                return pre_lut_id, str(candidate.resolve()), False
    return pre_lut_id, None, True


def _parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 30.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            d = float(den)
            return round(float(num) / d, 3) if d != 0 else 30.0
        except ValueError:
            return 30.0
    try:
        return round(float(rate_str), 3)
    except ValueError:
        return 30.0


def inspect_media(file_path: Path, luts_dir: Optional[Path] = None) -> MediaMetadata:
    ext = file_path.suffix.lower()
    media_type = "audio" if ext in AUDIO_EXTENSIONS else "video"
    stat = file_path.stat()
    fallback_ctime = datetime.fromtimestamp(stat.st_mtime).isoformat()

    ffprobe_bin = find_binary("ffprobe")
    if not ffprobe_bin:
        cspace, log_profile = detect_log_profile("", "", file_path.name, file_path=file_path)
        lut_id, lut_path, lut_missing = resolve_lut_asset(log_profile, luts_dir)
        return MediaMetadata(
            path=str(file_path.resolve()),
            filename=file_path.name,
            media_type=media_type,
            duration_ms=5000,
            fps=30.0 if media_type == "video" else 0.0,
            width=1920 if media_type == "video" else 0,
            height=1080 if media_type == "video" else 0,
            rotation=0,
            orientation="landscape" if media_type == "video" else "audio",
            creation_time=fallback_ctime,
            camera_model="Unknown (ffprobe missing)",
            color_transfer="unknown",
            color_space=cspace,
            log_profile=log_profile,
            pre_lut_id=lut_id,
            lut_file_path=lut_path,
            lut_missing=lut_missing,
            has_audio=True,
        )

    cmd = [
        ffprobe_bin,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except subprocess.TimeoutExpired:
        proc = None

    if proc is None or proc.returncode != 0 or not proc.stdout.strip():
        cspace, log_profile = detect_log_profile("", "", file_path.name, file_path=file_path)
        lut_id, lut_path, lut_missing = resolve_lut_asset(log_profile, luts_dir)
        return MediaMetadata(
            path=str(file_path.resolve()),
            filename=file_path.name,
            media_type=media_type,
            duration_ms=5000,
            fps=30.0 if media_type == "video" else 0.0,
            width=1920 if media_type == "video" else 0,
            height=1080 if media_type == "video" else 0,
            rotation=0,
            orientation="landscape" if media_type == "video" else "audio",
            creation_time=fallback_ctime,
            camera_model="Unknown",
            color_transfer="unknown",
            color_space=cspace,
            log_profile=log_profile,
            pre_lut_id=lut_id,
            lut_file_path=lut_path,
            lut_missing=lut_missing,
            has_audio=True,
        )

    data = json.loads(proc.stdout)
    fmt = data.get("format", {})
    tags = fmt.get("tags", {}) or {}
    streams = data.get("streams", [])

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration_sec = float(fmt.get("duration", 0.0) or 0.0)
    duration_ms = max(100, int(round(duration_sec * 1000)))
    fps = _parse_fps(v_stream.get("avg_frame_rate", "30/1")) if v_stream else 0.0
    raw_width = int(v_stream.get("width", 0)) if v_stream else 0
    raw_height = int(v_stream.get("height", 0)) if v_stream else 0
    rotation = _extract_rotation(v_stream)

    # Apply display rotation (Sony/iPhone vertical clips often store 3840x2160 + rotation=90/270)
    if rotation in (90, 270):
        width, height = raw_height, raw_width
    else:
        width, height = raw_width, raw_height

    if media_type == "audio" or (width == 0 and height == 0):
        orientation = "audio"
    elif height > width:
        orientation = "portrait"
    else:
        orientation = "landscape"

    color_transfer = (v_stream.get("color_transfer") if v_stream else "") or ""
    camera_model = (
        tags.get("com.apple.quicktime.model")
        or tags.get("model")
        or tags.get("encoder")
        or "Unknown"
    )
    creation_time = tags.get("creation_time") or fallback_ctime
    cspace, log_profile = detect_log_profile(color_transfer, camera_model, file_path.name, file_path=file_path)
    lut_id, lut_path, lut_missing = resolve_lut_asset(log_profile, luts_dir)

    return MediaMetadata(
        path=str(file_path.resolve()),
        filename=file_path.name,
        media_type=media_type,
        duration_ms=duration_ms,
        fps=fps,
        width=width,
        height=height,
        rotation=rotation,
        orientation=orientation,
        creation_time=creation_time,
        camera_model=camera_model,
        color_transfer=color_transfer or "bt709",
        color_space=cspace,
        log_profile=log_profile,
        pre_lut_id=lut_id,
        lut_file_path=lut_path,
        lut_missing=lut_missing,
        has_audio=a_stream is not None,
    )
