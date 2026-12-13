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

### Comparison: CAedit vs. CapCut AutoCut vs. Cloud AI Editors

| Feature | CAedit v2.1 | CapCut AutoCut | Cloud AI Editors (Gling, Descript...) |
| :--- | :--- | :--- | :--- |
| **Raw Footage Privacy** | 100% Local AI (raw video never leaves your PC) | Cloud-based templates | Requires uploading full raw footage |
| **B-Roll, Multi-Cam & External Audio** | Local AI scene classification + Cloud AI logic | Basic template matching | Limited multi-cam / CapCut sync |
| **Post-Edit Flexibility** | Direct native CapCut Desktop project export | Locked to template structure | Requires re-exporting or XML workarounds |
| **DeLog (.cube) Support** | Built-in auto-detection for all LOG profiles | Manual | Manual / Not supported |
| **Pricing** | 100% Free & Open Source (MIT) | Free / CapCut Pro | Monthly subscription / token limits |

### Frequently Asked Questions (FAQ)

#### 1. How is CAedit different from CapCut AutoCut or web-based AI video editors (like Gling or Descript)?
CAedit uses **Local AI** to recognize and classify scenes with high accuracy, allowing it to match B-Roll to A-Roll far more precisely. By pairing local analysis with **Cloud AI**, CAedit can follow complex editing instructions, including syncing multi-camera footage and external audio recordings, which standard auto-editors often misunderstand or fail to handle. Because the finished timeline is exported directly into **CapCut Desktop**, you can quickly tweak any minor AI mistakes yourself without spending extra tokens or waiting for cloud re-renders.

#### 2. Is CAedit free? Do I need to pay for AI API keys?
**CAedit is 100% free and open source (MIT License)**, so you can freely download and build upon the source code. To use it with an AI Agent or AI Chat, any standard account is enough to get started. Paid tiers with more capable models will naturally deliver higher accuracy and creativity. Currently, CAedit recommends **Hydrogen High** (for AI Agent) or **Neon Medium** (for AI Chat).

#### 3. Are my raw video files uploaded to the internet?
**No.** Your original footage never leaves your machine. All heavy video analysis runs locally. The Cloud AI only receives extracted scene frames (to decide text placement and pacing) along with a lightweight JSON file describing the video content.

#### 4. What are the minimum system requirements? Can it run without a dedicated GPU or on Snapdragon ARM64?
- **Minimum RAM:** 16GB (32GB RAM recommended for the smoothest performance).
- **Windows (No dedicated GPU / Snapdragon ARM64):** Fully supported, though processing times will be longer. CAedit was originally built for macOS Unified Memory to handle large local models, and RAM optimization for Windows is actively being improved in upcoming updates.

#### 5. Which CapCut Desktop versions are supported? Do I need CapCut Pro?
CAedit is compatible with the **latest CapCut Desktop** versions. If a CapCut update ever causes a compatibility issue, you can report it to the author or ask an AI Agent to patch it directly (these fixes are usually very fast). You do **not** need a CapCut Pro account to open exported projects, though CapCut Pro is recommended if you want to unlock all native CapCut effects. Note that Pro refers only to CapCut's own subscription; **CAedit itself has no paid version**.

#### 6. Which LOG color profiles work with the DeLog feature?
The DeLog workflow supports **all LOG color profiles** (Sony S-Log3, Apple Log, DJI D-Log M, and more). You simply add your preferred `.cube` LUT files into CAedit.

#### 7. Can I use CAedit if I am not technical and have never used an AI Agent (Antigravity / Claude)?
**Yes.** CAedit works seamlessly with regular **AI Chat** (such as Gemini or ChatGPT Web). You just drop the generated thumbnail frames and paste the pre-written prompt from CAedit into your chat window to get started.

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

### So sánh nhanh: CAedit với CapCut AutoCut và các công cụ AI Web

| Tiêu chí | CAedit v2.1 | CapCut AutoCut | Công cụ AI Web (Gling, Descript...) |
| :--- | :--- | :--- | :--- |
| **Bảo mật video gốc** | 100% Local AI (không upload file gốc) | Dựa trên mẫu có sẵn | Phải upload toàn bộ footage lên mạng |
| **Ghép B-Roll, đa góc máy, âm thanh rời** | Local AI nhận diện cảnh + AI Cloud dựng kịch bản | Khớp mẫu cơ bản | Hạn chế đồng bộ đa góc máy và CapCut |
| **Chỉnh sửa hậu kỳ** | Xuất thẳng file dự án CapCut Desktop | Khó tùy biến sâu theo mẫu | Phải xuất lại video hoặc qua XML trung gian |
| **Khôi phục màu DeLog (.cube)** | Tự động nhận diện, hỗ trợ mọi hệ màu LOG | Chỉnh thủ công | Chỉnh thủ công / Không hỗ trợ |
| **Chi phí** | Miễn phí 100%, mã nguồn mở (MIT) | Miễn phí / CapCut Pro | Trả phí theo tháng hoặc giới hạn token |

### Câu hỏi thường gặp (FAQ)

#### 1. CAedit khác gì so với tính năng AutoCut của CapCut hay các công cụ AI web (như Gling, Descript)?
CAedit sử dụng **AI Local** để nhận diện và phân loại cảnh ngay trên máy, giúp hệ thống ghép B-Roll vào A-Roll chính xác hơn rất nhiều. Nhờ kết hợp thêm với **AI Cloud**, CAedit đủ thông minh để xử lý các yêu cầu phức tạp như đồng bộ nhiều góc máy hay các tệp âm thanh thu ngoài, điều mà các trình edit tự động thông thường hay hiểu sai hoặc gây lỗi. Dự án tạo xong được xuất thẳng ra **CapCut Desktop** nên bạn rất dễ chỉnh lại các chi tiết nhỏ mà không tốn thêm token hay mất thời gian chờ đợi.

#### 2. CAedit có miễn phí không? Dùng với AI Agent hoặc AI Chat có tốn phí API không?
**CAedit hoàn toàn miễn phí và là mã nguồn mở (MIT License)**, bạn có thể thoải mái tải mã nguồn gốc về sử dụng hoặc tiếp tục phát triển. Khi dùng với AI Agent hoặc AI Chat, bạn chỉ cần có tài khoản là dùng được ngay. Nếu dùng các gói trả phí với model thông minh hơn thì độ chính xác và khả năng sáng tạo sẽ cao hơn. Hiện tại CAedit đề xuất dùng mô hình **Hydrogen High** (cho AI Agent) hoặc **Neon Medium** (cho AI Chat).

#### 3. Video gốc có bị tải lên mạng không?
**Không.** Video gốc hoàn toàn không bị upload lên mạng vì toàn bộ quá trình phân tích chạy nội bộ trên máy tính của bạn. AI Cloud chỉ nhận các phân cảnh hình ảnh cắt từ video (để quyết định vị trí đặt chữ) và tệp JSON mô tả nội dung video.

#### 4. Cấu hình máy tối thiểu là gì? Máy Windows không có card rời hoặc dùng chip Snapdragon ARM64 chạy được không?
- **RAM tối thiểu:** 16GB (khuyên dùng **32GB RAM** để chạy mượt nhất).
- **Máy Windows không có card rời hoặc chip Snapdragon ARM64:** Vẫn chạy được bình thường, tuy nhiên thời gian xử lý sẽ lâu hơn. Do ban đầu CAedit được viết cho macOS tận dụng bộ nhớ thống nhất (Unified Memory) để chạy các model lớn nên phần tối ưu RAM cho Windows sẽ tiếp tục được cải thiện trong các bản cập nhật tới.

#### 5. CAedit tương thích với bản CapCut nào? Có cần tài khoản CapCut Pro không?
CAedit tương thích với phiên bản **CapCut Desktop mới nhất**. Nếu gặp lỗi khi CapCut cập nhật, bạn có thể nhắn cho tác giả hoặc nhờ AI sửa trực tiếp (các lỗi này thường khắc phục rất nhanh). Xuất dự án sang CapCut **không cần tài khoản Pro** vẫn mở được bình thường, nhưng khuyến khích dùng CapCut Pro để mở khóa toàn bộ hiệu ứng gốc của CapCut. Lưu ý rằng gói Pro là của CapCut, còn **CAedit hiện không có bản trả phí**.

#### 6. Tính năng DeLog hỗ trợ những hệ màu nào?
Tính năng DeLog hỗ trợ **mọi hệ màu LOG** (Sony S-Log3, Apple Log, DJI D-Log M...), bạn chỉ cần tự thêm các tệp LUT `.cube` của mình vào phần mềm là sử dụng được ngay.

#### 7. Người không rành kỹ thuật hoặc chưa dùng AI Agent bao giờ có dùng được không?
**Có.** CAedit hỗ trợ đầy đủ **AI Chat** bản web thông thường (như Gemini, ChatGPT). Bạn chỉ cần kéo thả khung ảnh thu nhỏ và dán toàn bộ prompt do phần mềm soạn sẵn vào khung chat là hệ thống sẽ hoạt động.
