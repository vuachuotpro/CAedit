#!/usr/bin/env python3
"""
timeline_compiler.py - Deterministic Single-Source-of-Truth Timeline Compiler for CAedit v2 (macOS + Windows).

Eliminates ALL LLM mental-math drift and conflicting heuristic shifts by compiling ANY AI Cloud JSON
in one clean, deterministic 4-stage pipeline shared by BOTH Draft Timeline Preview and CapCut v193 Export:
  1. A-Roll Packing & SmoothCut: fixes accidental mute/speed on spoken A-Roll, bridges tiny <=420ms
     same-file micro-gaps, merges continuous <=220ms splits (unless `manual_locked`), and packs all
     A-Roll segments sequentially from 0ms with ZERO gaps/overlaps.
  2. Exact Timeline Cue & Word Projection: maps every 1-based global `cue_id` (matching `VOICE_SRT`)
     and every Qwen3-ForcedAligner word onto the FINAL packed timeline, plus builds a `(source_ms -> tl_ms)` map.
  3. Deterministic Overlay Anchoring (B-Roll, Text, Motion):
       - Priority 1: `srt_from`/`srt_to` as 1-based `cue_id` (100% trusted — NO +-5000ms refusal!)
                     refined to exact word via `sync_keyword` inside that cue.
       - Priority 2: `srt_from` as source milliseconds (>= 1000) mapped via A-Roll `[in_ms, out_ms]`
                     + refined via `sync_keyword`.
       - Priority 3: Global exact-phrase `sync_keyword` search across the ENTIRE compiled timeline!
       - Priority 4: Original `start_ms` / `timeline_start_ms` (for silent modes / opening hooks).
  4. Lock-Step SFX Binding: binds SFX within +-750ms of each Text/Motion's ORIGINAL planned timestamp
     BEFORE anchoring so SFX ALWAYS travels at exact 0ms offset with its Text/Motion (ZERO sound drift!).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

from srt_helper import build_timeline_srt_cues


def _strip_accents(s: str) -> str:
    nfkd = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")


def _norm_tokens(text: str, strip_accents: bool = False) -> List[str]:
    clean = re.sub(r"\*\*", "", str(text or "")).lower()
    if strip_accents:
        clean = _strip_accents(clean)
    return [t for t in re.findall(r"[0-9a-zA-ZÀ-ỹ]+", clean) if t]


def _find_nearest_analysis_cache(file_path: Path, max_depth: int = 5) -> Optional[Path]:
    """Walk up parent folders (for nested archive subfolders) to locate the nearest Analysis_Cache."""
    cur = file_path.parent
    for _ in range(max_depth + 1):
        cand = cur / "Analysis_Cache"
        if cand.is_dir():
            return cand
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def load_analysis_clips_for_segments(
    video_segments: List[Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]], Optional[Path]]:
    """Load local Analysis_Cache/analysis_*.json clips (and on-demand Archive folder indexes) preserving exact cue order."""
    by_path: Dict[str, Dict[str, Any]] = {}
    ordered_clips: List[Dict[str, Any]] = []
    first_cache_dir: Optional[Path] = None
    seen_dirs = set()
    needed_paths = {str(v.get("file_path") or "") for v in video_segments if v.get("file_path")}

    for vseg in video_segments:
        fp = str(vseg.get("file_path") or "")
        if not fp:
            continue
        cdir = _find_nearest_analysis_cache(Path(fp))
        if cdir is None:
            continue
        if first_cache_dir is None:
            first_cache_dir = cdir
        if str(cdir) in seen_dirs:
            continue
        seen_dirs.add(str(cdir))
        for cf in sorted(cdir.glob("analysis_*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                cdata = json.loads(cf.read_text(encoding="utf-8"))
                for cl in cdata.get("clips") or []:
                    cpath = cl.get("file_path") or (cl.get("metadata") or {}).get("path")
                    if cpath and cpath not in by_path:
                        by_path[cpath] = cl
                        ordered_clips.append(cl)
                # In Archive Mode, load ONLY referenced B-Roll clips from per-folder indexes on demand (constant RAM)
                if cdata.get("archive_mode"):
                    missing = needed_paths - set(by_path.keys())
                    if missing:
                        for fs in cdata.get("folder_summaries") or []:
                            if not missing:
                                break
                            idx_p = Path(str(fs.get("index_path") or ""))
                            if not idx_p.is_file():
                                continue
                            try:
                                fobj = json.loads(idx_p.read_text(encoding="utf-8"))
                                for cl in fobj.get("clips") or []:
                                    cpath = cl.get("file_path") or (cl.get("metadata") or {}).get("path")
                                    if cpath in missing:
                                        by_path[cpath] = cl
                                        ordered_clips.append(cl)
                                        missing.discard(cpath)
                            except Exception:
                                continue
                if ordered_clips:
                    break  # Use the single freshest analysis_*.json per cache folder so cue order matches Swift 1:1!
            except Exception:
                continue
    return by_path, ordered_clips, first_cache_dir


def _collect_timeline_words(tl_cues: List[Dict[str, Any]]) -> List[Tuple[int, int, str, str]]:
    """Flatten timeline cue words into [(tl_start_ms, tl_end_ms, lower_tok, ascii_tok), ...]."""
    out: List[Tuple[int, int, str, str]] = []
    for c in tl_cues:
        for w in c.get("words") or []:
            if isinstance(w, (list, tuple)) and len(w) >= 3:
                ws, we, wt = int(w[0]), int(w[1]), str(w[2]).strip()
                toks = _norm_tokens(wt, strip_accents=False)
                if toks:
                    t0 = toks[0]
                    out.append((ws, we, t0, _strip_accents(t0)))
    out.sort(key=lambda x: x[0])
    return out


def _find_phrase_span_ms(
    query: str,
    tl_words: List[Tuple[int, int, str, str]],
    window_ms: Optional[Tuple[int, int]] = None,
    prefer_near_ms: Optional[int] = None,
    min_score: float = 0.72,
) -> Optional[Tuple[int, int]]:
    """
    Search for a spoken phrase in `tl_words` and return `(first_word_start_ms, last_word_end_ms)`.
    Supports both constrained cue windows and global full-timeline search!
    """
    q_exact = _norm_tokens(query, strip_accents=False)
    q_ascii = _norm_tokens(query, strip_accents=True)
    if not q_exact:
        return None

    if window_ms is not None:
        lo, hi = window_ms
        indices = [i for i, w in enumerate(tl_words) if lo <= w[0] <= hi]
    else:
        indices = list(range(len(tl_words)))
    if not indices:
        return None

    n_q = len(q_exact)
    span_len = max(n_q + 1, min(n_q + 4, 14))
    best_span: Optional[Tuple[int, int]] = None
    best_score = 0.0
    best_dist = 10**12

    for idx in indices:
        sl = tl_words[idx : min(len(tl_words), idx + span_len)]
        if not sl:
            continue
        sl_exact = [x[2] for x in sl]
        sl_ascii = [x[3] for x in sl]

        # 1. Exact consecutive match (accent-exact or accent-insensitive) -> highest score!
        if len(sl_exact) >= n_q and (sl_exact[:n_q] == q_exact or sl_ascii[:n_q] == q_ascii):
            cand_start = sl[0][0]
            cand_end = sl[n_q - 1][1]
            score = 1.5 if sl_exact[:n_q] == q_exact else 1.4
        else:
            # 2. Ordered fuzzy token coverage inside short sliding window
            matched_pos: List[int] = []
            cursor = 0
            for qi in range(n_q):
                qt_e, qt_a = q_exact[qi], q_ascii[qi]
                found_p = -1
                for pi in range(cursor, len(sl_exact)):
                    if sl_exact[pi] == qt_e or sl_ascii[pi] == qt_a:
                        found_p = pi
                        break
                    if len(qt_a) >= 4 and (qt_a in sl_ascii[pi] or sl_ascii[pi] in qt_a):
                        found_p = pi
                        break
                if found_p >= 0:
                    matched_pos.append(found_p)
                    cursor = found_p + 1
            if not matched_pos:
                continue
            # Require matching ALL tokens for short <=3 word queries (prevents 2 Vietnamese stopwords
            # like "mình là" from falsely matching "mình là câu" in the wrong sentence!)
            if n_q <= 3 and len(matched_pos) < n_q:
                continue
            if n_q >= 4 and len(matched_pos) < max(2, n_q - 1):
                continue
            score = len(matched_pos) / float(n_q)
            if matched_pos[0] == 0:
                score += 0.15
            cand_start = sl[matched_pos[0]][0]
            cand_end = sl[matched_pos[-1]][1]

        if score < min_score:
            continue
        dist = abs(cand_start - prefer_near_ms) if prefer_near_ms is not None else cand_start
        if score > best_score + 0.02 or (abs(score - best_score) <= 0.02 and dist < best_dist):
            best_score = score
            best_span = (cand_start, cand_end)
            best_dist = dist

    return best_span


def _find_phrase_ms(
    query: str,
    tl_words: List[Tuple[int, int, str, str]],
    window_ms: Optional[Tuple[int, int]] = None,
    prefer_near_ms: Optional[int] = None,
    min_score: float = 0.72,
) -> Optional[int]:
    span = _find_phrase_span_ms(
        query=query,
        tl_words=tl_words,
        window_ms=window_ms,
        prefer_near_ms=prefer_near_ms,
        min_score=min_score,
    )
    return span[0] if span is not None else None


def _map_source_ms_to_timeline(
    src_ms: int,
    aroll_list: List[Dict[str, Any]],
    preferred_file: Optional[str] = None,
) -> Optional[int]:
    """Map a source millisecond timestamp (from an A-Roll clip) onto the compiled sequential timeline."""
    candidates = aroll_list
    if preferred_file:
        same_f = [a for a in aroll_list if a.get("file_path") == preferred_file]
        if same_f:
            candidates = same_f

    for a in candidates:
        a_in = int(a.get("in_ms", 0))
        a_out = int(a.get("out_ms", 0))
        if a_in - 1200 <= src_ms <= a_out + 1200:
            a_tl = int(a.get("timeline_start_ms", 0))
            a_spd = max(0.25, float(a.get("speed", 1.0) or 1.0))
            clamped_offset = max(0, min(a_out - a_in, src_ms - a_in))
            return a_tl + int(round(clamped_offset / a_spd))
    return None


def compile_timeline(
    plan: Dict[str, Any],
    detected_mode: str = "review",
    get_full_dur_ms: Optional[Callable[[str], int]] = None,
    log_fn: Optional[Callable[[str, str], None]] = None,
    max_broll_ms: int = 6500,
) -> Dict[str, Any]:
    """
    Deterministically compile `plan["timeline"]` IN PLACE so A-Roll, B-Roll, Text, Motion & SFX
    all sit at their exact, drift-free timeline milliseconds.
    Returns summary metadata (`tl_cues`, `analysis_clips_by_path`, `first_cache_dir`, `stats`).
    """
    def _log(tag: str, msg: str) -> None:
        if log_fn:
            log_fn(tag, msg)

    timeline = plan.get("timeline")
    if not isinstance(timeline, dict):
        return {"tl_cues": [], "analysis_clips_by_path": {}, "first_cache_dir": None, "stats": {}}

    video_segments: List[Dict[str, Any]] = timeline.get("video_segments") or []
    text_segments: List[Dict[str, Any]] = timeline.get("text_segments") or []
    motion_overlays: List[Dict[str, Any]] = timeline.get("motion_overlays") or []
    sfx_events: List[Dict[str, Any]] = timeline.get("sfx_events") or []

    stats = {
        "aroll_merged": 0,
        "aroll_repacked": 0,
        "broll_anchored": 0,
        "text_anchored": 0,
        "motion_anchored": 0,
        "sfx_followed": 0,
    }

    # Snapshot original timestamps of Text/Motion BEFORE moving them so paired SFX follow in lock-step!
    orig_text_starts = [
        max(0, int(t.get("start_ms") if t.get("start_ms") is not None else t.get("timeline_start_ms", 0)))
        for t in text_segments
    ]
    orig_motion_starts = [
        max(0, int(m.get("start_ms", 0)))
        for m in motion_overlays
    ]

    # Map standalone SFX index -> ("text"|"motion", owner_idx) if within +-750ms of original planned timestamp
    sfx_owner_link: Dict[int, Tuple[str, int]] = {}
    for si, ev in enumerate(sfx_events):
        if ev.get("manual_locked") or ev.get("srt_from") is not None or ev.get("sync_keyword"):
            continue
        ev_ms = max(0, int(ev.get("start_ms") if ev.get("start_ms") is not None else ev.get("timeline_start_ms", 0)))
        best_kind = ""
        best_idx = -1
        best_dist = 751
        for ti, t_ms in enumerate(orig_text_starts):
            d = abs(t_ms - ev_ms)
            if d < best_dist:
                best_dist = d
                best_kind, best_idx = "text", ti
        for mi, m_ms in enumerate(orig_motion_starts):
            d = abs(m_ms - ev_ms)
            if d < best_dist:
                best_dist = d
                best_kind, best_idx = "motion", mi
        if best_idx >= 0:
            sfx_owner_link[si] = (best_kind, best_idx)

    # Load local Analysis_Cache clips BEFORE Stage 1 so A-Roll supports word-exact `start_phrase`/`end_phrase`
    # trimming AND mechanical anti-syllable-chop protection!
    analysis_by_path, analysis_ordered, first_cache_dir = load_analysis_clips_for_segments(video_segments)

    def _get_clip_full_ms(fp: str) -> int:
        if callable(get_full_dur_ms):
            val = int(get_full_dur_ms(fp) or 0)
            if val > 0:
                return val
        cl = analysis_by_path.get(fp)
        if isinstance(cl, dict):
            d = int((cl.get("metadata") or {}).get("duration_ms") or 0)
            if d > 0:
                return d
        return 0

    def _collect_clip_words(fp: str) -> List[Tuple[int, int, str, str]]:
        cl = analysis_by_path.get(fp)
        if not isinstance(cl, dict):
            return []
        out_w: List[Tuple[int, int, str, str]] = []
        for sp in cl.get("speech_segments") or []:
            for w in sp.get("words") or []:
                if isinstance(w, (list, tuple)) and len(w) >= 3:
                    ws, we, wt = int(w[0]), int(w[1]), str(w[2]).strip()
                elif isinstance(w, dict):
                    ws = int(w.get("start_ms", 0) or 0)
                    we = int(w.get("end_ms", 0) or 0)
                    wt = str(w.get("word") or w.get("text") or "").strip()
                else:
                    continue
                toks = _norm_tokens(wt, strip_accents=False)
                if toks and we >= ws:
                    t0 = toks[0]
                    out_w.append((ws, max(ws, we), t0, _strip_accents(t0)))
        out_w.sort(key=lambda x: x[0])
        return out_w

    # Build global 1-based source cue index [(cue_id -> (file_path, start_ms, end_ms))] matching Models.swift 1:1
    source_cue_by_id: Dict[int, Tuple[str, int, int]] = {}
    src_cue_num = 1
    for cl in analysis_ordered:
        if str(cl.get("roll_type") or "") != "a_roll":
            continue
        cpath = str(cl.get("file_path") or (cl.get("metadata") or {}).get("path") or "")
        for sp in cl.get("speech_segments") or []:
            if str(sp.get("take_status") or "KEEP").upper() == "DROP_BAD_TAKE":
                continue
            s0, s1 = int(sp.get("start_ms", 0) or 0), int(sp.get("end_ms", 0) or 0)
            if str(sp.get("text") or "").strip() and s1 > s0:
                source_cue_by_id[src_cue_num] = (cpath, s0, s1)
                src_cue_num += 1

    # -----------------------------------------------------------------------
    # STAGE 1A: A-ROLL WORD-EXACT `start_phrase`/`end_phrase` TRIM & ANTI-SYLLABLE-CHOP GUARD
    # -----------------------------------------------------------------------
    clip_words_cache: Dict[str, List[Tuple[int, int, str, str]]] = {}
    aroll_word_snapped = 0
    for seg in video_segments:
        if seg.get("track", "a_roll") == "b_roll" or seg.get("manual_locked"):
            continue
        fp = str(seg.get("file_path") or "")
        if not fp or fp not in analysis_by_path:
            continue
        if fp not in clip_words_cache:
            clip_words_cache[fp] = _collect_clip_words(fp)
        cwords = clip_words_cache[fp]
        full_ms = _get_clip_full_ms(fp)
        in_ms = max(0, int(seg.get("in_ms", 0) or 0))
        out_ms = max(in_ms + 100, int(seg.get("out_ms", in_ms + 1000) or 0))
        if full_ms > 0:
            out_ms = min(full_ms, out_ms)

        start_phrase = str(seg.get("start_phrase") or "").strip()
        end_phrase = str(seg.get("end_phrase") or "").strip()

        # Optional 1: AI Cloud requested exact `start_phrase` inside this cue/clip -> snap `in_ms` to exact word start!
        if start_phrase and cwords:
            # Prefer searching inside referenced `srt_from..srt_to` window if valid for this file
            win_lo, win_hi = max(0, in_ms - 5000), out_ms + 1500
            sf_raw = seg.get("srt_from")
            st_raw = seg.get("srt_to")
            if isinstance(sf_raw, int) and sf_raw in source_cue_by_id and source_cue_by_id[sf_raw][0] == fp:
                win_lo = max(0, source_cue_by_id[sf_raw][1] - 500)
                if isinstance(st_raw, int) and st_raw in source_cue_by_id and source_cue_by_id[st_raw][0] == fp:
                    win_hi = source_cue_by_id[st_raw][2] + 500
                else:
                    win_hi = max(win_hi, source_cue_by_id[sf_raw][2] + 500)
            span = _find_phrase_span_ms(start_phrase, cwords, window_ms=(win_lo, win_hi), prefer_near_ms=in_ms, min_score=0.72)
            if span is not None and span[0] < out_ms - 200:
                in_ms = max(0, span[0] - 60)
                aroll_word_snapped += 1

        # Optional 2: AI Cloud requested exact `end_phrase` inside this cue/clip -> snap `out_ms` to exact word end!
        if end_phrase and cwords:
            win_lo, win_hi = max(0, in_ms - 300), out_ms + 5000
            st_raw = seg.get("srt_to") or seg.get("srt_from")
            if isinstance(st_raw, int) and st_raw in source_cue_by_id and source_cue_by_id[st_raw][0] == fp:
                win_hi = max(win_hi, source_cue_by_id[st_raw][2] + 500)
            span = _find_phrase_span_ms(end_phrase, cwords, window_ms=(win_lo, win_hi), prefer_near_ms=out_ms, min_score=0.72)
            if span is not None and span[1] > in_ms + 200:
                out_ms = min(full_ms, span[1] + 110) if full_ms > 0 else (span[1] + 110)
                aroll_word_snapped += 1

        # Mechanical safety guard: NEVER slice right through the middle of a single spoken syllable!
        if cwords:
            for ws, we, _, _ in cwords:
                if ws + 30 < in_ms < we - 30:
                    in_ms = max(0, ws - 50)
                    aroll_word_snapped += 1
                    break
            for ws, we, _, _ in cwords:
                if ws + 30 < out_ms < we - 30:
                    new_out = we + 90
                    out_ms = min(full_ms, new_out) if full_ms > 0 else new_out
                    aroll_word_snapped += 1
                    break

        if out_ms > in_ms + 80:
            seg["in_ms"] = in_ms
            seg["out_ms"] = out_ms

    if aroll_word_snapped > 0:
        _log("WordTrim", f"Precision-aligned {aroll_word_snapped} A-Roll cut boundary(s) to exact ForcedAligner word edges.")

    # -----------------------------------------------------------------------
    # STAGE 1B: A-ROLL SEAMLESS SEQUENTIAL PACKING (OBEYS AI CLOUD CUTS 100%!)
    # Only merges tiny <=150ms same-file micro-splits unless manual_locked; NEVER overrides AI's mute/speed!
    # -----------------------------------------------------------------------
    if detected_mode in ("review", "vlog"):
        merged_vsegs: List[Dict[str, Any]] = []
        last_a: Optional[Dict[str, Any]] = None
        for seg in video_segments:
            if seg.get("track", "a_roll") == "b_roll":
                merged_vsegs.append(seg)
                continue
            can_merge = (
                last_a is not None
                and last_a.get("file_path") == seg.get("file_path")
                and abs(float(last_a.get("speed", 1.0) or 1.0) - float(seg.get("speed", 1.0) or 1.0)) <= 0.01
                and bool(last_a.get("mute", False)) == bool(seg.get("mute", False))
                and not bool(seg.get("transition"))
                and not bool(last_a.get("manual_locked", False))
                and not bool(seg.get("manual_locked", False))
            )
            if can_merge and last_a is not None:
                gap_m = int(seg.get("in_ms", 0)) - int(last_a.get("out_ms", 0))
                if -50 <= gap_m <= 150:
                    last_a["out_ms"] = max(int(last_a["out_ms"]), int(seg.get("out_ms", 0)))
                    stats["aroll_merged"] += 1
                    continue
            merged_vsegs.append(seg)
            last_a = seg
        if stats["aroll_merged"] > 0:
            video_segments[:] = merged_vsegs
            _log("SmoothCut", f"Merged {stats['aroll_merged']} seamless A-Roll micro-split(s).")

    # Pack ALL A-Roll clips back-to-back from 0ms (NEVER leaves black gaps or stacked 0ms overlaps!)
    aroll_list = [s for s in video_segments if s.get("track", "a_roll") != "b_roll"]
    cursor_ms = 0
    for idx_a, aseg in enumerate(aroll_list):
        a_spd = max(0.25, min(20.0, float(aseg.get("speed", 1.0) or 1.0)))
        a_dur = max(33, int(round(max(0, int(aseg.get("out_ms", 0)) - int(aseg.get("in_ms", 0))) / a_spd)))
        if int(aseg.get("timeline_start_ms", -1)) != cursor_ms:
            aseg["timeline_start_ms"] = cursor_ms
            if idx_a > 0:
                stats["aroll_repacked"] += 1
        cursor_ms += a_dur
    total_aroll_ms = cursor_ms
    if stats["aroll_repacked"] > 0:
        _log("Compiler", f"Packed {len(aroll_list)} A-Roll segment(s) seamlessly -> {total_aroll_ms / 1000.0:.1f}s total.")

    # -----------------------------------------------------------------------
    # STAGE 2: PROJECT EXACT CUES & FORCED-ALIGNER WORDS ONTO PACKED TIMELINE
    # -----------------------------------------------------------------------
    tl_cues = build_timeline_srt_cues(video_segments, analysis_by_path, analysis_clips_ordered=analysis_ordered)
    by_cue_id: Dict[int, Dict[str, Any]] = {
        int(c["source_index"]): c for c in tl_cues if c.get("source_index") is not None
    }
    tl_words = _collect_timeline_words(tl_cues)

    def _get_usable_window(fp: str) -> Optional[Tuple[int, int]]:
        cl = analysis_by_path.get(fp)
        if not isinstance(cl, dict):
            return None
        us = cl.get("usable_segment")
        if isinstance(us, dict):
            u0, u1 = max(0, int(us.get("in_ms", 0) or 0)), max(0, int(us.get("out_ms", 0) or 0))
            if u1 > u0:
                return (u0, u1)
        return None

    def _resolve_anchor_window(
        item: Dict[str, Any],
        orig_ms: int,
        prefer_file: Optional[str] = None,
        allow_global_text_fallback: bool = False,
    ) -> Tuple[Optional[int], Optional[int], str]:
        """
        Deterministically resolve `(anchor_start_ms, hard_end_ms, reason)` for ANY B-Roll, Text, Motion or SFX.
        ZERO +-5000ms refusal bug: explicit `srt_from` cue ID or `sync_keyword` ALWAYS wins!
        """
        sf = item.get("srt_from")
        st = item.get("srt_to")
        sync_kw = str(item.get("sync_keyword") or "").strip()

        # Priority 1: Explicit 1-based SRT cue ID (`srt_from` / `srt_to`)
        if sf is not None or st is not None:
            try:
                i_from = int(sf if sf is not None else st)
                i_to = int(st if st is not None else sf)
            except (TypeError, ValueError):
                i_from = i_to = -1
            if i_to < i_from:
                i_from, i_to = i_to, i_from
            c_start = by_cue_id.get(i_from)
            c_end = by_cue_id.get(i_to) or c_start
            if c_start and c_end:
                cue_s = max(0, int(c_start["start_ms"]))
                cue_e = max(cue_s + 600, int(c_end["end_ms"]))
                if sync_kw and tl_words:
                    kw_ms = _find_phrase_ms(sync_kw, tl_words, window_ms=(max(0, cue_s - 400), cue_e + 400), min_score=0.66)
                    if kw_ms is not None:
                        return max(0, kw_ms - 80), cue_e, "cue+keyword"
                    # Safety net: if AI miscounted `srt_from` by a few cues, check if `sync_keyword`
                    # matches unambiguously elsewhere on the timeline before snapping to the wrong cue!
                    global_kw_ms = _find_phrase_ms(sync_kw, tl_words, window_ms=None, prefer_near_ms=cue_s, min_score=0.88)
                    if global_kw_ms is not None:
                        return max(0, global_kw_ms - 80), None, "keyword_rescued_cue"
                return cue_s, cue_e, "cue"

            # Priority 2: AI passed source milliseconds (>= 1000) in `srt_from`
            if i_from >= 1000:
                mapped_tl = _map_source_ms_to_timeline(i_from, aroll_list, preferred_file=prefer_file)
                if mapped_tl is not None:
                    if sync_kw and tl_words:
                        kw_ms = _find_phrase_ms(
                            sync_kw,
                            tl_words,
                            window_ms=(max(0, mapped_tl - 8000), mapped_tl + 12000),
                            prefer_near_ms=mapped_tl,
                            min_score=0.66,
                        )
                        if kw_ms is not None:
                            return max(0, kw_ms - 80), None, "src_ms+keyword"
                    return mapped_tl, None, "src_ms"

        # Priority 3: Global exact/high-confidence `sync_keyword` across ENTIRE timeline!
        if sync_kw and tl_words:
            # First search near orig_ms if plausible, else search the ENTIRE timeline globally!
            kw_ms = _find_phrase_ms(sync_kw, tl_words, window_ms=None, prefer_near_ms=orig_ms if orig_ms > 0 else None, min_score=0.72)
            if kw_ms is not None:
                return max(0, kw_ms - 80), None, "global_keyword"

        # Priority 4: Optional fallback for Text without srt_from/sync_keyword — match text tokens ONLY if high confidence
        if allow_global_text_fallback and tl_words:
            raw_txt = str(item.get("text") or "").strip()
            toks = _norm_tokens(raw_txt, strip_accents=True)
            if len(toks) >= 2 and orig_ms > 600:
                # Try local +-4s window first (safe), then high-confidence global phrase (>= 1.0)
                local_hit = _find_phrase_ms(raw_txt, tl_words, window_ms=(max(0, orig_ms - 4000), orig_ms + 4000), prefer_near_ms=orig_ms, min_score=0.75)
                if local_hit is not None:
                    return max(0, local_hit - 80), None, "local_text"
                global_hit = _find_phrase_ms(raw_txt, tl_words, window_ms=None, prefer_near_ms=orig_ms, min_score=1.0)
                if global_hit is not None:
                    return max(0, global_hit - 80), None, "global_text_exact"

        return None, None, "none"

    # -----------------------------------------------------------------------
    # STAGE 3A: PLACE B-ROLL DETERMINISTICALLY
    # -----------------------------------------------------------------------
    brolls = [s for s in video_segments if s.get("track", "a_roll") == "b_roll"]
    for bseg in brolls:
        if bseg.get("manual_locked"):
            continue
        fp = str(bseg.get("file_path") or "")
        full_ms = _get_clip_full_ms(fp)
        uw = _get_usable_window(fp)
        u_in, u_out = uw if uw else (0, full_ms)

        b_spd = max(0.25, float(bseg.get("speed", 1.0) or 1.0))
        has_in = bseg.get("in_ms") is not None and int(bseg.get("in_ms", 0)) >= 0
        b_in = max(0, int(bseg.get("in_ms", 0))) if has_in else u_in
        if full_ms > 0 and b_in >= full_ms - 500:
            b_in = u_in if (u_out > u_in and u_in < full_ms - 500) else 0
        b_out = max(b_in + 600, int(bseg.get("out_ms", b_in + 3500)))
        if full_ms > 0:
            b_out = min(full_ms, b_out)
        orig_tl_dur = max(800, int(round((b_out - b_in) / b_spd)))
        avail_src = max(600, (full_ms - b_in) if full_ms > b_in else (b_out - b_in))
        orig_st = max(0, int(bseg.get("timeline_start_ms", 0)))

        # Prefer preceding A-Roll's file when disambiguating source-ms `srt_from`
        b_pos_in_all = video_segments.index(bseg)
        prev_a_file = next(
            (str(video_segments[k].get("file_path") or "") for k in range(b_pos_in_all - 1, -1, -1) if video_segments[k].get("track", "a_roll") != "b_roll"),
            None,
        )

        anchor_st, anchor_end, reason = _resolve_anchor_window(bseg, orig_st, prefer_file=prev_a_file)
        if anchor_st is not None:
            bseg["timeline_start_ms"] = anchor_st
            # Respect AI Cloud's chosen in_ms..out_ms duration (only cap to physical source file length!)
            want_src_dur = min(avail_src, max(500, int(round(orig_tl_dur * b_spd))))
            bseg["in_ms"] = b_in
            bseg["out_ms"] = b_in + want_src_dur
            stats["broll_anchored"] += 1
        else:
            want_src_dur = min(avail_src, max(500, int(round(orig_tl_dur * b_spd))))
            bseg["in_ms"] = b_in
            bseg["out_ms"] = b_in + want_src_dur

    # Prevent overlapping B-Roll clips cleanly
    if brolls:
        brolls.sort(key=lambda x: int(x.get("timeline_start_ms", 0)))
        for bi in range(len(brolls) - 1):
            cur, nxt = brolls[bi], brolls[bi + 1]
            c_st = int(cur.get("timeline_start_ms", 0))
            c_spd = max(0.25, float(cur.get("speed", 1.0) or 1.0))
            c_in = int(cur.get("in_ms", 0))
            c_out = int(cur.get("out_ms", c_in + 1000))
            c_end = c_st + int(round((c_out - c_in) / c_spd))
            n_st = int(nxt.get("timeline_start_ms", 0))
            if c_end > n_st:
                new_tl = max(600, n_st - c_st)
                cur["out_ms"] = c_in + max(400, int(round(new_tl * c_spd)))

    # -----------------------------------------------------------------------
    # STAGE 3B: PLACE TEXT & MOTION OVERLAYS DETERMINISTICALLY
    # -----------------------------------------------------------------------
    # Build A-Roll clip boundary list [(tl_start, tl_end, has_transition_after)] so a text
    # belonging to clip A_k NEVER bleeds across a scene/transition cut into the next clip A_{k+1}!
    aroll_windows: List[Tuple[int, int]] = []
    for aseg in aroll_list:
        a_st = int(aseg.get("timeline_start_ms", 0))
        a_spd = max(0.25, min(20.0, float(aseg.get("speed", 1.0) or 1.0)))
        a_dur = max(33, int(round(max(0, int(aseg.get("out_ms", 0)) - int(aseg.get("in_ms", 0))) / a_spd)))
        aroll_windows.append((a_st, a_st + a_dur))

    def _enclosing_aroll_end(ms_val: int) -> Optional[int]:
        # Probe +120ms forward so a text starting right at a cut boundary (e.g. -80ms pre-roll
        # before clip A_{k+1} starts) ALWAYS belongs to the NEW clip A_{k+1}, never the dying tail of A_k!
        probe = ms_val + 120
        for ws, we in aroll_windows:
            if ws <= probe < we:
                return we
        for ws, we in aroll_windows:
            if ws <= ms_val < we:
                return we
        return None

    for ti, tseg in enumerate(text_segments):
        if tseg.get("manual_locked"):
            continue
        orig_st = orig_text_starts[ti]
        has_explicit_dur = tseg.get("duration_ms") is not None
        orig_dur = max(600, int(tseg.get("duration_ms", 2500)))
        anchor_st, anchor_end, reason = _resolve_anchor_window(tseg, orig_st, allow_global_text_fallback=True)
        if anchor_st is not None:
            tseg["start_ms"] = anchor_st
            final_dur = orig_dur
            # SRT End-Timing Sync:
            # 1. Explicit `end_keyword`: snap text end right to the exact ForcedAligner word end!
            end_kw = str(tseg.get("end_keyword") or "").strip()
            end_kw_matched = False
            if end_kw and tl_words:
                end_hi = (anchor_end + 2500) if anchor_end is not None else min(total_aroll_ms, anchor_st + 18000)
                end_span = _find_phrase_span_ms(
                    end_kw,
                    tl_words,
                    window_ms=(anchor_st + 250, max(anchor_st + 1000, end_hi)),
                    prefer_near_ms=anchor_st + orig_dur,
                    min_score=0.68,
                )
                if end_span is not None and end_span[1] > anchor_st + 500:
                    final_dur = max(800, (end_span[1] + 120) - anchor_st)
                    end_kw_matched = True
            # 2. Multi-cue `srt_to > srt_from` (e.g. live state label spanning #13..#14) or omitted duration:
            if not end_kw_matched and anchor_end is not None:
                sf_i = tseg.get("srt_from")
                st_i = tseg.get("srt_to")
                is_multi_cue = isinstance(sf_i, int) and isinstance(st_i, int) and st_i > sf_i
                if (is_multi_cue or not has_explicit_dur) and anchor_end > anchor_st + 700:
                    final_dur = max(900, anchor_end - anchor_st)
            # Hard-stop text cleanly before crossing into the NEXT A-Roll footage clip (unless srt_to / end_keyword spans past it!)
            clip_end = _enclosing_aroll_end(anchor_st)
            if clip_end is not None:
                spans_past_clip = (anchor_end is not None and anchor_end > clip_end + 250) or (
                    end_kw_matched and (anchor_st + final_dur) > clip_end + 250
                )
                if not spans_past_clip and (anchor_st + final_dur) > (clip_end - 50):
                    avail = (clip_end - 50) - anchor_st
                    if avail >= 900:
                        final_dur = avail
                    else:
                        # Text was anchored right at the tail of a short clip (e.g. 2.27s on a 3.27s clip):
                        # pull start earlier inside the SAME clip so it stays readable & ends right at the cut!
                        new_st = max(0, (clip_end - 50) - min(orig_dur, 1800))
                        # Never cross before the enclosing clip's own start
                        for ws, we in aroll_windows:
                            if we == clip_end:
                                new_st = max(ws, new_st)
                                break
                        tseg["start_ms"] = new_st
                        final_dur = max(600, (clip_end - 50) - new_st)
            tseg["duration_ms"] = final_dur
            if "beat_end_ms" in tseg and tseg["beat_end_ms"] is not None:
                tseg["beat_end_ms"] = int(tseg["start_ms"]) + final_dur
            tseg["_compiled_anchor"] = f"{reason}+end_kw" if end_kw_matched else reason
            stats["text_anchored"] += 1

    for mi, mseg in enumerate(motion_overlays):
        if mseg.get("manual_locked"):
            continue
        orig_st = orig_motion_starts[mi]
        orig_dur = max(800, int(mseg.get("duration_ms", 2800)))
        anchor_st, anchor_end, reason = _resolve_anchor_window(mseg, orig_st, allow_global_text_fallback=False)
        if anchor_st is not None:
            mseg["start_ms"] = anchor_st
            mseg["_compiled_anchor"] = reason
            stats["motion_anchored"] += 1

    # -----------------------------------------------------------------------
    # STAGE 4: LOCK-STEP SFX SYNC (ZERO SOUND DRIFT!)
    # -----------------------------------------------------------------------
    for si, ev in enumerate(sfx_events):
        if ev.get("manual_locked"):
            continue
        # 1. Explicit cue/keyword on SFX itself
        if ev.get("srt_from") is not None or ev.get("sync_keyword"):
            orig_st = max(0, int(ev.get("start_ms", 0)))
            a_st, _, _ = _resolve_anchor_window(ev, orig_st)
            if a_st is not None:
                ev["start_ms"] = a_st
                stats["sfx_followed"] += 1
                continue
        # 2. Follow paired Text/Motion in exact lock-step (0ms offset!)
        if si in sfx_owner_link:
            kind, owner_idx = sfx_owner_link[si]
            if kind == "text" and owner_idx < len(text_segments):
                ev["start_ms"] = max(0, int(text_segments[owner_idx].get("start_ms", 0)))
                stats["sfx_followed"] += 1
            elif kind == "motion" and owner_idx < len(motion_overlays):
                ev["start_ms"] = max(0, int(motion_overlays[owner_idx].get("start_ms", 0)))
                stats["sfx_followed"] += 1

    plan["_timeline_compiled"] = True
    _log(
        "Compiler",
        f"Deterministic Timeline Compiled: {len(aroll_list)} A-Roll ({total_aroll_ms/1000:.1f}s) · "
        f"{stats['broll_anchored']} B-Roll · {stats['text_anchored']} Text · "
        f"{stats['motion_anchored']} Motion · {stats['sfx_followed']} SFX locked.",
    )
    return {
        "tl_cues": tl_cues,
        "analysis_clips_by_path": analysis_by_path,
        "first_cache_dir": first_cache_dir,
        "stats": stats,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="CAedit Deterministic Timeline Compiler")
    parser.add_argument("--mode", default="review")
    args = parser.parse_args()
    raw = sys.stdin.read()
    plan = json.loads(raw)
    compile_timeline(plan, detected_mode=args.mode)
    print(json.dumps(plan, ensure_ascii=False))


if __name__ == "__main__":
    main()
