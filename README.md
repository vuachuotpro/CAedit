# CAedit v2.1: AI Agent & Auto Video Editor for CapCut Desktop (macOS & Windows)

<img width="1053" height="676" alt="Screenshot 2026-12-13 at 10 22 49" src="https://github.com/user-attachments/assets/54ac3da9-fb6f-4f92-91cc-d4753dbe1162" />
<img width="2048" height="1174" alt="933195761_3505706276269027_4497324907973014352_n" src="https://github.com/user-attachments/assets/73c04980-9e94-426c-be21-e95632ef22d5" />


**[English](#english) | [Tiếng Việt](#tiếng-việt)**

**CAedit v2.1** is an AI-powered auto video editor and footage organizer that exports timelines directly to **CapCut Desktop** on macOS and Windows.
**CAedit v2.1** là ứng dụng tự động dựng video, lọc source và xuất dự án trực tiếp sang **CapCut Desktop** trên cả macOS và Windows.

## English

**CAedit v2.1** runs a local AI pipeline (ASR, ForcedAligner, VLM, OCR, ASMR) to analyze raw footage on your machine, applies **4 standardized Theme Packs** (`Review`, `Vlog`, `Recap`, `Ẩm thực`), automates **DeLog (.cube)** color recovery, and generates native **CapCut Desktop** project files. It is built by default for **AI Agent** workflows (Antigravity, Claude) while fully supporting **AI Chat** (Gemini, ChatGPT Web).

> **Note on HyperFrames:** **HyperFrames (Motion Graphics ProRes 4444)** is temporarily removed in v2.1 to optimize performance and stability, and will return in a future release. CAedit v2.1 currently uses **100% native CapCut Text, Transitions, DeLog LUTs, and SFX** for maximum speed and compatibility.

### Key Features

- **Automated Footage Filtering & CapCut Export:** Analyzes video clips locally, cuts dead air, structures the edit, and exports a ready-to-open project directly to CapCut Desktop.
- **4 Standardized Theme Packs (`Review`, `Vlog`, `Recap`, `Ẩm thực`):**
  - Clean typography optimized for Vietnamese and Latin text using **`iCiel Panton`** and **`Oswald`** (auto-installed), avoiding heavy boxes that cause rendering glitches.
  - The **Review** pack includes **13 dedicated text styles**: `hook_title`, `chapter_title`, `popup_callout` (with `pop` SFX), `spec_callout` (with `cutlin`), `stat_metric`, `pro_point` (with `ding`), `con_warning` (with soft `wrong` SFX), `compare_label`, `quote_highlight`, `price_highlight`, `lower_third`, `emphasis_caption`, `cta_badge`.
- **Smart DeLog Color Workflow:** Automatically detects LOG footage (Sony S-Log3, Apple Log, DJI D-Log M...), prompts to install missing `.cube` LUT files, and shows a **`Đổi file DeLog`** (Switch DeLog File) button right after analysis.
- **Default AI Agent Mode & Live Control HUD:** Hands off end-to-end editing directly to Antigravity or Claude, complete with automated project quality control (`qc-draft`).
- **Cross-Platform (macOS & Windows):**
  - **macOS (Apple Silicon `arm64`):** Native SwiftUI app (`Sources/CapcutAutoEdit/`) packaged as an All-in-One Standalone `CAedit.app`.
  - **Windows (10 / 11 on Intel, AMD & Snapdragon ARM64):** Full feature parity with macOS plus a live **CPU, GPU, RAM, Disk** monitor bar. Distributed as a **1-click installer (`CAedit-v2.1.0-Windows-Setup.exe`)** that automatically installs WebView2, VC++ Runtime, Python AI, FFmpeg, and the Oswald + iCiel Panton fonts.

### Shared Data Directory (`Documents/CAedit_Data/`)

```text
Documents/CAedit_Data/
├── Models.nosync/         # Local AI models (.nosync suffix prevents iCloud auto-upload)
├── Theme_Packs/           # 4 standardized Theme Packs (review, vlog, recap, am_thuc)
├── Style_Profiles/        # EROS_Style_*.json & learned_text_dna_*.json
├── Skills/                # caedit-director/SKILL.md
├── CapCut_Templates/      # Sample_Draft + 2-Layer DeLog LUT
├── Shared_Assets/         # Transition catalog, SFX, LUTS (.cube), Fonts (Oswald & iCiel Panton)
└── Cache/                 # CapCut_Backups & Live HUD state
```

### Installation & Build

#### 1. macOS (Apple Silicon)

```bash
# Build Standalone All-in-One CAedit.app and install to /Applications
./scripts/build_app.sh
```

#### 2. Windows (10 / 11: Intel, AMD & Snapdragon ARM64)

- **Option 1 (Recommended, 1-Click Setup):** Download **`CAedit-v2.1.0-Windows-Setup.exe`** from the GitHub **[Releases](https://github.com/vuachuotpro/CAedit/releases)** or **Actions** tab and double-click to install. The installer automatically sets up WebView2, VC++ Runtime, Python AI, FFmpeg, and the Oswald + iCiel Panton fonts.
- **Option 2 (Build from source on Windows):**
  ```powershell
  .\scripts\build_windows.ps1 -Version "2.1.0"
  ```

### Project Structure

- `Sources/CapcutAutoEdit/`: Native macOS app (SwiftUI).
- `Windows/`: Windows Desktop app (`caedit_win.py`, `ui/index.html`, `CAedit.ico`).
- `Engine/`: Cross-platform Python core (`pipeline.py`, `agent_toolkit.py`, `timeline_compiler.py`, `capcut_engine.py`, `theme_packs.py`, `platform_compat.py`).
- `Workspace/`: Base templates and assets (`Style_Profiles/`, `CapCut_Templates/`, `Shared_Assets/Fonts/`, `Shared_Assets/LUTS/`).
- `.agents/skills/caedit-director/`: Director handbook and skill instructions for AI Agents.
- `.github/workflows/build-windows.yml`: CI workflow to automatically build `CAedit-v2.1.0-Windows-Setup.exe`.

## Tiếng Việt

**CAedit v2.1** sử dụng Local AI pipeline (ASR, ForcedAligner, VLM, OCR, ASMR) để phân tích footage ngay trên máy, quản lý **4 Bộ Chủ Đề chuẩn hóa** (`Review`, `Vlog`, `Recap`, `Ẩm thực`), tự động khôi phục màu **DeLog (.cube)** và xuất dự án trực tiếp sang **CapCut Desktop**. Ứng dụng được tối ưu mặc định cho **AI Agent** (Antigravity, Claude) và vẫn hỗ trợ đầy đủ **AI Chat** (Gemini, ChatGPT Web).

> **Thông báo về HyperFrames:** Tính năng **HyperFrames (Motion Graphics ProRes 4444)** tạm thời được gỡ khỏi bản v2.1 để tối ưu hiệu năng và độ ổn định, dự kiến sẽ quay lại ở phiên bản sau. Hiện tại CAedit v2.1 sử dụng **100% hiệu ứng Text, Transition, LUT DeLog và SFX gốc của CapCut** nhằm đạt tốc độ nhanh và độ tương thích cao nhất.

### Tính năng nổi bật

- **Tự động lọc source và xuất timeline CapCut:** Phân tích toàn bộ footage trên máy, lọc đoạn thừa, sắp xếp nhịp dựng và xuất thẳng file dự án sang CapCut Desktop.
- **4 Bộ Chủ Đề duy nhất (`Review`, `Vlog`, `Recap`, `Ẩm thực`):**
  - Phông chữ tối ưu tiếng Việt: chỉ dùng **`iCiel Panton`** và **`Oswald`** (tự động cài sẵn vào máy), hạn chế đóng khung để tránh lỗi hiển thị.
  - Riêng bộ **Review** có **13 kiểu text đa dạng**: `hook_title`, `chapter_title`, `popup_callout` (kèm âm `pop`), `spec_callout` (kèm `cutlin`), `stat_metric`, `pro_point` (kèm `ding`), `con_warning` (kèm âm `wrong` dịu tai), `compare_label`, `quote_highlight`, `price_highlight`, `lower_third`, `emphasis_caption`, `cta_badge`.
- **Quy trình màu DeLog thông minh:** Tự động nhận diện video quay LOG (Sony S-Log3, Apple Log, DJI D-Log M...), bật popup nhắc cài file `.cube` nếu thiếu và hiển thị nút **`Đổi file DeLog`** ngay sau khi phân tích nếu là footage LOG.
- **Mặc định chế độ AI Agent và Live Control HUD:** Bàn giao trực tiếp cho Antigravity hoặc Claude dựng từ đầu đến cuối, kèm bước hậu kiểm dự án (`qc-draft`).
- **Đa nền tảng macOS và Windows:**
  - **macOS (Apple Silicon `arm64`):** Ứng dụng native SwiftUI (`Sources/CapcutAutoEdit/`), đóng gói All-in-One Standalone `CAedit.app`.
  - **Windows (10 / 11 trên Intel, AMD và Snapdragon ARM64):** Giao diện đồng bộ 100% với macOS, kèm thanh thông số **CPU, GPU, RAM, Ổ đĩa**. Đóng gói gọn trong **1 file cài đặt 1-click `CAedit-v2.1.0-Windows-Setup.exe`**, tự động cài đủ WebView2, VC++ Runtime, Python AI, FFmpeg và bộ font Oswald, iCiel Panton.

### Thư mục dữ liệu chung (`Documents/CAedit_Data/`)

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

### Cài đặt và Đóng gói

#### 1. macOS (Apple Silicon)

```bash
# Đóng gói Standalone All-in-One CAedit.app và cài vào /Applications
./scripts/build_app.sh
```

#### 2. Windows (10 / 11: Intel, AMD và Snapdragon ARM64)

- **Cách 1 (Khuyên dùng, 1-Click Setup):** Tải file **`CAedit-v2.1.0-Windows-Setup.exe`** từ tab **[Releases](https://github.com/vuachuotpro/CAedit/releases)** hoặc **Actions** trên GitHub rồi bấm đúp để cài đặt. Bộ cài sẽ tự động cài đủ WebView2, VC++ Runtime, Python AI, FFmpeg và bộ font Oswald, iCiel Panton.
- **Cách 2 (Tự build trên Windows):**
  ```powershell
  .\scripts\build_windows.ps1 -Version "2.1.0"
  ```

### Cấu trúc dự án

- `Sources/CapcutAutoEdit/`: Ứng dụng macOS Native (SwiftUI).
- `Windows/`: Ứng dụng Windows Desktop (`caedit_win.py`, `ui/index.html`, `CAedit.ico`).
- `Engine/`: Lõi Python đa nền tảng (`pipeline.py`, `agent_toolkit.py`, `timeline_compiler.py`, `capcut_engine.py`, `theme_packs.py`, `platform_compat.py`).
- `Workspace/`: Mẫu gốc (`Style_Profiles/`, `CapCut_Templates/`, `Shared_Assets/Fonts/`, `Shared_Assets/LUTS/`).
- `.agents/skills/caedit-director/`: Sổ tay Đạo diễn cho AI Agent.
- `.github/workflows/build-windows.yml`: CI tự động đóng gói file `CAedit-v2.1.0-Windows-Setup.exe`.
