#!/usr/bin/env python3
"""
caedit_win.py - CAedit v2.1 Native Windows Desktop App (PyWebView + Obsidian UI matching macOS).

Features:
  - 100% UI parity with macOS (3 tabs: Bộ Chủ Đề / Thiết lập & AI / Timeline Draft, big AI Agent/AI Chat toggle).
  - Real-time Hardware Telemetry (CPU / GPU / RAM / Disk) with accurate Windows on ARM64 (Snapdragon) detection.
  - Pure CapCut native engine (4 unified Theme Packs: Review, Vlog, Recap, Ẩm thực; Oswald + iCiel Panton).
  - Smart DeLog workflow: popup alert when LOG footage lacks .cube LUT + "Đổi file DeLog" button only for LOG videos.
  - Crash shield (native Windows error dialog + crash log) & automatic WebView2 Runtime bootstrap check.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from typing import Any, Dict, List, Optional
import webbrowser

APP_VERSION = "2.2.0-private"
IS_WIN = sys.platform == "win32"


def _resolve_roots() -> tuple[Path, Path]:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        engine_dir = exe_dir / "Engine"
        if not engine_dir.is_dir() and hasattr(sys, "_MEIPASS"):
            engine_dir = Path(sys._MEIPASS) / "Engine"  # type: ignore[attr-defined]
        return exe_dir, engine_dir
    app_root = Path(__file__).resolve().parent.parent
    return app_root, app_root / "Engine"


APP_ROOT, ENGINE_DIR = _resolve_roots()
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from platform_compat import (  # noqa: E402
    bootstrap_caedit_data_dir,
    get_caedit_data_root,
    get_capcut_drafts_root,
    get_fonts_dir,
    get_hardware_telemetry,
    get_luts_dir,
    get_models_dir,
    get_skills_dir,
    get_style_profiles_dir,
    get_theme_packs_dir_shared,
    get_vlm_hardware_recommendation,
    is_arm64_host,
)
from theme_packs import load_all_theme_packs  # noqa: E402

MODE_LABELS = {
    "review": "Review",
    "vlog": "Vlog",
    "recap": "Recap",
    "food_silent": "Ẩm thực",
}

STYLE_FILE_MAP = {
    "review": "EROS_Style_Review.json",
    "vlog": "EROS_Style_Vlog.json",
    "recap": "EROS_Style_Recap.json",
    "food_silent": "EROS_Style_Food_Silent.json",
}


def _win_clipboard_get() -> str:
    """Read UTF-16 text from Windows clipboard natively (works reliably in WebView2 file:// context)."""
    if IS_WIN:
        try:
            import ctypes
            CF_UNICODETEXT = 13
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            user32.GetClipboardData.restype = ctypes.c_void_p
            kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
            kernel32.GlobalLock.restype = ctypes.c_void_p
            kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
            if user32.OpenClipboard(0):
                try:
                    handle = user32.GetClipboardData(CF_UNICODETEXT)
                    if handle:
                        ptr = kernel32.GlobalLock(handle)
                        if ptr:
                            try:
                                return ctypes.wstring_at(ptr)
                            finally:
                                kernel32.GlobalUnlock(handle)
                finally:
                    user32.CloseClipboard()
        except Exception:
            pass
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return out or ""
    except Exception:
        return ""


def _win_clipboard_set(text: str) -> bool:
    """Write UTF-16 text to Windows clipboard natively (works reliably in WebView2 file:// context)."""
    if IS_WIN:
        try:
            import ctypes
            CF_UNICODETEXT = 13
            GMEM_MOVEABLE = 0x0002
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
            kernel32.GlobalAlloc.restype = ctypes.c_void_p
            kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
            kernel32.GlobalLock.restype = ctypes.c_void_p
            kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
            user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
            data = (text + "\0").encode("utf-16-le")
            h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if h_mem:
                ptr = kernel32.GlobalLock(h_mem)
                if ptr:
                    ctypes.memmove(ptr, data, len(data))
                    kernel32.GlobalUnlock(h_mem)
                    if user32.OpenClipboard(0):
                        try:
                            user32.EmptyClipboard()
                            user32.SetClipboardData(CF_UNICODETEXT, h_mem)
                            return True
                        finally:
                            user32.CloseClipboard()
        except Exception:
            pass
    try:
        p = subprocess.Popen(
            ["clip"],
            stdin=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        p.communicate(input=text.encode("utf-16-le"), timeout=3)
        return p.returncode == 0
    except Exception:
        return False


def _build_compact_director_context(adata: Dict[str, Any]) -> str:
    """Build compact 1:1 macOS-style Director Context (1-based #cue A-Roll SRT + Visual B-Roll Storyboard)."""
    clips = adata.get("clips") or []
    lines: List[str] = []

    ph = adata.get("product_hints") or {}
    pname = str(ph.get("extracted_product_name") or "").strip()
    ocr_texts = [str(x).strip() for x in (ph.get("detected_on_screen_text") or []) if str(x).strip()]
    if pname or ocr_texts:
        hint_parts = []
        if pname:
            hint_parts.append(f"Folder/Topic: {pname}")
        if ocr_texts:
            hint_parts.append(f"On-screen text (verify against Contact Sheet): {', '.join(ocr_texts[:6])}")
        lines.append("=== PROJECT HINTS ===")
        lines.extend(hint_parts)
        lines.append("")

    aroll_lines: List[str] = []
    cue_idx = 1
    for c in clips:
        roll = str(c.get("roll_type") or "")
        ssegs = c.get("speech_segments") or []
        if roll != "a_roll" and not (roll == "b_roll_with_voice" and ssegs):
            continue
        meta = c.get("metadata") or {}
        fpath = str(c.get("file_path") or meta.get("path") or meta.get("filename") or "")
        dur_s = float(meta.get("duration_ms") or 0) / 1000.0
        aroll_lines.append(f"FILE: {fpath} ({dur_s:.1f}s)")
        for s in ssegs:
            if str(s.get("take_status") or "KEEP").upper() == "DROP_BAD_TAKE":
                continue
            s0 = int(s.get("start_ms") or 0)
            s1 = int(s.get("end_ms") or 0)
            txt = str(s.get("text") or "").strip()
            if txt and s1 > s0:
                emph = "* " if str(s.get("emphasis_level") or "").lower() == "high" else ""
                aroll_lines.append(f"#{cue_idx} [{s0}..{s1}] {emph}{txt}")
                cue_idx += 1
        aroll_lines.append("")

    if aroll_lines:
        lines.append("=== A-ROLL SPEECH TIMELINE (1-based #cue IDs, `*` = vocal emphasis) ===")
        lines.extend(aroll_lines)

    broll_lines: List[str] = []
    for c in clips:
        roll = str(c.get("roll_type") or "")
        if roll == "a_roll":
            continue
        meta = c.get("metadata") or {}
        usable = c.get("usable_segment") or {}
        fpath = str(c.get("file_path") or meta.get("path") or meta.get("filename") or "")
        dur_ms = int(meta.get("duration_ms") or 0)
        rec = str(usable.get("recommended_use") or "USABLE")
        score = int(round(float(usable.get("visual_quality_score") or 80)))
        bw = usable.get("best_window_ms") or {}
        bw0 = float(bw.get("in_ms") or 0) / 1000.0
        bw1 = float(bw.get("out_ms") or dur_ms) / 1000.0
        broll_lines.append(f"FILE: {fpath} ({dur_ms/1000.0:.1f}s | {rec} q={score} | best {bw0:.1f}-{bw1:.1f}s)")
        at = usable.get("action_timeline") or []
        if at:
            spans: List[List[Any]] = []
            for idx, item in enumerate(at):
                t0 = int(item.get("t_ms") or 0)
                t1 = int(at[idx + 1].get("t_ms") or dur_ms) if idx + 1 < len(at) else dur_ms
                desc = str(item.get("desc") or "").strip()
                if not desc:
                    continue
                if spans and spans[-1][2] == desc:
                    spans[-1][1] = max(spans[-1][1], t1)
                else:
                    spans.append([t0, max(t0 + 500, t1), desc])
            for t0, t1, desc in spans:
                broll_lines.append(f"  {t0/1000.0:.1f}-{t1/1000.0:.1f}s: {desc}")
        elif usable.get("visual_description"):
            broll_lines.append(f"  0.0-{dur_ms/1000.0:.1f}s: {usable['visual_description']}")
        broll_lines.append("")

    if broll_lines:
        lines.append("=== VISUAL B-ROLL STORYBOARD ===")
        lines.extend(broll_lines)

    return "\n".join(lines).strip() or json.dumps(adata, ensure_ascii=False)[:60000]


def _normalize_plan_dict(obj: Dict[str, Any], folder_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Normalize minor LLM schema variants into canonical CAedit timeline schema & resolve file_path."""
    tl = obj.get("timeline")
    if isinstance(tl, list):
        tl = {"video_segments": tl, "audio_segments": [], "sfx_events": [], "text_segments": []}
        obj["timeline"] = tl
    if not isinstance(tl, dict):
        return None
    if not isinstance(tl.get("video_segments"), list):
        merged: List[Dict[str, Any]] = []
        for k, trk in (
            ("a_roll_segments", "a_roll"),
            ("a_roll", "a_roll"),
            ("b_roll_segments", "b_roll"),
            ("b_roll", "b_roll"),
            ("clips", None),
            ("segments", None),
        ):
            arr = tl.get(k)
            if isinstance(arr, list):
                for item in arr:
                    if isinstance(item, dict):
                        seg = dict(item)
                        if trk and not seg.get("track"):
                            seg["track"] = trk
                        merged.append(seg)
        if merged:
            tl["video_segments"] = merged

    # Build basename -> full path lookup from current footage folder so abbreviated LLM filenames always resolve
    name_map: Dict[str, str] = {}
    if folder_path and folder_path.is_dir():
        try:
            for f in folder_path.iterdir():
                if f.is_file():
                    name_map[f.name.lower()] = str(f)
                    name_map[f.stem.lower()] = str(f)
        except Exception:
            pass

    path_aliases = (
        "file_path", "path", "file", "filename", "file_name",
        "clip", "clip_name", "clip_path", "source", "source_file",
        "source_path", "video", "video_path", "media", "media_path",
    )
    for seg in tl.get("video_segments") or []:
        if not isinstance(seg, dict):
            continue
        fp = ""
        for alias in path_aliases:
            val = seg.get(alias)
            if isinstance(val, str) and val.strip():
                fp = val.strip()
                break
        if fp:
            p_obj = Path(fp)
            if not p_obj.is_file() and name_map:
                base_l = p_obj.name.lower()
                stem_l = p_obj.stem.lower()
                if base_l in name_map:
                    fp = name_map[base_l]
                elif stem_l in name_map:
                    fp = name_map[stem_l]
            seg["file_path"] = fp

    if not isinstance(tl.get("text_segments"), list):
        for k in ("text_overlays", "texts"):
            if isinstance(tl.get(k), list):
                tl["text_segments"] = tl[k]
                break
    if not isinstance(tl.get("sfx_events"), list):
        for k in ("sound_effects", "sfx"):
            if isinstance(tl.get(k), list):
                tl["sfx_events"] = tl[k]
                break
    return obj


def _extract_json_object(raw: str, folder_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Extract valid CAedit Director JSON even when wrapped in markdown fences or surrounding prose."""
    s = (raw or "").strip().lstrip("\ufeff")
    if not s:
        return None
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", s, flags=re.IGNORECASE)
    candidates = [m.group(1)] if m else []
    first = s.find("{")
    last = s.rfind("}")
    if first != -1 and last > first:
        candidates.append(s[first : last + 1])
    candidates.append(s)
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict) and "timeline" in obj:
                norm = _normalize_plan_dict(obj, folder_path=folder_path)
                if norm is not None:
                    return norm
        except Exception:
            continue
    return None


def _show_win_error(title: str, message: str) -> None:
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
            return
        except Exception:
            pass
    print(f"[{title}] {message}", file=sys.stderr)


def _check_webview2_installed() -> bool:
    if not IS_WIN:
        return True
    try:
        import winreg  # type: ignore
        guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        keys = [
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
            (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}"),
        ]
        for root, path in keys:
            try:
                with winreg.OpenKey(root, path) as k:
                    pv, _ = winreg.QueryValueEx(k, "pv")
                    if pv and str(pv) != "0.0.0.0":
                        return True
            except OSError:
                continue
    except Exception:
        return True
    return False


def _ensure_webview2_if_missing() -> None:
    if not IS_WIN or _check_webview2_installed():
        return
    local_installer = APP_ROOT / "redist" / "MicrosoftEdgeWebview2Setup.exe"
    if local_installer.is_file():
        try:
            subprocess.run([str(local_installer), "/silent", "/install"], timeout=180, check=False)
            return
        except Exception:
            pass
    try:
        import urllib.request
        tmp = Path(tempfile.gettempdir()) / "MicrosoftEdgeWebview2Setup.exe"
        urllib.request.urlretrieve("https://go.microsoft.com/fwlink/p/?LinkId=2124703", str(tmp))
        subprocess.run([str(tmp), "/silent", "/install"], timeout=180, check=False)
    except Exception:
        pass


def _detect_system_language() -> str:
    """Return 'vi' if OS UI language is Vietnamese, else 'en'."""
    if IS_WIN:
        try:
            import ctypes
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            # 0x042A = Vietnamese (vi-VN), primary lang ID 0x2A
            if (lang_id & 0x3FF) == 0x2A:
                return "vi"
            return "en"
        except Exception:
            pass
    try:
        import locale
        loc = (locale.getlocale()[0] or os.environ.get("LANG") or "").lower()
        return "vi" if loc.startswith("vi") else "en"
    except Exception:
        return "en"


class CAeditBridge:
    def __init__(self) -> None:
        self.data_root = get_caedit_data_root()
        self.data_root.mkdir(parents=True, exist_ok=True)
        # Seed editable templates/assets asynchronously so window opens instantaneously
        threading.Thread(target=bootstrap_caedit_data_dir, args=(APP_ROOT,), daemon=True).start()
        self.language: str = self._load_initial_language()
        self.auto_gain: bool = self._load_initial_auto_gain()
        self.logs: List[str] = []
        self.active_proc: Optional[subprocess.Popen[str]] = None
        self.is_running: bool = False
        self.progress_current: int = 0
        self.progress_total: int = 0
        self.current_phase: str = ""
        self.current_stage: str = ""
        self.detected_log_profiles: List[str] = []
        self.missing_luts: List[str] = []
        self.show_missing_delog_popup: bool = False
        self.contact_sheets: List[str] = []
        self.current_folder: Optional[Path] = None
        self._seen_agent_events: set[str] = set()
        self._lock = threading.Lock()
        self._window: Any = None
        # Warm up psutil cpu_percent baseline
        try:
            import psutil  # type: ignore
            psutil.cpu_percent(interval=None)
        except Exception:
            pass
        hw = get_hardware_telemetry()
        self._append_log(
            f"[SYS] CAedit v{APP_VERSION} · {hw['cpu_name']} ({hw['arch_label']}) · GPU: {hw['gpu_name']} · RAM {hw['ram_total_gb']}GB"
        )
        self._append_log(f"[SYS] Data dir: {self.data_root}")

    def _prefs_file(self) -> Path:
        p = self.data_root / "Cache" / "ui_prefs.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def _load_initial_language(self) -> str:
        try:
            pf = self._prefs_file()
            if pf.is_file():
                data = json.loads(pf.read_text(encoding="utf-8"))
                saved = str(data.get("language") or "").strip().lower()
                if saved in ("en", "vi"):
                    return saved
        except Exception:
            pass
        return _detect_system_language()

    def set_language(self, lang: str) -> Dict[str, Any]:
        code = "vi" if str(lang or "").strip().lower() == "vi" else "en"
        self.language = code
        try:
            pf = self._prefs_file()
            data = json.loads(pf.read_text(encoding="utf-8")) if pf.is_file() else {}
            data["language"] = code
            pf.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        return {"ok": True, "language": code}

    def _load_initial_auto_gain(self) -> bool:
        try:
            pf = self._prefs_file()
            if pf.is_file():
                data = json.loads(pf.read_text(encoding="utf-8"))
                if data.get("auto_gain") is not None:
                    return bool(data.get("auto_gain"))
        except Exception:
            pass
        return True

    def set_auto_gain(self, enabled: bool) -> Dict[str, Any]:
        val = bool(enabled)
        self.auto_gain = val
        try:
            pf = self._prefs_file()
            data = json.loads(pf.read_text(encoding="utf-8")) if pf.is_file() else {}
            data["auto_gain"] = val
            pf.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        return {"ok": True, "auto_gain": val}

    def on_closing(self) -> None:
        self.stop_active()

    def set_window(self, win: Any) -> None:
        self._window = win

    def _append_log(self, line: str) -> None:
        with self._lock:
            self.logs.append(line)
            if len(self.logs) > 400:
                self.logs = self.logs[-400:]

    def _python_exe(self) -> str:
        env_py = os.environ.get("CAEDIT_PYTHON", "").strip()
        if env_py and Path(env_py).is_file():
            return env_py
        for cand in (
            APP_ROOT / "python_env" / "python.exe",
            APP_ROOT / "python_env" / "Scripts" / "python.exe",
            APP_ROOT / "python_env" / "bin" / "python3",
        ):
            if cand.is_file():
                return str(cand)
        if not getattr(sys, "frozen", False):
            return sys.executable
        return shutil.which("python") or shutil.which("python3") or "python"

    @staticmethod
    def _is_pe_arm64(exe_path: str) -> bool:
        """Read Windows PE header machine type (0xAA64 = ARM64) so we know if python_env is native ARM64."""
        try:
            with open(exe_path, "rb") as f:
                if f.read(2) != b"MZ":
                    return False
                f.seek(0x3C)
                pe_off = int.from_bytes(f.read(4), "little")
                f.seek(pe_off)
                if f.read(4) != b"PE\x00\x00":
                    return False
                machine = int.from_bytes(f.read(2), "little")
                return machine == 0xAA64
        except Exception:
            return False

    def _build_env(self, theme_pack_id: str = "auto", vlm_tier: str = "4b") -> Dict[str, str]:
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        models_dir = get_models_dir()
        env["CAEDIT_DATA_DIR"] = str(self.data_root)
        env["HF_HOME"] = str(models_dir)
        env["HUGGINGFACE_HUB_CACHE"] = str(models_dir / "hub")
        env["CAEDIT_THEME_PACKS_DIR"] = str(get_theme_packs_dir_shared())
        env["CAEDIT_STYLE_PROFILES_DIR"] = str(get_style_profiles_dir())
        env["CAEDIT_THEME_PACK_ID"] = theme_pack_id
        env["CAEDIT_AUTO_GAIN"] = "1" if self.auto_gain else "0"
        env["CAEDIT_VLM_TIER"] = (vlm_tier or "4b").strip().lower()
        # Put bundled ffmpeg on PATH first
        ffmpeg_dir = APP_ROOT / "bin"
        if ffmpeg_dir.is_dir():
            env["PATH"] = str(ffmpeg_dir) + os.pathsep + env.get("PATH", "")
        # Safe CPU ISA ONLY when running x64 python_env under Snapdragon Prism emulation.
        # Native ARM64 python_env (PE machine 0xAA64) uses full ARM64 NEON speed!
        if IS_WIN and is_arm64_host():
            py_exe = self._python_exe()
            if not self._is_pe_arm64(py_exe):
                env.setdefault("CT2_FORCE_CPU_ISA", "GENERIC")
            env.setdefault("CAEDIT_WHISPER_COMPUTE", "int8")
        return env

    def _sync_log_status_from_file(self, analysis_file: Path) -> None:
        self.detected_log_profiles = []
        self.missing_luts = []
        if not analysis_file.is_file():
            return
        try:
            obj = json.loads(analysis_file.read_text(encoding="utf-8"))
            found = set(obj.get("detected_log_profiles") or [])
            for c in obj.get("clips") or []:
                m = c.get("metadata") or {}
                if m.get("color_space") == "LOG" and m.get("log_profile"):
                    found.add(str(m["log_profile"]))
            self.detected_log_profiles = sorted(found)
            miss = [str(x) for x in (obj.get("missing_luts") or []) if x]
            # Re-check whether user already installed the .cube file
            luts_dirs = [get_luts_dir(), APP_ROOT / "Workspace" / "Shared_Assets" / "LUTS"]
            still_missing = []
            for prof in miss:
                fname = self._lut_filename_for(prof)
                if not any((d / fname).is_file() for d in luts_dirs):
                    still_missing.append(prof)
            self.missing_luts = still_missing
            if still_missing:
                self.show_missing_delog_popup = True
        except Exception:
            pass

    @staticmethod
    def _lut_filename_for(profile: str) -> str:
        mapping = {
            "Sony S-Log3": "Sony_SLog3_to_Rec709.cube",
            "Apple Log": "Apple_Log_to_Rec709.cube",
            "DJI D-Log M": "DJI_DLogM_to_Rec709.cube",
        }
        return mapping.get(profile, profile.replace(" ", "_") + ".cube")

    def get_initial_state(self) -> Dict[str, Any]:
        packs = []
        try:
            for p in load_all_theme_packs():
                packs.append({
                    "id": p.get("id"),
                    "name": p.get("name"),
                    "subtitle": p.get("subtitle", ""),
                    "target_modes": p.get("target_modes", []),
                    "preview_palette": p.get("preview_palette", {}),
                    "copywriting_vibe": p.get("copywriting_vibe", ""),
                    "text_roles": p.get("text_roles", {}),
                    "transitions": p.get("transitions", {}),
                    "sound_profile": p.get("sound_profile", {}),
                })
        except Exception as exc:
            self._append_log(f"[WARN] Không tải được Bộ Chủ Đề: {exc}")

        return {
            "version": APP_VERSION,
            "language": self.language,
            "auto_gain": self.auto_gain,
            "telemetry": get_hardware_telemetry(),
            "vlm_recommendation": get_vlm_hardware_recommendation(),
            "default_target": "ai_agent",
            "data_root": str(self.data_root),
            "models_dir": str(get_models_dir()),
            "capcut_drafts_root": str(get_capcut_drafts_root()),
            "theme_packs": packs,
            "drafts": self.list_capcut_drafts(),
            "logs": list(self.logs),
        }

    def list_capcut_drafts(self) -> List[Dict[str, Any]]:
        root = get_capcut_drafts_root()
        out: List[Dict[str, Any]] = []
        if not root.is_dir():
            return out
        try:
            dirs = [
                d for d in root.iterdir()
                if d.is_dir() and ((d / "draft_content.json").is_file() or (d / "draft_info.json").is_file())
            ]
            dirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            for d in dirs[:25]:
                st = d.stat()
                out.append({
                    "name": d.name,
                    "path": str(d),
                    "mtime": time.strftime("%d/%m/%Y %H:%M", time.localtime(st.st_mtime)),
                })
        except Exception:
            pass
        return out

    def poll_status(self) -> Dict[str, Any]:
        live_obj: Optional[Dict[str, Any]] = None
        try:
            live_file = self.data_root / "Cache" / "agent_live.json"
            if live_file.is_file():
                data = json.loads(live_file.read_text(encoding="utf-8"))
                age = time.time() - float(data.get("updated_at") or 0)
                if age < (900 if data.get("active") else 420):
                    live_obj = data
                    for ev in (data.get("recent_events") or []):
                        t_s = str(ev.get("time") or "")
                        stg = str(ev.get("stage") or "")
                        txt = str(ev.get("text") or "")
                        ekey = f"{t_s}|{stg}|{txt}"
                        if txt and ekey not in self._seen_agent_events:
                            self._seen_agent_events.add(ekey)
                            self._append_log(f"[AGENT {t_s}] {txt}")
                    if len(self._seen_agent_events) > 200:
                        self._seen_agent_events.clear()
        except Exception:
            live_obj = None

        # Collect telemetry OUTSIDE self._lock so hardware queries never block log streaming
        tele = get_hardware_telemetry()
        with self._lock:
            return {
                "is_running": self.is_running,
                "progress_current": self.progress_current,
                "progress_total": self.progress_total,
                "current_phase": self.current_phase,
                "current_stage": self.current_stage,
                "detected_log_profiles": list(self.detected_log_profiles),
                "missing_luts": list(self.missing_luts),
                "show_missing_delog_popup": self.show_missing_delog_popup,
                "contact_sheets": list(self.contact_sheets),
                "telemetry": tele,
                "logs": list(self.logs),
                "agent_live": live_obj,
            }

    def dismiss_delog_popup(self) -> Dict[str, Any]:
        self.show_missing_delog_popup = False
        return {"ok": True}

    def import_lut_file(self, profile: str) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "Cửa sổ chưa sẵn sàng."}
        try:
            import webview  # type: ignore
            res = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("LUT Files (*.cube)", "All files (*.*)"),
            )
            if not res or len(res) == 0:
                return {"ok": False, "cancelled": True}
            src = Path(str(res[0]))
            if not src.is_file():
                return {"ok": False, "error": "File .cube không hợp lệ."}
            target_name = self._lut_filename_for(profile)
            for d in (get_luts_dir(), APP_ROOT / "Workspace" / "Shared_Assets" / "LUTS"):
                d.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, d / target_name)
            self.missing_luts = [p for p in self.missing_luts if p != profile]
            if not self.missing_luts:
                self.show_missing_delog_popup = False
            self._append_log(f"[OK] Đã cài file DeLog ({src.name}) cho {profile}")
            return {"ok": True, "filename": src.name, "profile": profile, "missing_luts": self.missing_luts}
        except Exception as exc:
            self._append_log(f"[ERROR] Không thể cài file DeLog: {exc}")
            return {"ok": False, "error": str(exc)}

    def pick_folder(self, mode: str = "review") -> Dict[str, Any]:
        if self._window is not None:
            try:
                import webview  # type: ignore
                res = self._window.create_file_dialog(webview.FOLDER_DIALOG)
                if res and len(res) > 0:
                    return self.inspect_folder(str(res[0]), mode)
            except Exception as exc:
                self._append_log(f"[WARN] Lỗi chọn thư mục: {exc}")
        return {"ok": False, "path": ""}

    def inspect_folder(self, folder_path: str, mode: str) -> Dict[str, Any]:
        p = Path(folder_path.strip())
        if not p.is_dir():
            return {"ok": False, "error": "Thư mục không tồn tại."}
        exts = {".mp4", ".mov", ".m4v", ".mkv", ".mts", ".avi", ".wav", ".mp3", ".m4a"}
        clips = [
            f for f in p.rglob("*")
            if f.is_file()
            and f.suffix.lower() in exts
            and not f.name.startswith(".")
            and "Analysis_Cache" not in f.parts
        ]
        cache_dir = p / "Analysis_Cache"
        analysis_file = cache_dir / f"analysis_{mode}.json"
        sheets = sorted(str(s) for s in cache_dir.glob("director_contact_sheet*.jpg")) if cache_dir.is_dir() else []
        if not sheets and (cache_dir / "folders").is_dir():
            sheets = sorted(str(s) for s in (cache_dir / "folders").glob("*/contact_sheet*.jpg"))
        self.contact_sheets = sheets
        self.current_folder = p
        self._sync_log_status_from_file(analysis_file)
        return {
            "ok": True,
            "path": str(p),
            "clip_count": len(clips),
            "has_cache": analysis_file.is_file(),
            "analysis_path": str(analysis_file),
            "contact_sheets": sheets,
            "detected_log_profiles": list(self.detected_log_profiles),
            "missing_luts": list(self.missing_luts),
            "show_missing_delog_popup": self.show_missing_delog_popup,
        }

    def read_clipboard(self) -> Dict[str, Any]:
        txt = _win_clipboard_get()
        return {"ok": bool(txt), "text": txt}

    def write_clipboard(self, text: str) -> Dict[str, Any]:
        ok = _win_clipboard_set(str(text or ""))
        return {"ok": ok}

    def reveal_contact_sheets(self) -> Dict[str, Any]:
        if not self.contact_sheets:
            return {"ok": False, "error": "Chưa có ảnh Contact Sheet."}
        first = Path(self.contact_sheets[0]).resolve()
        if not first.exists():
            return {"ok": False, "error": "Không tìm thấy ảnh Contact Sheet."}
        try:
            if IS_WIN:
                norm_path = os.path.normpath(str(first))
                # Windows explorer requires /select, unquoted and ONLY the path quoted!
                subprocess.Popen(f'explorer /select,"{norm_path}"')
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(first)])
            else:
                subprocess.Popen(["xdg-open", str(first.parent)])
            return {"ok": True, "path": str(first)}
        except Exception:
            return self.open_path(str(first.parent))

    def open_path(self, target: str) -> Dict[str, Any]:
        p = Path(target)
        if not p.exists():
            return {"ok": False, "error": f"Không tìm thấy: {target}"}
        try:
            if IS_WIN:
                os.startfile(str(p))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p)])
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def start_analysis(self, folder_path: str, mode: str, brief: str, theme_pack_id: str, vlm_tier: str = "4b") -> Dict[str, Any]:
        if self.is_running:
            return {"ok": False, "error": "Đang có tiến trình chạy."}
        src = Path(folder_path.strip())
        if not src.is_dir():
            return {"ok": False, "error": "Vui lòng chọn thư mục footage hợp lệ."}

        cache_dir = src / "Analysis_Cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        out_json = cache_dir / f"analysis_{mode}.json"
        style_path = get_style_profiles_dir() / STYLE_FILE_MAP.get(mode, "EROS_Style_Review.json")
        if not style_path.is_file():
            style_path = APP_ROOT / "Workspace" / "Style_Profiles" / STYLE_FILE_MAP.get(mode, "EROS_Style_Review.json")

        cmd = [
            self._python_exe(), "-u",
            str(ENGINE_DIR / "pipeline.py"),
            "--source", str(src),
            "--mode", mode,
            "--style", str(style_path),
            "--out", str(out_json),
            "--luts-dir", str(get_luts_dir()),
            "--lang", "auto",
        ]
        if brief.strip():
            cmd.extend(["--brief", brief.strip()])

        self.is_running = True
        self.progress_current = 0
        self.progress_total = 0
        self.current_phase = "Đang chuẩn bị phân tích..."
        self.current_stage = ""
        self.detected_log_profiles = []
        self.missing_luts = []
        self.show_missing_delog_popup = False
        self._append_log(f"[AI] Bắt đầu phân tích ({MODE_LABELS.get(mode, mode)}) -> {src.name}")

        def _worker() -> None:
            try:
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0
                export_env = self._build_env(theme_pack_id, vlm_tier=vlm_tier)
                export_env["CAEDIT_LIVE_FROM_GUI"] = "1"
                proc = subprocess.Popen(
                    cmd,
                    env=export_env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                )
                self.active_proc = proc
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    s = raw_line.rstrip()
                    if not s:
                        continue
                    if s.startswith("[PHASE] "):
                        self.current_phase = s[8:].strip()
                    elif s.startswith("[PROGRESS] "):
                        payload = s[11:].strip()
                        parts = payload.split(" ", 1)
                        if "/" in parts[0]:
                            try:
                                a, b = parts[0].split("/", 1)
                                self.progress_current = int(a)
                                self.progress_total = int(b)
                            except ValueError:
                                pass
                        self.current_stage = parts[1] if len(parts) > 1 else payload
                    elif s.startswith("[LOG_DETECTED] "):
                        self.detected_log_profiles = [x.strip() for x in s[15:].split(",") if x.strip()]
                    elif s.startswith("[LUT_MISSING] "):
                        self.missing_luts = [x.strip() for x in s[14:].split(",") if x.strip()]
                        if self.missing_luts:
                            self.show_missing_delog_popup = True
                    self._append_log(s)
                rc = proc.wait()
                if rc == 0:
                    self._sync_log_status_from_file(out_json)
                    self.contact_sheets = sorted(str(s) for s in cache_dir.glob("director_contact_sheet*.jpg")) if cache_dir.is_dir() else []
                    self.current_phase = "Phân tích hoàn tất"
                    self._append_log("[OK] Phân tích hoàn tất!")
                else:
                    self._append_log(f"[ERROR] Phân tích dừng (mã {rc})")
            except Exception as exc:
                self._append_log(f"[ERROR] Lỗi chạy pipeline: {exc}")
            finally:
                self.active_proc = None
                self.is_running = False

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def stop_active(self) -> Dict[str, Any]:
        proc = self.active_proc
        if proc is not None and proc.poll() is None:
            try:
                if IS_WIN and proc.pid:
                    subprocess.run(
                        ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=4,
                        check=False,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                else:
                    proc.terminate()
                self._append_log("[SYS] Stopped active process." if self.language == "en" else "[SYS] Đã dừng tiến trình hiện tại.")
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
        self.is_running = False
        return {"ok": True}

    def build_prompt(self, target: str, folder_path: str, mode: str, brief: str, theme_pack_id: str) -> Dict[str, Any]:
        src = Path(folder_path.strip()) if folder_path.strip() else Path("<Chưa chọn thư mục>")
        cache_dir = src / "Analysis_Cache"
        analysis_path = cache_dir / f"analysis_{mode}.json"
        plan_path = cache_dir / f"director_plan_{mode}.json"
        sheets = sorted(str(s) for s in cache_dir.glob("director_contact_sheet*.jpg")) if cache_dir.is_dir() else []
        if not sheets and (cache_dir / "folders").is_dir():
            sheets = sorted(str(s) for s in (cache_dir / "folders").glob("*/contact_sheet*.jpg"))
        capcut_root = str(get_capcut_drafts_root())
        skill_doc = str(get_skills_dir() / "caedit-director" / "SKILL.md")
        py_exe = self._python_exe()

        folder_name = re.sub(r"^\d{6,8}[_\-\s]*", "", src.name)
        proj_name = re.sub(r"[^A-Za-z0-9_\-]+", "_", folder_name).strip("_") or "CAedit_Project"
        sheet_block = "\n".join(f"  - `{s}`" for s in sheets) if sheets else "  (Chưa có — kiểm tra Analysis_Cache sau khi phân tích)"
        brief_text = brief.strip() or "(Không có ghi chú thêm — dựng theo mạch nội dung tự nhiên)"

        if True:
            is_archive = False
            archive_block = ""
            if analysis_path.is_file():
                try:
                    adata_meta = json.loads(analysis_path.read_text(encoding="utf-8"))
                    is_archive = bool(adata_meta.get("archive_mode"))
                except Exception:
                    is_archive = False
            if is_archive:
                archive_block = f"""
## 3B. QUY TRÌNH KHO LỚN (PROGRESSIVE DRILL-DOWN · VECTOR SEARCH · TỐI ƯU TOKEN)
- **KHÔNG** đọc toàn bộ các file `folder_index.json` cùng lúc!
- Tầng 0 (Đề xuất tổng): `"{py_exe}" "{ENGINE_DIR / 'agent_toolkit.py'}" archive-overview --analysis "{analysis_path}"`
- Tầng 1 (Tìm kiếm Vector đa ngôn ngữ): `"{py_exe}" "{ENGINE_DIR / 'agent_toolkit.py'}" vector-search --analysis "{analysis_path}" --query "<mô tả cảnh>" --level both --top 25`
- Tầng 2 (Soi chi tiết đúng thư mục liên quan): `"{py_exe}" "{ENGINE_DIR / 'agent_toolkit.py'}" inspect-folder-detail --analysis "{analysis_path}" --folder "<folder_id>"`
- Tầng 3 (Gộp kịch bản chương): `"{py_exe}" "{ENGINE_DIR / 'agent_toolkit.py'}" merge-plans --plans plan_ch_01.json ... --out "{plan_path}" --project-name "{proj_name}"`
"""
            pack_note = (
                "Chủ kênh để `Tự động` — AI Agent toàn quyền xem footage và chọn 1 trong 4 Bộ Chủ Đề (`review`, `vlog`, `recap`, `am_thuc`)."
                if theme_pack_id == "auto"
                else f"Chủ kênh chọn sẵn Bộ Chủ Đề: `{theme_pack_id}`."
            )
            prompt = f"""# CAedit v2.2 (Private Archive) × AI Agent — LỆNH ĐIỀU PHỐI DỰNG VIDEO TỰ ĐỘNG (PURE CAPCUT)

Hãy đóng vai **Đạo diễn & Tổng biên tập dựng phim chuyên nghiệp**, sử dụng trực tiếp bộ công cụ `CAedit` trên máy để dựng hoàn chỉnh bằng **100% hiệu ứng CapCut thuần** (không dùng HyperFrames) và xuất thẳng ra **CapCut Pro**.

## 1. THÔNG TIN DỰ ÁN & ĐƯỜNG DẪN THẬT TRÊN MÁY
- **CAedit Engine Path**: `{APP_ROOT}`
- **Thư mục Dữ liệu chung (Theme Packs · Skills · LUTs · Models)**: `{self.data_root}`
- **Thư mục Footage**: `{src}`
- **Chế độ dựng (`mode`)**: `{mode}` ({MODE_LABELS.get(mode, mode)})
- **Tên dự án CapCut đề xuất**: `{proj_name}`
- **File phân tích CAedit**: `{analysis_path}`
- **Ảnh Contact Sheet**:
{sheet_block}
- **File kịch bản JSON đầu ra**: `{plan_path}`
- **Thư mục CapCut Drafts**: `{capcut_root}`
- **Ghi chú / Brief của chủ kênh**: {brief_text}

## 2. BỘ CHỦ ĐỀ & QUY CHUẨN CHỮ / ÂM THANH
- **`theme_pack_id`**: `{theme_pack_id}` — {pack_note}
- **Phông chữ duy nhất**: CHỈ dùng **`iCiel Panton`** (`Black`, `Black Italic`, `Light`) và **`Oswald`** (`Oswald-Bold`, `Oswald-SemiBold`). Hạn chế tối đa text đóng khung (`bg_pill: false`) để tối ưu tiếng Việt.
- **Quy tắc dấu câu Text (BẮT BUỘC)**: KHÔNG dùng dấu gạch dài (luôn thay bằng `-`), KHÔNG dùng dấu chấm đơn ngăn cách ý (luôn thay bằng `:`, ví dụ `TEST THỰC TẾ: PIN CON Ó`).
- **Đa dạng text cho Review (13 role)**: phối linh hoạt `hook_title`, `chapter_title`, `popup_callout` (kèm âm `pop`), `spec_callout` (`cutlin`), `stat_metric` (`ding`), `pro_point` (`ding`), `con_warning` (âm `wrong`/`wrong_soft` dịu tai), `compare_label`, `quote_highlight`, `price_highlight`, `lower_third` (im lặng), `cta_badge`.

## 3. QUY TRÌNH THỰC THI
0. Đọc Skill Đạo diễn tại `{skill_doc}` và chạy `"{py_exe}" "{ENGINE_DIR / 'agent_toolkit.py'}" inspect-catalog`.
1. Đọc dữ liệu phân tích `{analysis_path}` (nếu `archive_mode: true` thì dùng đúng quy trình Đào sâu Phân tầng ở mục 3B để tối ưu token).
2. Lập kịch bản `{plan_path}` chuẩn xác (không cụt giữa câu, giữ cảnh hành động sau câu dẫn, không đặt transition ẩn dưới B-Roll, đóng chữ đúng nhịp bằng `end_keyword`).
3. Xuất sang CapCut bằng:
   `"{py_exe}" "{ENGINE_DIR / 'capcut_engine.py'}" --plan "{plan_path}" --template "{self.data_root / 'CapCut_Templates' / 'Sample_Draft'}" --output-root "{capcut_root}" --live`
4. Chạy hậu kiểm `qc-draft` đảm bảo `qc_passed: true` rồi báo cáo ngắn gọn bằng tiếng Việt!
{archive_block}"""
            return {"ok": True, "prompt": prompt}

        mode_to_pack = {
            "review": "review",
            "vlog": "vlog",
            "recap": "recap",
            "food_silent": "am_thuc",
        }
        resolved_pack = mode_to_pack.get(mode, "review") if theme_pack_id == "auto" else theme_pack_id
        aspect_ratio = "9:16"
        canvas_w, canvas_h = 1080, 1920
        est_aroll_sec = 60.0
        compact_ctx = "(Chưa có dữ liệu phân tích - hãy chạy Phân tích Footage trước)"
        if analysis_path.is_file():
            try:
                adata = json.loads(analysis_path.read_text(encoding="utf-8"))
                ar = str(adata.get("project_aspect_ratio") or adata.get("aspect_ratio") or "").strip()
                if ar in ("9:16", "16:9", "1:1", "4:5"):
                    aspect_ratio = ar
                cv = adata.get("project_canvas") or {}
                if isinstance(cv, dict) and cv.get("width") and cv.get("height"):
                    canvas_w, canvas_h = int(cv["width"]), int(cv["height"])
                elif aspect_ratio == "16:9":
                    canvas_w, canvas_h = 1920, 1080
                aroll_dur_ms = sum(
                    int((c.get("metadata") or {}).get("duration_ms") or 0)
                    for c in (adata.get("clips") or [])
                    if str(c.get("roll_type") or "") == "a_roll"
                )
                if aroll_dur_ms > 0:
                    est_aroll_sec = max(15.0, aroll_dur_ms / 1000.0)
                compact_ctx = _build_compact_director_context(adata)
            except Exception:
                compact_ctx = analysis_path.read_text(encoding="utf-8")[:60000]

        est_min = max(0.5, est_aroll_sec / 60.0)
        min_texts = max(5, min(14, int(round(est_min * 4.5))))
        max_texts = max(min_texts + 4, min(22, int(round(est_min * 7.5))))

        prompt = f"""SYSTEM ROLE: CAedit v2.1 - CapCut AutoEdit Director AI (Pure CapCut Native Effects)
MODE: {MODE_LABELS.get(mode, mode)} ({mode}) | THEME_PACK: {resolved_pack} | CANVAS: {canvas_w}x{canvas_h} ({aspect_ratio})
BRIEF: {brief_text}

VISUAL CONTACT SHEET & CAPCUT COORDINATES (CRITICAL FOR TEXT PLACEMENT):
- CapCut normalized coordinates: Y `+0.72` = top safe, `0.0` = center, `-0.72` = bottom safe; X `-0.65` = left third, `0.0` = center, `+0.65` = right third.
- Inspect the attached `director_contact_sheet*.jpg` (with cyan Y-Ruler `+0.6 / 0.0 / -0.6`) and place EVERY `text_segment` in clean negative space for that specific shot — NEVER cover the Host's face, eyes, hands, or product!

RULES (MANDATORY):
1. Pure CapCut native effects ONLY (NO HyperFrames / motion_overlays).
2. Fonts ONLY: `iCiel Panton` (`Black`, `Black Italic`, `Light`) and `Oswald` (`Oswald-Bold`, `Oswald-SemiBold`). Avoid boxed/pill backgrounds (`bg_pill: false`) for clean Vietnamese display.
2b. HUMAN PUNCTUATION RULE (MANDATORY): NEVER use long dashes -> always use standard `-`. NEVER use single middle dots/bullets as separators -> always use `:` (e.g. `TEST THỰC TẾ: PIN CON Ó`).
3. CLEAN ROUGH CUT: Cut out genuine false starts, aborted intro takes, countdowns (`1 2 3`, `lại`, `quên lại`), stutters, and dead pauses; keep full spoken sentences & action demos through the closing outro. Use `start_phrase` / `end_phrase` (2-4 exact words) when trimming inside a long cue.
4. MANDATORY RICH EDIT:
   - `video_segments`: include BOTH Main A-Roll (`"track": "a_roll"`) AND B-Roll overlays (`"track": "b_roll"`, 2.5-4.5s, `mute: true` unless genuine ASMR) covering key talking points. Do NOT place visible transitions on A-Roll cuts hidden underneath B-Roll.
   - `text_segments`: include {min_texts}-{max_texts} crisp 2-5 word callouts evenly across the video (`hook_title`, `chapter_title`, `popup_callout` + `pop`, `spec_callout` + `cutlin`, `stat_metric` + `ding`, `pro_point` + `ding`, `con_warning` + `wrong_soft`, `compare_label`, `quote_highlight`, `price_highlight`, `lower_third` silent, `emphasis_caption`, `cta_badge`), ALWAYS with `sync_keyword` + `end_keyword` and shot-matched `(x_pos, y_pos)`.
   - `sfx_events`: include {min_texts}-{max_texts} subtle SFX (`pop`, `ding`, `cutlin`, `swish`, `camera_shutter`, `ui_hint`, `wrong_soft`) synced to text/transitions.
5. `srt_from` / `srt_to` MUST be 1-based integer `#cue` IDs from A-ROLL SPEECH TIMELINE (NEVER milliseconds). Copy the EXACT `file_path` strings shown below.

OUTPUT REQUIREMENT: Return ONLY a single valid JSON object (no commentary) matching this EXACT schema:
{{
  "project_name": "{proj_name}",
  "project_aspect_ratio": "{aspect_ratio}",
  "theme_pack_id": "{resolved_pack}",
  "mode": "{mode}",
  "timeline": {{
    "video_segments": [
      {{
        "file_path": "EXACT full path from FILE: below",
        "track": "a_roll",
        "srt_from": 1,
        "srt_to": 2,
        "start_phrase": null,
        "end_phrase": null,
        "in_ms": 0,
        "out_ms": 5000,
        "timeline_start_ms": 0,
        "speed": 1.0,
        "scale": 1.0,
        "motion_feel": null,
        "mute": false,
        "is_asmr": false,
        "volume": 1.0,
        "transition": "mix | film_blur | pull_in | zoom_switch | fast_swipe | glide_fade | black_fade | null",
        "pre_lut_id": null
      }},
      {{
        "file_path": "EXACT full B-Roll path from FILE: below",
        "track": "b_roll",
        "srt_from": 1,
        "sync_keyword": "2-4 spoken words from cue",
        "in_ms": 1000,
        "out_ms": 4200,
        "timeline_start_ms": 1500,
        "speed": 1.0,
        "scale": 1.0,
        "motion_feel": "slow_push_in",
        "mute": true,
        "is_asmr": false,
        "volume": 0.0,
        "transition": null,
        "pre_lut_id": null
      }}
    ],
    "audio_segments": [],
    "sfx_events": [
      {{
        "sfx_type": "pop | ding | cutlin | swish | camera_shutter | ui_hint | wrong_soft",
        "srt_from": 1,
        "sync_keyword": "2-4 spoken words",
        "start_ms": 1500,
        "volume": 0.65
      }}
    ],
    "text_segments": [
      {{
        "text": "2-5 WORD CALLOUT",
        "archetype": "hook_title | chapter_title | popup_callout | spec_callout | stat_metric | pro_point | con_warning | compare_label | quote_highlight | price_highlight | lower_third | emphasis_caption | cta_badge",
        "srt_from": 1,
        "srt_to": 1,
        "sync_keyword": "2-4 start words",
        "end_keyword": "2-4 end words",
        "anim_in": "zoom_pop | bounce_in | slam_in | slide_up | wipe_lr | fade_smooth",
        "start_ms": 1500,
        "duration_ms": 2500,
        "x_pos": 0.0,
        "y_pos": 0.56,
        "font_size": 15.0,
        "sfx_type": "pop",
        "animate": true
      }}
    ]
  }}
}}

LOCAL AI CONTEXT DATA:
{compact_ctx}
"""
        return {"ok": True, "prompt": prompt}

    def export_capcut(self, raw_json: str, theme_pack_id: str) -> Dict[str, Any]:
        if self.is_running:
            return {"ok": False, "error": "Đang có tiến trình chạy."}
        obj = _extract_json_object(raw_json, folder_path=self.current_folder)
        if obj is None:
            return {"ok": False, "error": "JSON chưa hợp lệ hoặc thiếu trường 'timeline'."}

        tmp_plan = Path(tempfile.gettempdir()) / f"caedit_win_plan_{os.getpid()}.json"
        tmp_plan.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")

        tpl_path = self.data_root / "CapCut_Templates" / "Sample_Draft"
        if not tpl_path.is_dir():
            tpl_path = APP_ROOT / "Workspace" / "CapCut_Templates" / "Sample_Draft"
        out_root = get_capcut_drafts_root()

        cmd = [
            self._python_exe(), "-u",
            str(ENGINE_DIR / "capcut_engine.py"),
            "--plan", str(tmp_plan),
            "--template", str(tpl_path),
            "--output-root", str(out_root),
            "--live",
        ]
        self.is_running = True
        self.current_phase = "Đang xuất dự án CapCut..."
        self._append_log(f"[ENGINE] Đang xuất dự án '{obj.get('project_name', 'CAedit_Project')}' vào CapCut...")

        def _worker() -> None:
            try:
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0
                export_env = self._build_env(theme_pack_id, vlm_tier=vlm_tier)
                export_env["CAEDIT_LIVE_FROM_GUI"] = "1"
                proc = subprocess.Popen(
                    cmd,
                    env=export_env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                )
                self.active_proc = proc
                assert proc.stdout is not None
                for line in proc.stdout:
                    s = line.rstrip()
                    if s:
                        self._append_log(s)
                rc = proc.wait()
                self.current_phase = "Xuất CapCut hoàn tất" if rc == 0 else "Xuất CapCut lỗi"
                self._append_log("[OK] Đã xuất dự án CapCut thành công!" if rc == 0 else f"[ERROR] Xuất CapCut lỗi (mã {rc})")
            except Exception as exc:
                self._append_log(f"[ERROR] Lỗi xuất CapCut: {exc}")
            finally:
                tmp_plan.unlink(missing_ok=True)
                self.active_proc = None
                self.is_running = False

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}


def main() -> None:
    try:
        _ensure_webview2_if_missing()
        bridge = CAeditBridge()
        ui_html = APP_ROOT / "Windows" / "ui" / "index.html"
        if not ui_html.is_file() and hasattr(sys, "_MEIPASS"):
            ui_html = Path(sys._MEIPASS) / "Windows" / "ui" / "index.html"  # type: ignore[attr-defined]
        if not ui_html.is_file():
            _show_win_error("CAedit - Thiếu giao diện", f"Không tìm thấy file giao diện tại:\n{ui_html}")
            return
        try:
            import webview  # type: ignore
            win = webview.create_window(
                f"CAedit v{APP_VERSION}: AI Auto-Editor for CapCut Desktop",
                url=ui_html.as_uri(),
                js_api=bridge,
                width=1160,
                height=740,
                min_size=(960, 620),
                background_color="#0A0E17",
            )
            bridge.set_window(win)
            try:
                win.events.closing += bridge.on_closing
            except Exception:
                pass
            webview.start(debug=False)
        except Exception as wv_exc:
            # Never crash silently - log full traceback and report exact error
            crash_log = get_caedit_data_root() / "Cache" / "win_webview_fallback.log"
            crash_log.parent.mkdir(parents=True, exist_ok=True)
            crash_log.write_text(f"{wv_exc}\n{traceback.format_exc()}", encoding="utf-8")
            _show_win_error(
                "CAedit - Lỗi khởi chạy giao diện",
                f"Không thể khởi chạy cửa sổ giao diện ứng dụng.\n"
                f"Chi tiết: {wv_exc}\n\n"
                f"Log chi tiết: {crash_log}\n"
                f"Vui lòng cài lại bằng CAedit Setup hoặc cài Microsoft Edge WebView2 Runtime.",
            )
    except Exception as exc:
        try:
            crash_log = Path.home() / "Documents" / "CAedit_Data" / "Cache" / "win_crash.log"
            crash_log.parent.mkdir(parents=True, exist_ok=True)
            crash_log.write_text(f"{exc}\n{traceback.format_exc()}", encoding="utf-8")
        except Exception:
            pass
        _show_win_error("CAedit - Lỗi khởi động", f"Ứng dụng gặp lỗi khi khởi động:\n{exc}\n\nLog chi tiết lưu tại Documents\\CAedit_Data\\Cache\\win_crash.log")


if __name__ == "__main__":
    main()
