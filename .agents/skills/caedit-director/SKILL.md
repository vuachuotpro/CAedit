---
name: caedit-director
description: Creative Director & Motion Graphics Orchestration Skill for CAedit v2 + HyperFrames (Antigravity AI Agent mode). Use whenever directing, cutting, styling text/effects, building transparent ProRes 4444 HyperFrames motion graphics, and exporting QC-verified CapCut Pro drafts.
---

# CAedit × HyperFrames — AI Agent Creative Director Playbook

You are acting as a **Senior Video Editor, Motion Designer, and Creative Director** operating the local **CAedit v2** + **HyperFrames (ProRes 4444 Alpha)** production suite in `/Users/macbookpro-dc9x/Documents/Ung dung MacOS/CAedit` (shared data in `~/Documents/CAedit_Data/`).

Your goal is **significantly higher precision, visual taste, and motion-graphics polish** than any single-shot chat prompt. Follow this exact 5-stage studio workflow:

---

## Stage 1 — Inspect Local Assets & Source Data (Zero Guessing)
1. **Check available verified tools, fonts, templates, transitions, and SFX**:
   ```bash
   .venv/bin/python3 Engine/agent_toolkit.py inspect-catalog
   ```
   - Use ONLY `verified_full_vn_fonts` (100% Vietnamese diacritics). **NEVER** use broken fonts like `Rubik`.
   - CapCut Pro is **UNLOCKED** — any transition in `auto_pullable_pro_transitions` auto-downloads on demand.
2. **Read `Analysis_Cache/analysis_<mode>.json`** completely via Python:
   - Never skip the second half of long videos (15–30+ min). Number A-Roll cues `#1..#N` strictly across `roll_type == "a_roll"` clips in original order (matching `Engine/srt_helper.py` 1:1).
   - Read ALL `action_timeline` timestamps, `detected_text` (OCR), `asmr_peaks_ms`, and `creation_time`.
3. **Inspect Visual Composition**:
   - View ALL `director_contact_sheet*.jpg` pages with `read_file`.
   - For key hero moments, product closeups, or anywhere you plan to place a **HyperFrames Motion Graphic** or **Callout Pointer**, extract a crisp coordinate-gridded frame first:
     ```bash
     .venv/bin/python3 Engine/agent_toolkit.py extract-frame \
       --video "<clip_path>" --sec <seconds> --out "<scratch>/frame_check.png"
     ```
     Open it with `read_file` to measure exact `(x, y)` negative space (cyan grid shows CapCut `x, y ∈ [-0.6, 0.0, +0.6]`) so graphics NEVER cover faces, eyes, or key product details!

---

## Stage 2 — Precision Rough Cut & Storytelling Rhythm
- **Preserve Full Story & Visual Payoffs (NEVER Over-Prune!)**:
  - Read every A-Roll clip completely and keep ALL distinct valuable talking points (only cut genuine bad retakes, countdowns, crew chatter, and boring dead silences).
  - **Keep Visual Action After Setup Lines**: Whenever the Host sets up an on-camera action (e.g. *"làm một miếng có cả sợi phở này"*, *"bây giờ mình test thử..."*, *"cắm mic vào nhé"*), **DO NOT** blindly cut the 2–6s silent gap right after that line — extract a frame to check if the Host is actually eating/demonstrating on camera and KEEP that visual payoff!
- **Natural Speech Rhythm (ZERO Mid-Clause / Fragmented Cuts)**:
  - Check consecutive speech cues before ending any A-Roll segment. Always keep complete clauses/thoughts and avoid ultra-choppy `< 1.2s` soundbites unless intentionally punchy.
  - When a valuable cue begins with a countdown/stutter (e.g. `"Lại một ba ok Còn bây giờ..."`) or ends with a false-start tail (`"...sợi phở mềm được em ăn hết đi em"`), keep the cue and set **`"start_phrase"`** and/or **`"end_phrase"`** (2–4 exact spoken words) — `Engine/timeline_compiler.py` slices cleanly to the Qwen3-ForcedAligner word boundary!
- **B-Roll Craft & Intentional Transitions (Think Like a Human Editor)**:
  - Layer muted B-Roll (`2.5–5.0s`) over matching spoken phrases using exact `action_timeline` seconds (`in_ms..out_ms`), anchored via `srt_from` + `sync_keyword`. Keep authentic `is_asmr: true, volume: 0.42` only on genuine tactile/food/product sound peaks. Always set `"pre_lut_id": null`.
  - **Be Intentional About B-Roll vs Transitions**: If you intentionally cover an A-Roll cut with B-Roll (smooth L-cut/J-cut), set `"transition": null` on that hidden A-Roll cut (and do NOT add a `Swish` SFX over a cut that nobody can see!). Conversely, if you want a visible scene-shift transition (`film_blur`, `film_flash`, `zoom_switch` + subtle `Swish`), keep that cut open on A-Roll instead of covering it with B-Roll. Keep same-scene jump cuts clean (`transition: null`).
  - Use subtle `motion_feel` (`slow_push_in` / `slow_pull_out`) sparingly on static emphasis beats or verdict lines.

---

## Stage 3 — Creative Typography & Sound Design
- **Human-Centric Hierarchy (2–5 words per label, NEVER subtitle spam)**:
  - **Tight SRT-Bound Start & End (`sync_keyword` + `end_keyword`)**: Every `text_segment` MUST end right when the Host finishes that specific point — ALWAYS pass **`"end_keyword"`** (the last 2–3 spoken words of that beat) or a tight `duration_ms` so text NEVER lingers past its topic or crosses into the next scene!
  - **Live A/B State Labels**: `CHƯA CẮM MIC` → `ĐÃ CẮM MIC`, `CHỐNG ỒN: BẬT` → `CHỐNG ỒN: TẮT`, `KHOẢNG CÁCH: 50–70M`.
  - **Chapter Headers & Product Specs**: Crisp chapter headers on real topic shifts + concise spec/price callouts when concrete numbers, ports, accessories, or pros/cons are spoken.
  - **Dynamic Visual Placement**: Choose `(x_pos, y_pos)` per shot based on the real frame composition (`director_contact_sheet*.jpg` / `extract-frame`) — never pin every label into one fixed corner!
  - **Audio Restraint**: Keep `lower_third` auxiliary/taste/state labels **silent** (`"sfx_type": null`). Pair major titles/specs/prices cleanly with the Theme Pack's SFX (`lightbulb`, `ding`, `ui_hint`, `magic_reveal`).

---

## Stage 4 — Broadcast-Grade Motion Graphics with HyperFrames (ProRes 4444 Alpha)
For **2–6 standout moments** per video (key specs, animated callout pointers, live feature comparisons, audio/ANC visualizers, pro/con verdict cards, price/score spotlights), build **custom HTML5 + CSS3 + SVG + GSAP compositions** rendered via **HyperFrames** into transparent **Apple ProRes 4444 `.mov`** overlays!

### Mandatory HyperFrames Technical Contract
1. **Canvas & Transparency**:
   - Match the project's exact canvas (`1920x1080` for 16:9, `1080x1920` for 9:16).
   - Set `html, body, #root { margin: 0; padding: 0; background: transparent; overflow: hidden; }`.
   - Root element: `<div id="root" data-composition-id="scene1" data-start="0" data-duration="3.5" data-width="1920" data-height="1080">`.
2. **Deterministic Paused GSAP Timeline**:
   - Include `<script src="./gsap.min.js"></script>` (`agent_toolkit.py render-hyperframe` auto-copies local `gsap.min.js` into the folder for 100% offline deterministic rendering!).
   - Always create `const tl = gsap.timeline({ paused: true });`, register `window.__timelines = { scene1: tl };` matching `data-composition-id`.
   - Prefer `tl.fromTo(...)` for crisp entrance (`power3.out` / `back.out(1.4)` in `0.40–0.55s`), subtle breathing/progress motion in the middle, and clean exit (`power2.in` in final `0.30–0.40s`).
   - Animate GPU-friendly transforms (`x`, `y`, `scale`, `opacity`, `clipPath`, SVG `strokeDashoffset`) — avoid layout-thrashing CSS properties.
3. **Vietnamese Typography & Broadcast Aesthetics**:
   - Use crisp Vietnamese-safe fonts (`-apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", sans-serif` — or copy a verified `FULL_VN` `.ttf`/`.otf` from CapCut's cache into the composition folder with `@font-face`).
   - Design like Apple Keynote / MKBHD / The Verge: deep translucent dark glass (`rgba(11, 15, 25, 0.84)`), hairline luminous borders (`1.5px solid rgba(255,255,255,0.16)`), 1 restrained brand accent color matching the active Theme Pack, generous padding, clean typographic hierarchy, and crisp custom inline SVGs (animated elbow pointers, pulsing target rings, waveform bars, check/cross badges, animated counter numbers).
   - Keep safe margins (`>= 64px` from edges on 16:9; `>= 48px` horizontal and `>= 180px` top/bottom safe zones on 9:16 TikTok/Reels/Shorts).

### Style Review Công nghệ 2 — Ocean Liquid Glass (`vv_youtube` 16:9 & `vv_tiktok` 9:16)
When the active Theme Pack is **`vv_youtube`** (*Review Công nghệ 2 — YouTube 16:9*) or **`vv_tiktok`** (*Review Công nghệ 2 — TikTok 9:16*) (modern tech review pacing × Water-Element Ocean Palette × Apple Liquid Glass):
1. **Color Tokens (Luxury Ocean / Sky-Water Tech)**:
   - Deep Liquid Glass Card: `background: linear-gradient(135deg, rgba(14, 165, 233, 0.16) 0%, rgba(8, 22, 40, 0.80) 48%, rgba(6, 16, 30, 0.88) 100%);`
   - Specular Glass Rim: `border: 1.5px solid rgba(186, 230, 253, 0.38); box-shadow: 0 24px 56px rgba(2, 12, 27, 0.52), inset 0 1.5px 0 rgba(255, 255, 255, 0.32), inset 0 -1px 0 rgba(56, 189, 248, 0.22);`
   - Primary Ocean Pulse: `#0EA5E9` → Luminous Glacial Aqua `#38BDF8`
   - Headlines & Primary Text: Ice White `#F8FAFC` · Secondary Eyebrow: `#BAE6FD`
   - Key Price / Benchmark / Hook Highlight: `#FCD34D` (`vv_youtube`) or `#FFE047` (`vv_tiktok`)
   - Pros / Cons: Seafoam Emerald `#34D399` / Coral Crimson `#FB7185`
2. **Unified `iCiel Panton` Vietnamese Typography (Auto-Staged by `render-hyperframe`!)**:
   - `agent_toolkit.py render-hyperframe` auto-copies installed `icielpanton-*.otf` into `./fonts/` inside the composition directory! Always declare:
     ```css
     @font-face { font-family: 'Panton'; src: url('./fonts/icielpanton-black.otf') format('opentype'); font-weight: 900; font-style: normal; }
     @font-face { font-family: 'Panton'; src: url('./fonts/icielpanton-blackitalic.otf') format('opentype'); font-weight: 900; font-style: italic; }
     @font-face { font-family: 'Panton'; src: url('./fonts/icielpanton-light.otf') format('opentype'); font-weight: 300; font-style: normal; }
     ```
   - Pair `font-weight: 900` (headlines, hero numbers, badges) with `font-weight: 300` (sub-labels, captions, disclaimers) for crisp luxury tech contrast.
3. **Installed Tagged HyperFrames Library (`Workspace/HyperFrames_Library/`, 12 Ready-to-Render Ocean Liquid Glass Templates)**:
   Instead of writing boilerplate from scratch every time, search and instantiate from the pre-built library first (or tweak the generated `index.html` if you need custom variations):
   ```bash
   # 1) Search by aspect or tag
   .venv/bin/python3 Engine/agent_toolkit.py list-templates --aspect 16:9 --tag benchmark

   # 2) Instantiate + Compile ProRes 4444 .mov + Visual QC Composite PNG in ONE command
   .venv/bin/python3 Engine/agent_toolkit.py use-template \
     --id vv_yt_spec_sidebar \
     --vars '{"side":"right","eyebrow":"THÔNG SỐ","title":"Pin & Sạc","rows":[{"label":"Dung lượng","value":"6.000 mAh"},{"label":"Sạc nhanh","value":"100W"}]}' \
     --work-dir "<scratch>/hf_spec_pin" \
     --out "<motion_cache>/hf_spec_pin.mov" \
     --bg-video "<active_clip_path>" --bg-sec <sec> \
     --preview-png "<scratch>/preview_spec_pin.png"
   ```
   | Aspect | Template ID | Category | Key Search Tags | Best For |
   |---|---|---|---|---|
   | **16:9** | `vv_yt_chapter_slate` | `chapter` | `youtube`, `chapter`, `mo_muc` | Mở chương `01 / 02 / 03` góc dưới trái |
   | **16:9** | `vv_yt_spec_sidebar` | `specs` | `youtube`, `spec`, `thong_so` | Bảng 2–5 thông số kỹ thuật trượt trái/phải |
   | **16:9** | `vv_yt_callout_pointer` | `callout` | `youtube`, `callout`, `svg`, `closeup` | Vòng target + đường khuỷu SVG trỏ đúng toạ độ `(x, y)` |
   | **16:9** | `vv_yt_ab_audio_meter` | `audio_test` | `youtube`, `audio_test`, `anc`, `mic` | Test bật/tắt chống ồn ANC hoặc cắm/rút Mic có sóng 7 cột |
   | **16:9** | `vv_yt_vs_compare` | `comparison` | `youtube`, `compare`, `vs`, `so_sanh` | So sánh 2 sản phẩm/thế hệ + huy hiệu `VS` phát sáng |
   | **16:9** | `vv_yt_benchmark_bars` | `benchmark` | `youtube`, `benchmark`, `chart`, `antutu` | Thanh điểm Antutu/Geekbench/FPS/Pin chạy mượt + đếm số |
   | **16:9** | `vv_yt_pro_con_verdict` | `verdict` | `youtube`, `pro_con`, `verdict`, `price` | Tổng kết ưu/nhược điểm + giá bán + luồng sáng lướt kính |
   | **9:16** | `vv_tt_hook_banner` | `hook` | `tiktok`, `9:16`, `hook`, `mo_dau` | Banner hook 0–3s giữ chân đầu video dọc (chuẩn safe-zone) |
   | **9:16** | `vv_tt_spec_pill` | `specs` | `tiktok`, `9:16`, `spec`, `pill` | Thẻ thông số gọn né hoàn toàn cột nút phải TikTok |
   | **9:16** | `vv_tt_feature_ring` | `callout` | `tiktok`, `9:16`, `callout`, `ring`, `svg` | Vòng SVG nét đứt xoay + thẻ chú thích chuẩn safe-zone |
   | **9:16** | `vv_tt_ab_state_badge` | `audio_test` | `tiktok`, `9:16`, `audio_test`, `anc`, `mic` | Badge A/B âm thanh/ANC góc trên-trái video dọc |
   | **9:16** | `vv_tt_price_verdict` | `verdict` | `tiktok`, `9:16`, `price`, `verdict`, `cta` | Thẻ chốt giá bán & đánh giá cuối clip phía trên vùng caption |

### Mandatory Visual QC Loop (NEVER Ship Blind Graphics!)
Render each HyperFrames composition AND composite its peak frame directly over the real video shot:
```bash
.venv/bin/python3 Engine/agent_toolkit.py render-hyperframe \
  --html "<motion_dir>/spec_usbc" \
  --out "<motion_cache>/hf_spec_usbc.mov" \
  --fps 30 \
  --bg-video "<active_clip_path>" \
  --bg-sec <active_clip_sec> \
  --preview-png "<scratch>/preview_spec_usbc.png"
```
1. Open `<scratch>/preview_spec_usbc.png` with `read_file` immediately!
2. Inspect: contrast over real footage, face/product clearance, Vietnamese diacritics, padding, alignment.
3. If anything can look sharper, tweak the HTML/CSS/GSAP and re-render (~4 seconds!), then reference `"mov_path": "<motion_cache>/hf_spec_usbc.mov"` inside `timeline.motion_overlays` (anchored via `srt_from` + `sync_keyword`!).

---

## Stage 5 — Export to CapCut & Automated Post-Export QC
1. For long videos (> 10 min), assemble `director_plan_<mode>.json` programmatically via Python chapter-by-chapter so zero segments or overlays are dropped.
2. Export directly to CapCut (with `BypassSandbox: true`):
   ```bash
   .venv/bin/python3 Engine/capcut_engine.py \
     --plan "<director_plan.json>" \
     --template "Workspace/CapCut_Templates/Sample_Draft" \
     --output-root "/Users/macbookpro-dc9x/Movies/CapCut/User Data/Projects/com.lveditor.draft"
   ```
3. Immediately run the automated QC audit:
   ```bash
   .venv/bin/python3 Engine/agent_toolkit.py qc-draft \
     --draft "/Users/macbookpro-dc9x/Movies/CapCut/User Data/Projects/com.lveditor.draft/<project_name>" \
     --analysis "<analysis_json_path>"
   ```
4. Fix any QC warnings, re-export if needed, and report a crisp Vietnamese summary (project name, duration, chapter breakdown, A-Roll/B-Roll/Text/HyperFrames counts, and QC status).
