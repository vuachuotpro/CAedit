# CAedit v2 — AI Agent & Auto-Editor for CapCut (macOS & Windows)

**CAedit v2** là bộ công cụ phân tích footage local (ASR + ForcedAligner + VLM + OCR + ASMR), quản lý kho mẫu **HyperFrames ProRes 4444 Alpha**, **7 Bộ Chủ Đề (`v9`)** và biên dịch/xuất dự án trực tiếp sang **CapCut Desktop** — thiết kế tối ưu mặc định cho chế độ **AI Agent (Antigravity / Claude)** và vẫn hỗ trợ đầy đủ **AI Chat (Gemini / ChatGPT Web)**.

---

## Tính năng nổi bật (v2.0)
- **Mặc định chế độ AI Agent:** Mở app lên sẵn sàng bàn giao trực tiếp cho Antigravity / Claude tự xem contact sheet, cắt ghép chuẩn tới từng mili-giây (`start_phrase` / `end_phrase`), chọn & duyệt mắt đồ họa động, xuất CapCut và tự hậu kiểm (`qc-draft`).
- **Thư mục dữ liệu chung dễ chỉnh sửa (`Documents/CAedit_Data/`):**
  ```text
  Documents/CAedit_Data/
  ├── Models.nosync/         # Toàn bộ model AI local (hậu tố .nosync chống iCloud tự upload)
  ├── HyperFrames_Library/   # 12 mẫu Ocean Liquid Glass (7 ngang 16:9 + 5 dọc 9:16) + catalog.json
  ├── Theme_Packs/           # 7 Bộ Chủ Đề v10 (Review Công nghệ 2 16:9 & 9:16, Review Studio 1, Vlog Du lịch...)
  ├── Style_Profiles/        # EROS_Style_*.json (gồm Ẩm thực Silent v2), learned_text_dna_*.json
  ├── Skills/                # caedit-director/SKILL.md (AI Agent đọc & cập nhật dễ dàng)
  ├── CapCut_Templates/      # Sample_Draft + LUT Sony S-Log3 2-Layer
  ├── Shared_Assets/         # Catalog Transition, SFX, BGM, LUTs
  └── Cache/                 # Motion_Overlays (.mov ProRes 4444) & CapCut_Backups
  ```
- **Kho 12 mẫu HyperFrames gắn tag:** Dùng được cho cả **AI Agent** (`agent_toolkit.py list-templates / use-template`) lẫn **AI Chat** (`motion_overlays[].hf_template + hf_vars`).
- **Đa nền tảng macOS & Windows:**
  - **macOS:** Native SwiftUI (`Sources/CapcutAutoEdit/`) + đóng gói All-in-One Standalone `CAedit.app` (`arm64` Apple Silicon + MLX).
  - **Windows:** Native Desktop GUI bằng PyWebView (`Windows/caedit_win.py`) dùng chung 100% lõi `Engine/` + GitHub Actions tự biên dịch `CAedit_Windows.zip` (`CAedit.exe`).

---

## Cài đặt & Đóng gói

### 1. macOS (Apple Silicon)
```bash
# Chạy nhanh bản Dev
swift build && swift run

# Đóng gói Standalone All-in-One CAedit.app v2.0 & cài vào /Applications
./scripts/build_app.sh
rm -rf /Applications/CAedit.app && mv dist/CAedit.app /Applications/CAedit.app
```

### 2. Windows (10 / 11)
- **Cách 1 (Khuyên dùng):** Tải trực tiếp file `CAedit-v2-Windows` (`CAedit_Windows.zip`) từ tab **Actions / Releases** trên GitHub, giải nén và mở `CAedit.exe`.
- **Cách 2 (Tự chạy/build từ source trên Windows):**
  ```powershell
  pip install -r Windows\requirements_win.txt
  python Windows\caedit_win.py

  # Hoặc đóng gói thành CAedit.exe + dist\CAedit_Windows.zip
  .\scripts\build_windows.ps1
  ```
*(Khuyến nghị cài thêm `ffmpeg` trong `PATH` và `Node.js` + `hyperframes` trong `Workspace/Tools/hyperframes/` để render đồ họa ProRes 4444 alpha).*

---

## Cấu trúc dự án
- `Sources/CapcutAutoEdit/` — Ứng dụng macOS Native (SwiftUI)
- `Windows/` — Ứng dụng Windows Desktop (PyWebView + HTML5 Liquid Glass UI)
- `Engine/` — Lõi Python đa nền tảng (`pipeline.py`, `agent_toolkit.py`, `hyperframes_library.py`, `timeline_compiler.py`, `capcut_engine.py`, `theme_packs.py`, `platform_compat.py`)
- `Workspace/` — Mẫu gốc (`HyperFrames_Library/`, `Style_Profiles/`, `CapCut_Templates/`, `Shared_Assets/`)
- `.agents/skills/caedit-director/` — Sổ tay Đạo diễn cho AI Agent
- `.github/workflows/build-windows.yml` — CI tự động đóng gói phiên bản Windows `.exe`
