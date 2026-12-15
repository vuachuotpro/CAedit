"""
platform_compat.py - Cross-Platform (macOS + Windows) Paths, Hardware & RAM Auto-Tier Helpers for CAedit v2.
Zero external dependencies (Python stdlib only) so every Engine module shares 100% portable logic.
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import List, Optional


IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"


def get_system_ram_gb() -> float:
    """Detect total physical system RAM in GB across macOS, Windows, and Linux."""
    try:
        if IS_MAC:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=3).strip()
            return round(int(out) / (1024.0 ** 3), 1)
        if IS_WIN:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                return round(stat.ullTotalPhys / (1024.0 ** 3), 1)
        # POSIX / Linux fallback
        if hasattr(os, "sysconf"):
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            if pages > 0 and page_size > 0:
                return round((pages * page_size) / (1024.0 ** 3), 1)
    except Exception:
        pass
    return 16.0


def get_vlm_hardware_recommendation() -> dict:
    """
    Detect hardware tier and recommend VLM model for v2.2 Large Archive Engine:
      - Default everywhere (especially 16GB RAM / CPU-only): Qwen3-VL-4B (Q4_K_M / 4bit)
      - High-spec machines (RAM >= 32 GB): suggest optional upgrade to Qwen3.5-9B
    """
    ram_gb = get_system_ram_gb()
    active_tier = os.environ.get("CAEDIT_VLM_TIER", "4b").strip().lower()
    if active_tier not in ("4b", "9b"):
        active_tier = "4b"
    can_upgrade_9b = ram_gb >= 32.0
    if IS_MAC:
        model_4b = "mlx-community/Qwen3-VL-4B-Instruct-8bit" if ram_gb >= 32.0 else "mlx-community/Qwen3-VL-4B-Instruct-4bit"
        model_9b = "mlx-community/Qwen3.5-9B-MLX-8bit" if ram_gb >= 32.0 else "mlx-community/Qwen3.5-9B-MLX-4bit"
    else:
        model_4b = "unsloth/Qwen3-VL-4B-Instruct-GGUF (Q4_K_M)"
        model_9b = "unsloth/Qwen3.5-9B-GGUF (Q8_0)" if ram_gb >= 32.0 else "unsloth/Qwen3.5-9B-GGUF (Q4_K_M)"
    return {
        "ram_gb": round(ram_gb, 1),
        "active_tier": active_tier,
        "default_tier": "4b",
        "can_upgrade_9b": can_upgrade_9b,
        "model_4b": model_4b,
        "model_9b": model_9b,
        "upgrade_hint": (
            f"Phát hiện máy RAM {ram_gb:.0f}GB — có thể nâng lên Qwen3.5-9B để nhận diện chi tiết hơn (mặc định đang dùng Qwen3-VL-4B tối ưu tốc độ)."
            if can_upgrade_9b
            else f"Máy RAM {ram_gb:.0f}GB — tối ưu mặc định Qwen3-VL-4B Q4_K_M (an toàn cho CPU-only & 16GB RAM)."
        ),
    }


def select_default_vlm_repo(tier: Optional[str] = None) -> str:
    """
    Auto-select local VLM model (overrideable via `CAEDIT_VLM_MODEL` or `CAEDIT_VLM_TIER=4b|9b`):
      - Default (`4b`): Qwen3-VL-4B-Instruct (Q4_K_M on Windows ~2.5GB, 4bit/8bit MLX on macOS)
      - High-spec opt-in (`9b`): Qwen3.5-9B (Q8_0/Q6_K/Q4_K_M on Windows, 8bit/4bit MLX on macOS)
    """
    env_override = os.environ.get("CAEDIT_VLM_MODEL", "").strip()
    if env_override:
        return env_override
    chosen = (tier or os.environ.get("CAEDIT_VLM_TIER", "4b")).strip().lower()
    ram_gb = get_system_ram_gb()
    if chosen == "9b":
        if IS_MAC:
            return (
                "mlx-community/Qwen3.5-9B-MLX-8bit"
                if ram_gb >= 32.0
                else "mlx-community/Qwen3.5-9B-MLX-4bit"
            )
        if ram_gb >= 32.0:
            return "unsloth/Qwen3.5-9B-GGUF (Q8_0)"
        if ram_gb >= 22.0:
            return "unsloth/Qwen3.5-9B-GGUF (Q6_K)"
        return "unsloth/Qwen3.5-9B-GGUF (Q4_K_M)"
    # Default: Qwen3-VL-4B (CPU-only & 16GB RAM friendly)
    if IS_MAC:
        return (
            "mlx-community/Qwen3-VL-4B-Instruct-8bit"
            if ram_gb >= 32.0
            else "mlx-community/Qwen3-VL-4B-Instruct-4bit"
        )
    return "unsloth/Qwen3-VL-4B-Instruct-GGUF (Q4_K_M)"


def select_windows_vlm_gguf_spec(tier: Optional[str] = None) -> tuple[str, str, str]:
    """Return (hf_repo, model_gguf_filename, mmproj_gguf_filename) for Windows llama-server."""
    chosen = (tier or os.environ.get("CAEDIT_VLM_TIER", "4b")).strip().lower()
    if chosen == "9b":
        ram_gb = get_system_ram_gb()
        if ram_gb >= 32.0:
            return (
                "unsloth/Qwen3.5-9B-GGUF",
                "Qwen3.5-9B-Q8_0.gguf",
                "mmproj-F16.gguf",
            )
        if ram_gb >= 22.0:
            return (
                "unsloth/Qwen3.5-9B-GGUF",
                "Qwen3.5-9B-Q6_K.gguf",
                "mmproj-F16.gguf",
            )
        return (
            "unsloth/Qwen3.5-9B-GGUF",
            "Qwen3.5-9B-Q4_K_M.gguf",
            "mmproj-F16.gguf",
        )
    return (
        "unsloth/Qwen3-VL-4B-Instruct-GGUF",
        "Qwen3-VL-4B-Instruct-Q4_K_M.gguf",
        "mmproj-F16.gguf",
    )


def get_ffmpeg_hwaccel_args() -> List[str]:
    """Return OS-appropriate FFmpeg hardware decode flags (safe to fall back to CPU on failure)."""
    if IS_MAC:
        return ["-hwaccel", "videotoolbox"]
    if IS_WIN:
        return ["-hwaccel", "d3d11va"]
    return []


def get_capcut_user_data_root() -> Path:
    """Locate CapCut Desktop `User Data` folder across macOS and Windows."""
    env_dir = os.environ.get("CAEDIT_CAPCUT_USER_DATA", "").strip()
    if env_dir:
        return Path(env_dir)
    if IS_WIN:
        local_app = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return local_app / "CapCut" / "User Data"
    return Path.home() / "Movies" / "CapCut" / "User Data"


def get_capcut_drafts_root() -> Path:
    return get_capcut_user_data_root() / "Projects" / "com.lveditor.draft"


def get_capcut_cache_root() -> Path:
    return get_capcut_user_data_root() / "Cache"


def get_capcut_cache_effect_dir() -> Path:
    return get_capcut_cache_root() / "effect"


def get_system_font_candidates(bold: bool = True) -> List[str]:
    """Return ordered list of readable sans-serif system font paths on macOS, Windows, and Linux."""
    if IS_WIN:
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        names = (
            ["segoeuib.ttf", "arialbd.ttf", "calibrib.ttf", "arial.ttf"]
            if bold
            else ["segoeui.ttf", "arial.ttf", "calibri.ttf"]
        )
        return [str(win_fonts / n) for n in names]
    if IS_MAC:
        return (
            [
                "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                "/System/Library/Fonts/SFNS.ttf",
                "/System/Library/Fonts/Supplemental/HelveticaNeue.ttc",
                "/System/Library/Fonts/Helvetica.ttc",
            ]
            if bold
            else [
                "/System/Library/Fonts/Supplemental/Arial.ttf",
                "/System/Library/Fonts/SFNS.ttf",
                "/System/Library/Fonts/Supplemental/HelveticaNeue.ttc",
                "/System/Library/Fonts/Helvetica.ttc",
            ]
        )
    return [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]


def find_first_system_font(bold: bool = True) -> Optional[str]:
    for cand in get_system_font_candidates(bold=bold):
        if Path(cand).is_file():
            return cand
    return None


def get_browser_candidates() -> List[str]:
    """Locate Chromium-based browsers (Chrome / Edge / Brave) for headless HTML5 Motion rendering."""
    cands: List[str] = []
    if IS_MAC:
        cands.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ])
    elif IS_WIN:
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")
        cands.extend([
            os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local_app, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
        ])
    for name in ("google-chrome", "chromium", "msedge", "chrome"):
        found = shutil.which(name)
        if found and found not in cands:
            cands.append(found)
    return cands


def get_platform_summary() -> str:
    return f"{platform.system()} {platform.machine()} · RAM {get_system_ram_gb():.0f}GB"


# ---------------------------------------------------------------------------
# Unified Cross-Platform Shared Data Root: ~/Documents/CAedit_Data/
# (Shared across macOS app, Windows app, CLI, and AI Agents like Antigravity / Claude!)
# ---------------------------------------------------------------------------

def get_caedit_data_root() -> Path:
    """
    Unified writable data directory in user's Documents folder:
      macOS   : ~/Documents/CAedit_Data
      Windows : %USERPROFILE%\\Documents\\CAedit_Data
    Overrideable via CAEDIT_DATA_DIR environment variable.
    """
    env_dir = os.environ.get("CAEDIT_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return Path.home() / "Documents" / "CAedit_Data"


def get_models_dir() -> Path:
    """
    AI Model cache folder inside Documents/CAedit_Data/Models.nosync/
    (`.nosync` suffix tells macOS iCloud Drive NOT to upload ~18GB of local AI weights!).
    """
    env_dir = os.environ.get("CAEDIT_MODELS_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return get_caedit_data_root() / "Models.nosync"


def configure_model_cache_env() -> Path:
    """Point HuggingFace / MLX / Whisper model caches directly to Documents/CAedit_Data/Models.nosync."""
    mdir = get_models_dir()
    hub_dir = mdir / "hub"
    try:
        hub_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    os.environ.setdefault("HF_HOME", str(mdir))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(hub_dir))
    os.environ.setdefault("TRANSFORMERS_CACHE", str(hub_dir))
    # Prevent indefinite hangs on flaky/offline networks during initial download checks
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "10")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "30")
    return mdir


def resolve_local_hf_model(repo_id: str) -> tuple[str, bool]:
    """
    Offline-First HuggingFace model resolver.
    Checks local cache directories (`~/Documents/CAedit_Data/Models.nosync/hub/` and `~/.cache/huggingface/hub/`)
    for a complete local snapshot (config.json + weights).
    - If found locally: returns (local_snapshot_dir, True) -> 0 network requests, works 100% offline!
    - If not found locally: returns (repo_id, False) -> allows first-time automatic download from HF Hub.
    """
    if not repo_id:
        return repo_id, False
    p = Path(repo_id)
    if p.is_dir() and (p / "config.json").is_file():
        return str(p), True

    folder_name = "models--" + repo_id.replace("/", "--")
    search_hubs = [
        get_models_dir() / "hub",
        Path.home() / ".cache" / "huggingface" / "hub",
    ]
    env_hub = os.environ.get("HUGGINGFACE_HUB_CACHE", "").strip()
    if env_hub:
        eh = Path(env_hub)
        if eh not in search_hubs:
            search_hubs.insert(0, eh)

    def _is_complete_snapshot(snap: Path) -> bool:
        if not snap.is_dir() or not (snap / "config.json").exists():
            return False
        weight_globs = ("*.safetensors", "*.bin", "*.npz", "model.safetensors.index.json")
        return any(any(snap.glob(pat)) for pat in weight_globs)

    for hub in search_hubs:
        model_root = hub / folder_name
        snaps_dir = model_root / "snapshots"
        if not snaps_dir.is_dir():
            continue
        # Prefer snapshot pinned by refs/main
        ref_main = model_root / "refs" / "main"
        if ref_main.is_file():
            try:
                rev = ref_main.read_text(encoding="utf-8").strip()
                if rev:
                    cand = snaps_dir / rev
                    if _is_complete_snapshot(cand):
                        return str(cand), True
            except OSError:
                pass
        # Otherwise pick newest complete snapshot directory
        try:
            snaps = sorted(
                [d for d in snaps_dir.iterdir() if d.is_dir()],
                key=lambda d: d.stat().st_mtime,
                reverse=True,
            )
            for cand in snaps:
                if _is_complete_snapshot(cand):
                    return str(cand), True
        except OSError:
            continue

    return repo_id, False


def get_luts_dir() -> Path:
    d = get_caedit_data_root() / "Shared_Assets" / "LUTS"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_fonts_dir() -> Path:
    d = get_caedit_data_root() / "Shared_Assets" / "Fonts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_theme_packs_dir_shared() -> Path:
    env_dir = os.environ.get("CAEDIT_THEME_PACKS_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return get_caedit_data_root() / "Theme_Packs"


def get_style_profiles_dir() -> Path:
    env_dir = os.environ.get("CAEDIT_STYLE_PROFILES_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return get_caedit_data_root() / "Style_Profiles"


def get_skills_dir() -> Path:
    return get_caedit_data_root() / "Skills"


def get_motion_cache_dir() -> Path:
    env_dir = os.environ.get("CAEDIT_MOTION_CACHE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return get_caedit_data_root() / "Cache" / "Motion_Overlays"


def get_capcut_backups_dir() -> Path:
    return get_caedit_data_root() / "Cache" / "CapCut_Backups"


def bootstrap_caedit_data_dir(bundle_root: Optional[Path] = None) -> Path:
    """
    Create ~/Documents/CAedit_Data/ structure and seed/sync editable resources
    (Style_Profiles, Skills, Theme_Packs, Shared_Assets, CapCut_Templates)
    from the app bundle or repo workspace without overwriting user customizations.
    """
    src_root = bundle_root or Path(__file__).resolve().parent.parent
    data_root = get_caedit_data_root()
    for sub in (
        get_models_dir() / "hub",
        get_theme_packs_dir_shared(),
        get_style_profiles_dir(),
        get_skills_dir(),
        get_capcut_backups_dir(),
        data_root / "CapCut_Templates",
        data_root / "Shared_Assets" / "LUTS",
        data_root / "Shared_Assets" / "Fonts",
    ):
        try:
            sub.mkdir(parents=True, exist_ok=True)
        except OSError:
            return data_root

    def _copy_missing_tree(src: Path, dst: Path) -> None:
        if not src.is_dir():
            return
        for item in src.rglob("*"):
            if ".DS_Store" in item.parts or "__pycache__" in item.parts or ".snapshots" in item.parts:
                continue
            rel = item.relative_to(src)
            target = dst / rel
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            elif not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(item, target)
                except OSError:
                    pass

    _copy_missing_tree(src_root / "Workspace" / "Style_Profiles", get_style_profiles_dir())
    _copy_missing_tree(src_root / "Workspace" / "CapCut_Templates", data_root / "CapCut_Templates")
    _copy_missing_tree(src_root / "Workspace" / "Shared_Assets", data_root / "Shared_Assets")

    # Seed/sync system-managed AI Agent skill into Documents/CAedit_Data/Skills/caedit-director/
    # Always refresh SKILL.md when the bundled version changes (e.g. v2.0.2 -> v2.1.1 Pure CapCut).
    for skill_cand in (
        src_root / ".agents" / "skills" / "caedit-director",
        src_root / "Skills" / "caedit-director",
    ):
        if skill_cand.is_dir():
            dst_skill_dir = get_skills_dir() / "caedit-director"
            _copy_missing_tree(skill_cand, dst_skill_dir)
            src_md = skill_cand / "SKILL.md"
            dst_md = dst_skill_dir / "SKILL.md"
            if src_md.is_file():
                try:
                    if not dst_md.is_file() or src_md.read_bytes() != dst_md.read_bytes():
                        dst_md.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src_md, dst_md)
                except OSError:
                    pass
            break

    # Migrate legacy Application Support user assets/theme packs if present (non-destructive)
    legacy_root = (
        Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "CAedit"
        if IS_WIN
        else Path.home() / "Library" / "Application Support" / "CAedit"
    )
    if legacy_root.is_dir():
        _copy_missing_tree(legacy_root / "Style_Profiles" / "Theme_Packs", get_theme_packs_dir_shared())
        legacy_lib = legacy_root / "Style_Profiles" / "caedit_asset_library.json"
        if legacy_lib.is_file() and not (get_style_profiles_dir() / "caedit_asset_library.json").is_file():
            try:
                shutil.copy2(legacy_lib, get_style_profiles_dir() / "caedit_asset_library.json")
            except OSError:
                pass

    return data_root


def is_arm64_host() -> bool:
    """True when running on Apple Silicon or Windows on ARM64 (Snapdragon X Elite/Plus/8cx), even under x64 Prism emulation."""
    m = platform.machine().lower()
    if "arm" in m or "aarch64" in m:
        return True
    if IS_WIN:
        pa = (os.environ.get("PROCESSOR_ARCHITECTURE") or "").lower()
        pw = (os.environ.get("PROCESSOR_ARCHITEW6432") or "").lower()
        pid = (os.environ.get("PROCESSOR_IDENTIFIER") or "").lower()
        if "arm" in pa or "arm" in pw or "arm" in pid or "qualcomm" in pid or "snapdragon" in pid:
            return True
        cpu_name = get_real_cpu_name().lower()
        if "snapdragon" in cpu_name or "qualcomm" in cpu_name or "oryon" in cpu_name or "arm" in cpu_name:
            return True
    return False


_CACHED_CPU_NAME: Optional[str] = None
_CACHED_GPU_NAME: Optional[str] = None


def get_real_cpu_name() -> str:
    """Return real human-readable CPU name (fixes Windows x64 emulation misreporting Snapdragon as AMD64)."""
    global _CACHED_CPU_NAME
    if _CACHED_CPU_NAME:
        return _CACHED_CPU_NAME
    name = ""
    if IS_WIN:
        try:
            import winreg  # type: ignore
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "ProcessorNameString")
                name = str(val or "").strip()
        except Exception:
            pass
        if not name:
            try:
                out = subprocess.check_output(
                    ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)"],
                    text=True,
                    timeout=3,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                ).strip()
                if out:
                    name = out
            except Exception:
                pass
    elif IS_MAC:
        try:
            name = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=2).strip()
        except Exception:
            pass
    if not name:
        name = platform.processor() or platform.machine() or "CPU"
    name = " ".join(name.split())
    _CACHED_CPU_NAME = name
    return name


def get_real_gpu_name() -> str:
    """Return primary GPU name (Adreno, NVIDIA RTX/GTX, AMD Radeon, Intel Iris/Arc, Apple Silicon)."""
    global _CACHED_GPU_NAME
    if _CACHED_GPU_NAME:
        return _CACHED_GPU_NAME
    name = ""
    if IS_WIN:
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join ' | '"],
                text=True,
                timeout=3,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).strip()
            if out:
                # Prefer discrete / Adreno over Microsoft Basic Display Adapter
                parts = [p.strip() for p in out.split("|") if p.strip() and "basic display" not in p.lower()]
                name = parts[0] if parts else out.split("|")[0].strip()
        except Exception:
            pass
    elif IS_MAC:
        name = get_real_cpu_name() + " GPU"
    _CACHED_GPU_NAME = name or "Integrated GPU"
    return _CACHED_GPU_NAME


_CACHED_GPU_PCT: Optional[float] = None
_GPU_POLL_TS: float = 0.0
_GPU_POLL_RUNNING: bool = False


def _refresh_win_gpu_async(gpu_name: str) -> None:
    """Non-blocking background GPU % poller for ALL Windows GPUs (NVIDIA, Qualcomm Adreno, Intel, AMD)."""
    global _CACHED_GPU_PCT, _GPU_POLL_TS, _GPU_POLL_RUNNING
    import threading
    import time as _time
    now = _time.monotonic()
    if _GPU_POLL_RUNNING or (now - _GPU_POLL_TS) < 3.0:
        return
    _GPU_POLL_RUNNING = True
    _GPU_POLL_TS = now

    def _run() -> None:
        global _CACHED_GPU_PCT, _GPU_POLL_RUNNING
        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            if "nvidia" in (gpu_name or "").lower():
                try:
                    out = subprocess.check_output(
                        ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                        text=True,
                        timeout=1.5,
                        creationflags=cflags,
                    ).strip()
                    if out:
                        _CACHED_GPU_PCT = round(min(100.0, max(0.0, float(out.splitlines()[0].strip()))), 1)
                        return
                except Exception:
                    pass

            # Universal Windows 10/11 WDDM GPU counter (works on Qualcomm Adreno, Intel, AMD & NVIDIA)
            out = subprocess.check_output(
                ["typeperf", r"\GPU Engine(*)\Utilization Percentage", "-sc", "1"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3.5,
                creationflags=cflags,
            )
            data_lines = [ln.strip() for ln in out.splitlines() if ln.strip().startswith('"') and "," in ln]
            if len(data_lines) >= 2:
                vals = [p.strip().strip('"') for p in data_lines[-1].split(",")[1:]]
                total = 0.0
                for v in vals:
                    try:
                        fv = float(v)
                        if fv > 0:
                            total += fv
                    except Exception:
                        continue
                _CACHED_GPU_PCT = round(min(100.0, max(0.0, total)), 1)
        except Exception:
            pass
        finally:
            _GPU_POLL_RUNNING = False

    threading.Thread(target=_run, daemon=True).start()


def get_hardware_telemetry() -> dict:
    """Real-time CPU / GPU / RAM / Disk telemetry for Windows & macOS UI status bar (non-blocking)."""
    cpu_name = get_real_cpu_name()
    gpu_name = get_real_gpu_name()
    arm64 = is_arm64_host()

    cpu_pct = 0.0
    ram_used_gb = 0.0
    ram_total_gb = 0.0
    ram_pct = 0.0
    disk_free_gb = 0.0
    disk_total_gb = 0.0

    try:
        import psutil  # type: ignore
        cpu_pct = round(float(psutil.cpu_percent(interval=None)), 1)
        vm = psutil.virtual_memory()
        ram_total_gb = round(vm.total / (1024 ** 3), 1)
        ram_used_gb = round(vm.used / (1024 ** 3), 1)
        ram_pct = round(float(vm.percent), 1)
    except Exception:
        if IS_WIN:
            try:
                import ctypes
                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]
                ms = MEMORYSTATUSEX()
                ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                    ram_total_gb = round(ms.ullTotalPhys / (1024 ** 3), 1)
                    ram_used_gb = round((ms.ullTotalPhys - ms.ullAvailPhys) / (1024 ** 3), 1)
                    ram_pct = float(ms.dwMemoryLoad)
            except Exception:
                pass

    try:
        du = shutil.disk_usage(str(get_caedit_data_root()))
        disk_free_gb = round(du.free / (1024 ** 3), 1)
        disk_total_gb = round(du.total / (1024 ** 3), 1)
    except Exception:
        pass

    gpu_pct = None
    if IS_WIN:
        _refresh_win_gpu_async(gpu_name)
        gpu_pct = _CACHED_GPU_PCT

    return {
        "cpu_name": cpu_name,
        "gpu_name": gpu_name,
        "is_arm64": arm64,
        "arch_label": "ARM64 (Snapdragon)" if (IS_WIN and arm64) else (platform.machine() or "x64"),
        "cpu_percent": cpu_pct,
        "gpu_percent": gpu_pct,
        "ram_used_gb": ram_used_gb,
        "ram_total_gb": ram_total_gb,
        "ram_percent": ram_pct,
        "disk_free_gb": disk_free_gb,
        "disk_total_gb": disk_total_gb,
    }
