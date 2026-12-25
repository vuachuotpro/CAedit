---
name: caedit-director
description: Đạo diễn & Tổng biên tập dựng video CapCut Pro bằng CAedit v2 (100% hiệu ứng CapCut thuần, 4 Bộ Chủ Đề Review/Vlog/Recap/Ẩm thực, font iCiel Panton & Oswald).
---

# CAedit v2 — Hướng dẫn Đạo diễn Dựng Phim CapCut Pro (Pure CapCut Edition)

> **Lưu ý:** HyperFrames đang tạm gỡ để tối ưu và sẽ phát hành lại ở bản sau. Chỉ sử dụng **100% hiệu ứng Text, Transition, LUT DeLog và SFX gốc của CapCut**.

## 1. Quy trình chuẩn 4 bước
1. **Khảo sát kho tài nguyên**: chạy `<python> Engine/agent_toolkit.py inspect-catalog` (dùng đúng đường dẫn Python được truyền trong lệnh prompt trên Windows/macOS) để nắm danh sách 4 Bộ Chủ Đề (`review`, `vlog`, `recap`, `am_thuc`), font tiếng Việt chuẩn, transitions và SFX.
2. **Đọc phân tích & soi khung hình**: đọc `Analysis_Cache/analysis_<mode>.json` + xem ảnh Contact Sheet. Dùng `extract-frame --sec ... --grid` cho các góc quan trọng cần đặt chữ gọn sạch.
3. **Lập kịch bản `director_plan_<mode>.json`**:
   - Chọn `theme_pack_id`: `review`, `vlog`, `recap`, hoặc `am_thuc`.
   - **Phông chữ duy nhất**: chỉ dùng **`iCiel Panton`** (`iCiel Panton Black`, `iCiel Panton Black Italic`, `iCiel Panton Light`) và **`Oswald`** (`Oswald-Bold`, `Oswald-SemiBold`).
   - **Hạn chế đóng khung (`bg_pill: false`)**: ưu tiên chữ sạch có viền mảnh + bóng nhẹ để hiển thị tiếng Việt đẹp nhất, không lỗi khung.
   - **Đa dạng Text cho Review (13 vai trò)**: phối linh hoạt `hook_title`, `chapter_title`, `popup_callout` (nảy kèm âm `pop`), `spec_callout`, `stat_metric`, `pro_point` (xanh ngọc + `ding`), `con_warning` (đỏ san hô + `wrong` dịu tai), `compare_label`, `quote_highlight`, `price_highlight`, `lower_third` (im lặng), `emphasis_caption`, `cta_badge`.
   - **Hiệu ứng chữ CapCut**: `bounce_in` / `popup` (kèm SFX `pop`), `zoom_pop`, `mini_zoom`, `slide_up`, `wipe_lr`, `showing_right`, `typewriter`, `wave_in`, `slam_in`, `fade_smooth` + `fade_out`.
   - **SFX ưu tiên**: `pop` (đi kèm chữ popup), `ding`, `cutlin` (nhấn ý), `swish` / `transition_sfx` (chuyển cảnh), `camera_shutter`, `ui_hint` / `ui_prompt`, và **`wrong` / `wrong_soft`** (âm báo sai/nhược điểm dịu tai, không chói).
   - **Quy tắc dựng có nhân tính**: không cắt cụt giữa câu, giữ trọn cảnh demo sau câu dẫn, không đặt transition ẩn dưới B-Roll, luôn đóng chữ đúng nhịp bằng `end_keyword`.
4. **Xuất dự án & hậu kiểm QC**:
   - Chạy `capcut_engine.py --plan ... --template ... --output-root ... --live`
   - Chạy `agent_toolkit.py qc-draft` đảm bảo `qc_passed: true` rồi báo cáo ngắn gọn bằng tiếng Việt.

## 2. Chế độ Kho Footage Lớn (`archive_mode: true`, hàng trăm thư mục / 950 GB + VO / A-Roll dài)
Khi `analysis_<mode>.json` có `"archive_mode": true`, **KHÔNG** đọc toàn bộ các file `folder_index.json` cùng lúc để tối ưu token và tránh tràn ngữ cảnh. Dùng quy trình **Đào sâu Phân tầng (Progressive Drill-Down)** kết hợp Vector Search:
1. **Tầng 0 - Đọc tổng quan & lập Đề xuất tổng**: chạy `<python> Engine/agent_toolkit.py archive-overview --analysis <analysis.json>` để xem toàn bộ danh sách Chương VO (`ch_01`, `ch_02`...) cùng bảng rút gọn tất cả thư mục sự kiện (`2026/...`), ngày tháng và hệ màu LOG. Từ đây xác định khung xương kịch bản tổng (chương nào ghép thư mục sự kiện nào).
2. **Tầng 1 - Tìm kiếm Vector đa ngôn ngữ**: với mỗi chương VO hoặc ý cảnh cần tìm, chạy `<python> Engine/agent_toolkit.py vector-search --analysis <analysis.json> --query "<mô tả tiếng Việt hoặc tiếng Anh>" --level both --top 25` (có thể thêm `--folders "ten_thu_muc_1,ten_thu_muc_2"` để khoanh vùng).
3. **Tầng 2 - Soi chi tiết đúng thư mục liên quan**: chỉ với những thư mục sự kiện thực sự khớp, chạy `<python> Engine/agent_toolkit.py inspect-folder-detail --analysis <analysis.json> --folder "<folder_id hoặc tên thư mục>"` để trích xuất chi tiết các clip bên trong + đường dẫn Contact Sheet riêng của thư mục đó (hoặc dùng `export-chapter-bundle --chapter ch_01 --top 30`).
4. **Dựng từng chương & Gộp Master Plan**: lập kịch bản chuẩn `video_segments` cho từng chương (`plan_ch_01.json`, `plan_ch_02.json`...), sau đó gộp thành 1 kịch bản tổng duy nhất bằng:
   `<python> Engine/agent_toolkit.py merge-plans --plans plan_ch_01.json plan_ch_02.json ... --out master_plan.json --project-name "<Tên dự án>"`
5. **Xuất CapCut & QC**: xuất `master_plan.json` sang CapCut (`capcut_engine.py`, tự áp đúng DeLog `.cube` theo từng clip) và chạy `qc-draft` như bình thường.

## 3. Đồng bộ Thanh Tiến Trình & Log Trực Tiếp lên CAedit UI (Bắt buộc)
- Mọi lệnh CLI (`pipeline.py`, `archive-overview`, `vector-search`, `inspect-folder-detail`, `export-chapter-bundle`, `merge-plans`, `capcut_engine.py`, `qc-draft`) đều **tự động** cập nhật `~/Documents/CAedit_Data/Cache/agent_live.json` để thanh tiến trình và Log trên CAedit nhảy theo thời gian thực.
- Khi AI Agent chuyển sang bước lập kế hoạch dài hoặc bắt đầu dựng từng chương (`ch_01..ch_N`), hãy gọi thêm lệnh siêu nhẹ `agent-status` để người dùng luôn thấy chính xác Agent đang dựng đến chương nào:
  `<python> Engine/agent_toolkit.py agent-status --stage planning --step 3 --progress 0.65 --title "Đang dựng Chương 3/8: Đà Lạt" --detail "Đang ghép 18 clip B-Roll + chữ"`
- Khi đã hoàn tất toàn bộ và pass `qc-draft`, gọi `agent-status --stage done --step 5 --progress 1.0 --title "Hoàn tất dự án CapCut" --done` để đóng trạng thái chạy.

## 5. QUY TẮC CỐT LÕI KHI VIẾT TEXT TRÊN VIDEO (BẮT BUỘC)
- **KHÔNG dùng dấu gạch dài** (`em-dash` / `en-dash`) trong mọi text chèn lên video -> luôn thay bằng dấu gạch nối thường **`-`** (ví dụ: `5-10 phút`, `Pin 6000mAh - Sạc 100W`).
- **KHÔNG dùng dấu chấm đơn giữa dòng** (`middle dot` / `bullet`) để ngăn cách ý -> luôn thay bằng dấu hai chấm **`:`** (ví dụ: `TEST THỰC TẾ: PIN CON Ó`, `Chống ồn: 48dB`) để tự nhiên đúng cách người Việt viết.
