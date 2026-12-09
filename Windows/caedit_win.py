#!/usr/bin/env python3
"""
caedit_win.py - CAedit v2 Cross-Platform Desktop GUI (Windows / macOS) powered by PyWebView.

- Defaults to AI Agent (Antigravity) orchestration mode on startup.
- Shares 100% of Engine/ and ~/Documents/CAedit_Data/ (Models.nosync, HyperFrames_Library,
  Theme_Packs, Style_Profiles, Skills, Cache) with the macOS SwiftUI version.
- Supports both PyWebView native window (Windows Edge WebView2) and local web fallback.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional


def get_app_root() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "Engine").is_dir():
            return exe_dir
        if hasattr(sys, "_MEIPASS"):
            return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


APP_ROOT = get_app_root()
ENGINE_DIR = APP_ROOT / "Engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from platform_compat import (  # noqa: E402
    IS_WIN,
    bootstrap_caedit_data_dir,
    configure_model_cache_env,
    get_caedit_data_root,
    get_capcut_drafts_root,
    get_hyperframes_library_dir,
    get_models_dir,
    get_motion_cache_dir,
    get_platform_summary,
    get_skills_dir,
    get_style_profiles_dir,
    get_theme_packs_dir_shared,
)
from theme_packs import load_all_theme_packs  # noqa: E402


MODE_LABELS = {
    "review": "Review",
    "recap": "Recap/Montage",
    "vlog": "Vlog/Travel",
    "food_silent": "Ẩm thực - Silent",
}

STYLE_FILE_MAP = {
    "review": "EROS_Style_Review.json",
    "recap": "EROS_Style_Recap.json",
    "vlog": "EROS_Style_Vlog.json",
    "food_silent": "EROS_Style_Food_Silent.json",
}


class CAeditBridge:
    """JS <-> Python API bridge exposed to PyWebView."""

    def __init__(self) -> None:
        self.data_root = bootstrap_caedit_data_dir(APP_ROOT)
        configure_model_cache_env()
        self.logs: List[str] = [
            f"[SYS] CAedit v2.0.1 Desktop sẵn sàng ({get_platform_summary()})",
            f"[SYS] Chế độ mặc định: AI Agent · Dữ liệu chung: {self.data_root}",
        ]
        self.is_running: bool = False
        self.active_proc: Optional[subprocess.Popen[str]] = None
        self._lock = threading.Lock()
        self._window: Any = None

    def set_window(self, win: Any) -> None:
        self._window = win

    def _append_log(self, line: str) -> None:
        with self._lock:
            self.logs.append(line)
            if len(self.logs) > 300:
                self.logs = self.logs[-300:]

    def _python_exe(self) -> str:
        # 1. Bundled All-in-One portable Windows Python runtime right next to CAedit.exe!
        bundled_py = APP_ROOT / "python_runtime" / ("python.exe" if IS_WIN else "bin/python3")
        if bundled_py.is_file():
            return str(bundled_py)
        if not getattr(sys, "frozen", False):
            return sys.executable
        for cand in ("python", "python3"):
            found = __import__("shutil").which(cand)
            if found:
                return found
        return sys.executable

    def _build_env(self, theme_pack_id: str = "auto") -> Dict[str, str]:
        env = dict(os.environ)
        models_dir = get_models_dir()
        bundled_bin = APP_ROOT / "bin"
        if bundled_bin.is_dir():
            sep = ";" if IS_WIN else ":"
            env["PATH"] = f"{bundled_bin}{sep}{env.get('PATH', '')}"
        env["PYTHONPATH"] = str(ENGINE_DIR)
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONUTF8"] = "1"
        env["CAEDIT_DATA_DIR"] = str(self.data_root)
        env["CAEDIT_MODELS_DIR"] = str(models_dir)
        env["HF_HOME"] = str(models_dir)
        env["HUGGINGFACE_HUB_CACHE"] = str(models_dir / "hub")
        env["CAEDIT_THEME_PACKS_DIR"] = str(get_theme_packs_dir_shared())
        env["CAEDIT_HYPERFRAMES_DIR"] = str(get_hyperframes_library_dir())
        env["CAEDIT_STYLE_PROFILES_DIR"] = str(get_style_profiles_dir())
        env["CAEDIT_MOTION_CACHE_DIR"] = str(get_motion_cache_dir())
        env["CAEDIT_THEME_PACK_ID"] = theme_pack_id
        return env

    def get_initial_state(self) -> Dict[str, Any]:
        packs = []
        try:
            for p in load_all_theme_packs():
                packs.append({
                    "id": p.get("id"),
                    "name": p.get("name"),
                    "subtitle": p.get("subtitle", ""),
                    "target_modes": p.get("target_modes", []),
                })
        except Exception as exc:
            self._append_log(f"[WARN] Không tải được Theme Packs: {exc}")

        return {
            "version": "2.0.1",
            "platform": get_platform_summary(),
            "default_target": "ai_agent",
            "data_root": str(self.data_root),
            "models_dir": str(get_models_dir()),
            "capcut_drafts_root": str(get_capcut_drafts_root()),
            "theme_packs": packs,
            "logs": list(self.logs),
        }

    def poll_status(self) -> Dict[str, Any]:
        live_obj: Optional[Dict[str, Any]] = None
        try:
            live_file = self.data_root / "Cache" / "agent_live.json"
            if live_file.is_file():
                data = json.loads(live_file.read_text(encoding="utf-8"))
                import time as _time
                age = _time.time() - float(data.get("updated_at") or 0)
                if age < (900 if data.get("active") else 420):
                    live_obj = data
        except Exception:
            live_obj = None
        with self._lock:
            return {
                "is_running": self.is_running,
                "logs": list(self.logs),
                "agent_live": live_obj,
            }

    def pick_folder(self) -> Dict[str, Any]:
        if self._window is not None:
            try:
                import webview  # type: ignore
                res = self._window.create_file_dialog(webview.FOLDER_DIALOG)
                if res and len(res) > 0:
                    return self.inspect_folder(str(res[0]), "review")
            except Exception as exc:
                self._append_log(f"[WARN] Folder dialog error: {exc}")
        return {"ok": False, "path": ""}

    def inspect_folder(self, folder_path: str, mode: str) -> Dict[str, Any]:
        p = Path(folder_path.strip())
        if not p.is_dir():
            return {"ok": False, "error": "Thư mục không tồn tại."}
        exts = {".mp4", ".mov", ".m4v", ".mkv", ".mts", ".avi"}
        clips = [f for f in p.iterdir() if f.is_file() and f.suffix.lower() in exts and not f.name.startswith("._")]
        cache_dir = p / "Analysis_Cache"
        analysis_file = cache_dir / f"analysis_{mode}.json"
        sheets = sorted(str(s) for s in cache_dir.glob("director_contact_sheet*.jpg")) if cache_dir.is_dir() else []
        return {
            "ok": True,
            "path": str(p),
            "clip_count": len(clips),
            "has_cache": analysis_file.is_file(),
            "analysis_path": str(analysis_file),
            "contact_sheets": sheets,
        }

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

    def start_analysis(self, folder_path: str, mode: str, brief: str, theme_pack_id: str) -> Dict[str, Any]:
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
        ]
        if brief.strip():
            cmd.extend(["--brief", brief.strip()])

        self.is_running = True
        self._append_log(f"[AI] Bắt đầu phân tích ({MODE_LABELS.get(mode, mode)}) -> {src.name}")

        def _worker() -> None:
            try:
                proc = subprocess.Popen(
                    cmd,
                    env=self._build_env(theme_pack_id),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                self.active_proc = proc
                assert proc.stdout is not None
                for line in proc.stdout:
                    s = line.rstrip()
                    if s:
                        self._append_log(s)
                rc = proc.wait()
                self._append_log("[OK] Phân tích hoàn tất!" if rc == 0 else f"[ERROR] Phân tích dừng (mã {rc})")
            except Exception as exc:
                self._append_log(f"[ERROR] Lỗi chạy pipeline: {exc}")
            finally:
                self.active_proc = None
                self.is_running = False

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def stop_active(self) -> Dict[str, Any]:
        if self.active_proc is not None:
            try:
                self.active_proc.terminate()
                self._append_log("[SYS] Đã dừng tiến trình hiện tại.")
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
        capcut_root = str(get_capcut_drafts_root())
        skill_doc = str(get_skills_dir() / "caedit-director" / "SKILL.md")
        py_exe = self._python_exe()

        folder_name = re.sub(r"^\d{6,8}[_\-\s]*", "", src.name)
        proj_name = re.sub(r"[^A-Za-z0-9_\-]+", "_", folder_name).strip("_") or "CAedit_Project"
        sheet_block = "\n".join(f"  - `{s}`" for s in sheets) if sheets else "  (Chưa có — kiểm tra Analysis_Cache sau khi phân tích)"
        brief_text = brief.strip() or "(Không có ghi chú thêm — dựng theo mạch nội dung tự nhiên)"

        if target == "ai_agent":
            pack_note = (
                "Chủ kênh để `Tự động` — AI Agent toàn quyền xem footage, chạy `inspect-catalog` + `list-templates` "
                "để tự đề xuất Bộ Chủ Đề & mẫu HyperFrames phù hợp nhất!"
                if theme_pack_id == "auto"
                else f"Chủ kênh chọn sẵn Bộ Chủ Đề: `{theme_pack_id}`."
            )
            prompt = f"""# CAedit v2 × AI Agent — LỆNH ĐIỀU PHỐI DỰNG VIDEO TỰ ĐỘNG (A → Z)

Hãy đóng vai **Đạo diễn & Tổng biên tập dựng phim chuyên nghiệp**, sử dụng trực tiếp bộ công cụ `CAedit` trên máy để dựng hoàn chỉnh và xuất thẳng ra **CapCut Pro**.

## 1. THÔNG TIN DỰ ÁN & ĐƯỜNG DẪN THẬT TRÊN MÁY
- **CAedit Engine Path**: `{APP_ROOT}`
- **Thư mục Dữ liệu chung (Templates · Skills · Theme Packs · Models)**: `{self.data_root}`
- **Thư mục Footage**: `{src}`
- **Chế độ dựng (`mode`)**: `{mode}` ({MODE_LABELS.get(mode, mode)})
- **Tên dự án CapCut đề xuất**: `{proj_name}`
- **File phân tích CAedit**: `{analysis_path}`
- **Ảnh Contact Sheet**:
{sheet_block}
- **File kịch bản JSON đầu ra**: `{plan_path}`
- **Thư mục CapCut Drafts**: `{capcut_root}`
- **Ghi chú / Brief của chủ kênh**: {brief_text}

## 2. BỘ CHỦ ĐỀ
- **`theme_pack_id`**: `{theme_pack_id}` — {pack_note}

## 3. QUY TRÌNH THỰC THI
0. Đọc Skill Đạo diễn tại `{skill_doc}` và chạy `"{py_exe}" "{ENGINE_DIR / 'agent_toolkit.py'}" inspect-catalog`.
1. Đọc toàn bộ `{analysis_path}` + mở xem ảnh Contact Sheet. Dùng `extract-frame` cho các góc quan trọng cần đặt chữ/đồ họa.
2. Tra cứu kho 12 mẫu HyperFrames tại `{get_hyperframes_library_dir()}` bằng `list-templates`, gọi `use-template` cho 2–6 khoảnh khắc đắt giá và tự duyệt mắt qua `--preview-png`.
3. Lập kịch bản `{plan_path}` chuẩn xác (không cụt giữa câu, giữ cảnh hành động sau câu dẫn, không đặt transition ẩn dưới B-Roll, đóng chữ đúng nhịp bằng `end_keyword`).
4. Xuất sang CapCut bằng:
   `"{py_exe}" "{ENGINE_DIR / 'capcut_engine.py'}" --plan "{plan_path}" --template "{self.data_root / 'CapCut_Templates' / 'Sample_Draft'}" --output-root "{capcut_root}"`
5. Chạy hậu kiểm `qc-draft` đảm bảo `qc_passed: true` rồi báo cáo ngắn gọn bằng tiếng Việt!
"""
            return {"ok": True, "prompt": prompt}

        # AI Chat mode (Gemini Web / ChatGPT)
        context_text = analysis_path.read_text(encoding="utf-8") if analysis_path.is_file() else "{}"
        prompt = (
            f"SYSTEM ROLE: CAedit v2 — CapCut AutoEdit Director AI\n"
            f"MODE: {MODE_LABELS.get(mode, mode)} ({mode}) | THEME_PACK: {theme_pack_id}\n"
            f"BRIEF: {brief_text}\n"
            f"RULES: Giữ trọn câu nói hoàn chỉnh & cảnh demo sau câu dẫn; không đặt transition ẩn dưới B-Roll; "
            f"luôn đóng text bằng end_keyword; có thể gọi 12 mẫu HyperFrames Ocean Glass qua motion_overlays[].hf_template + hf_vars.\n"
            f"Return ONLY valid JSON matching CAedit schema (`project_name`, `project_aspect_ratio`, `theme_pack_id`, `timeline`).\n\n"
            f"ANALYSIS DATA:\n{context_text[:120000]}"
        )
        return {"ok": True, "prompt": prompt}

    def export_capcut(self, raw_json: str, theme_pack_id: str) -> Dict[str, Any]:
        if self.is_running:
            return {"ok": False, "error": "Đang có tiến trình chạy."}
        raw = raw_json.strip()
        m = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", raw, flags=re.IGNORECASE)
        candidate = m.group(1) if m else raw
        try:
            obj = json.loads(candidate)
            if "timeline" not in obj:
                return {"ok": False, "error": "JSON thiếu trường 'timeline'."}
        except Exception as exc:
            return {"ok": False, "error": f"JSON chưa hợp lệ: {exc}"}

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
        self._append_log(f"[ENGINE] Đang xuất dự án '{obj.get('project_name', 'CAedit_Project')}' vào CapCut...")

        def _worker() -> None:
            try:
                proc = subprocess.Popen(
                    cmd,
                    env=self._build_env(theme_pack_id),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                self.active_proc = proc
                assert proc.stdout is not None
                for line in proc.stdout:
                    s = line.rstrip()
                    if s:
                        self._append_log(s)
                rc = proc.wait()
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
    bridge = CAeditBridge()
    ui_html = APP_ROOT / "Windows" / "ui" / "index.html"
    if not ui_html.is_file() and hasattr(sys, "_MEIPASS"):
        ui_html = Path(sys._MEIPASS) / "Windows" / "ui" / "index.html"  # type: ignore[attr-defined]
    try:
        import webview  # type: ignore
        win = webview.create_window(
            "CAedit v2 — Auto-Editor for CapCut",
            url=ui_html.as_uri(),
            js_api=bridge,
            width=1020,
            height=680,
            min_size=(860, 560),
            background_color="#0A0E17",
        )
        bridge.set_window(win)
        webview.start(debug=False)
    except ImportError:
        print("[CAedit] PyWebView chưa cài — mở giao diện bằng trình duyệt mặc định (cài `pip install pywebview` để chạy cửa sổ native).")
        webbrowser.open(ui_html.as_uri())


if __name__ == "__main__":
    main()
