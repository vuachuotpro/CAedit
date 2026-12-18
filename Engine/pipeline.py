#!/usr/bin/env python3
"""
pipeline.py - Parallel Local AI Pre-processing, LOG vs Rec.709 LUT Check & Qwen3-ASR/ForcedAligner Orchestrator.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import sys
import threading
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from platform_compat import configure_model_cache_env, find_first_system_font, get_platform_summary
configure_model_cache_env()

from audio_vad import analyze_audio_loudness_profile, classify_roll_and_vad, classify_roll_and_vad_with_pcm, detect_asmr_peaks, detect_silent_action_demos, extract_audio_pcm_in_memory, extract_beat_grid, generate_audio_ducking_keyframes, unload_asr_models
from media_inspector import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS, inspect_media
from vision_inmemory import (
    VLM_MODEL_REPO,
    analyze_blur_and_shake,
    prepare_clip_vision_in_memory,
    run_vlm_on_prepared_clip,
    score_and_tag_all_clips,
)

_log_lock = threading.Lock()


def log(tag: str, message: str) -> None:
    with _log_lock:
        print(f"[{tag}] {message}", flush=True)


def _extract_aroll_topic_hints(
    folder_slug: str,
    aroll_texts: List[str],
    custom_brief: str = "",
) -> List[str]:
    """Extract concise product & feature topic hints from A-Roll Whisper transcript + folder name + brief."""
    hints: List[str] = []
    if folder_slug:
        hints.append(folder_slug)
    if custom_brief.strip():
        for part in re.split(r"[,;\n·•|]+", custom_brief.strip()):
            p = part.strip()
            if 3 <= len(p) <= 45 and p not in hints:
                hints.append(p)
    # Extract distinct informative phrases from A-Roll KEEP sentences (up to 14 short topic clues)
    seen = {h.lower() for h in hints}
    for txt in aroll_texts:
        clean = txt.strip()
        if len(clean) < 12:
            continue
        # Keep concise clause snippet so Qwen2.5-VL-7B knows what features/demos the Host talks about
        snippet = clean[:55].strip()
        if snippet.lower() not in seen:
            seen.add(snippet.lower())
            hints.append(snippet)
        if len(hints) >= 16:
            break
    return hints


def _process_single_file(
    file_path: Path,
    mode: str,
    luts_dir: Path,
    custom_brief: str = "",
    recommended_use_override: Optional[str] = None,
    precomputed_vad: Optional[Tuple[str, List[object]]] = None,
    topic_hints: Optional[List[str]] = None,
) -> Dict[str, object]:
    meta = inspect_media(file_path, luts_dir=luts_dir)
    if meta.color_space == "LOG" and meta.log_profile:
        if meta.lut_missing:
            log("Color", f"{meta.filename}: LOG ({meta.log_profile}) -> LUT MISSING in Shared_Assets/LUTS")
        else:
            log("Color", f"{meta.filename}: LOG ({meta.log_profile}) -> LUT ready ({Path(meta.lut_file_path or '').name})")
    else:
        log("Color", f"{meta.filename}: Rec.709 (standard) -> No LUT needed")

    if meta.media_type == "audio":
        beat_info = extract_beat_grid(meta.path, meta.duration_ms) if mode == "recap" else None
        if beat_info:
            log("Audio", f"Librosa Beat Grid ({meta.filename}): {beat_info['bpm']} BPM ({len(beat_info['beat_grid_ms'])} beats)")
        return {"kind": "audio", "audio": meta.to_dict(), "beat_grid": beat_info, "missing_lut": None}

    if mode == "food_silent":
        # Silent Culinary mode: skip Whisper voice transcription; analyze 100% clips visually
        roll_type = "ambient_roll" if meta.has_audio else "b_roll_mute"
        speech_segs = []
        log("VAD", f"{meta.filename} -> {roll_type.upper()} (food_silent visual-first mode)")
    elif precomputed_vad is not None:
        roll_type, speech_segs = precomputed_vad  # type: ignore
    else:
        roll_type, speech_segs = classify_roll_and_vad(
            media_path=meta.path,
            filename=meta.filename,
            duration_ms=meta.duration_ms,
            has_audio=meta.has_audio,
        )
        keep_count = sum(1 for s in speech_segs if s.take_status == "KEEP")
        drop_count = len(speech_segs) - keep_count
        log("VAD", f"{meta.filename} -> {roll_type.upper()} (KEEP={keep_count}, DROP={drop_count})")

    usable = analyze_blur_and_shake(
        video_path=meta.path,
        duration_ms=meta.duration_ms,
        is_log_footage=(meta.color_space == "LOG"),
        describe_scene=(mode == "food_silent" or roll_type != "a_roll"),
        orig_width=meta.width,
        orig_height=meta.height,
        culinary_mode=(mode == "food_silent"),
        custom_brief=custom_brief,
        topic_hints=topic_hints,
    )
    if recommended_use_override:
        usable.recommended_use = recommended_use_override
    silent_demos = detect_silent_action_demos(meta.path, speech_segs) if roll_type == "a_roll" else []
    if silent_demos:
        log("Demo", f"{meta.filename}: detected {len(silent_demos)} ACTION_DEMO intervals (preserved from cutting)")
    log(
        "Vision",
        f"{meta.filename} [{usable.recommended_use} Q={usable.visual_quality_score}] SafeZone={usable.safe_text_zone.get('zone')} ({usable.safe_text_zone.get('aspect')}) | {usable.visual_description}",
    )

    return {
        "kind": "video",
        "missing_lut": meta.log_profile if meta.lut_missing else None,
        "clip": {
            "metadata": meta.to_dict(),
            "roll_type": roll_type,
            "speech_segments": [s.to_dict() for s in speech_segs],
            "silent_action_demos": silent_demos,
            "usable_segment": usable.to_dict(),
        },
    }


def _build_director_contact_sheet(
    clips: List[Dict[str, object]],
    out_path: Path,
    project_canvas: Dict[str, int],
    project_aspect: str,
) -> List[Path]:
    """
    Generate Auto-Paginated low-res Visual Storyboard Contact Sheet(s) (16 tiles/page, ~250KB each!)
    with CapCut normalized Y-axis ruler ticks (+0.6 / 0.0 / -0.6) stamped on every tile and exact
    real video resolution stamped on the top header.
    - Small projects (<= 16 tiles) -> 1 file: `director_contact_sheet.jpg`
    - Large projects (15-min / 20–64 clips) -> auto-paginated `director_contact_sheet_1.jpg`, `_2.jpg`, ...
    - Prioritizes ALL A-Roll camera angles + `TOP_PICK` B-Roll first; skips `LOW_QUALITY` & `DUPLICATE_ANGLE`.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore
        import subprocess
        from media_inspector import find_binary
    except Exception:
        return []

    ffmpeg_bin = find_binary("ffmpeg")
    if not ffmpeg_bin or not clips:
        return []

    is_portrait = project_aspect == "9:16"
    tile_w, tile_h = (220, 390) if is_portrait else (320, 180)
    targets: List[Tuple[str, int, str]] = []

    # 1. Sample key frames across ALL A-Roll files (more samples for long 10-15min A-Roll!)
    arolls = [c for c in clips if c.get("roll_type") == "a_roll"]
    for a_idx, a0 in enumerate(arolls[:4]):
        meta = a0.get("metadata") or {}  # type: ignore
        fp = str(meta.get("path") or "")  # type: ignore
        fn = str(meta.get("filename") or "A-Roll")  # type: ignore
        dur = max(1000, int(meta.get("duration_ms") or 10000))  # type: ignore
        if not fp or not Path(fp).is_file():
            continue
        if len(arolls) == 1:
            sample_pcts = (
                ((0.05, "Hook"), (0.22, "P1"), (0.40, "P2"), (0.58, "P3"), (0.76, "P4"), (0.92, "End"))
                if dur >= 480_000 else ((0.06, "Hook"), (0.35, "Mid"), (0.68, "Demo"), (0.90, "End"))
            )
        else:
            sample_pcts = ((0.15, f"A{a_idx+1}-Start"), (0.65, f"A{a_idx+1}-Mid"))
        for pct, tag in sample_pcts:
            t_ms = int(dur * pct)
            targets.append((fp, t_ms, f"A-ROLL {fn} ({tag} @{t_ms//1000}s)"))

    # 2. Include ALL valid B-Roll clips (>= 800ms) sorted by quality score (NO OpenCV LOW_QUALITY/DUPLICATE_ANGLE hiding!)
    brolls = [c for c in clips if c.get("roll_type") != "a_roll"]
    def _broll_rank(c: Dict[str, object]) -> Tuple[int, float]:
        u = c.get("usable_segment") or {}  # type: ignore
        rec = str(u.get("recommended_use") or "USABLE")  # type: ignore
        q = float(u.get("visual_quality_score") or 75.0)  # type: ignore
        r_ord = 0 if rec == "TOP_PICK" else (1 if rec == "USABLE" else 2)
        return (r_ord, -q)

    for c in sorted(brolls, key=_broll_rank):
        if len(targets) >= 64:
            break
        meta = c.get("metadata") or {}  # type: ignore
        usable = c.get("usable_segment") or {}  # type: ignore
        dur_ms = int(meta.get("duration_ms") or 0)  # type: ignore
        if dur_ms < 800:
            continue
        fp = str(meta.get("path") or "")  # type: ignore
        fn = str(meta.get("filename") or "clip")  # type: ignore
        bw = usable.get("best_window_ms") or {}  # type: ignore
        t0 = int(bw.get("in_ms") or 0)  # type: ignore
        t1 = int(bw.get("out_ms") or int(meta.get("duration_ms") or 4000))  # type: ignore
        t_mid = (t0 + t1) // 2
        if fp and Path(fp).is_file():
            targets.append((fp, t_mid, f"{fn} @{t_mid/1000.0:.1f}s"))

    if not targets:
        return []

    def _render_one_tile(item: Tuple[int, str, int, str]) -> Optional[Tuple[int, object, str]]:
        idx, fp, t_ms, lbl = item
        cmd = [
            ffmpeg_bin, "-nostdin", "-v", "error",
            "-ss", f"{max(0.0, t_ms / 1000.0):.2f}",
            "-i", fp,
            "-an", "-sn", "-dn",
            "-frames:v", "1",
            "-vf", f"scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease,pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:black",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
        ]
        try:
            proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6, check=False)
            if proc.returncode == 0 and len(proc.stdout) >= tile_w * tile_h * 3:
                im = Image.frombytes("RGB", (tile_w, tile_h), proc.stdout[: tile_w * tile_h * 3])
                return (idx, im, lbl)
        except Exception:
            return None
        return None

    tile_jobs = [(i, fp, t_ms, lbl) for i, (fp, t_ms, lbl) in enumerate(targets)]
    rendered_ordered: List[Tuple[int, object, str]] = []
    sheet_workers = min(6, max(2, len(tile_jobs)))
    with ThreadPoolExecutor(max_workers=sheet_workers) as pool:
        for res in pool.map(_render_one_tile, tile_jobs):
            if res is not None:
                rendered_ordered.append(res)
    rendered_ordered.sort(key=lambda x: x[0])
    rendered_tiles: List[Tuple[object, str]] = [(im, lbl) for _, im, lbl in rendered_ordered]

    if not rendered_tiles:
        return []

    # Clean up stale contact sheet pages from previous runs
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for stale in out_path.parent.glob("director_contact_sheet*.jpg"):
        try:
            stale.unlink()
        except Exception:
            pass

    try:
        sys_bold_font = find_first_system_font(bold=True)
        if sys_bold_font:
            font_hdr = ImageFont.truetype(sys_bold_font, 16)
            font_lbl = ImageFont.truetype(sys_bold_font, 12)
            font_tick = ImageFont.truetype(sys_bold_font, 10)
        else:
            font_hdr = font_lbl = font_tick = ImageFont.load_default()
    except Exception:
        font_hdr = font_lbl = font_tick = ImageFont.load_default()

    real_w = project_canvas.get("width", 1080)
    real_h = project_canvas.get("height", 1920)
    per_page = 16
    pages = [rendered_tiles[i : i + per_page] for i in range(0, len(rendered_tiles), per_page)]
    saved_paths: List[Path] = []

    for p_idx, page_tiles in enumerate(pages, start=1):
        cols = 4 if len(page_tiles) >= 4 else len(page_tiles)
        rows = (len(page_tiles) + cols - 1) // cols
        pad = 10
        header_h = 44
        sheet_w = cols * tile_w + (cols + 1) * pad
        sheet_h = header_h + rows * tile_h + (rows + 1) * pad
        canvas = Image.new("RGB", (sheet_w, sheet_h), (12, 16, 26))
        draw = ImageDraw.Draw(canvas)

        page_tag = f" [Page {p_idx}/{len(pages)}]" if len(pages) > 1 else ""
        hdr_txt = f"CAedit VISUAL STORYBOARD{page_tag}  |  REAL VIDEO: {real_w}x{real_h} ({project_aspect})  |  Y-Ruler: +0.6 / 0.0 / -0.6"
        draw.text((pad, 12), hdr_txt, fill=(56, 189, 248), font=font_hdr)

        for idx, (tile_im, lbl) in enumerate(page_tiles):
            r, c = divmod(idx, cols)
            x0 = pad + c * (tile_w + pad)
            y0 = header_h + pad + r * (tile_h + pad)
            canvas.paste(tile_im, (x0, y0))
            draw.rectangle([x0, y0, x0 + tile_w, y0 + 20], fill=(8, 12, 22))
            draw.text((x0 + 5, y0 + 3), lbl[:28], fill=(245, 250, 255), font=font_lbl)
            for y_val, y_frac in (("+0.6", 0.20), ("0.0", 0.50), ("-0.6", 0.80)):
                ty = y0 + int(tile_h * y_frac)
                draw.line([(x0, ty), (x0 + 18, ty)], fill=(0, 229, 255), width=2)
                draw.rectangle([x0 + 20, ty - 7, x0 + 50, ty + 7], fill=(8, 14, 28))
                draw.text((x0 + 22, ty - 6), y_val, fill=(0, 229, 255), font=font_tick)

        target_file = out_path if len(pages) == 1 else (out_path.parent / f"director_contact_sheet_{p_idx}.jpg")
        canvas.save(str(target_file), format="JPEG", quality=80, optimize=True)
        saved_paths.append(target_file)
    return saved_paths


def run_pipeline(
    source_dir: Path,
    mode: str,
    broll_density: float,
    style_profile_path: Path,
    output_context_path: Path,
    luts_dir: Path,
    custom_brief: str = "",
    speech_lang: str = "auto",
    force_archive: bool = False,
) -> None:
    luts_dir.mkdir(parents=True, exist_ok=True)
    log("IO", f"Mounted Source Directory: {source_dir}")
    if not source_dir.exists() or not source_dir.is_dir():
        log("ERROR", f"Source directory not found: {source_dir}")
        sys.exit(1)

    style_profile = {}
    if style_profile_path.exists():
        style_profile = json.loads(style_profile_path.read_text(encoding="utf-8"))
        log("Style", f"Loaded profile: {style_profile.get('profile_name', style_profile_path.name)}")

    files = sorted(
        [
            p for p in source_dir.rglob("*")
            if p.is_file() and not p.name.startswith(".")
            and "Analysis_Cache" not in p.parts
            and p.suffix.lower() in (VIDEO_EXTENSIONS | AUDIO_EXTENSIONS)
        ]
    )
    total = len(files)

    # Auto-switch to Zero-RAM-Overflow Streaming Archive Mode for large/multi-folder projects (e.g. 950GB / 100+ event folders)
    from archive_indexer import run_archive_pipeline, should_use_archive_mode
    use_archive, folder_groups = should_use_archive_mode(source_dir, files)
    if force_archive or use_archive:
        run_archive_pipeline(
            source_dir=source_dir,
            groups=folder_groups,
            mode=mode,
            broll_density=broll_density,
            style_profile_path=style_profile_path,
            output_context_path=output_context_path,
            luts_dir=luts_dir,
            custom_brief=custom_brief,
            speech_lang=speech_lang,
            log_fn=log,
            build_contact_sheet_fn=_build_director_contact_sheet,
        )
        return
    # Smart Stage 1 worker cap: saturate decoders cleanly without thrashing disk/RAM on Windows or 16GB machines
    cpu_n = os.cpu_count() or 6
    if sys.platform == "win32":
        workers = min(4, max(2, cpu_n // 2))
    else:
        workers = min(8, max(4, cpu_n))
    log("IO", f"Discovered {total} media files (mode={mode}, lang={speech_lang}, broll_density={int(broll_density * 100)}%, cpu_workers={workers})")
    log("PROGRESS", f"0/{total} Đang kiểm tra tệp media...")

    clips: List[Dict[str, object]] = []
    audio_assets: List[Dict[str, object]] = []
    beat_grid: Dict[str, object] = {}
    missing_luts: Set[str] = set()
    detected_log_profiles: Set[str] = set()
    scoring_summary: Dict[str, int] = {}

    if total > 0:
        # STAGE 1 (100% ALL-CORE CPU PARALLEL): Inspect + VAD/Whisper + Single-Pass FFmpeg/OpenCV + Contact Sheet RAM prep!
        # Eliminates redundant double FFmpeg decoding so M4 Pro CPU runs at full throttle in Stage 1
        # and GPU (Qwen3-VL-8B) runs non-stop with ZERO FFmpeg wait in Stage 2!
        log("PHASE", "1/2 Quét & đánh giá chất lượng cảnh")
        log("PROGRESS", f"0/{total} Đang đọc khung hình & lọc âm thanh...")

        def _stage1_prepare(fp: Path) -> Dict[str, object]:
            meta = inspect_media(fp, luts_dir=luts_dir)
            if meta.color_space == "LOG" and meta.log_profile:
                if meta.lut_missing:
                    log("Color", f"{meta.filename}: LOG ({meta.log_profile}) -> LUT MISSING")
                else:
                    log("Color", f"{meta.filename}: LOG ({meta.log_profile}) -> LUT ready")

            if meta.media_type == "audio":
                beat_info = extract_beat_grid(meta.path, meta.duration_ms) if mode == "recap" else None
                return {"kind": "audio", "meta": meta, "beat_grid": beat_info, "missing_lut": None}

            pcm_audio = None
            if mode == "food_silent":
                roll_type = "ambient_roll" if meta.has_audio else "b_roll_mute"
                speech_segs = []
            else:
                roll_type, speech_segs, pcm_audio = classify_roll_and_vad_with_pcm(
                    media_path=meta.path,
                    filename=meta.filename,
                    duration_ms=meta.duration_ms,
                    has_audio=meta.has_audio,
                    initial_prompt=source_dir.name,
                    speech_lang=speech_lang,
                )
                keep_c = sum(1 for s in speech_segs if s.take_status == "KEEP")
                drop_c = len(speech_segs) - keep_c
                log("VAD", f"{meta.filename} -> {roll_type.upper()} (KEEP={keep_c}, DROP={drop_c})")

            need_vlm = (mode == "food_silent" or roll_type != "a_roll")
            prep = prepare_clip_vision_in_memory(
                video_path=meta.path,
                duration_ms=meta.duration_ms,
                is_log_footage=(meta.color_space == "LOG"),
                describe_scene=need_vlm,
                orig_width=meta.width,
                orig_height=meta.height,
            )
            silent_demos = detect_silent_action_demos(meta.path, speech_segs, pcm=pcm_audio) if roll_type == "a_roll" else []
            # Fast A-Roll Live-Demo Guard: tag windows where Host is physically demonstrating the product
            # directly to camera so AI Director keeps the Host visible instead of covering with redundant B-Roll!
            live_demo_windows: List[Dict[str, int]] = []
            if roll_type == "a_roll":
                demo_cues = (
                    "các bạn nhìn", "cho các bạn xem", "nhìn phần", "nhìn cái",
                    "cạo thử", "nhấn rất mạnh", "đặt vào là", "thành quả", "ở đây này",
                    "look at this", "let me show you", "as you can see", "right here", "watch this",
                )
                for seg_d in speech_segs:
                    if seg_d.take_status == "DROP_BAD_TAKE":
                        continue
                    low_t = (seg_d.text or "").lower()
                    if any(dc in low_t for dc in demo_cues):
                        live_demo_windows.append({"in_ms": int(seg_d.start_ms), "out_ms": int(seg_d.end_ms)})
                for sd in silent_demos:
                    live_demo_windows.append({"in_ms": int(sd.get("start_ms", 0)), "out_ms": int(sd.get("end_ms", 0))})
                live_demo_windows.sort(key=lambda x: x["in_ms"])
            if mode == "food_silent" and meta.has_audio and pcm_audio is None:
                pcm_audio = extract_audio_pcm_in_memory(meta.path, sr=16000)
            asmr_peaks = detect_asmr_peaks(meta.path, meta.duration_ms, pcm=pcm_audio) if (meta.has_audio and roll_type != "a_roll") else []
            audio_profile = analyze_audio_loudness_profile(pcm_audio, sr=16000, speech_segments=speech_segs, target_lufs=-16.0) if (meta.has_audio and pcm_audio is not None) else None
            # Release decoded PCM array immediately after audio detectors complete
            pcm_audio = None
            return {
                "kind": "video",
                "file": fp,
                "meta": meta,
                "roll_type": roll_type,
                "speech_segs": speech_segs,
                "silent_demos": silent_demos,
                "live_demo_windows": live_demo_windows,
                "asmr_peaks": asmr_peaks,
                "audio_profile": audio_profile,
                "prep": prep,
                "missing_lut": meta.log_profile if meta.lut_missing else None,
            }

        ordered_stage1: Dict[int, Optional[Dict[str, object]]] = {}
        with ThreadPoolExecutor(max_workers=workers) as executor:
            fmap = {executor.submit(_stage1_prepare, f): idx for idx, f in enumerate(files)}
            done1 = 0
            for fut in as_completed(fmap):
                idx = fmap[fut]
                done1 += 1
                try:
                    ordered_stage1[idx] = fut.result()
                except Exception as exc:
                    log("WARN", f"Skipped {files[idx].name}: {exc}")
                    ordered_stage1[idx] = None
                log("PROGRESS", f"{done1}/{total} {files[idx].name}")

        video_items = [ordered_stage1[i] for i in range(total) if ordered_stage1.get(i) and ordered_stage1[i]["kind"] == "video"]  # type: ignore
        for i in range(total):
            item = ordered_stage1.get(i)
            if not item:
                continue
            if item.get("missing_lut"):
                missing_luts.add(str(item["missing_lut"]))
            if item["kind"] == "audio":
                audio_assets.append(item["meta"].to_dict())  # type: ignore
                if not beat_grid and item.get("beat_grid"):
                    beat_grid = item["beat_grid"]  # type: ignore

        # Non-destructive quality & duplicate-angle scoring on all video clips (instant in RAM)
        if video_items and mode == "food_silent":
            score_inputs = [
                {
                    "quality_score": it["prep"]["quality_score"],  # type: ignore
                    "hist": it["prep"]["hist"],  # type: ignore
                    "too_short": it["prep"]["too_short"],  # type: ignore
                }
                for it in video_items
            ]
            labels, scoring_summary = score_and_tag_all_clips(score_inputs)
            for it, lb in zip(video_items, labels):
                it["prep"]["usable"].recommended_use = lb  # type: ignore
            log(
                "Score",
                f"Scored {scoring_summary.get('total', 0)} clips "
                f"(TOP_PICK={scoring_summary.get('top_pick', 0)}, USABLE={scoring_summary.get('usable', 0)}, "
                f"DUPLICATE_ANGLE={scoring_summary.get('duplicate_angle', 0)}, LOW_QUALITY={scoring_summary.get('low_quality', 0)})",
            )

        # Free Stage 1 ASR/Aligner models from RAM/GPU before loading Stage 2 VLM (crucial for 16-24GB RAM!)
        unload_asr_models()

        # STAGE 2 (CONTINUOUS GPU PIPELINE — ZERO CPU/FFMPEG WAIT):
        vlm_targets = [it for it in video_items if it["prep"].get("describe_scene")]  # type: ignore
        if vlm_targets:
            vlm_label = VLM_MODEL_REPO.split("/")[-1].replace("-Instruct", "")
            log("System", f"{get_platform_summary()} · VLM={vlm_label}")
            log("PHASE", f"2/2 Nhận diện nội dung cảnh quay ({vlm_label})")
            log("PROGRESS", f"0/{len(vlm_targets)} Đang khởi chạy {vlm_label}...")
            for v_idx, it in enumerate(vlm_targets, start=1):
                meta = it["meta"]
                usable = run_vlm_on_prepared_clip(it["prep"], culinary_mode=(mode == "food_silent"))  # type: ignore
                log(
                    "Vision",
                    f"{meta.filename} [{usable.recommended_use} Q={usable.visual_quality_score}] | {usable.visual_description}",
                )
                log("PROGRESS", f"{v_idx}/{len(vlm_targets)} {meta.filename}")

        for it in video_items:
            meta = it["meta"]
            usable = it["prep"]["usable"]  # type: ignore
            if meta.color_space == "LOG" and meta.log_profile:
                detected_log_profiles.add(str(meta.log_profile))
            clips.append({
                "metadata": meta.to_dict(),
                "roll_type": it["roll_type"],
                "speech_segments": [s.to_dict() for s in it["speech_segs"]],  # type: ignore
                "silent_action_demos": it["silent_demos"],
                "live_demo_windows_ms": it.get("live_demo_windows") or [],
                "asmr_peaks_ms": it.get("asmr_peaks") or [],
                "audio_profile": it.get("audio_profile"),
                "usable_segment": usable.to_dict(),
            })

    if detected_log_profiles:
        log("LOG_DETECTED", ",".join(sorted(detected_log_profiles)))
    if missing_luts:
        log("LUT_MISSING", ",".join(sorted(missing_luts)))

    if mode == "vlog":
        clips.sort(key=lambda c: c["metadata"]["creation_time"])  # type: ignore
        log("Timeline", "Sorted clips chronologically by creation_time for Vlog/Travel mode")

    speech_windows: List[Tuple[int, int]] = []
    timeline_cursor_ms = 0
    for c in clips:
        usable = c["usable_segment"]  # type: ignore
        seg_dur = max(500, int(usable["out_ms"]) - int(usable["in_ms"]))
        if c["roll_type"] in ("a_roll", "ambient_roll"):
            speech_windows.append((timeline_cursor_ms, timeline_cursor_ms + seg_dur))
        timeline_cursor_ms += seg_dur

    ducking_keyframes = (
        generate_audio_ducking_keyframes(speech_windows) if mode == "vlog" else []
    )
    if ducking_keyframes:
        log("Audio", f"Generated {len(ducking_keyframes)} Auto Audio Ducking keyframes (-15dB / 0dB)")

    # Load available native CapCut SFX aliases (omitted in food_silent since audio/BGM is added manually later)
    available_sfx = [] if mode == "food_silent" else [
        {"sfx_type": "lightbulb", "use_for": "bright idea / key feature / movie_titles callout (signature EROS SFX)"},
        {"sfx_type": "ding", "use_for": "sync at exact start_ms of emphasis_caption / spec_callout"},
        {"sfx_type": "popup", "use_for": "clean modern UI pop for hook_title / cta_badge"},
        {"sfx_type": "ui_hint", "use_for": "subtle studio chime for secondary callouts"},
        {"sfx_type": "swish", "use_for": "clean whoosh for fast B-Roll motion transitions"},
        {"sfx_type": "magic_reveal", "use_for": "hero product reveal / finale"},
    ]

    # Extract product/model hints from source folder name, optional brief .txt/.md, and on-screen OCR text
    folder_name = source_dir.name
    cleaned_slug = re.sub(r"^\d{6,8}[_\-\s]*", "", folder_name).strip() or folder_name
    on_screen_texts: List[str] = []
    for c in clips:
        for txt in c.get("usable_segment", {}).get("detected_text", []):  # type: ignore
            if txt not in on_screen_texts:
                on_screen_texts.append(txt)

    brief_notes = ""
    for bp in sorted(source_dir.glob("*")):
        if bp.is_file() and bp.suffix.lower() in (".txt", ".md") and bp.stat().st_size < 32_000:
            try:
                brief_notes = bp.read_text(encoding="utf-8").strip()[:2000]
                log("IO", f"Loaded product brief/notes from {bp.name}")
                break
            except Exception:
                pass

    product_hints = {
        "source_folder_name": folder_name,
        "extracted_product_name": cleaned_slug,
        "detected_on_screen_text": on_screen_texts,
        "brief_notes": brief_notes,
    }
    log("Product", f"Hints -> folder='{cleaned_slug}', on_screen_text={on_screen_texts}")

    # Determine project aspect ratio by majority vote across all video footage (tie breaks toward A-Roll)
    portrait_count = sum(1 for c in clips if c["metadata"].get("orientation") == "portrait")  # type: ignore
    landscape_count = sum(1 for c in clips if c["metadata"].get("orientation") == "landscape")  # type: ignore
    if portrait_count > landscape_count:
        project_aspect = "9:16"
        project_canvas = {"width": 1080, "height": 1920}
    elif landscape_count > portrait_count:
        project_aspect = "16:9"
        project_canvas = {"width": 1920, "height": 1080}
    else:
        aroll_first = next((c for c in clips if c.get("roll_type") == "a_roll"), clips[0] if clips else None)
        is_port = bool(aroll_first and aroll_first["metadata"].get("orientation") == "portrait")  # type: ignore
        project_aspect = "9:16" if is_port else "16:9"
        project_canvas = {"width": 1080, "height": 1920} if is_port else {"width": 1920, "height": 1080}
    log("Aspect", f"Majority orientation: {project_aspect} (portrait={portrait_count}, landscape={landscape_count}) -> canvas {project_canvas['width']}x{project_canvas['height']}")

    # Auto-load accumulated Self-Learning Memory (Copywriting Voice, Video Reference Blueprint, Manual Edit Preferences)
    profiles_dir = style_profile_path.parent
    learned_memory: Dict[str, object] = {}
    dna_p = profiles_dir / f"learned_text_dna_{mode}.json"
    if dna_p.exists():
        try:
            dna_data = json.loads(dna_p.read_text(encoding="utf-8"))
            if dna_data.get("copywriting_voice_samples"):
                learned_memory["copywriting_voice_samples"] = dna_data["copywriting_voice_samples"]
        except Exception:
            pass
    ref_bp_p = profiles_dir / f"ref_blueprint_{mode}.json"
    if ref_bp_p.exists():
        try:
            learned_memory["video_reference_blueprint"] = json.loads(ref_bp_p.read_text(encoding="utf-8"))
        except Exception:
            pass
    edit_mem_p = profiles_dir / "eros_edit_memory.json"
    if edit_mem_p.exists():
        try:
            em_data = json.loads(edit_mem_p.read_text(encoding="utf-8"))
            if em_data.get("by_mode", {}).get(mode):
                learned_memory["user_edit_preferences"] = em_data["by_mode"][mode]
        except Exception:
            pass
    if learned_memory:
        log("Memory", f"Loaded learned style memory for '{mode}': {list(learned_memory.keys())}")

    # Load verified CapCut Local Asset Catalog (transitions + SFX) so Gemini can pick from real cached assets
    catalog_path = style_profile_path.parent.parent / "Shared_Assets" / "capcut_catalog.json"
    available_transitions: List[Dict[str, object]] = []
    if catalog_path.exists():
        try:
            cat_data = json.loads(catalog_path.read_text(encoding="utf-8"))
            for tname, tinfo in (cat_data.get("transitions") or {}).items():
                available_transitions.append({
                    "name": tname,
                    "alias": tinfo.get("alias", tname),
                    "category": tinfo.get("category", "smooth"),
                    "duration_ms": tinfo.get("duration_ms", 500),
                })
        except Exception:
            pass

    # Auto-infer Emotional Vibe from SRT speech rate, conversational/playful cues & visual pacing (ZERO manual sliders!)
    keep_texts: List[str] = []
    wps_vals: List[float] = []
    high_emph = 0
    total_emph = 0
    for c in clips:
        for s in c.get("speech_segments") or []:  # type: ignore
            if str(s.get("take_status", "KEEP")).upper() == "DROP_BAD_TAKE":
                continue
            txt_s = str(s.get("text") or "").strip()
            if txt_s:
                keep_texts.append(txt_s.lower())
            wps = float(s.get("speech_rate_wps", 0.0) or 0.0)
            if 0.5 <= wps <= 9.0:
                wps_vals.append(wps)
            total_emph += 1
            if s.get("emphasis_level") == "high":
                high_emph += 1

    joined_speech = " ".join(keep_texts)
    avg_wps = round(sum(wps_vals) / len(wps_vals), 2) if wps_vals else 0.0
    playful_markers = ("hài", "đùa", "ngứa", "méo", "trời ơi", "cười", "lạ nha", "ảo thật", "chịu luôn", "vui")
    warm_markers = ("cảm giác", "thật sự", "nhẹ nhàng", "chill", "êm", "ngon", "thơm", "ấm cúng", "mình thích", "tâm sự")
    punchy_markers = ("cực kỳ", "ăn tiền", "khác biệt", "đỉnh", "mạnh", "nhanh", "sắc bén", "so sánh", "giá rẻ")
    playful_hits = sum(1 for m in playful_markers if m in joined_speech)
    warm_hits = sum(1 for m in warm_markers if m in joined_speech)
    punchy_hits = sum(1 for m in punchy_markers if m in joined_speech)
    high_emph_ratio = (high_emph / total_emph) if total_emph else 0.0

    if mode == "food_silent":
        auto_vibe = {
            "vibe_id": "cinematic_warm_foodie",
            "label": "Ấm cúng & Cuốn hút (Cinematic Warm)",
            "avg_speech_wps": 0.0,
            "pacing_curve": "Hook 0–4s (nhanh, mọng mắt) -> Không gian 4–12s (nhịp thở êm, slow_push_in) -> Món ăn & Cận cảnh (nhịp linh hoạt 1.4–2.2s, giữ 2–4 khoảnh khắc ASMR tiếng xèo xèo/chạm ly/cắn giòn) -> Kết quán ấm áp.",
            "text_attitude": "Kể chuyện như rủ bạn thân đi ăn, có cảm xúc vị giác thật (tránh giọng quảng cáo sáo rỗng).",
        }
    elif mode == "recap":
        auto_vibe = {
            "vibe_id": "dynamic_story_recap",
            "label": "Sóng năng lượng (Dynamic Story Arc)",
            "avg_speech_wps": avg_wps,
            "pacing_curve": "Mở không khí (chậm nhẹ 2–3s) -> Tăng tốc theo beat (0.8–1.4s) -> Lắng lại ở khoảnh khắc cảm xúc (slow_push_in + giữ 1–2 tiếng vỗ tay/hò reo thật) -> Bùng nổ cao trào.",
            "text_attitude": "Tối giản, chỉ đặt chữ ngắn đắt giá ở điểm rơi cảm xúc.",
        }
    elif mode == "vlog" or (warm_hits >= 2 and avg_wps < 3.4):
        auto_vibe = {
            "vibe_id": "authentic_warm",
            "label": "Chân thật & Gần gũi (Authentic Storyteller)",
            "avg_speech_wps": avg_wps,
            "pacing_curve": "Nhịp thở tự nhiên (3–6s), không cắt quá gắt. Dùng slow_push_in mượt ở khoảnh khắc chia sẻ thật; giữ 2–3 đoạn ASMR môi trường sạch (cà phê, mưa, không khí quán).",
            "text_attitude": "Gần gũi, đời thường, để nhiều khoảng thở 35% không chữ.",
        }
    elif playful_hits >= 2:
        auto_vibe = {
            "vibe_id": "playful_candid",
            "label": "Duyên dáng & Đời thường (Playful & Candid)",
            "avg_speech_wps": avg_wps,
            "pacing_curve": "Hook nhanh (0–5s) -> Nhịp kể tự nhiên (giữ nguyên đoạn đùa duyên, biểu cảm cười của Host, không cắt mất chất người!) -> Đẩy B-Roll cận cảnh dày khi chứng minh tính năng -> Kết thân thiện.",
            "text_attitude": "Xen giữa thông số là các câu reaction dí dỏm, đời thường (VD: 'Nhấn méo miệng vẫn êm!', 'Quá gọn cho 1 đường').",
        }
    elif avg_wps >= 3.8 or (punchy_hits >= 3 and high_emph_ratio >= 0.25):
        auto_vibe = {
            "vibe_id": "energetic_punchy",
            "label": "Năng lượng & Sắc nét (Energetic Tech)",
            "avg_speech_wps": avg_wps,
            "pacing_curve": "Hook gắt (0–5s) -> B-Roll phủ dày theo từng tính năng -> Chậm lại 1 nhịp (slow_push_in) ở câu chốt giá trị/nhược điểm thật để tăng độ tin cậy -> Kết dứt khoát.",
            "text_attitude": "Sắc gọn, trực diện, có quan điểm rõ ràng nhưng vẫn gần gũi người dùng thật.",
        }
    else:
        auto_vibe = {
            "vibe_id": "balanced_human",
            "label": "Tự nhiên & Tin cậy (Balanced Human)",
            "avg_speech_wps": avg_wps,
            "pacing_curve": "Sóng nhịp 4 pha: Hook sắc (0–5s) -> Trải nghiệm thật (giữ biểu cảm tự nhiên + slow_push_in) -> Chứng minh tính năng (phủ dày B-Roll) -> Chốt gọn chân thành.",
            "text_attitude": "Cân bằng giữa thông số rõ ràng và lời nhận xét đời thường có cảm xúc.",
        }
    log("Vibe", f"Auto-detected Emotional Vibe -> {auto_vibe['label']} (avg_wps={avg_wps})")

    # Release local VLM from Unified Memory cleanly after Stage 2
    assistant_rough_cut: Dict[str, object] = {}
    if clips:
        try:
            from vision_inmemory import unload_vlm_model
            unload_vlm_model()
            log("Memory", f"Unloaded {VLM_MODEL_REPO.split('/')[-1]} cleanly from Unified Memory.")
        except Exception:
            pass

    context_payload = {
        "director_mode": mode,
        "auto_emotional_vibe": auto_vibe,
        "assistant_rough_cut": assistant_rough_cut,
        "project_aspect_ratio": project_aspect,
        "project_canvas": project_canvas,
        "broll_density": round(broll_density, 2),
        "footage_scoring_summary": scoring_summary,
        "learned_memory": learned_memory,
        "product_hints": product_hints,
        "detected_log_profiles": sorted(detected_log_profiles),
        "missing_luts": sorted(missing_luts),
        "available_native_sfx": available_sfx,
        "available_transitions": available_transitions,
        "style_profile": style_profile,
        "beat_grid": beat_grid,
        "audio_ducking_keyframes": ducking_keyframes,
        "audio_assets": audio_assets,
        "clips": clips,
    }

    output_context_path.parent.mkdir(parents=True, exist_ok=True)
    output_context_path.write_text(json.dumps(context_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Export clean .srt subtitle files for every A-Roll clip with speech (Review / Vlog / Recap)
    try:
        from srt_helper import build_source_srt_cues, write_srt_file
        srt_count = 0
        for c in clips:
            ssegs = c.get("speech_segments") or []  # type: ignore
            if ssegs:
                cues = build_source_srt_cues(ssegs)  # type: ignore
                fname = Path(str((c.get("metadata") or {}).get("filename", "aroll"))).stem  # type: ignore
                if write_srt_file(cues, output_context_path.parent / f"{fname}.srt"):
                    srt_count += 1
        if srt_count > 0:
            log("SRT", f"Exported {srt_count} source .srt subtitle file(s) into {output_context_path.parent.name}/")
    except Exception as exc:
        log("WARN", f"SRT export skipped: {exc}")

    # Export Auto-Paginated low-res Director Contact Sheet(s) with CapCut Y-Ruler ticks (+0.6 / 0.0 / -0.6)
    try:
        sheet_paths = _build_director_contact_sheet(
            clips=clips,
            out_path=output_context_path.parent / "director_contact_sheet.jpg",
            project_canvas=project_canvas,
            project_aspect=project_aspect,
        )
        if sheet_paths:
            log("Visual", f"Exported {len(sheet_paths)} Director Contact Sheet page(s) -> {output_context_path.parent.name}/")
    except Exception as exc:
        log("WARN", f"Contact Sheet export skipped: {exc}")

    log("DONE", f"Pre-processing complete ({len(clips)} videos, {len(audio_assets)} audio). Context -> {output_context_path.name}")
    try:
        from agent_live import emit_agent_live
        emit_agent_live(
            "analyze",
            1,
            f"Đã phân tích xong {len(clips)} clip ({source_dir.name})",
            f"Sẵn sàng dựng · {output_context_path.name}",
            progress=0.22,
            project_name=source_dir.name,
            preview_image=str(sheet_paths[0]) if ("sheet_paths" in locals() and sheet_paths) else "",
        )
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Capcut AutoEdit by EROS - Local AI Pipeline")
    parser.add_argument("--source", required=True, help="Source footage directory")
    parser.add_argument("--mode", choices=["review", "recap", "vlog", "food_silent"], default="review")
    parser.add_argument("--density", type=float, default=0.65)
    parser.add_argument("--style", required=True, help="Path to Style Profile JSON")
    parser.add_argument("--out", required=True, help="Output context JSON path")
    parser.add_argument("--luts-dir", default="Workspace/Shared_Assets/LUTS", help="Shared LUTs directory")
    parser.add_argument("--brief", default="", help="Optional user custom brief / dish list for local VLM guidance")
    parser.add_argument("--lang", choices=["auto", "vi", "en"], default="auto", help="Speech recognition language (default: auto-detect from voice)")
    parser.add_argument("--archive-mode", action="store_true", help="Force Zero-RAM-Overflow per-folder Archive Indexing mode")
    args = parser.parse_args()

    run_pipeline(
        source_dir=Path(args.source),
        mode=args.mode,
        broll_density=max(0.0, min(1.0, args.density)),
        style_profile_path=Path(args.style),
        output_context_path=Path(args.out),
        luts_dir=Path(args.luts_dir),
        custom_brief=args.brief,
        speech_lang=args.lang,
        force_archive=bool(args.archive_mode),
    )


if __name__ == "__main__":
    main()
