# CAedit v2.1.0: Tóm tắt bàn giao & Quy ước dự án (Context Handoff)

## 1. Cấu trúc thư mục & GitHub
- **Source code:** `/Users/macbookpro-dc9x/Documents/Ung dung MacOS/CAedit/` *(tuyệt đối không đụng thư mục anh em `MiniScreenCableTime/`)*
- **Dữ liệu dùng chung (Mac & Win):** `~/Documents/CAedit_Data/` (`Models.nosync/`, `Theme_Packs/`, `Style_Profiles/`, `Skills/`, `CapCut_Templates/`, `Shared_Assets/LUTS/`, `Shared_Assets/Fonts/`, `Cache/`)
- **GitHub:** `https://github.com/vuachuotpro/CAedit` (nhánh `main`, đã đồng bộ tới commit `a788fa7`, MIT License)
- **GitHub Releases (`v2.1.0` đã publish):**
  - **Tên chuẩn bản Release:** `CAedit v2.1.0: AI Auto-Editor for CapCut Desktop`
  - **Assets:** `CAedit-v2.1.0-macOS-arm64.dmg` và `CAedit-v2.1.0-Windows-Setup.exe`
  - **GitHub Actions CI:** `Build CAedit v2.1 for Windows (1-Click Setup)` (PASS trên `a788fa7`)
- **App macOS đã cài:** `/Applications/CAedit.app` (`codesign --verify --strict` PASS)
- **Bộ cài macOS DMG cục bộ:** `CAedit/dist/CAedit-v2.1.0-macOS-arm64.dmg` (855 MB)

## 2. Quy tắc bắt buộc khi cập nhật GitHub & Tài liệu
1. **Không dùng gạch dài (No em-dash / en-dash):** Tuyệt đối không sử dụng ký tự gạch dài (em-dash `U+2014` hoặc en-dash `U+2013`) trong `README.md`, Release notes, mô tả GitHub và tài liệu. Thay bằng dấu gạch ngang ngắn (`-`), dấu hai chấm (`:`), dấu phẩy (`,`) hoặc ngoặc đơn.
2. **Song ngữ (Anh - Việt):** Toàn bộ `README.md`, Release notes và tài liệu công khai trên GitHub phải viết song ngữ **English** và **Tiếng Việt** đầy đủ (`[English](#english) | [Tiếng Việt](#tiếng-việt)`).
3. **Chuẩn đặt tên bản Release:** Thống nhất dùng định dạng **`CAedit vX.Y.Z: AI Auto-Editor for CapCut Desktop`** (hiện tại: **`CAedit v2.1.0: AI Auto-Editor for CapCut Desktop`**).
4. **Giấy phép & Đề xuất model:** MIT License (`Copyright (c) 2026 vuachuotpro`); README hiện đề xuất model **Hydrogen High** (AI Agent) hoặc **Neon Medium** (AI Chat).

## 3. Trạng thái tính năng v2.1.0 (Đã hoàn tất)
1. **100% Hiệu ứng CapCut thuần (đã gỡ hẳn HyperFrames):**
   - Đã xoá `hyperframes_library.py`, `motion_renderer.py`, `HyperFrames_Library/`.
   - Đã ghi chú trong `README.md` (song ngữ) rằng HyperFrames tạm gỡ ở v2.1 để tối ưu hiệu năng và sẽ quay lại ở phiên bản sau.
2. **4 Bộ Chủ Đề duy nhất (`Engine/theme_packs.py`, schema v4):**
   - **`review`** (13 vai trò text sạch, hạn chế `bg_pill`/đóng khung: `hook_title`, `chapter_title`, `popup_callout` + `pop`, `spec_callout` + `cutlin`, `stat_metric`, `pro_point` + `ding`, `con_warning` + `wrong` dịu tai, `compare_label`, `quote_highlight`, `price_highlight`, `lower_third` im lặng, `emphasis_caption`, `cta_badge`).
   - **`vlog`**, **`recap`**, **`am_thuc`** (9 vai trò mỗi bộ).
   - **Phông chữ duy nhất:** **`iCiel Panton`** (4 kiểu) + **`Oswald`** (`Oswald-Bold.ttf`, `Oswald-SemiBold.ttf` bản đầy đủ tiếng Việt), nhúng sẵn trong `Workspace/Shared_Assets/Fonts/` và tự cài trên cả Mac & Win.
   - **SFX ưu tiên:** `pop` (`[System sound set 01-popup](17675)`), `ding`, `cutlin`/`culin`, `swish`, `camera_shutter`, `ui_hint`, `wrong` (`Wrong Answer`), `wrong_soft` (`Boooo`).
3. **Quy trình màu DeLog (cả macOS & Windows):**
   - `pipeline.py` phát hiện LOG (`[LOG_DETECTED]` + `[LUT_MISSING]`).
   - Thiếu file `.cube`: tự bật **popup** cho chọn file `.cube` cài vào.
   - Sau khi phân tích xong, nếu là footage LOG: hiện nút **`Đổi file DeLog`** (video thường Rec.709 thì ẩn hoàn toàn).
4. **Bản Windows 1-Click Setup (`CAedit-v2.1.0-Windows-Setup.exe`):**
   - `Windows/caedit_win.py` + `Windows/ui/index.html` đồng bộ giao diện 3 tab + icon `Windows/CAedit.ico` giống macOS.
   - Thanh thông số **CPU, GPU, RAM, Ổ đĩa** đọc chuẩn chip **Snapdragon ARM64 / Intel / AMD** (Registry + `PROCESSOR_ARCHITEW6432` + GPU) và tự bật chế độ `int8`/`GENERIC` an toàn trên Snapdragon.
   - `scripts/build_windows.ps1` + `scripts/CAedit_Setup.iss` (Inno Setup) tự cài đủ WebView2, VC++ Runtime, Python AI, FFmpeg và bộ font Oswald + iCiel Panton.
   - Bản Windows ARM64 native: để giai đoạn sau.

## 4. Việc có thể làm tiếp (Khi người dùng yêu cầu)
- Test thực tế `CAedit-v2.1.0-Windows-Setup.exe` trên máy Windows x64 và Snapdragon ARM64.
- Bổ sung hỗ trợ nhận diện giọng nói / phụ đề đa ngôn ngữ (Tiếng Anh + Tự động) hoặc giao diện song ngữ VI / EN trong app (hiện `audio_vad.py` đang cố định tiếng Việt).
- Tối ưu & phát hành lại HyperFrames hoặc làm bản Windows ARM64 native ở phiên bản sau.
