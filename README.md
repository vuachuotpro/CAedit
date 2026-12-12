# CAedit v2.1 — AI Agent & Auto-Editor for CapCut (macOS & Windows)

**CAedit v2.1** là bộ công cụ phân tích footage local (ASR + ForcedAligner + VLM + OCR + ASMR), quản lý **4 Bộ Chủ Đề chuẩn hoá (`Review` · `Vlog` · `Recap` · `Ẩm thực`)**, hỗ trợ khôi phục màu **DeLog (.cube)** tự động và xuất dự án trực tiếp sang **CapCut Desktop** — tối ưu mặc định cho **AI Agent (Antigravity / Claude)** và vẫn hỗ trợ đầy đủ **AI Chat (Gemini / ChatGPT Web)**.

> **Thông báo về HyperFrames:** Tính năng **HyperFrames (Motion Graphics ProRes 4444)** tạm thời được gỡ khỏi phiên bản v2.1 để tối ưu hoá hiệu năng và độ ổn định, và **sẽ được phát hành trở lại ở phiên bản sau**. Hiện tại CAedit v2.1 sử dụng **100% hiệu ứng Text, Transition, LUT DeLog và SFX gốc của CapCut** để đạt tốc độ nhanh và độ tương thích cao nhất.

---

## Tính năng nổi bật (v2.1)
- **4 Bộ Chủ Đề duy nhất (`Review`, `Vlog`, `Recap`, `Ẩm thực`):**
  - Phông chữ tối ưu tiếng Việt: chỉ sử dụng **`iCiel Panton`** và **`Oswald`** (tự động cài sẵn vào máy), hạn chế đóng khung tránh lỗi hiển thị.
  - Riêng bộ **Review** có **13 kiểu text đa dạng** (`hook_title`, `chapter_title`, `popup_callout` + âm `pop`, `spec_callout` + `cutlin`, `stat_metric`, `pro_point` + `ding`, `con_warning` + âm `wrong` dịu tai, `compare_label`, `quote_highlight`, `price_highlight`, `lower_third`, `emphasis_caption`, `cta_badge`).
- **Quy trình màu DeLog thông minh:** Tự động nhận diện video quay LOG (Sony S-Log3, Apple Log, DJI D-Log M...); bật popup thông báo cài file `.cube` nếu thiếu và hiển thị nút **`Đổi file DeLog`** ngay sau khi phân tích nếu là footage LOG.
- **Mặc định chế độ AI Agent + Live Control HUD:** Bàn giao trực tiếp cho Antigravity / Claude dựng từ A → Z và hậu kiểm (`qc-draft`).
- **Thư mục dữ liệu chung (`Documents/CAedit_Data/`):**
  ```text
  Documents/CAedit_Data/
  ├── Models.nosync/         # Toàn bộ model AI local (hậu tố .nosync chống iCloud tự upload)
  ├── Theme_Packs/           # 4 Bộ Chủ Đề chuẩn (review, vlog, recap, am_thuc)
  ├── Style_Profiles/        # EROS_Style_*.json & learned_text_dna_*.json
  ├── Skills/                # caedit-director/SKILL.md
  ├── CapCut_Templates/      # Sample_Draft + LUT DeLog 2-Layer
  ├── Shared_Assets/         # Catalog Transition, SFX, LUTS (.cube), Fonts (Oswald & iCiel Panton)
  └── Cache/                 # CapCut_Backups & Live HUD state
  ```
- **Đa nền tảng macOS & Windows:**
  - **macOS:** Native SwiftUI (`Sources/CapcutAutoEdit/`) + đóng gói All-in-One Standalone `CAedit.app` (`arm64` Apple Silicon).
  - **Windows:** Giao diện đồng bộ 100% với macOS + thanh thông số **CPU · GPU · RAM · Ổ đĩa** (nhận chuẩn chip **Snapdragon ARM64 / Intel / AMD**), đóng gói thành **1 file cài đặt 1-click `CAedit-v2.1.0-Windows-Setup.exe`** tự động cài mọi thành phần còn thiếu (WebView2, VC++ Runtime, Python AI, FFmpeg, font Oswald & iCiel Panton).

---

## Cài đặt & Đóng gói

### 1. macOS (Apple Silicon)
```bash
# Đóng gói Standalone All-in-One CAedit.app & cài vào /Applications
./scripts/build_app.sh
```

### 2. Windows (10 / 11 — Intel, AMD & Snapdragon)
- **Cách 1 (Khuyên dùng — 1-Click Setup):** Tải file **`CAedit-v2.1.0-Windows-Setup.exe`** từ tab **Releases / Actions** trên GitHub, bấm đúp cài đặt — bộ cài sẽ tự động cài đủ WebView2, VC++ Runtime, Python AI, FFmpeg và bộ font Oswald + iCiel Panton.
- **Cách 2 (Tự build trên Windows):**
  ```powershell
  .\scripts\build_windows.ps1 -Version "2.1.0"
  ```

---

## Cấu trúc dự án
- `Sources/CapcutAutoEdit/` — Ứng dụng macOS Native (SwiftUI)
- `Windows/` — Ứng dụng Windows Desktop (`caedit_win.py`, `ui/index.html`, `CAedit.ico`)
- `Engine/` — Lõi Python đa nền tảng (`pipeline.py`, `agent_toolkit.py`, `timeline_compiler.py`, `capcut_engine.py`, `theme_packs.py`, `platform_compat.py`)
- `Workspace/` — Mẫu gốc (`Style_Profiles/`, `CapCut_Templates/`, `Shared_Assets/Fonts/`, `Shared_Assets/LUTS/`)
- `.agents/skills/caedit-director/` — Sổ tay Đạo diễn cho AI Agent
- `.github/workflows/build-windows.yml` — CI tự động đóng gói file `CAedit-v2.1.0-Windows-Setup.exe`
