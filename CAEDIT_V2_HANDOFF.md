# CAedit — Auto-Editor for CapCut (v1.0 → v2.0 Handoff Guide)

> Tài liệu bàn giao đầy đủ kiến trúc, luồng làm việc, quy tắc kỹ thuật cốt lõi (CapCut v193) và quy trình build để tiếp tục phát triển **CAedit v2** trong cuộc trò chuyện mới mà không mất ngữ cảnh.

---

## 1. Tổng quan dự án & Môi trường
- **Tên app**: **CAedit** — *Auto-Editor for CapCut* (Bundle ID: `com.eros.caedit`, bản hiện tại: `v1.0.0`)
- **Bản đã cài đặt**: `/Applications/CAedit.app` (`1.9 GB`, **All-in-One Portable arm64** — nhúng sẵn Python 3.15.2, MLX 0.32.5, static `ffmpeg/ffprobe` 9.1, `Engine/`, `Workspace/`).
- **Thư mục Source Code**: `/Users/macbookpro-dc9x/Documents/Ung dung MacOS` *(Lưu ý: `MiniScreenCableTime/` nằm chung thư mục này là dự án khác — **KHÔNG đụng vào**).*
- **Phần cứng mục tiêu**: MacBook Pro M4 Pro · 48GB Unified Memory · 512GB SSD.
- **Nguyên tắc cứng**:
  - **Zero temp video/frame writes to SSD** (toàn bộ tách frame/audio xử lý In-Memory; chỉ ghi `Analysis_Cache/` trong thư mục footage gốc, `.mov` Motion Overlays, và file dự án CapCut).
  - **CapCut đích**: CapCut Desktop macOS **v193** (`schema 360000`), thư mục dự án: `~/Movies/CapCut/User Data/Projects/com.lveditor.draft/`.
  - **Cache model AI Local (18 GB đã có sẵn offline)**: `~/.cache/huggingface/hub/` gồm `Qwen3-ASR-1.7B-8bit`, `Qwen3-ForcedAligner-0.6B-8bit`, `Qwen3-VL-8B-Instruct-4bit`, `Qwen3-14B-4bit`, `whisper-large-v3-turbo`.
  - **Dữ liệu ghi của app Standalone**: `~/Library/Application Support/CAedit/` (`Style_Profiles/`, `Motion_Overlays/`, `CapCut_Backups/`).

---

## 2. Bản đồ Source Code & Tài nguyên

### A. Giao diện macOS Native (SwiftUI — `Sources/CapcutAutoEdit/`)
- `CapcutAutoEditApp.swift`: Entry point, Dark Liquid Glass window, Menu `CapCut` (Rollback DB, mở CapCut, mở thư mục draft).
- `ContentView.swift`: Giao diện 2 cột chính (chọn folder, 4 Director Mode, B-Roll Density, Brief, nút Phân tích, mở Director Contact Sheet, Copy Prompt, dán JSON AI Cloud, Xuất dự án CapCut, Học Style).
- `AppViewModel.swift`: Điều phối tiến trình Python, ưu tiên đọc `Bundle.main.resourceURL` khi chạy từ `/Applications/CAedit.app` (fallback về workspace khi chạy `swift run`), tự bơm `PYTHONHOME`, `PYTHONPATH`, `PATH` (bundled `ffmpeg/ffprobe`), `CAEDIT_MOTION_CACHE_DIR`, `CAEDIT_STYLE_PROFILES_DIR`.
- `Models.swift`: Chứa **4 Director Mode Prompts thích ứng** (`review`, `recap`, `vlog`, `foodSilent`), bộ luật dựng phim, xây dựng `B-ROLL / VISUAL TIMELINE INDEX`, và JSON schema chuẩn gửi cho AI Cloud (Gemini / Claude).

### B. Core AI & CapCut Engine (Python — `Engine/`)
- `pipeline.py`: Pipeline phân tích In-Memory → tạo `Analysis_Cache/analysis_<mode>.json`, `<A-Roll>.srt`, và **Director Contact Sheet tự động chia trang** (16 ô/trang, gắn thước Y CapCut `+0.6 / 0.0 / -0.6` và độ phân giải thực). *(Stage 3 `Qwen3-14B` rough-cut đã tắt hẳn vì ảo giác).*
- `media_inspector.py`: Đọc metadata `ffprobe` + **quét nhanh 256KB đầu/cuối `.MP4` & sidecar `M01.XML`** bắt chính xác Sony `CaptureGammaEquation="s-log3-cine"` (`is_sony_slog3_file`), tách biệt tuyệt đối S-Log3 vs Rec.709.
- `audio_vad.py`: Chạy `Qwen3-ASR-1.7B` + `Qwen3-ForcedAligner-0.6B` (fallback Whisper), phân loại `a_roll` / `b_roll_with_voice` / `b_roll_mute`, nhận diện `🎧 ASMR`, bảo vệ không cắt sau từ nối tiếng Việt (`đang`, `các`, `khả`, `chúng`...) và chế độ non-destructive giữ 100% câu nói thật cho AI Cloud quyết định.
- `vision_inmemory.py` + `vision_ane.swift` (`Engine/bin/vision_ane`): Phân tích blur/shake/usable_segment, chuyển động máy quay, Apple Neural Engine (Vision) phát hiện khuôn mặt/chủ thể, và `Qwen3-VL-8B` mô tả từng mốc **`[mm:ss]`** (tối đa 6 mốc/clip).
- `srt_helper.py`: Xuất SRT đồng bộ theo timeline sau cắt (`_timeline.srt`), khóa `text_segments`/`motion_overlays` vào biên câu SRT (`resolve_srt_cue_bounds`), và khóa B-Roll theo `srt_from`/`srt_to` (`resolve_broll_srt_bounds`) kèm **kẹp cứng `usable_segment`**, trần `<= 6.5s`, và giữ sub-cue start nếu câu SRT `> 7s`.
- `layout_engine.py`:
  - `compute_sandwich_layout`: ANE Face & Product Avoidance 7 dải dọc (`+0.72` đến `-0.70`), quét cả `hook_title`, lấy mẫu khung đầu + giữa clip.
  - `build_cinematic_motion_keyframes`: Tạo 6 kiểu chuyển động máy quay chuẩn CapCut v193 (`slow_push_in`, `slow_pull_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`).
  - `apply_3layer_sound_design` & `sync_overlays_to_speech_words`.
- `html_motion_renderer.py` + `motion_renderer.py`: Render đồ họa động **ProRes 4444 Alpha `.mov`** bằng headless Chrome (Neon Cyan / Deep Navy Tech UI: `kpi_cards`, `vs_compare`, `step_flow`, `spec_card`, `progress_bar`, `price_tag`, `callout_pointer`, `curve_chart`, `full_cutaway`, và `custom_html` tự do) + auto `swish` SFX.
- `capcut_engine.py`: Lắp ráp toàn bộ `draft_info.json` + đăng ký vào `root_meta_info.json` (tự động backup trước khi ghi), SmoothCut gộp A-Roll liên tục, B-Roll Jump-Cut Masking (`±850ms → 400ms`), Micro-Gap Bridging (`1..650ms`), 2-layer Sony S-Log3 Adjust Tracks, Native CapCut Tech Text Templates, và QC Summary.
- `assistant_editor.py`: Chỉ dùng `Qwen3-14B` (optional) gợi ý thêm `motion_overlays` khi AI Cloud bỏ trống.
- `smart_learner.py` / `style_extractor.py` / `text_style_learner.py` / `capcut_catalog.py`: Học style từ dự án CapCut hoặc video mẫu.

### C. Templates & Prototypes (`Workspace/CapCut_Templates/Sample_Draft/`)
- `draft_info.json`: Dự án mẫu CapCut v193 sạch làm khung clone.
- `eros_slog3_adjust_proto.json`: Prototype 2 layer màu Sony S-Log3 trích từ `Pin_Sac_Bravio_Titan_Sau_1_Thoi_Gian` (Layer 1 `Adjust1` trống + Layer 2 LUT `1_SGamut3CineSLog3_To_LC-709.cube`, `val=1.0`).
- `eros_tech_text_templates.json`: 3 CapCut Tech Text Templates đã hiệu chỉnh sạch không lỗi đa giác (`movie_titles`, `sparkle_creative`, `creative_titles`) dùng font `Oswald-Bold.ttf` (`7182504807289065985`).
- `eros_oswald_styles.json` / `eros_signature_text.json` / `eros_food_silent_assets.json` / `eros_text_animations.json`.

---

## 3. Luồng hoạt động End-to-End (CAedit v1.0)
1. **Bước 1 — Phân tích Local In-Memory (`pipeline.py`)**:
   - Người dùng chọn thư mục footage + Director Mode (`Review` / `Recap` / `Vlog` / `Ẩm thực Silent`) + Brief tùy chọn.
   - Chạy `media_inspector` (detect LOG/Rec.709, resolution, rotation) → `audio_vad` (Qwen3-ASR + ForcedAligner + ASMR) → `vision_inmemory` (blur/shake `usable_segment`, camera motion, Qwen3-VL `[mm:ss]` timeline) → tạo `director_contact_sheet*.jpg` (16 ô/trang có thước Y CapCut).
   - Lưu cache tại `<Thư mục footage>/Analysis_Cache/`.
2. **Bước 2 — Đạo diễn AI Cloud (`Models.swift` → Gemini / Claude)**:
   - Người dùng bấm **Copy Prompt** + đính kèm `director_contact_sheet*.jpg` gửi cho AI Cloud.
   - AI Cloud trả về 1 JSON timeline hoàn chỉnh (`video_segments` có `srt_from`/`srt_to` & `motion_feel`, `text_segments`, `motion_overlays`, `sfx_events`).
3. **Bước 3 — Xuất dự án CapCut v193 (`capcut_engine.py`)**:
   - Dán JSON → bấm **Tạo dự án CapCut**.
   - Engine thực hiện: SmoothCut A-Roll → Xuất `_timeline.srt` → Khóa B-Roll theo SRT + kẹp `usable_segment` + trần `6.5s` → Che jump-cut & hàn khe hở B-Roll → Gắn Keyframes theo `source_timerange` → Tự động dựng **2 Layer S-Log3** cho clip Sony S-Log3 (A-Roll riêng, B-Roll riêng cắt khớp từng micro-giây) → Render Motion Overlays `.mov` đặt **trên** các lớp LUT → ANE Face/Product Dodge cho Text → Cân bằng SFX → Backup `root_meta_info.json` → Inject dự án vào CapCut.

---

## 4. Quy tắc vàng & Bài học kỹ thuật xương máu (KHÔNG ĐƯỢC PHÁ VỠ ở v2!)
1. **CapCut v193 Keyframes (`common_keyframes`)**:
   - `time_offset` tính theo **`source_timerange`** (`source_start_us` → `source_start_us + src_dur_us - 33_333`), **KHÔNG PHẢI** `0 → target_dur_us`!
   - Luôn xuất **đủ cặp** `KFTypePositionX + KFTypePositionY` (cho Pan/Tilt) và `KFTypeScaleX + KFTypeScaleY` (cho Zoom), đồng thời gán `clip.transform` ban đầu khớp keyframe 1 — nếu thiếu 1 trục hoặc `time_offset >= duration`, CapCut sẽ xóa keyframe 2 khi mở!
2. **CapCut Text Templates (`text_template`)**:
   - **TUYỆT ĐỐI KHÔNG** đổi `tmat["name"]` thành UUID mới! CapCut bind text vào `artistEffect/.../content.json` bằng đúng `tmat["name"]`.
   - Giữ `letter_spacing = 0.0` (tránh `-1` làm dính chữ).
3. **Sony S-Log3 2-Layer Adjust**:
   - `ffprobe` trả `color_transfer = None` cho file Sony XAVC `.MP4` → phải đọc XML `CaptureGammaEquation` ở đầu/cuối file `.MP4`.
   - Thứ tự Track bắt buộc từ dưới lên: `A-Roll Video` → `A-Roll Adjust (Trống)` → `A-Roll Adjust (LUT)` → `B-Roll Video` → `B-Roll Adjust (Trống)` → `B-Roll Adjust (LUT)` → `Motion Graphics (.mov)` → `Text` → `Audio`.
   - Giữ `enable_lut: false` trên từng video segment để không bị áp LUT 2 lần.
4. **Đóng gói Standalone All-in-One (`scripts/build_app.sh`)**:
   - Phải copy binary Python **thật** từ `/Library/Frameworks/Python.framework/Versions/3.15/Resources/Python.app/Contents/MacOS/Python` (KHÔNG copy launcher stub `bin/python3.15`), `lipo -thin arm64`, `install_name_tool` về `@executable_path/../Python`.
   - Phải `codesign --force --sign -` **trực tiếp** cho `Python`, `python3.15`, `ffmpeg`, `ffprobe`, `vision_ane` và toàn bộ `.so`/`.dylib` trong `python_runtime/lib` (vì `codesign --deep` trên `.app` bỏ sót file trong `Contents/Resources/` gây `SIGKILL 137` trên Apple Silicon!).
5. **macOS Python / Sandbox**:
   - Tránh backslash `\"` trong f-string khi viết script Python 1 dòng.
   - `swift build`, `codesign`, và truy cập `~/Movies/CapCut/...` cần chạy ngoài sandbox (`BypassSandbox: true`).

---

## 5. Lệnh Build, Chạy Dev & Đóng gói lại
```bash
cd "/Users/macbookpro-dc9x/Documents/Ung dung MacOS"

# 1. Chạy bản Dev nhanh khi đang code SwiftUI
swift build && swift run

# 2. Kiểm tra cú pháp Python Engine
python3 -m py_compile Engine/*.py

# 3. Đóng gói lại bản All-in-One Standalone CAedit.app & cài vào /Applications
./scripts/build_app.sh
rm -rf /Applications/CAedit.app && mv dist/CAedit.app /Applications/CAedit.app
rm -rf dist .build
```

---

## 6. Gợi ý hướng nâng cấp cho CAedit v2
- **Tích hợp gọi AI Cloud trực tiếp (API Key / Vertex / Gemini / Claude)** ngay trong app (1-click từ chọn folder → ra dự án CapCut, vẫn giữ chế độ Copy Prompt thủ công nếu muốn).
- **Hệ thống đa Font chữ** (ngoài `Oswald-Bold`, bổ sung thêm 3–4 font hiện đại cho Review / Vlog / Recap / Ẩm thực, tự map font theo Style & Archetype).
- **Hỗ trợ đa chuẩn LOG** (mở rộng cơ chế 2-Layer Adjust sang Apple Log, DJI D-Log M, Canon C-Log, kèm chọn file `.cube` LUT ngay trên giao diện app).
- **Nâng cấp Motion Graphics v2**: Preview trực tiếp Motion Overlay ngay trong app trước khi xuất CapCut, thêm thư viện biểu đồ/callout chuyên nghiệp hơn.
- **Tự động tinh chỉnh B-Roll theo từ khóa (`sync_keyword` cho B-Roll)** ở mức word-timestamp để cắt B-Roll trúng từng cụm từ trong các câu SRT dài `> 7s`.
