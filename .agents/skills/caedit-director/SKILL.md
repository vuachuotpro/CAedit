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

## 2. Chế độ Kho Footage Lớn (`archive_mode: true`, hàng trăm thư mục / 950 GB + VO dài 30 phút)
Khi `analysis_<mode>.json` có `"archive_mode": true`, **KHÔNG** đọc toàn bộ từng `folder_index.json` cùng lúc để tránh tràn ngữ cảnh. Thay vào đó dùng quy trình khoanh vùng theo cụm (Cluster-by-Cluster):
1. Chạy `python3 Engine/agent_toolkit.py archive-chapters --analysis <analysis.json>` để xem toàn bộ danh sách Chương VO (`ch_01`, `ch_02`...) và các thư mục sự kiện khớp nhất cho từng chương.
2. Với từng chương, chạy `python3 Engine/agent_toolkit.py export-chapter-bundle --analysis <analysis.json> --chapter ch_01 --top 35` (hoặc `search-archive --query "..." --folders "..." --top 35`) để lấy đúng Top 35 clip B-Roll sát nghĩa nhất + đường dẫn Contact Sheet riêng của các thư mục sự kiện liên quan.
3. Lập kịch bản riêng cho từng chương (`plan_ch_01.json`, `plan_ch_02.json`...), sau đó gộp thành 1 kịch bản tổng duy nhất bằng:
   `python3 Engine/agent_toolkit.py merge-plans --plans plan_ch_01.json plan_ch_02.json ... --out master_plan.json --project-name "<Tên dự án>"`
4. Xuất `master_plan.json` sang CapCut và chạy `qc-draft` như bình thường.
