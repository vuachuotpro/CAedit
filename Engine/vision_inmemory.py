"""
vision_inmemory.py - Zero-Disk-Write In-Memory Multi-Keyframe Action Timeline,
OpenCV Blur/Shake Filtering, Smart Text Safe-Zone Detector (Face + Edge Busyness),
& Local MLX-VLM (Qwen2.5-VL) Contact-Sheet Analysis.
"""

from __future__ import annotations

import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

from media_inspector import find_binary
from platform_compat import get_ffmpeg_hwaccel_args, resolve_local_hf_model, select_default_vlm_repo

try:
    import numpy as np  # type: ignore
except ImportError:
    np = None

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None

try:
    from PIL import Image, ImageDraw  # type: ignore
except ImportError:
    Image = None
    ImageDraw = None

try:
    import mlx_vlm  # type: ignore
    from mlx_vlm.prompt_utils import apply_chat_template  # type: ignore
except ImportError:
    mlx_vlm = None
    apply_chat_template = None

VLM_MODEL_REPO = select_default_vlm_repo()


def unload_vlm_model() -> None:
    """Explicitly unload local VLM (macOS MLX-VLM or Windows llama-server) after Stage 2."""
    global _vlm_cache
    import gc
    with _vlm_lock:
        if _vlm_cache is not None:
            _vlm_cache = None
    _stop_win_llama_server()
    gc.collect()
    try:
        import mlx.core as mx  # type: ignore
        if hasattr(mx, "clear_cache"):
            mx.clear_cache()
        elif hasattr(mx, "metal") and hasattr(mx.metal, "clear_cache"):
            mx.metal.clear_cache()
    except Exception:
        pass


_vlm_lock = threading.Lock()
_vlm_cache: Optional[Tuple[object, object, object]] = None
_vlm_warned = False
_face_cascade = None

# ---------------------------------------------------------------------------
# Windows Cross-Platform Local VLM (llama-server.exe Vulkan GPU / Multi-Core CPU + Qwen2.5-VL GGUF)
# - RAM >= 32 GB: Qwen2.5-VL-7B-Instruct Q4_K_M
# - RAM 16-24 GB: Qwen2.5-VL-3B-Instruct Q4_K_M
# - Snapdragon ARM64: downloads native win-vulkan-arm64 binary (Adreno GPU + ARM64 native!)
# - Intel / AMD / NVIDIA x64: downloads win-vulkan-x64 binary (Vulkan GPU + AVX2 CPU!)
# ---------------------------------------------------------------------------
_win_llama_proc: Optional[subprocess.Popen] = None
_win_llama_port: int = 0
_win_llama_ngl: int = 0
_win_llama_force_cpu: bool = False
_win_llama_failed: bool = False


def _stop_win_llama_server() -> None:
    global _win_llama_proc, _win_llama_port
    proc = _win_llama_proc
    _win_llama_proc = None
    _win_llama_port = 0
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


import atexit as _atexit
_atexit.register(_stop_win_llama_server)


def _find_bundled_win_llama_server() -> Optional[Path]:
    """Locate bundled llama-server.exe shipped inside {app}\\bin\\llama\\ (CI-verified, zero runtime download)."""
    app_root = Path(__file__).resolve().parent.parent
    for cand in (
        app_root / "bin" / "llama" / "llama-server.exe",
        app_root / "bin" / "llama-server.exe",
    ):
        if cand.is_file():
            return cand
    return None


def _ensure_win_llama_server_bin(variant: str = "cpu-x64") -> Optional[Path]:
    """
    Locate bundled llama-server.exe first (zero network, CI-verified on real Windows),
    falling back to Documents/CAedit_Data/Models.nosync/llama_bin_<variant>/ only in dev mode.
    """
    bundled = _find_bundled_win_llama_server()
    if bundled is not None:
        return bundled

    from platform_compat import get_models_dir
    import urllib.request
    import zipfile

    safe_var = variant.replace("/", "_")
    bin_dir = get_models_dir() / f"llama_bin_{safe_var}"
    if bin_dir.is_dir():
        found = next(bin_dir.rglob("llama-server.exe"), None)
        if found and found.is_file():
            return found

    bin_dir.mkdir(parents=True, exist_ok=True)
    print(f"[PHASE] 2/2 Đang tải engine VLM Windows ({variant})...", flush=True)
    print(f"[Vision] Downloading llama.cpp Windows {variant} runtime (first-time setup)...", flush=True)
    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8",
            headers={"User-Agent": "CAedit-v2.1"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            releases = json.loads(resp.read().decode("utf-8"))

        dl_url = ""
        target_pat = f"win-{variant}.zip"
        for rel in releases:
            for asset in rel.get("assets") or []:
                aname = str(asset.get("name") or "").lower()
                if aname.endswith(target_pat):
                    dl_url = str(asset.get("browser_download_url") or "")
                    break
            if dl_url:
                break
        if not dl_url:
            print(f"[WARN] Could not find llama.cpp asset matching *{target_pat}", flush=True)
            return None

        zip_tmp = bin_dir / "llama_runtime.zip"
        urllib.request.urlretrieve(dl_url, str(zip_tmp))
        with zipfile.ZipFile(zip_tmp, "r") as zf:
            zf.extractall(bin_dir)
        zip_tmp.unlink(missing_ok=True)
        found = next(bin_dir.rglob("llama-server.exe"), None)
        return found if (found and found.is_file()) else None
    except Exception as exc:
        print(f"[WARN] Could not download Windows llama-server ({variant}): {exc}", flush=True)
        return None


def _ensure_win_vlm_gguf() -> Optional[Tuple[Path, Path]]:
    """Offline-First resolver/downloader for Windows VLM GGUF + mmproj (isolated per repo to prevent mmproj collisions)."""
    from platform_compat import get_models_dir, select_windows_vlm_gguf_spec
    from huggingface_hub import hf_hub_download  # type: ignore

    repo_id, model_file, mmproj_file = select_windows_vlm_gguf_spec()
    repo_slug = repo_id.split("/")[-1]
    base_vlm_dir = get_models_dir() / "vlm"
    vlm_dir = base_vlm_dir / repo_slug
    vlm_dir.mkdir(parents=True, exist_ok=True)

    m_local = vlm_dir / model_file
    p_local = vlm_dir / mmproj_file
    if m_local.is_file() and p_local.is_file():
        return m_local, p_local

    # Legacy fallback for already-downloaded Qwen3.5-9B files stored directly in Models.nosync/vlm/
    if "Qwen3.5-9B" in repo_slug:
        leg_m = base_vlm_dir / model_file
        leg_p = base_vlm_dir / mmproj_file
        if leg_m.is_file() and leg_p.is_file():
            return leg_m, leg_p

    # Try HF local cache first (0 network requests), else download once
    try:
        m_path = Path(hf_hub_download(repo_id=repo_id, filename=model_file, local_dir=str(vlm_dir), local_files_only=True))
        p_path = Path(hf_hub_download(repo_id=repo_id, filename=mmproj_file, local_dir=str(vlm_dir), local_files_only=True))
        if m_path.is_file() and p_path.is_file():
            return m_path, p_path
    except Exception:
        pass

    print(f"[PHASE] 2/2 Đang tải model VLM ({model_file}) lần đầu...", flush=True)
    print(f"[Vision] Downloading {repo_id} ({model_file} + {mmproj_file})...", flush=True)
    try:
        m_path = Path(hf_hub_download(repo_id=repo_id, filename=model_file, local_dir=str(vlm_dir)))
        p_path = Path(hf_hub_download(repo_id=repo_id, filename=mmproj_file, local_dir=str(vlm_dir)))
        return (m_path, p_path) if (m_path.is_file() and p_path.is_file()) else None
    except Exception as exc:
        print(f"[WARN] Could not download Windows VLM GGUF: {exc}", flush=True)
        return None


def _ensure_win_llama_server_running(force_cpu: bool = False) -> int:
    """
    Start local llama-server.exe with resilient automatic fallback:
      - Snapdragon ARM64: tries pure CPU ARM64 first -> falls back to pure CPU x64 (uses bundled vc_redist.x64).
      - Intel / AMD / NVIDIA x64: tries Vulkan x64 (-ngl 99) -> CPU x64 (-ngl 0).
    Captures stderr to Documents/CAedit_Data/Cache/win_vlm_server.log so errors are never silent.
    """
    global _win_llama_proc, _win_llama_port, _win_llama_ngl, _win_llama_force_cpu, _win_llama_failed
    from platform_compat import get_caedit_data_root, is_arm64_host
    import socket
    import time
    import urllib.request

    if force_cpu:
        _win_llama_force_cpu = True
    if _win_llama_failed:
        return 0
    if _win_llama_proc is not None and _win_llama_proc.poll() is None and _win_llama_port > 0:
        return _win_llama_port

    ggufs = _ensure_win_vlm_gguf()
    if not ggufs:
        _win_llama_failed = True
        return 0

    model_path, mmproj_path = ggufs
    n_threads = max(4, (os.cpu_count() or 8) - 2)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    log_file = get_caedit_data_root() / "Cache" / "win_vlm_server.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)

    def _pick_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    bundled_exe = _find_bundled_win_llama_server()
    if bundled_exe is not None:
        launch_plan = [("bundled-cpu-arm64" if is_arm64_host() else "bundled-cpu-x64", 0)]
    elif is_arm64_host():
        launch_plan = [("cpu-arm64", 0), ("cpu-x64", 0)]
    elif _win_llama_force_cpu:
        launch_plan = [("cpu-x64", 0)]
    else:
        launch_plan = [("vulkan-x64", 99), ("cpu-x64", 0)]

    for variant, ngl in launch_plan:
        exe_path = _ensure_win_llama_server_bin(variant)
        if not exe_path:
            continue
        port = _pick_port()
        mode_lbl = f"{variant} GPU" if ngl > 0 else f"{variant} ({n_threads} threads)"
        print(f"[Vision] Starting Windows Local VLM ({model_path.name} · {mode_lbl})...", flush=True)
        cmd = [
            str(exe_path),
            "-m", str(model_path),
            "--mmproj", str(mmproj_path),
            "--host", "127.0.0.1",
            "--port", str(port),
            "-c", "4096",
            "--image-min-tokens", "1024",
            "-t", str(n_threads),
            "-ngl", str(ngl),
        ]
        try:
            lf = open(log_file, "wb")
            proc = subprocess.Popen(
                cmd,
                cwd=str(exe_path.parent),
                stdin=subprocess.DEVNULL,
                stdout=lf,
                stderr=lf,
                creationflags=creationflags,
            )
            deadline = time.monotonic() + 90.0
            ready = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5) as r:
                        if r.status == 200:
                            ready = True
                            break
                except Exception:
                    time.sleep(0.6)
            if ready:
                _win_llama_proc = proc
                _win_llama_port = port
                _win_llama_ngl = ngl
                print(f"[Vision] Windows Local VLM ready ({mode_lbl}, port={port})!", flush=True)
                return port
            rc = proc.poll()
            try:
                proc.kill()
            except Exception:
                pass
            try:
                lf.close()
                tail = log_file.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:]
                tail_str = " | ".join(tail)
            except Exception:
                tail_str = ""
            print(f"[WARN] llama-server ({mode_lbl}) exited rc={rc}: {tail_str}", flush=True)
        except Exception as exc:
            print(f"[WARN] llama-server start failed ({mode_lbl}): {exc}", flush=True)

    _win_llama_failed = True
    return 0


def _generate_win_vlm_text(sheet: object, prompt_text: str, max_tokens: int = 260) -> Optional[str]:
    """Query local Windows llama-server.exe with base64 JPEG contact sheet; auto-falls back from Vulkan GPU to CPU on runtime error."""
    import base64
    import urllib.request

    # Keep contact sheet compact (<=1024px wide) so multimodal vision encoding is fast and never OOMs
    img_to_send = sheet
    try:
        if hasattr(sheet, "size") and hasattr(sheet, "resize"):
            sw, sh = sheet.size  # type: ignore[attr-defined]
            if sw > 1024:
                nh = max(1, int(round(sh * (1024.0 / sw))))
                img_to_send = sheet.resize((1024, nh))  # type: ignore[attr-defined]
    except Exception:
        img_to_send = sheet

    buf = io.BytesIO()
    img_to_send.save(buf, format="JPEG", quality=80)  # type: ignore[attr-defined]
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    payload_bytes = json.dumps({
        "model": "qwen-vl",
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    {"type": "text", "text": prompt_text},
                ],
            }
        ],
    }).encode("utf-8")

    with _vlm_lock:
        for attempt in range(2):
            port = _ensure_win_llama_server_running(force_cpu=(attempt == 1))
            if port <= 0:
                return None
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    data=payload_bytes,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=180) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                choices = data.get("choices") or []
                if not choices:
                    return None
                raw_out = str((choices[0].get("message") or {}).get("content") or "")
                return re.sub(r"<think>[\s\S]*?</think>\s*", "", raw_out, flags=re.IGNORECASE).strip()
            except Exception as exc:
                # If Vulkan GPU crashed or timed out during vision inference, restart in CPU mode and retry!
                if attempt == 0 and _win_llama_ngl > 0:
                    print(f"[WARN] Vulkan GPU VLM inference failed ({exc}) -> switching cleanly to Native CPU mode...", flush=True)
                    _stop_win_llama_server()
                    continue
                raise
    return None


def _get_face_cascade():
    global _face_cascade
    if _face_cascade is None and cv2 is not None:
        try:
            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            clf = cv2.CascadeClassifier(cascade_path)
            if not clf.empty():
                _face_cascade = clf
        except Exception:
            _face_cascade = None
    return _face_cascade


@dataclass
class UsableSegment:
    in_ms: int
    out_ms: int
    blur_score: float
    shake_score: float
    energy_level: str  # "low" | "medium" | "high"
    visual_description: str
    action_timeline: List[Dict[str, object]]
    detected_text: List[str]
    safe_text_zone: Dict[str, object]
    tags: List[str]
    visual_quality_score: float = 75.0
    recommended_use: str = "USABLE"  # "TOP_PICK" | "USABLE" | "DUPLICATE_ANGLE" | "LOW_QUALITY"
    best_window_ms: Optional[Dict[str, int]] = None
    action_peaks_ms: Optional[List[Dict[str, int]]] = None
    matched_topics: Optional[List[str]] = None
    camera_motion: Optional[Dict[str, object]] = None

    def to_dict(self) -> dict:
        return asdict(self)


def extract_frames_in_memory(
    video_path: str,
    duration_ms: int,
    width: int = 320,
    height: int = 180,
    is_log_footage: bool = False,
    max_frames: int = 48,
) -> Tuple[List[object], List[int]]:
    """
    Uniform time-based frame sampler directly into RAM via VideoToolbox (zero disk write):
      - Short clips (<= 8s): every 1.0s (up to 8 frames) so subtle actions are NEVER missed.
      - Medium clips (8..25s): every 1.5s (6..17 frames).
      - Long clips (> 25s): every 2.5s (<= 90s) or 3.0s (> 90s), capped at `max_frames` (default 48).
    """
    ffmpeg_bin = find_binary("ffmpeg")
    if not ffmpeg_bin or np is None:
        return [], []

    dur_sec = max(0.8, duration_ms / 1000.0)
    frame_size = width * height * 3

    if dur_sec <= 8.0:
        step_sec = 1.0
    elif dur_sec <= 25.0:
        step_sec = 1.5
    elif dur_sec <= 90.0:
        step_sec = 2.5
    else:
        step_sec = 3.0

    # Fast Keyframe Seek for long clips (> 25s): jump straight to every uniform timestamp in parallel
    if dur_sec > 25.0:
        from concurrent.futures import ThreadPoolExecutor
        num_samples = min(max_frames, max(10, int(math.floor(dur_sec / step_sec)) + 1))
        vf_seek = [f"scale={width}:{height}"]
        if is_log_footage:
            vf_seek.append("eq=contrast=1.35:saturation=1.45:brightness=0.02")
        vf_str = ",".join(vf_seek)

        def _seek_one(i: int) -> Optional[Tuple[int, object, int]]:
            t_sec = (dur_sec * i) / float(max(1, num_samples - 1))
            t_sec = min(max(0.0, t_sec), max(0.0, dur_sec - 0.35))
            cmd = [
                ffmpeg_bin, "-nostdin", "-v", "error",
                "-ss", f"{t_sec:.2f}",
                "-i", video_path,
                "-an", "-sn", "-dn",
                "-frames:v", "1",
                "-vf", vf_str,
                "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
            ]
            try:
                proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, check=False)
                if proc.returncode == 0 and len(proc.stdout) >= frame_size:
                    arr = np.frombuffer(proc.stdout[:frame_size], dtype=np.uint8).reshape((height, width, 3))
                    return (i, arr, int(round(t_sec * 1000)))
            except subprocess.TimeoutExpired:
                return None
            return None

        seek_workers = min(4, num_samples)
        ordered_res: List[Tuple[int, object, int]] = []
        with ThreadPoolExecutor(max_workers=seek_workers) as pool:
            for item in pool.map(_seek_one, range(num_samples)):
                if item is not None:
                    ordered_res.append(item)
        ordered_res.sort(key=lambda x: x[0])
        frames = [x[1] for x in ordered_res]
        timestamps_ms = [x[2] for x in ordered_res]
        if frames:
            return frames, timestamps_ms

    # Short & medium clips (<= 25s): single-pass hardware-accelerated VideoToolbox pipe at uniform fps
    sample_fps = 1.0 / step_sec
    target_frames = min(max_frames, max(2, int(math.ceil(dur_sec * sample_fps)) + 1))
    vf_filters = [f"fps={sample_fps:.4f}", f"scale={width}:{height}"]
    if is_log_footage:
        vf_filters.append("eq=contrast=1.35:saturation=1.45:brightness=0.02")

    def _run_ffmpeg(use_hwaccel: bool) -> bytes:
        cmd = [ffmpeg_bin, "-nostdin", "-v", "error"]
        if use_hwaccel:
            cmd += get_ffmpeg_hwaccel_args()
        cmd += [
            "-i", video_path,
            "-vf", ",".join(vf_filters),
            "-frames:v", str(target_frames),
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "pipe:1",
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
                check=False,
            )
            return proc.stdout if proc.returncode == 0 else b""
        except subprocess.TimeoutExpired:
            return b""

    raw = _run_ffmpeg(use_hwaccel=True)
    if not raw:
        raw = _run_ffmpeg(use_hwaccel=False)
    if not raw:
        return [], []

    num_frames = len(raw) // frame_size
    frames: List[object] = []
    timestamps_ms: List[int] = []
    for i in range(num_frames):
        chunk = raw[i * frame_size : (i + 1) * frame_size]
        arr = np.frombuffer(chunk, dtype=np.uint8).reshape((height, width, 3))
        frames.append(arr)
        t_ms = min(duration_ms, int(round((i / sample_fps) * 1000)))
        timestamps_ms.append(t_ms)
    return frames, timestamps_ms


def analyze_text_safe_zone(
    frame_rgb: object,
    orig_width: int = 0,
    orig_height: int = 0,
    ane_data: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    """
    3x3 Grid Smart Text Safe-Zone Detector powered by Apple Neural Engine (Face + Saliency) + OpenCV Edge Map.
    Supports both 16:9 landscape (left/right beside host, or bottom) and 9:16 portrait (top/lower_mid).
    Recommends exact (x_pos, y_pos, font_size) avoiding BOTH Host's head AND main food/product subject.
    """
    is_landscape = (orig_width > orig_height) if (orig_width and orig_height) else False
    aspect = "16:9" if is_landscape else "9:16"

    if frame_rgb is None or cv2 is None or np is None:
        return {
            "aspect": aspect,
            "zone": "left_mid" if is_landscape else "top_center",
            "recommended_x": -0.52 if is_landscape else 0.0,
            "recommended_y": 0.08 if is_landscape else 0.61,
            "recommended_font_size": 16.0 if is_landscape else 14.0,
            "empty_pct": 80,
            "avoid_text": False,
            "face_detected": False,
            "grid_candidates": [],
        }

    h, w, _ = frame_rgb.shape
    if orig_width == 0 or orig_height == 0:
        is_landscape = w > h
        aspect = "16:9" if is_landscape else "9:16"

    gray = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 65, 150)

    # Prefer Apple Neural Engine Face + Saliency boxes; fallback to OpenCV Haar if ANE didn't run
    face_boxes: List[Tuple[float, float, float, float]] = []
    saliency_boxes: List[Tuple[float, float, float, float]] = []
    used_ane = bool(ane_data and ane_data.get("used_ane"))

    if used_ane and ane_data:
        for b in ane_data.get("face_boxes") or []:  # type: ignore
            if isinstance(b, list) and len(b) == 4:
                face_boxes.append((float(b[0]), float(b[1]), float(b[2]), float(b[3])))
        for b in ane_data.get("saliency_boxes") or []:  # type: ignore
            if isinstance(b, list) and len(b) == 4:
                saliency_boxes.append((float(b[0]), float(b[1]), float(b[2]), float(b[3])))
    else:
        cascade = _get_face_cascade()
        if cascade is not None:
            faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(20, 20))
            for (fx, fy, fw, fh) in faces:
                x1 = max(0.0, (fx - fw * 0.25) / float(w))
                y1 = max(0.0, (fy - fh * 0.35) / float(h))
                x2 = min(1.0, (fx + fw * 1.25) / float(w))
                y2 = min(1.0, (fy + fh * 1.35) / float(h))
                face_boxes.append((x1, y1, x2, y2))

    # Define candidate safe regions (x1, y1, x2, y2 in 0..1 image coords -> CapCut transform x, y)
    if is_landscape:
        regions = [
            ("left_mid",      0.04, 0.20, 0.34, 0.72, -0.56,  0.08),
            ("right_mid",     0.66, 0.20, 0.96, 0.72,  0.56,  0.08),
            ("bottom_center", 0.20, 0.76, 0.80, 0.94,  0.00, -0.70),
            ("top_left",      0.04, 0.06, 0.38, 0.28, -0.52,  0.64),
            ("top_right",     0.62, 0.06, 0.96, 0.28,  0.52,  0.64),
        ]
    else:
        regions = [
            ("top_center",    0.10, 0.10, 0.90, 0.28,  0.00,  0.61),
            ("upper_mid",     0.10, 0.22, 0.90, 0.36,  0.00,  0.46),
            ("bottom_center", 0.10, 0.68, 0.90, 0.84,  0.00, -0.56),
        ]

    def _overlap_ratio(rx1: float, ry1: float, rx2: float, ry2: float, boxes: List[Tuple[float, float, float, float]]) -> float:
        r_area = max(1e-6, (rx2 - rx1) * (ry2 - ry1))
        best_ov = 0.0
        for (bx1, by1, bx2, by2) in boxes:
            ix1, iy1 = max(rx1, bx1), max(ry1, by1)
            ix2, iy2 = min(rx2, bx2), min(ry2, by2)
            if ix2 > ix1 and iy2 > iy1:
                best_ov = max(best_ov, ((ix2 - ix1) * (iy2 - iy1)) / r_area)
        return best_ov

    scored = []
    for name, x1, y1, x2, y2, cc_x, cc_y in regions:
        patch = edges[int(h * y1) : int(h * y2), int(w * x1) : int(w * x2)]
        busy = float(np.mean(patch > 0)) if patch.size else 0.1
        face_ov = _overlap_ratio(x1, y1, x2, y2, face_boxes)
        sal_ov = _overlap_ratio(x1, y1, x2, y2, saliency_boxes)
        hits_face = face_ov > 0.05
        penalty = busy + (0.85 if hits_face else 0.0) + (sal_ov * 0.45)
        empty_pct = int(round(max(0.0, min(100.0, (1.0 - busy * 3.5 - sal_ov * 0.55) * 100.0))))
        if hits_face:
            empty_pct = min(empty_pct, 15)
        # Dynamic font size based on how open/empty the region is
        if empty_pct >= 82:
            rec_size = 18.0 if is_landscape else 16.0
        elif empty_pct >= 60:
            rec_size = 15.0 if is_landscape else 14.0
        else:
            rec_size = 12.5 if is_landscape else 12.0
        scored.append({
            "zone": name,
            "x": cc_x,
            "y": cc_y,
            "empty_pct": empty_pct,
            "hits_face": hits_face,
            "font_size": rec_size,
            "penalty": round(penalty, 4),
            "luma": int(round(float(np.mean(gray[int(h * y1) : int(h * y2), int(w * x1) : int(w * x2)])))) if patch.size else 128,
        })

    scored.sort(key=lambda item: item["penalty"])
    best = scored[0]
    avoid = best["penalty"] > 0.65
    best_luma = int(best.get("luma", 128))
    luma_tone = "dark" if best_luma < 95 else ("bright" if best_luma > 165 else "mid")

    return {
        "aspect": aspect,
        "zone": "avoid_text" if avoid else best["zone"],
        "recommended_x": None if avoid else best["x"],
        "recommended_y": None if avoid else best["y"],
        "recommended_font_size": None if avoid else best["font_size"],
        "empty_pct": best["empty_pct"],
        "zone_luma": best_luma,
        "zone_tone": luma_tone,
        "avoid_text": avoid,
        "face_detected": len(face_boxes) > 0,
        "saliency_detected": len(saliency_boxes) > 0,
        "engine": "apple_neural_engine" if used_ane else "opencv",
        "grid_candidates": [
            {"zone": c["zone"], "x": c["x"], "y": c["y"], "empty_pct": c["empty_pct"], "font_size": c["font_size"]}
            for c in scored[:3] if not c["hits_face"]
        ],
    }


def _select_representative_keyframes(
    frames: List[object],
    timestamps_ms: List[int],
    max_keyframes: int = 8,
) -> List[Tuple[int, object]]:
    """
    Adaptive Scene-Change Keyframe Picker (100% In-Memory):
    Combines anchor coverage (start + end) with the strongest visual-change peaks
    (histogram + center-frame difference) so keyframes land on real action moments
    (lifting noodles, dipping sauce, rotating product) instead of static filler frames.
    """
    n = len(frames)
    if n == 0:
        return []
    if n <= max_keyframes:
        return [(timestamps_ms[i], frames[i]) for i in range(n)]

    if cv2 is None or np is None:
        step = (n - 1) / float(max_keyframes - 1)
        chosen = sorted({int(round(i * step)) for i in range(max_keyframes)})
        return [(timestamps_ms[i], frames[i]) for i in chosen]

    # Compute visual change magnitude between consecutive frames (center motion + color change)
    change_scores: List[float] = [0.0] * n
    prev_gray = cv2.cvtColor(frames[0], cv2.COLOR_RGB2GRAY).astype(np.float32)
    for i in range(1, n):
        cur_gray = cv2.cvtColor(frames[i], cv2.COLOR_RGB2GRAY).astype(np.float32)
        change_scores[i] = float(np.mean(np.abs(cur_gray - prev_gray)) / 255.0)
        prev_gray = cur_gray

    # Always include first usable anchor (index 0) and last anchor (n - 1)
    chosen_set = {0, n - 1}
    # Partition middle into (max_keyframes - 2) buckets and pick the strongest action peak in each bucket
    middle_slots = max_keyframes - 2
    if middle_slots > 0:
        edges = np.linspace(1, n - 1, middle_slots + 1)
        for b in range(middle_slots):
            lo = int(edges[b])
            hi = max(lo + 1, int(edges[b + 1]))
            best_i = max(range(lo, min(hi, n - 1)), key=lambda idx: change_scores[idx])
            chosen_set.add(best_i)

    # Backfill if any bucket collapsed
    if len(chosen_set) < max_keyframes:
        step = (n - 1) / float(max_keyframes - 1)
        for i in range(max_keyframes):
            chosen_set.add(int(round(i * step)))
            if len(chosen_set) >= max_keyframes:
                break

    chosen = sorted(chosen_set)[:max_keyframes]
    return [(timestamps_ms[i], frames[i]) for i in chosen]


def _build_contact_sheet_in_memory(keyframes: List[Tuple[int, object]], is_portrait: bool = False) -> object:
    """
    Assemble 4-8 high-detail keyframes with timestamp badges [00:03] into a single RGB Contact Sheet in RAM.
    Uses higher-resolution tiles (270x480 portrait / 480x270 landscape) so Qwen2.5-VL-7B can read
    fine product details, ports, screens, dishes, and Vietnamese signage accurately.
    """
    if Image is None or not keyframes:
        return None

    n = len(keyframes)
    cols = 2 if n <= 4 else (3 if n <= 6 else 4)
    rows = math.ceil(n / cols)
    tile_w, tile_h = (270, 480) if is_portrait else (480, 270)
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), (12, 12, 12))
    draw = ImageDraw.Draw(sheet)

    for idx, (t_ms, arr) in enumerate(keyframes):
        r, c = divmod(idx, cols)
        tile = Image.fromarray(arr).resize((tile_w, tile_h))
        x0, y0 = c * tile_w, r * tile_h
        sheet.paste(tile, (x0, y0))
        sec = t_ms // 1000
        badge = f"[{sec // 60:02d}:{sec % 60:02d}]"
        draw.rectangle([x0 + 4, y0 + 4, x0 + 82, y0 + 26], fill=(0, 0, 0))
        draw.text((x0 + 9, y0 + 8), badge, fill=(255, 214, 10))

    return sheet


def _analyze_contact_sheet_vlm(
    keyframes: List[Tuple[int, object]],
    duration_ms: int,
    is_portrait: bool = False,
    culinary_mode: bool = False,
    custom_brief: str = "",
    topic_hints: Optional[List[str]] = None,
) -> Tuple[str, List[Dict[str, object]], List[str], List[str]]:
    """
    Run MLX-VLM (Qwen2.5-VL-7B-Instruct-4bit) once on the HD in-memory Contact Sheet
    to produce rich dish/product descriptions, timestamped action_timeline, visible OCR text,
    and semantic `matched_topics` aligned with A-Roll speech or Custom Brief.
    """
    global _vlm_cache, _vlm_warned
    fallback_timeline = [
        {"t_ms": t_ms, "desc": "Long timelapse/static segment" if duration_ms >= 60_000 else "Visual B-roll segment"}
        for t_ms, _ in keyframes
    ]

    if mlx_vlm is None or Image is None or not keyframes:
        if not _vlm_warned:
            _vlm_warned = True
            print("[Vision] mlx-vlm not installed -> using lightweight action placeholders.", flush=True)
        overall = "Long timelapse/static clip" if duration_ms >= 60_000 else "Visual B-Roll clip"
        return overall, fallback_timeline, [], []

    sheet = _build_contact_sheet_in_memory(keyframes, is_portrait=is_portrait)
    if sheet is None:
        return "Visual B-Roll clip", fallback_timeline, [], []

    ts_list = ", ".join(f"[{t // 60000:02d}:{(t // 1000) % 60:02d}]" for t, _ in keyframes)
    try:
        with _vlm_lock:
            if _vlm_cache is None:
                vlm_target, is_local = resolve_local_hf_model(VLM_MODEL_REPO)
                print(f"[Vision] Loading MLX-VLM ({VLM_MODEL_REPO}, {'local cache - offline' if is_local else 'downloading from HF'}) on Apple Silicon GPU...", flush=True)
                model, processor = mlx_vlm.load(vlm_target)
                config = mlx_vlm.utils.load_config(vlm_target)
                _vlm_cache = (model, processor, config)

            model, processor, config = _vlm_cache
            if culinary_mode:
                # CRITICAL: Keep VLM 100% OBJECTIVE — NEVER inject user's brief dish names here,
                # otherwise Qwen-VL suffers confirmation bias and mislabels every dish with the main dish name!
                prompt_text = (
                    f"This grid shows sequential frames from one restaurant video clip at timestamps {ts_list}. "
                    "Describe ONLY what you physically and objectively see (do NOT guess restaurant/dish names unless printed on a sign). "
                    "For each timestamp on its OWN line write: "
                    "[MM:SS] <WIDE|MEDIUM|CLOSEUP> - <exact physical appearance of the container/object (e.g. claypot soup with thick white noodles, bamboo tube/skewer with dipping sauce, small white rice cakes on mini plates, shredded green salad with herbs, boiling stock pot on stove, green storefront sign, printed menu, empty dining room) and exact hand action> (under 18 words). "
                    "On the final separate line write: VISIBLE_TEXT: <exact text clearly printed on sign/menu, or NONE>."
                )
                max_tok = 280
            else:
                # Objective physical description for Tech/Vlog B-Roll (no leading bias)
                prompt_text = (
                    f"This grid shows sequential frames from one video clip at timestamps {ts_list}. "
                    "Describe ONLY what you physically and objectively see in each frame. "
                    "For each timestamp on its OWN line write: "
                    "[MM:SS] <WIDE|MEDIUM|CLOSEUP> - <exact visible object/part (e.g. 3 rotary shaver blades, USB-C port, LED battery display, metal body, travel pouch, water rinse, hand pressing button) and exact action> (under 16 words). "
                    "On the final separate line write: VISIBLE_TEXT: <exact printed brand/model/numbers clearly readable, or NONE>."
                )
                max_tok = 250
            try:
                formatted = apply_chat_template(processor, config, prompt_text, num_images=1, enable_thinking=False)
            except TypeError:
                formatted = apply_chat_template(processor, config, prompt_text, num_images=1)
            output = mlx_vlm.generate(model, processor, formatted, [sheet], max_tokens=max_tok, repetition_penalty=1.12, verbose=False)
            raw_text = output.text if hasattr(output, "text") else str(output)
            if "</think>" in raw_text:
                raw_text = raw_text.split("</think>", 1)[-1].strip()
            raw_text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()

        # Anti-hallucination guard: reject garbage outputs like "!!!!!!!!!!"
        alnum_chars = sum(1 for ch in raw_text if ch.isalnum())
        if len(raw_text) > 10 and (alnum_chars / max(1, len(raw_text))) < 0.35:
            return "Close-up B-Roll clip", fallback_timeline, [], []

        parsed_timeline: List[Dict[str, object]] = []
        detected_text: List[str] = []
        for line in raw_text.splitlines():
            stripped = line.strip()
            if stripped.upper().startswith("VISIBLE_TEXT:"):
                val = stripped.split(":", 1)[1].strip()
                if val and val.upper() != "NONE":
                    detected_text = [x.strip() for x in val.split(",") if x.strip() and x.strip().upper() != "NONE"]
                continue
            m = re.match(r"^\s*\[?(\d{1,2}):(\d{2})\]?\s*[:\-]?\s*(.+)$", stripped)
            if m:
                mins, secs, desc = int(m.group(1)), int(m.group(2)), m.group(3).strip()
                # Strip any stray trailing VISIBLE_TEXT / MATCHED_TOPICS leaked onto the same line
                desc = re.sub(r"\s*(?:VISIBLE_TEXT|MATCHED_TOPICS)\s*:.*$", "", desc, flags=re.IGNORECASE).strip()
                if desc:
                    parsed_timeline.append({"t_ms": (mins * 60 + secs) * 1000, "desc": desc})

        if parsed_timeline:
            def _fmt_t(ms: int) -> str:
                s = max(0, int(ms) // 1000)
                return f"[{s // 60:02d}:{s % 60:02d}]"
            overall = " -> ".join(f"{_fmt_t(item['t_ms'])} {item['desc']}" for item in parsed_timeline[:6])
            return overall, parsed_timeline, detected_text, []

        clean_one = " ".join(raw_text.strip().split())[:180]
        return clean_one or "Visual B-Roll clip", [{"t_ms": keyframes[0][0], "desc": clean_one}], detected_text, []
    except Exception as exc:
        print(f"[WARN] MLX-VLM contact-sheet skipped: {exc}", flush=True)
        return ("Long timelapse/static clip" if duration_ms >= 60_000 else "Visual B-Roll clip"), fallback_timeline, [], []


def _compute_quality_and_best_window(
    frames: List[object],
    timestamps_ms: List[int],
    blur_scores: List[float],
    shake_scores: List[float],
    duration_ms: int,
    window_target_ms: int = 2200,
) -> Tuple[float, Dict[str, int], Optional[object]]:
    """
    Score visual aesthetic quality (0..100: sharpness, smoothness, balanced exposure, food color vibrancy),
    find the sharpest/steadiest ~2.2s window inside the clip (skipping camera raise/lower at head/tail),
    and compute a normalized HSV histogram for duplicate-angle culling.
    """
    if not frames or cv2 is None or np is None:
        return 60.0, {"in_ms": 0, "out_ms": min(duration_ms, window_target_ms)}, None

    n = len(frames)
    # Sharpness (0..45 pts), Smoothness (0..25 pts), Exposure (0..15 pts), Color Vibrancy (0..15 pts)
    frame_scores: List[float] = []
    for i, fr in enumerate(frames):
        sharp_pts = min(45.0, (blur_scores[i] / 220.0) * 45.0)
        smooth_pts = max(0.0, 25.0 * (1.0 - min(1.0, shake_scores[i] / 0.22)))
        hsv = cv2.cvtColor(fr, cv2.COLOR_RGB2HSV)
        val_mean = float(hsv[:, :, 2].mean())
        sat_mean = float(hsv[:, :, 1].mean())
        # Ideal brightness around 90..190; penalize very dark (<45) or blown out (>235)
        if 80.0 <= val_mean <= 195.0:
            exp_pts = 15.0
        else:
            dist = min(abs(val_mean - 80.0), abs(val_mean - 195.0))
            exp_pts = max(0.0, 15.0 - (dist / 70.0) * 15.0)
        vib_pts = min(15.0, (sat_mean / 120.0) * 15.0)
        frame_scores.append(sharp_pts + smooth_pts + exp_pts + vib_pts)

    # Pick best center frame (prefer middle 15%..85% of clip to avoid shaky head/tail)
    lo = 1 if n >= 5 else 0
    hi = n - 1 if n >= 5 else n
    best_idx = max(range(lo, hi), key=lambda idx: frame_scores[idx])
    best_center_ms = timestamps_ms[best_idx]
    half_win = window_target_ms // 2
    b_in = max(0, best_center_ms - half_win)
    b_out = min(duration_ms, b_in + window_target_ms)
    if b_out - b_in < min(duration_ms, 1200):
        b_in = max(0, duration_ms - min(duration_ms, window_target_ms))
        b_out = duration_ms

    overall_quality = round(float(np.percentile(frame_scores, 75)), 1)

    # Normalized 2D Hue-Saturation histogram of best frame for duplicate-angle detection
    best_hsv = cv2.cvtColor(frames[best_idx], cv2.COLOR_RGB2HSV)
    hist = cv2.calcHist([best_hsv], [0, 1], None, [24, 12], [0, 180, 0, 256])
    cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)

    return overall_quality, {"in_ms": int(b_in), "out_ms": int(b_out)}, hist


def quick_score_clip_in_memory(
    video_path: str,
    duration_ms: int,
    orig_width: int = 0,
    orig_height: int = 0,
    is_log_footage: bool = False,
) -> Dict[str, object]:
    """
    Fast Stage-1 OpenCV visual quality & duplicate-angle fingerprint (NO VLM).
    Allows culling 80-90 raw culinary clips down to top ~35-40 best shots before running Qwen2.5-VL.
    """
    is_portrait = (orig_height > orig_width) if (orig_width and orig_height) else False
    sample_w, sample_h = (160, 284) if is_portrait else (284, 160)
    frames, timestamps_ms = extract_frames_in_memory(
        video_path=video_path,
        duration_ms=duration_ms,
        width=sample_w,
        height=sample_h,
        is_log_footage=is_log_footage,
        max_frames=10,
    )
    if not frames or cv2 is None or np is None:
        return {
            "quality_score": 50.0,
            "best_window_ms": {"in_ms": 0, "out_ms": min(duration_ms, 2000)},
            "hist": None,
            "too_short": duration_ms < 900,
        }

    blur_scores: List[float] = []
    shake_scores: List[float] = [0.0]
    prev_gray = None
    for fr in frames:
        gray = cv2.cvtColor(fr, cv2.COLOR_RGB2GRAY)
        blur_scores.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
        if prev_gray is not None:
            shake_scores.append(float(np.mean(np.abs(gray.astype(np.float32) - prev_gray.astype(np.float32))) / 255.0))
        prev_gray = gray

    q_score, best_win, hist = _compute_quality_and_best_window(
        frames, timestamps_ms, blur_scores, shake_scores, duration_ms
    )
    return {
        "quality_score": q_score,
        "best_window_ms": best_win,
        "hist": hist,
        "too_short": duration_ms < 900,
    }


def cull_and_dedup_clips(
    scored_items: List[Dict[str, object]],
    max_keep: int = 40,
    min_quality: float = 28.0,
    dup_corr_thresh: float = 0.88,
) -> Tuple[List[int], Dict[str, int]]:
    """
    Stage-1 Smart Visual Culler for large culinary folders (e.g., 80-90 raw clips -> top ~35-40 best shots):
    1. Drop clips that are too short (< 0.9s) or too blurry/dark/shaky (quality < min_quality).
    2. Group consecutive/nearby near-duplicate takes (HSV histogram correlation >= dup_corr_thresh)
       and keep only the highest-quality take(s) per visual angle.
    3. If remaining clips exceed `max_keep`, pick the top `max_keep` by quality while preserving chronological order.
    """
    n = len(scored_items)
    if n <= max_keep:
        # Still drop obviously unusable clips (< 20 quality or < 0.9s)
        kept = [
            i for i, item in enumerate(scored_items)
            if not item.get("too_short") and float(item.get("quality_score", 50.0)) >= 20.0
        ]
        if not kept and n > 0:
            kept = list(range(n))
        return kept, {"total": n, "kept": len(kept), "dropped_low_quality": n - len(kept), "dropped_duplicate": 0}

    dropped_low = 0
    dropped_dup = 0
    candidates: List[int] = []
    for i, item in enumerate(scored_items):
        if item.get("too_short") or float(item.get("quality_score", 0.0)) < min_quality:
            dropped_low += 1
        else:
            candidates.append(i)

    # Deduplicate consecutive/nearby shots with nearly identical color/framing histogram
    deduped: List[int] = []
    if cv2 is not None:
        i = 0
        while i < len(candidates):
            cluster = [candidates[i]]
            base_hist = scored_items[candidates[i]].get("hist")
            j = i + 1
            while j < len(candidates) and (j - i) <= 5:
                h_j = scored_items[candidates[j]].get("hist")
                if base_hist is not None and h_j is not None:
                    corr = float(cv2.compareHist(base_hist, h_j, cv2.HISTCMP_CORREL))
                    if corr >= dup_corr_thresh:
                        cluster.append(candidates[j])
                        j += 1
                        continue
                break
            # Keep only the single highest quality take in each duplicate cluster (or top 2 if cluster >= 4)
            cluster.sort(key=lambda idx: float(scored_items[idx].get("quality_score", 0.0)), reverse=True)
            keep_n = 2 if (len(cluster) >= 4 and n <= 60) else 1
            deduped.extend(cluster[:keep_n])
            dropped_dup += max(0, len(cluster) - keep_n)
            i = j
    else:
        deduped = candidates

    # Cap to top `max_keep` by quality score, then restore chronological order
    if len(deduped) > max_keep:
        by_q = sorted(deduped, key=lambda idx: float(scored_items[idx].get("quality_score", 0.0)), reverse=True)
        dropped_low += len(deduped) - max_keep
        kept = sorted(by_q[:max_keep])
    else:
        kept = sorted(deduped)

    if not kept and n > 0:
        kept = sorted(range(n), key=lambda idx: float(scored_items[idx].get("quality_score", 0.0)), reverse=True)[: min(n, max_keep)]
        kept.sort()

    return kept, {
        "total": n,
        "kept": len(kept),
        "dropped_low_quality": dropped_low,
        "dropped_duplicate": dropped_dup,
    }


def score_and_tag_all_clips(
    scored_items: List[Dict[str, object]],
    min_quality: float = 35.0,
    top_quality: float = 78.0,
    dup_corr_thresh: float = 0.88,
) -> Tuple[List[str], Dict[str, int]]:
    """
    Non-destructive footage scorer for Gemini:
    Evaluates 100% of clips WITHOUT dropping any file, assigning each clip a clear recommendation tag:
      - "TOP_PICK": Sharp, stable, vibrant, unique angle (high priority for Gemini)
      - "USABLE": Good quality clip
      - "DUPLICATE_ANGLE": Visually very similar to a higher-scoring nearby take
      - "LOW_QUALITY": Too short (<0.9s), blurry, dark, or shaky
    """
    n = len(scored_items)
    labels = ["USABLE"] * n
    low_cnt = 0
    dup_cnt = 0
    top_cnt = 0

    for i, item in enumerate(scored_items):
        q = float(item.get("quality_score", 60.0))
        if item.get("too_short") or q < min_quality:
            labels[i] = "LOW_QUALITY"
            low_cnt += 1
        elif q >= top_quality:
            labels[i] = "TOP_PICK"

    # Flag visually near-identical consecutive takes so Gemini knows which take in each cluster is best
    if cv2 is not None:
        i = 0
        while i < n:
            if labels[i] == "LOW_QUALITY":
                i += 1
                continue
            cluster = [i]
            base_hist = scored_items[i].get("hist")
            j = i + 1
            while j < n and (j - i) <= 5:
                if labels[j] == "LOW_QUALITY":
                    j += 1
                    continue
                h_j = scored_items[j].get("hist")
                if base_hist is not None and h_j is not None:
                    corr = float(cv2.compareHist(base_hist, h_j, cv2.HISTCMP_CORREL))
                    if corr >= dup_corr_thresh:
                        cluster.append(j)
                        j += 1
                        continue
                break
            if len(cluster) > 1:
                best_in_cluster = max(cluster, key=lambda idx: float(scored_items[idx].get("quality_score", 0.0)))
                for idx in cluster:
                    if idx != best_in_cluster:
                        labels[idx] = "DUPLICATE_ANGLE"
                        dup_cnt += 1
            i = j

    top_cnt = sum(1 for lb in labels if lb == "TOP_PICK")
    usable_cnt = sum(1 for lb in labels if lb == "USABLE")
    return labels, {
        "total": n,
        "top_pick": top_cnt,
        "usable": usable_cnt,
        "duplicate_angle": dup_cnt,
        "low_quality": low_cnt,
    }


def _detect_action_peaks(
    frames: List[object],
    timestamps_ms: List[int],
    blur_scores: List[float],
    duration_ms: int,
    max_peaks: int = 3,
) -> List[Dict[str, int]]:
    """
    Distinguish purposeful Subject Motion (center 55% moving) from Camera Shake (border moving)
    to find the cleanest, tightest 1.8s–3.2s action sub-clips (trimming dead-air head/tail).
    """
    if not frames or len(frames) < 3 or cv2 is None or np is None:
        return [{"in_ms": 0, "out_ms": min(duration_ms, 2500)}]

    n = len(frames)
    h, w, _ = frames[0].shape
    y1, y2 = int(h * 0.22), int(h * 0.78)
    x1, x2 = int(w * 0.22), int(w * 0.78)

    grays = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY).astype(np.float32) for f in frames]
    action_scores: List[float] = [0.0] * n
    for i in range(1, n):
        diff = np.abs(grays[i] - grays[i - 1]) / 255.0
        center_motion = float(np.mean(diff[y1:y2, x1:x2]))
        total_motion = float(np.mean(diff))
        border_motion = max(0.0, (total_motion - center_motion * 0.31) / 0.69)
        sharp_norm = min(1.0, blur_scores[i] / 200.0)
        # Reward clear center subject action when border camera shake is low
        score = sharp_norm * (center_motion * 2.5 - border_motion * 1.4 + 0.15)
        # Slightly penalize very first & very last frame (camera raise/lower)
        if i == 0 or i == n - 1:
            score *= 0.6
        action_scores[i] = max(0.0, score)

    # Pick up to `max_peaks` non-overlapping peak windows (~2.2s–2.8s each)
    win_ms = 2400 if duration_ms >= 5000 else min(duration_ms, 2000)
    ranked = sorted(range(n), key=lambda idx: action_scores[idx], reverse=True)
    peaks: List[Dict[str, int]] = []
    for idx in ranked:
        if len(peaks) >= max_peaks:
            break
        center_t = timestamps_ms[idx]
        p_in = max(0, center_t - win_ms // 2)
        p_out = min(duration_ms, p_in + win_ms)
        if p_out - p_in < 1000:
            continue
        if any(not (p_out <= ex["in_ms"] + 400 or p_in >= ex["out_ms"] - 400) for ex in peaks):
            continue
        peaks.append({"in_ms": int(p_in), "out_ms": int(p_out)})

    peaks.sort(key=lambda item: item["in_ms"])
    return peaks or [{"in_ms": 0, "out_ms": min(duration_ms, 2400)}]


def _detect_camera_motion(frames: List[object]) -> Dict[str, object]:
    """
    Estimate dominant camera movement direction (static, pan_left, pan_right, tilt_up, tilt_down,
    zoom_in, zoom_out, handheld) using lightweight OpenCV Farneback optical flow in RAM (~6ms/clip).
    Helps the AI Director pick motion-matched transitions (e.g. slide on pan, zoom on push-in).
    """
    if not frames or len(frames) < 2 or cv2 is None or np is None:
        return {"direction": "static", "magnitude": 0.0}
    try:
        step = max(1, len(frames) // 5)
        sampled = frames[::step][:6]
        if len(sampled) < 2:
            return {"direction": "static", "magnitude": 0.0}

        dxs, dys, divs = [], [], []
        prev = cv2.resize(cv2.cvtColor(sampled[0], cv2.COLOR_RGB2GRAY), (120, 120))
        h, w = prev.shape
        cy, cx = h / 2.0, w / 2.0
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        rx = (xx - cx) / max(1.0, cx)
        ry = (yy - cy) / max(1.0, cy)

        for fr in sampled[1:]:
            cur = cv2.resize(cv2.cvtColor(fr, cv2.COLOR_RGB2GRAY), (120, 120))
            flow = cv2.calcOpticalFlowFarneback(prev, cur, None, 0.5, 2, 11, 2, 5, 1.1, 0)
            fx, fy = flow[:, :, 0], flow[:, :, 1]
            # Image flow moves opposite to camera pan
            dxs.append(float(-np.median(fx)))
            dys.append(float(-np.median(fy)))
            # Radial divergence detects zoom_in (positive outward flow) vs zoom_out
            radial = float(np.mean(fx * rx + fy * ry))
            divs.append(radial)
            prev = cur

        mean_dx = float(np.mean(dxs))
        mean_dy = float(np.mean(dys))
        mean_div = float(np.mean(divs))
        mag = round(float(math.hypot(mean_dx, mean_dy)), 2)

        if mag < 0.45 and abs(mean_div) < 0.25:
            direction = "static"
        elif abs(mean_div) > 0.35 and abs(mean_div) > mag * 0.45:
            direction = "zoom_in" if mean_div > 0 else "zoom_out"
        elif abs(mean_dx) >= abs(mean_dy) * 1.35 and abs(mean_dx) >= 0.65:
            direction = "pan_right" if mean_dx > 0 else "pan_left"
        elif abs(mean_dy) >= abs(mean_dx) * 1.35 and abs(mean_dy) >= 0.65:
            direction = "tilt_down" if mean_dy > 0 else "tilt_up"
        else:
            direction = "handheld"

        return {"direction": direction, "magnitude": mag}
    except Exception:
        return {"direction": "static", "magnitude": 0.0}


def prepare_clip_vision_in_memory(
    video_path: str,
    duration_ms: int,
    is_log_footage: bool = False,
    describe_scene: bool = True,
    orig_width: int = 0,
    orig_height: int = 0,
) -> Dict[str, object]:
    """
    Single-pass CPU/VideoToolbox vision preparation (100% lock-free, runs across ALL M4 Pro CPU cores!):
    Decodes video ONCE, computes blur/shake/quality/best_window/action_peaks/safe_zone/color_hist,
    and pre-renders the HD Contact Sheet in RAM so Stage-2 GPU (Qwen2.5-VL-7B) never waits for FFmpeg.
    """
    is_portrait = (orig_height > orig_width) if (orig_width and orig_height) else False
    sample_w, sample_h = (270, 480) if is_portrait else (480, 270)
    frames, timestamps_ms = extract_frames_in_memory(
        video_path=video_path,
        duration_ms=duration_ms,
        width=sample_w,
        height=sample_h,
        is_log_footage=is_log_footage,
    )

    if not frames or cv2 is None or np is None:
        trim_ms = min(300, duration_ms // 10)
        in_ms = trim_ms
        out_ms = max(in_ms + 500, duration_ms - trim_ms)
        fallback_seg = UsableSegment(
            in_ms=in_ms,
            out_ms=min(out_ms, duration_ms),
            blur_score=85.0,
            shake_score=0.12,
            energy_level="medium",
            visual_description="Visual B-Roll clip",
            action_timeline=[],
            detected_text=[],
            safe_text_zone={"aspect": "9:16" if is_portrait else "16:9", "zone": "top_center", "recommended_x": 0.0, "recommended_y": 0.61, "recommended_font_size": 14.0, "avoid_text": False, "face_detected": False},
            tags=["b-roll", "in-memory-fallback"],
            visual_quality_score=50.0,
            recommended_use="LOW_QUALITY" if duration_ms < 900 else "USABLE",
            best_window_ms={"in_ms": in_ms, "out_ms": min(out_ms, in_ms + 2200)},
            action_peaks_ms=[{"in_ms": in_ms, "out_ms": min(out_ms, in_ms + 2200)}],
            matched_topics=[],
        )
        return {
            "usable": fallback_seg,
            "quality_score": 50.0,
            "hist": None,
            "too_short": duration_ms < 900,
            "keyframes": [],
            "contact_sheet": None,
            "is_portrait": is_portrait,
            "duration_ms": duration_ms,
            "describe_scene": False,
        }

    blur_scores: List[float] = []
    shake_scores: List[float] = [0.0]

    prev_gray = None
    for frame in frames:
        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        blur_scores.append(lap_var)
        if prev_gray is not None:
            diff = float(np.mean(np.abs(gray.astype(np.float32) - prev_gray.astype(np.float32))) / 255.0)
            shake_scores.append(diff)
        prev_gray = gray

    blur_threshold = max(25.0, float(np.percentile(blur_scores, 20)))
    shake_threshold = 0.24

    usable_indices = [
        i for i in range(len(frames))
        if blur_scores[i] >= blur_threshold and shake_scores[i] <= shake_threshold
    ]

    if usable_indices:
        in_ms = timestamps_ms[usable_indices[0]]
        last_idx = usable_indices[-1]
        out_ms = duration_ms if last_idx == len(frames) - 1 else min(duration_ms, timestamps_ms[last_idx] + 1000)
        out_ms = min(duration_ms, max(in_ms + 500, out_ms))
    else:
        in_ms = 0
        out_ms = duration_ms

    avg_blur = round(float(np.mean(blur_scores)), 2)
    avg_shake = round(float(np.mean(shake_scores)), 4)

    if avg_shake > 0.12:
        energy = "high"
    elif avg_shake < 0.04:
        energy = "low"
    else:
        energy = "medium"

    mid_idx = len(frames) // 2
    mid_frame = frames[mid_idx]
    safe_zone = analyze_text_safe_zone(mid_frame, orig_width=orig_width, orig_height=orig_height, ane_data=None)
    quality_score, best_window_ms, hist = _compute_quality_and_best_window(
        frames, timestamps_ms, blur_scores, shake_scores, duration_ms
    )
    action_peaks = _detect_action_peaks(frames, timestamps_ms, blur_scores, duration_ms, max_peaks=3)
    cam_motion = _detect_camera_motion(frames)
    tags = _tag_frames_with_vision(mid_frame, is_log_footage, energy)
    if duration_ms >= 60_000 and energy == "low":
        tags.append("candidate:timelapse")

    # Uniform time-based batching for VLM (stored as compact in-memory JPEG bytes so 16GB RAM machines stay lean!)
    contact_sheets: List[Tuple[bytes, List[int]]] = []
    if describe_scene:
        all_kf = list(zip(timestamps_ms, frames))
        batch_size = 8 if len(all_kf) <= 8 else 6
        for b_start in range(0, len(all_kf), batch_size):
            batch_kf = all_kf[b_start : b_start + batch_size]
            b_sheet = _build_contact_sheet_in_memory(batch_kf, is_portrait=is_portrait)
            if b_sheet is not None:
                buf = io.BytesIO()
                b_sheet.save(buf, format="JPEG", quality=85)
                contact_sheets.append((buf.getvalue(), [t for t, _ in batch_kf]))
                b_sheet.close()

    # Never demote bokeh / S-Log3 footage to LOW_QUALITY via OpenCV sharpness score; only flag clips < 800ms
    rec_use = "LOW_QUALITY" if duration_ms < 800 else ("TOP_PICK" if quality_score >= 78.0 else "USABLE")
    usable_obj = UsableSegment(
        in_ms=in_ms,
        out_ms=out_ms,
        blur_score=avg_blur,
        shake_score=avg_shake,
        energy_level=energy,
        visual_description="A-Roll Host clip" if not describe_scene else "Visual B-Roll clip",
        action_timeline=[],
        detected_text=[],
        safe_text_zone=safe_zone,
        tags=tags,
        visual_quality_score=quality_score,
        recommended_use=rec_use,
        best_window_ms=best_window_ms,
        action_peaks_ms=action_peaks,
        matched_topics=[],
        camera_motion=cam_motion,
    )
    return {
        "usable": usable_obj,
        "quality_score": quality_score,
        "hist": hist,
        "too_short": duration_ms < 800,
        "contact_sheets": contact_sheets,
        "is_portrait": is_portrait,
        "duration_ms": duration_ms,
        "describe_scene": describe_scene,
    }


def run_vlm_on_prepared_clip(
    prepared: Dict[str, object],
    culinary_mode: bool = False,
) -> UsableSegment:
    """Run local VLM (Qwen3.5-9B-MLX-8bit) across ALL uniform contact-sheet batches of a clip."""
    usable: UsableSegment = prepared["usable"]  # type: ignore
    sheets: List[Tuple[object, List[int]]] = prepared.get("contact_sheets") or []  # type: ignore
    duration_ms = int(prepared.get("duration_ms", 5000))

    if not prepared.get("describe_scene") or not sheets:
        return usable

    merged_timeline: List[Dict[str, object]] = []
    seen_ts: set = set()
    merged_text: List[str] = list(usable.detected_text)
    seen_low = {t.lower() for t in merged_text}

    for sheet_payload, batch_ts in sheets:
        if isinstance(sheet_payload, (bytes, bytearray)) and Image is not None:
            sheet_img = Image.open(io.BytesIO(sheet_payload)).convert("RGB")
        else:
            sheet_img = sheet_payload
        _, b_tl, b_txt, _ = _analyze_prebuilt_sheet_vlm(
            sheet=sheet_img,
            kf_timestamps=batch_ts,
            duration_ms=duration_ms,
            culinary_mode=culinary_mode,
        )
        if isinstance(sheet_payload, (bytes, bytearray)) and hasattr(sheet_img, "close"):
            try:
                sheet_img.close()
            except Exception:
                pass
        for item in b_tl:
            t_key = int(item.get("t_ms", 0))
            if t_key not in seen_ts:
                seen_ts.add(t_key)
                merged_timeline.append(item)
        for t in b_txt:
            if t.lower() not in seen_low:
                seen_low.add(t.lower())
                merged_text.append(t)

    merged_timeline.sort(key=lambda x: int(x.get("t_ms", 0)))
    if merged_timeline:
        def _fmt_t(ms: int) -> str:
            s = max(0, int(ms) // 1000)
            return f"[{s // 60:02d}:{s % 60:02d}]"
        usable.visual_description = " -> ".join(f"{_fmt_t(int(item['t_ms']))} {item['desc']}" for item in merged_timeline[:16])
    usable.action_timeline = merged_timeline
    usable.detected_text = merged_text[:12]
    usable.matched_topics = []
    # Release PIL image memory immediately after GPU forward pass
    prepared["contact_sheets"] = []
    return usable


def _analyze_prebuilt_sheet_vlm(
    sheet: object,
    kf_timestamps: List[int],
    duration_ms: int,
    culinary_mode: bool = False,
) -> Tuple[str, List[Dict[str, object]], List[str], List[str]]:
    global _vlm_cache, _vlm_warned
    fallback_timeline = [
        {"t_ms": t_ms, "desc": "Long timelapse/static segment" if duration_ms >= 60_000 else "Visual B-roll segment"}
        for t_ms in kf_timestamps
    ]
    if sheet is None or not kf_timestamps:
        return ("Long timelapse/static clip" if duration_ms >= 60_000 else "Visual B-Roll clip"), fallback_timeline, [], []
    is_win_vlm = (mlx_vlm is None and os.name == "nt")
    if mlx_vlm is None and not is_win_vlm:
        if not _vlm_warned:
            _vlm_warned = True
            print("[Vision] mlx-vlm not installed -> using lightweight action placeholders.", flush=True)
        return ("Long timelapse/static clip" if duration_ms >= 60_000 else "Visual B-Roll clip"), fallback_timeline, [], []

    ts_list = ", ".join(f"[{t // 60000:02d}:{(t // 1000) % 60:02d}]" for t in kf_timestamps)
    if culinary_mode:
        prompt_text = (
            f"This grid shows sequential frames from one restaurant video clip at timestamps {ts_list}. "
            "Describe ONLY what you physically and objectively see (do NOT guess restaurant/dish names unless printed on a sign). "
            "For each timestamp on its OWN line write: "
            "[MM:SS] <WIDE|MEDIUM|CLOSEUP> - <exact physical appearance of the container/object (e.g. claypot soup with thick white noodles, bamboo tube/skewer with dipping sauce, small white rice cakes on mini plates, shredded green salad with herbs, boiling stock pot on stove, green storefront sign, printed menu, empty dining room) and exact hand action> (under 18 words). "
            "On the final separate line write: VISIBLE_TEXT: <exact text clearly printed on sign/menu, or NONE>."
        )
        max_tok = 280
    else:
        prompt_text = (
            f"This grid shows sequential frames from one video clip at timestamps {ts_list}. "
            "Describe ONLY what you physically and objectively see in each frame. "
            "For each timestamp on its OWN line write: "
            "[MM:SS] <WIDE|MEDIUM|CLOSEUP> - <exact visible object/part (e.g. 3 rotary shaver blades, USB-C port, LED battery display, metal body, travel pouch, water rinse, hand pressing button) and exact action> (under 16 words). "
            "On the final separate line write: VISIBLE_TEXT: <exact printed brand/model/numbers clearly readable, or NONE>."
        )
        max_tok = 250

    try:
        if is_win_vlm:
            raw_text = _generate_win_vlm_text(sheet, prompt_text, max_tokens=max_tok) or ""
            if not raw_text:
                return ("Long timelapse/static clip" if duration_ms >= 60_000 else "Visual B-Roll clip"), fallback_timeline, [], []
        else:
            with _vlm_lock:
                if _vlm_cache is None:
                    vlm_target, is_local = resolve_local_hf_model(VLM_MODEL_REPO)
                    print(f"[Vision] Loading MLX-VLM ({VLM_MODEL_REPO}, {'local cache - offline' if is_local else 'downloading from HF'}) on Apple Silicon GPU...", flush=True)
                    model, processor = mlx_vlm.load(vlm_target)
                    config = mlx_vlm.utils.load_config(vlm_target)
                    _vlm_cache = (model, processor, config)

                model, processor, config = _vlm_cache
                try:
                    formatted = apply_chat_template(processor, config, prompt_text, num_images=1, enable_thinking=False)
                except TypeError:
                    formatted = apply_chat_template(processor, config, prompt_text, num_images=1)
                output = mlx_vlm.generate(model, processor, formatted, [sheet], max_tokens=max_tok, repetition_penalty=1.12, verbose=False)
                raw_text = output.text if hasattr(output, "text") else str(output)
        if "</think>" in raw_text:
            raw_text = raw_text.split("</think>", 1)[-1].strip()
        raw_text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()

        alnum_chars = sum(1 for ch in raw_text if ch.isalnum())
        if len(raw_text) > 10 and (alnum_chars / max(1, len(raw_text))) < 0.35:
            return "Close-up B-Roll clip", fallback_timeline, [], []

        parsed_timeline: List[Dict[str, object]] = []
        detected_text: List[str] = []
        for line in raw_text.splitlines():
            stripped = line.strip()
            if stripped.upper().startswith("VISIBLE_TEXT:"):
                val = stripped.split(":", 1)[1].strip()
                if val and val.upper() != "NONE":
                    detected_text = [x.strip() for x in val.split(",") if x.strip() and x.strip().upper() != "NONE"]
                continue
            m = re.match(r"^\s*\[?(\d{1,2}):(\d{2})\]?\s*[:\-]?\s*(.+)$", stripped)
            if m:
                mins, secs, desc = int(m.group(1)), int(m.group(2)), m.group(3).strip()
                desc = re.sub(r"\s*(?:VISIBLE_TEXT|MATCHED_TOPICS)\s*:.*$", "", desc, flags=re.IGNORECASE).strip()
                if desc:
                    parsed_timeline.append({"t_ms": (mins * 60 + secs) * 1000, "desc": desc})

        if parsed_timeline:
            def _fmt_t(ms: int) -> str:
                s = max(0, int(ms) // 1000)
                return f"[{s // 60:02d}:{s % 60:02d}]"
            overall = " -> ".join(f"{_fmt_t(item['t_ms'])} {item['desc']}" for item in parsed_timeline[:6])
            return overall, parsed_timeline, detected_text, []

        clean_one = " ".join(raw_text.strip().split())[:180]
        return clean_one or "Visual B-Roll clip", [{"t_ms": kf_timestamps[0], "desc": clean_one}], detected_text, []
    except Exception as exc:
        print(f"[WARN] MLX-VLM contact-sheet skipped: {exc}", flush=True)
        return ("Long timelapse/static clip" if duration_ms >= 60_000 else "Visual B-Roll clip"), fallback_timeline, [], []


def analyze_blur_and_shake(
    video_path: str,
    duration_ms: int,
    is_log_footage: bool = False,
    describe_scene: bool = True,
    orig_width: int = 0,
    orig_height: int = 0,
    culinary_mode: bool = False,
    custom_brief: str = "",
    topic_hints: Optional[List[str]] = None,
) -> UsableSegment:
    """Backward-compatible single-call wrapper combining CPU preparation + GPU VLM."""
    prep = prepare_clip_vision_in_memory(
        video_path=video_path,
        duration_ms=duration_ms,
        is_log_footage=is_log_footage,
        describe_scene=describe_scene,
        orig_width=orig_width,
        orig_height=orig_height,
    )
    return run_vlm_on_prepared_clip(prep, culinary_mode=culinary_mode)


def _tag_frames_with_vision(mid_frame: object, is_log: bool, energy: str) -> List[str]:
    tags = [f"energy:{energy}"]
    if is_log:
        tags.append("color:de-log-compensated")

    if np is not None and hasattr(mid_frame, "mean"):
        brightness = float(mid_frame.mean())
        if brightness < 75:
            tags.append("lighting:low-key")
        elif brightness > 175:
            tags.append("lighting:bright")
        else:
            tags.append("lighting:balanced")

    return tags
