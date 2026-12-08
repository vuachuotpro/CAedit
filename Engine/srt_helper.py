"""
srt_helper.py - Timeline-Synced SRT Generator & Cue Resolver for CapCut AutoEdit by EROS.
Projects Qwen3-ForcedAligner word/segment timestamps onto the edited A-Roll timeline,
exports a standard .srt file into Analysis_Cache/, and resolves `srt_from`/`srt_to` cues cleanly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _fmt_srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    hrs = ms // 3_600_000
    rem = ms % 3_600_000
    mins = rem // 60_000
    rem %= 60_000
    secs = rem // 1000
    millis = rem % 1000
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def build_source_srt_cues(speech_segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert KEEP speech segments into clean numbered SRT cues."""
    cues: List[Dict[str, Any]] = []
    idx = 1
    for seg in speech_segments:
        if str(seg.get("take_status", "KEEP")).upper() == "DROP_BAD_TAKE":
            continue
        txt = str(seg.get("text") or "").strip()
        if not txt:
            continue
        s0 = int(seg.get("start_ms", 0))
        s1 = int(seg.get("end_ms", s0 + 1000))
        if s1 <= s0:
            continue
        cues.append({"index": idx, "start_ms": s0, "end_ms": s1, "text": txt})
        idx += 1
    return cues


def build_timeline_srt_cues(
    video_segments: List[Dict[str, Any]],
    analysis_clips_by_path: Dict[str, Dict[str, Any]],
    analysis_clips_ordered: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Project A-Roll speech words/segments onto the exact edited timeline (`timeline_start_ms`).
    Preserves BOTH:
    - `index`: 1-based sequential index on the edited timeline (for writing <project>_timeline.srt)
    - `source_index`: exact 1-based cue index from the source A-ROLL SPEECH TIMELINE in Models.swift
      (iterating the EXACT original `analysis_*.json` clip order with `roll_type == "a_roll"` ONLY,
       so dropping/reordering A-Roll clips or adding `b_roll_with_voice` NEVER shifts cue IDs!)
    """
    src_cue_idx_map: Dict[Tuple[str, int], int] = {}
    src_counter = 1
    ordered_clips: List[Dict[str, Any]] = []
    if analysis_clips_ordered:
        ordered_clips = analysis_clips_ordered
    else:
        ordered_clips = list(analysis_clips_by_path.values())

    for clip in ordered_clips:
        if str(clip.get("roll_type") or "") != "a_roll":
            continue
        fp = str(clip.get("file_path") or (clip.get("metadata") or {}).get("path") or "")
        if not fp:
            continue
        for s in clip.get("speech_segments") or []:
            if str(s.get("take_status", "KEEP")).upper() == "DROP_BAD_TAKE":
                continue
            txt_s = str(s.get("text") or "").strip()
            s0_s = int(s.get("start_ms", 0))
            s1_s = int(s.get("end_ms", 0))
            if txt_s and s1_s > s0_s:
                src_cue_idx_map[(fp, s0_s)] = src_counter
                src_counter += 1

    cues: List[Dict[str, Any]] = []
    idx = 1
    for seg in video_segments:
        if seg.get("track", "a_roll") == "b_roll":
            continue
        fp = str(seg.get("file_path") or "")
        clip = analysis_clips_by_path.get(fp)
        if not clip:
            continue
        in_ms = int(seg.get("in_ms", 0))
        out_ms = int(seg.get("out_ms", 0))
        tl_start = int(seg.get("timeline_start_ms", 0))
        spd = max(0.25, float(seg.get("speed", 1.0) or 1.0))

        for s in clip.get("speech_segments") or []:
            if str(s.get("take_status", "KEEP")).upper() == "DROP_BAD_TAKE":
                continue
            s0 = int(s.get("start_ms", 0))
            s1 = int(s.get("end_ms", 0))
            if s1 <= in_ms or s0 >= out_ms:
                continue
            src_idx = src_cue_idx_map.get((fp, s0))
            # Prefer exact word-level clipping if `words` exists
            raw_words = s.get("words") or []
            if raw_words:
                kept_w: List[Tuple[int, int, str]] = []
                tl_words: List[Tuple[int, int, str]] = []
                for w in raw_words:
                    if isinstance(w, list) and len(w) >= 3:
                        ws, we, wt = int(w[0]), int(w[1]), str(w[2]).strip()
                        if we > in_ms and ws < out_ms and wt:
                            c0, c1 = max(in_ms, ws), min(out_ms, we)
                            kept_w.append((c0, c1, wt))
                            tl_words.append((
                                tl_start + int(round((c0 - in_ms) / spd)),
                                tl_start + int(round((c1 - in_ms) / spd)),
                                wt,
                            ))
                if not kept_w:
                    continue
                tl0 = tl_words[0][0]
                tl1 = tl_words[-1][1]
                txt = " ".join(x[2] for x in kept_w).strip()
            else:
                tl_words = []
                clipped0 = max(in_ms, s0)
                clipped1 = min(out_ms, s1)
                if clipped1 - clipped0 < 200:
                    continue
                tl0 = tl_start + int(round((clipped0 - in_ms) / spd))
                tl1 = tl_start + int(round((clipped1 - in_ms) / spd))
                txt = str(s.get("text") or "").strip()

            if txt and tl1 > tl0:
                cues.append({
                    "index": idx,
                    "source_index": src_idx,
                    "start_ms": tl0,
                    "end_ms": tl1,
                    "text": txt,
                    "words": tl_words,
                })
                idx += 1
    return cues


def format_srt_text(cues: List[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for c in cues:
        lines.append(str(c["index"]))
        lines.append(f"{_fmt_srt_time(c['start_ms'])} --> {_fmt_srt_time(c['end_ms'])}")
        lines.append(str(c["text"]))
        lines.append("")
    return "\n".join(lines).strip() + ("\n" if lines else "")


def write_srt_file(cues: List[Dict[str, Any]], out_path: Path) -> Optional[Path]:
    if not cues:
        return None
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(format_srt_text(cues), encoding="utf-8")
        return out_path
    except Exception:
        return None


def resolve_srt_cue_bounds(
    items: List[Dict[str, Any]],
    cues: List[Dict[str, Any]],
) -> int:
    """
    If Gemini specified `srt_from` / `srt_to` (1-based SOURCE VOICE_SRT cue indices) on a text_segment
    or motion_overlay, lock its `_hard_end_ms` strictly to the exact sentence end boundary so text
    never bleeds into the next sentence — WITHOUT ever teleporting `start_ms` far away from its
    planned timestamp (sanity guard +-5000ms) and WITHOUT overriding `sync_keyword` word-level timing!
    """
    if not items or not cues:
        return 0
    by_src_idx = {int(c["source_index"]): c for c in cues if c.get("source_index") is not None}
    if not by_src_idx:
        return 0
    resolved = 0
    for item in items:
        if item.get("manual_locked"):
            continue
        s_from = item.get("srt_from")
        s_to = item.get("srt_to")
        if s_from is None and s_to is None:
            continue
        c_start = by_src_idx.get(int(s_from)) if s_from is not None else None
        c_end = by_src_idx.get(int(s_to)) if s_to is not None else c_start
        if not (c_start and c_end):
            continue
        orig_st = int(item.get("start_ms", 0))
        orig_dur = max(600, int(item.get("duration_ms", 2500)))
        cue_st = max(0, int(c_start["start_ms"]) - 60)
        cue_en = max(cue_st + 600, int(c_end["end_ms"]))

        # Sanity guard: never teleport an overlay more than +-5000ms away from its planned position
        if abs(cue_st - orig_st) > 5000 and not (cue_st <= orig_st <= cue_en):
            continue

        # Keep planned start_ms if it already falls cleanly inside [cue_st, cue_en - 800];
        # otherwise gently clamp it inside the cue window, and set _hard_end_ms = cue_en.
        if cue_st <= orig_st <= max(cue_st, cue_en - 800):
            new_st = orig_st
        else:
            new_st = cue_st
        new_dur = min(orig_dur, max(700, cue_en - new_st))
        item["start_ms"] = new_st
        item["duration_ms"] = new_dur
        item["_hard_end_ms"] = cue_en
        resolved += 1
    return resolved


def _find_keyword_ms_in_cues(
    keyword: str,
    cues_in_range: List[Dict[str, Any]],
) -> Optional[int]:
    """Match a Vietnamese/English `sync_keyword` phrase against ForcedAligner word timestamps in cues."""
    import re as _re
    kw_tokens = [_re.sub(r"[^\w]", "", t.lower()) for t in str(keyword or "").split()]
    kw_tokens = [t for t in kw_tokens if t]
    if not kw_tokens:
        return None
    flat_words: List[Tuple[int, str]] = []
    for c in cues_in_range:
        for w in c.get("words") or []:
            if isinstance(w, (list, tuple)) and len(w) >= 3:
                tok = _re.sub(r"[^\w]", "", str(w[2]).lower())
                if tok:
                    flat_words.append((int(w[0]), tok))
    if not flat_words:
        return None
    n_kw = len(kw_tokens)
    best_ms: Optional[int] = None
    best_score = 0.0
    for i in range(len(flat_words)):
        window = [flat_words[j][1] for j in range(i, min(len(flat_words), i + n_kw + 2))]
        if not window:
            continue
        # Exact consecutive prefix match
        if len(window) >= n_kw and window[:n_kw] == kw_tokens:
            return flat_words[i][0]
        # Partial token overlap fallback (handles minor ASR punctuation/diacritic splits)
        hits = sum(1 for kt in kw_tokens if kt in window)
        score = hits / float(n_kw)
        if score >= 0.66 and score > best_score:
            best_score = score
            best_ms = flat_words[i][0]
    return best_ms


def resolve_broll_srt_bounds(
    video_segments: List[Dict[str, Any]],
    cues: List[Dict[str, Any]],
    get_full_dur_ms: Any = None,
    get_usable_window_ms: Any = None,
    max_broll_ms: int = 6500,
) -> int:
    """
    Lock B-Roll clips with `srt_from` / `srt_to` (and optional word-level `sync_keyword`) onto exact
    post-cut timeline timestamps:
      1. TRUSTS AI Cloud's chosen `in_ms`/`out_ms` from `[mm:ss]` timeline (only falls back to
         `usable_segment` if `in_ms` was omitted or invalid, and clamps safely to `[0, full_ms]`).
      2. When `sync_keyword` is provided on a B-Roll, anchors `timeline_start_ms` directly to the
         exact ForcedAligner word timestamp inside the `srt_from..srt_to` span (ideal for cues > 7s!).
      3. Prevents single B-Roll shots from bloating past `max_broll_ms` (default 6.5s).
    """
    if not video_segments or not cues:
        return 0
    by_src_idx = {int(c["source_index"]): c for c in cues if c.get("source_index") is not None}
    if not by_src_idx:
        return 0

    brolls = [s for s in video_segments if s.get("track", "a_roll") == "b_roll"]
    resolved = 0
    for bseg in brolls:
        if bseg.get("manual_locked"):
            continue
        fpath = str(bseg.get("file_path") or "")
        full_ms = int(get_full_dur_ms(fpath)) if callable(get_full_dur_ms) else 0
        u_in, u_out = 0, full_ms
        if callable(get_usable_window_ms):
            uw = get_usable_window_ms(fpath)
            if uw and uw[1] > uw[0]:
                u_in, u_out = int(uw[0]), int(uw[1])

        b_spd = max(0.25, float(bseg.get("speed", 1.0) or 1.0))
        has_explicit_in = bseg.get("in_ms") is not None and int(bseg.get("in_ms", 0)) >= 0
        orig_in = max(0, int(bseg.get("in_ms", 0))) if has_explicit_in else u_in
        if full_ms > 0 and orig_in >= full_ms - 500:
            orig_in = u_in if (u_out > u_in and u_in < full_ms - 500) else 0
        orig_out = max(orig_in + 800, int(bseg.get("out_ms", orig_in + 3500)))
        if full_ms > 0:
            orig_out = min(full_ms, orig_out)
        orig_tl_dur = max(800, int(round((orig_out - orig_in) / b_spd)))
        orig_tl_st = max(0, int(bseg.get("timeline_start_ms", 0)))

        b_in = orig_in
        avail_src = max(600, (full_ms - b_in) if full_ms > b_in else (orig_out - orig_in))

        sf = bseg.get("srt_from")
        st = bseg.get("srt_to")
        sync_kw = str(bseg.get("sync_keyword") or "").strip()
        if sf is not None or st is not None:
            try:
                i_from = int(sf if sf is not None else st)
                i_to = int(st if st is not None else sf)
            except (TypeError, ValueError):
                i_from = i_to = -1
            if i_to < i_from:
                i_from, i_to = i_to, i_from
            c_start = by_src_idx.get(i_from)
            c_end = by_src_idx.get(i_to)
            if c_start and c_end:
                cue_start = max(0, int(c_start["start_ms"]))
                cue_end = max(cue_start + 800, int(c_end["end_ms"]))
                cue_span = cue_end - cue_start
                # 1. Highest precision: word-level `sync_keyword` match inside [i_from..i_to]
                kw_ms: Optional[int] = None
                if sync_kw:
                    span_cues = [by_src_idx[k] for k in range(i_from, i_to + 1) if k in by_src_idx]
                    kw_ms = _find_keyword_ms_in_cues(sync_kw, span_cues)
                if kw_ms is not None:
                    target_start = max(cue_start, kw_ms - 80)
                elif cue_span > 7000 and cue_start <= orig_tl_st <= (cue_end - 1500):
                    target_start = orig_tl_st
                else:
                    target_start = cue_start
                max_span_here = min(max_broll_ms, max(1200, cue_end - target_start))
                want_tl_dur = min(max_span_here, max(1500, min(orig_tl_dur, max_broll_ms) if (cue_span > max_broll_ms or kw_ms is not None) else cue_span))
                want_src_dur = min(avail_src, int(round(want_tl_dur * b_spd)))
                bseg["in_ms"] = b_in
                bseg["out_ms"] = b_in + max(600, want_src_dur)
                bseg["timeline_start_ms"] = target_start
                resolved += 1
                continue

        # Fallback 1: If AI passed source milliseconds in `srt_from` (e.g. 63650 instead of cue index 12),
        # map it onto the exact A-Roll segment whose [in_ms, out_ms] contains that source timestamp!
        if sf is not None:
            try:
                sf_val = int(sf)
            except (TypeError, ValueError):
                sf_val = -1
            if sf_val >= 1000 and sf_val not in by_src_idx:
                arolls = [s for s in video_segments if s.get("track", "a_roll") != "b_roll"]
                matched_a = next(
                    (a for a in arolls if int(a.get("in_ms", 0)) - 1000 <= sf_val <= int(a.get("out_ms", 0)) + 1000),
                    None,
                )
                if matched_a is not None:
                    a_in = int(matched_a.get("in_ms", 0))
                    a_tl = int(matched_a.get("timeline_start_ms", 0))
                    a_spd = max(0.25, float(matched_a.get("speed", 1.0) or 1.0))
                    mapped_tl = a_tl + int(round(max(0, sf_val - a_in) / a_spd))
                    # Refine with sync_keyword inside cues near mapped_tl if provided
                    if sync_kw:
                        near_cues = [c for c in cues if abs(int(c["start_ms"]) - mapped_tl) <= 12000 or int(c["start_ms"]) <= mapped_tl <= int(c["end_ms"])]
                        kw_ms = _find_keyword_ms_in_cues(sync_kw, near_cues or cues)
                        if kw_ms is not None:
                            mapped_tl = max(0, kw_ms - 80)
                    want_tl_dur = min(max_broll_ms, max(1200, orig_tl_dur))
                    want_src_dur = min(avail_src, int(round(want_tl_dur * b_spd)))
                    bseg["in_ms"] = b_in
                    bseg["out_ms"] = b_in + max(600, want_src_dur)
                    bseg["timeline_start_ms"] = mapped_tl
                    resolved += 1
                    continue

        # Fallback 2: Even without srt_from/srt_to, support `sync_keyword` across all timeline cues + max_broll_ms cap
        if sync_kw:
            kw_ms = _find_keyword_ms_in_cues(sync_kw, cues)
            if kw_ms is not None and (orig_tl_st == 0 or abs(kw_ms - orig_tl_st) <= 6000):
                bseg["timeline_start_ms"] = max(0, kw_ms - 80)
                resolved += 1
        want_tl_dur = min(max_broll_ms, max(1000, orig_tl_dur))
        want_src_dur = min(avail_src, int(round(want_tl_dur * b_spd)))
        bseg["in_ms"] = b_in
        bseg["out_ms"] = b_in + max(600, want_src_dur)

    if brolls:
        brolls.sort(key=lambda x: int(x.get("timeline_start_ms", 0)))
        for bi in range(len(brolls) - 1):
            cur = brolls[bi]
            nxt = brolls[bi + 1]
            c_st = int(cur.get("timeline_start_ms", 0))
            c_in = int(cur.get("in_ms", 0))
            c_out = int(cur.get("out_ms", c_in + 1000))
            c_spd = max(0.25, float(cur.get("speed", 1.0) or 1.0))
            c_end_tl = c_st + int(round((c_out - c_in) / c_spd))
            n_st = int(nxt.get("timeline_start_ms", 0))
            if c_end_tl > n_st and n_st >= c_st + 500:
                cur["out_ms"] = c_in + int(round((n_st - c_st) * c_spd))
    return resolved
