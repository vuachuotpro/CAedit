#!/usr/bin/env python3
"""
layout_engine.py - Font-Measured Typography, Real-Frame ANE Subject-Aware Sandwich Placement,
Editor-Grade Timing/Cut-Snapping/Transition Discipline, Subtle Static-Clip Motion, and Pre-Export QC.
Zero temp disk writes (all FFmpeg frame extraction & ANE Vision runs 100% in RAM).
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import textwrap
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from media_inspector import find_binary

try:
    import numpy as np  # type: ignore
except ImportError:
    np = None

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None

try:
    from PIL import ImageFont  # type: ignore
except ImportError:
    ImageFont = None

# CapCut macOS v193 font-size to canvas-pixel calibration on 1080p reference:
# Calibrated against CapCut Desktop rendering: tmplarken-black.otf @ 13.5 wraps cleanly at ~22-25 chars,
# while body font.ttf @ 10.5 fits ~38-42 chars on 1 line, and Montserrat-Bold @ 11.0 splits cleanly at comma.
CAPCUT_FONT_PX_SCALE = 5.05


# ---------------------------------------------------------------------------
# 1. REAL FONT-MEASURED PIXEL WRAPPING & OVERFLOW GUARD
# ---------------------------------------------------------------------------

def _load_truetype_font(font_path: str, px_size: int) -> Optional[Any]:
    if ImageFont is None:
        return None
    from platform_compat import get_system_font_candidates
    candidates = [font_path] + get_system_font_candidates(bold=True)
    for fp in candidates:
        if fp and Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, max(12, px_size))
            except Exception:
                continue
    return None


def _measure_line_px(text: str, font_obj: Optional[Any], font_size: float) -> float:
    if not text:
        return 0.0
    if font_obj is not None:
        try:
            bbox = font_obj.getbbox(text)
            if bbox:
                return float(bbox[2] - bbox[0])
        except Exception:
            try:
                return float(font_obj.getlength(text))
            except Exception:
                pass
    # Fallback proportional estimate if PIL unavailable
    return float(len(text)) * font_size * 3.1


def _split_balanced_by_px(line: str, font_obj: Optional[Any], font_size: float, max_px: float) -> List[str]:
    """
    Split a single overflowing line into balanced, semantically clean lines using REAL pixel width:
      1. Prefer natural Vietnamese punctuation boundaries (comma, period, dash) near the middle.
      2. Otherwise split words into balanced halves minimizing width imbalance (never 1 orphan word!).
    """
    s = line.strip()
    if not s or _measure_line_px(s, font_obj, font_size) <= max_px:
        return [s] if s else []

    words = s.split()
    if len(words) <= 1:
        return [s]

    # 1. Try clean punctuation split near the middle if both halves fit in max_px
    mid_px = _measure_line_px(s, font_obj, font_size) / 2.0
    best_punct: Optional[Tuple[float, str, str]] = None
    for m in re.finditer(r"[,.;:–—·]\s+", s):
        left = s[: m.end()].strip()
        right = s[m.end() :].strip()
        if not left or not right or len(right.split()) < 2:
            continue
        lw = _measure_line_px(left, font_obj, font_size)
        rw = _measure_line_px(right, font_obj, font_size)
        if lw <= max_px and rw <= max_px:
            imbalance = abs(lw - rw)
            if best_punct is None or imbalance < best_punct[0]:
                best_punct = (imbalance, left, right)
    if best_punct is not None:
        return [best_punct[1], best_punct[2]]

    # 2. If 2 lines suffice, pick the exact word boundary that balances both lines best (zero orphans!)
    total_px = _measure_line_px(s, font_obj, font_size)
    if total_px <= max_px * 1.92:
        best_split: Optional[Tuple[float, str, str]] = None
        for i in range(1, len(words)):
            left = " ".join(words[:i])
            right = " ".join(words[i:])
            # Avoid leaving 1 tiny word on either side when we have >= 4 words
            if len(words) >= 4 and (i == 1 or i == len(words) - 1) and min(len(left), len(right)) <= 8:
                continue
            lw = _measure_line_px(left, font_obj, font_size)
            rw = _measure_line_px(right, font_obj, font_size)
            if lw <= max_px and rw <= max_px:
                score = abs(lw - rw) + (0.0 if lw >= rw * 0.85 else 15.0)
                if best_split is None or score < best_split[0]:
                    best_split = (score, left, right)
        if best_split is not None:
            return [best_split[1], best_split[2]]

    # 3. Multi-line greedy balanced wrap for 3+ line passages
    lines: List[str] = []
    cur: List[str] = []
    target_px = min(max_px, total_px / max(2, math.ceil(total_px / max_px)) * 1.12)
    for w in words:
        cand = " ".join(cur + [w])
        if cur and _measure_line_px(cand, font_obj, font_size) > target_px:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))

    # Anti-orphan pass: pull 1 word down if last line is a single short word
    if len(lines) >= 2 and len(lines[-1].split()) == 1 and len(lines[-2].split()) >= 3:
        prev_w = lines[-2].split()
        moved = prev_w.pop()
        cand_last = f"{moved} {lines[-1]}"
        if _measure_line_px(cand_last, font_obj, font_size) <= max_px:
            lines[-2] = " ".join(prev_w)
            lines[-1] = cand_last
    return lines


def measure_and_wrap_text(
    text: str,
    font_path: str,
    font_size: float,
    canvas_width: int,
    is_portrait: bool,
    has_bg_pill: bool = False,
) -> Tuple[str, float, bool]:
    """
    Measure text with the ACTUAL CapCut font file, wrap overflowing lines cleanly into balanced lines,
    and gently step down font_size if a line still exceeds safe canvas width (86% portrait / 78% landscape).
    Returns: (wrapped_text, adjusted_font_size, overflow_prevented_flag).
    """
    width_ratio = (0.82 if has_bg_pill else 0.86) if is_portrait else 0.78
    max_px = float(canvas_width) * width_ratio
    cur_size = float(font_size)
    px_size = int(round(cur_size * CAPCUT_FONT_PX_SCALE))
    font_obj = _load_truetype_font(font_path, px_size)

    wrapped_lines: List[str] = []
    did_wrap = False
    for raw_ln in text.splitlines():
        clean_ln = raw_ln.strip()
        if not clean_ln:
            continue
        if _measure_line_px(clean_ln, font_obj, cur_size) > max_px:
            did_wrap = True
            wrapped_lines.extend(_split_balanced_by_px(clean_ln, font_obj, cur_size, max_px))
        else:
            wrapped_lines.append(clean_ln)

    if not wrapped_lines:
        return text, cur_size, False

    # Step down font_size slightly (at most -2.0pt) if any single wrapped line still exceeds max_px
    for _ in range(4):
        widest = max(_measure_line_px(ln, font_obj, cur_size) for ln in wrapped_lines)
        if widest <= max_px or cur_size <= 9.0:
            break
        cur_size = round(max(9.0, cur_size - 0.5), 1)
        font_obj = _load_truetype_font(font_path, int(round(cur_size * CAPCUT_FONT_PX_SCALE)))

    return "\n".join(wrapped_lines), cur_size, did_wrap


def extract_inline_highlights(raw_text: str) -> Tuple[str, List[str]]:
    """
    Extract **highlighted** keyword phrases from Gemini's caption text and return
    (clean_text_without_asterisks, list_of_highlighted_phrases).
    """
    phrases: List[str] = []
    def _repl(m: re.Match) -> str:
        inner = m.group(1).strip()
        if inner:
            phrases.append(inner)
        return inner
    cleaned = re.sub(r"\*\*([^\*\n]+?)\*\*", _repl, raw_text)
    return cleaned, phrases


def _utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def build_capcut_styled_runs(
    final_text: str,
    base_style: Dict[str, Any],
    highlight_phrases: List[str],
    has_bg_pill: bool = False,
    preserve_effect_style: bool = False,
) -> List[Dict[str, Any]]:
    """
    Build contiguous, non-overlapping CapCut v193 UTF-16 style runs so **keyword** phrases
    render in high-contrast accent color + bold inside the exact same text layer!
    100% emoji-safe (uses exact UTF-16 code unit offsets).
    """
    import copy as _copy

    total_u16 = _utf16_len(final_text)
    base_clean = _copy.deepcopy(base_style)
    base_clean["range"] = [0, total_u16]
    if not highlight_phrases or not final_text:
        return [base_clean]

    # Locate non-overlapping character spans in final_text (allowing \n inside wrapped phrases)
    char_spans: List[Tuple[int, int]] = []
    cursor = 0
    for phrase in highlight_phrases:
        words = phrase.split()
        if not words:
            continue
        pattern = r"\s+".join(re.escape(w) for w in words)
        m = re.search(pattern, final_text[cursor:])
        if m:
            s_idx = cursor + m.start()
            e_idx = cursor + m.end()
            char_spans.append((s_idx, e_idx))
            cursor = e_idx

    if not char_spans:
        return [base_clean]

    # Convert char spans -> contiguous UTF-16 runs
    runs: List[Dict[str, Any]] = []
    pos_char = 0
    for s_char, e_char in char_spans:
        if s_char > pos_char:
            u_start = _utf16_len(final_text[:pos_char])
            u_end = _utf16_len(final_text[:s_char])
            if u_end > u_start:
                st = _copy.deepcopy(base_clean)
                st["range"] = [u_start, u_end]
                runs.append(st)
        u_hs = _utf16_len(final_text[:s_char])
        u_he = _utf16_len(final_text[:e_char])
        if u_he > u_hs:
            hl = _copy.deepcopy(base_clean)
            hl["range"] = [u_hs, u_he]
            hl["bold"] = True
            if preserve_effect_style and hl.get("effectStyle"):
                # Food Silent white bubble effectStyle: keep bubble shader intact and bump size +8%
                base_sz = float(hl.get("size", 11.0) or 11.0)
                hl["size"] = round(base_sz * 1.08, 1)
            elif has_bg_pill:
                # High-contrast rich crimson-amber on white/cream pill card
                hl.pop("effectStyle", None)
                hl["useLetterColor"] = True
                hl["fill"] = {"content": {"solid": {"color": [0.80, 0.22, 0.08]}}, "render_type": "solid"}
            else:
                # EROS Signature Golden-Yellow keyword highlight (keeps Oswald font, black outline & shadows!)
                hl.pop("effectStyle", None)
                hl["useLetterColor"] = True
                hl["fill"] = {"content": {"solid": {"color": [1.0, 0.88, 0.18]}}, "render_type": "solid"}
                if not hl.get("strokes"):
                    hl["strokes"] = [{"width": 0.08, "mode": 0, "content": {"solid": {"color": [0.0, 0.0, 0.0]}, "render_type": "solid"}}]
            runs.append(hl)
        pos_char = e_char

    if pos_char < len(final_text):
        u_start = _utf16_len(final_text[:pos_char])
        if total_u16 > u_start:
            st = _copy.deepcopy(base_clean)
            st["range"] = [u_start, total_u16]
            runs.append(st)

    return runs or [base_clean]


# ---------------------------------------------------------------------------
# 2. PURE-MATH SAFE MARGIN & ANTI-COLLISION TEXT LAYOUT (RESPECTS AI CLOUD Y)
# ---------------------------------------------------------------------------

def compute_sandwich_layout(
    text_segments: List[Dict[str, Any]],
    video_segments: List[Dict[str, Any]],
    is_portrait: bool,
    mode: str,
    style_profiles_dir: Path,
) -> Dict[str, int]:
    """
    Lightweight cross-platform text layout guard (NO Apple Vision ANE override):
      - Respects 100% of the `y_pos` chosen by AI Cloud from the Y-ruler Contact Sheet.
      - Clamps `y_pos` cleanly inside TikTok/Reels safe margins on 9:16 ([-0.64, +0.72])
        and provides sensible defaults only when `y_pos` is omitted.
      - Anti-Collision Stack Guard: separates two temporally overlapping texts sitting at
        nearly identical `y_pos` (< 0.135 apart) into two crisp stacked rows.
    """
    stats = {"ane_frames_scanned": 0, "sandwiches_placed": 0, "subject_overlaps_avoided": 0}
    if not text_segments or not is_portrait:
        return stats

    for ts in text_segments:
        arch = str(ts.get("archetype") or ts.get("style") or "").lower()
        default_y = -0.60 if arch in ("emphasis_caption", "food_review_note") else 0.62
        raw_y = ts.get("y_pos")
        cur_y = float(raw_y) if raw_y is not None else default_y
        ts["y_pos"] = round(max(-0.64, min(0.72, cur_y)), 3)

    # Anti-Collision Stack Guard — NEVER let two temporally overlapping texts sit at the same y_pos!
    n_ts = len(text_segments)
    for i in range(n_ts):
        s_i = int(text_segments[i].get("start_ms", 0))
        e_i = s_i + int(text_segments[i].get("duration_ms", 2000))
        y_i = float(text_segments[i].get("y_pos", 0.0))
        for j in range(i + 1, n_ts):
            s_j = int(text_segments[j].get("start_ms", 0))
            e_j = s_j + int(text_segments[j].get("duration_ms", 2000))
            if min(e_i, e_j) - max(s_i, s_j) <= 150:
                continue
            y_j = float(text_segments[j].get("y_pos", 0.0))
            if abs(y_i - y_j) < 0.135:
                if y_i <= 0.0:
                    text_segments[i]["y_pos"] = -0.47
                    text_segments[j]["y_pos"] = -0.62
                    y_i = -0.47
                else:
                    text_segments[i]["y_pos"] = 0.71
                    text_segments[j]["y_pos"] = 0.56
                    y_i = 0.71
                stats["subject_overlaps_avoided"] += 1

    return stats


# ---------------------------------------------------------------------------
# 3. EDITOR-GRADE TIMING, CUT-SNAPPING, TRANSITION DISCIPLINE & STATIC ZOOM
# ---------------------------------------------------------------------------

def apply_editor_polish(
    video_segments: List[Dict[str, Any]],
    text_segments: List[Dict[str, Any]],
    mode: str = "food_silent",
) -> Dict[str, Any]:
    """
    Lightweight physical bounds guard ONLY — respects 100% of AI Cloud's transitions, text wording,
    and timing! Never deletes transitions, never splits AI text, and never chops durations early.
    """
    polish_stats = {
        "reading_extended": 0,
        "snapped_to_cuts": 0,
        "transitions_thinned": 0,
        "transitions_kept": 0,
    }

    total_vid_ms = 0
    for seg in video_segments:
        st = int(seg.get("timeline_start_ms", 0))
        in_ms = int(seg.get("in_ms", 0))
        out_ms = int(seg.get("out_ms", in_ms + 1500))
        spd = max(0.25, float(seg.get("speed", 1.0) or 1.0))
        dur = int(round(max(100, out_ms - in_ms) / spd))
        total_vid_ms = max(total_vid_ms, st + dur)
        tr_name = str(seg.get("transition") or "").lower().strip()
        if tr_name and tr_name not in ("none", "null"):
            polish_stats["transitions_kept"] += 1

    # Physical timeline bounds guard ONLY (keep AI Cloud's exact start_ms & duration_ms intact)
    for ts in text_segments:
        txt = str(ts.get("text") or "").strip()
        if not txt:
            continue
        st = max(0, int(ts.get("start_ms") if ts.get("start_ms") is not None else ts.get("timeline_start_ms", 0)))
        dur = max(600, int(ts.get("duration_ms") or 2400))
        if total_vid_ms > 0:
            if st >= total_vid_ms:
                st = max(0, total_vid_ms - 1000)
            if st + dur > total_vid_ms:
                dur = max(600, total_vid_ms - st)
        ts["start_ms"] = st
        ts["duration_ms"] = dur

    return polish_stats


def build_subtle_zoom_keyframes(target_dur_us: int, start_scale: float = 1.0, end_scale: float = 1.05) -> List[Dict[str, Any]]:
    """
    Build native CapCut macOS v193 linear scale keyframes (KFTypeScaleX + KFTypeScaleY)
    matching exact schema verified from real user project 1125/draft_info.json.
    """
    return build_cinematic_motion_keyframes(
        target_dur_us=target_dur_us,
        motion_feel="slow_push_in" if end_scale >= start_scale else "slow_pull_out",
        base_scale=min(start_scale, end_scale),
        zoom_delta=abs(end_scale - start_scale),
    )[0]


def build_cinematic_motion_keyframes(
    target_dur_us: int,
    motion_feel: str,
    base_scale: float = 1.0,
    zoom_delta: float = 0.12,
    source_start_us: int = 0,
    source_dur_us: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], float, Tuple[float, float]]:
    """
    Build verified CapCut macOS v193 native camera movement keyframes (verified from user project 1125):
      - CRITICAL: CapCut v193 stores `time_offset` in SOURCE_TIMERANGE space
        (`source_start_us` -> `source_start_us + source_dur_us - 33_333`), NOT `0 -> target_dur_us`!
      - Always emit paired `KFTypePositionX` + `KFTypePositionY` for pan/tilt and
        `KFTypeScaleX` + `KFTypeScaleY` for zoom so CapCut never drops the 2nd keyframe on open.
      - `slow_push_in` / `slow_pull_out`: smooth 12% zoom (1.00 -> 1.12)
      - `pan_left` / `pan_right`: safe 1.18x scale + smooth ±0.082 horizontal glide (zero black borders)
      - `tilt_up` / `tilt_down`: safe 1.18x scale + smooth ±0.082 vertical glide (zero black borders)
    Returns: (common_keyframes_list, effective_clip_scale, (init_tx, init_ty)).
    """
    eff_dur = int(source_dur_us) if (source_dur_us and source_dur_us > 0) else int(target_dur_us)
    t0 = max(0, int(source_start_us))
    # Place 2nd keyframe 1 frame (~33.3ms) before clip end so CapCut never trims/drops it on load
    t1 = max(t0 + 100_000, t0 + max(100_000, eff_dur - 33_333))

    def _kf_track(prop_type: str, v_start: float, v_end: float) -> Dict[str, Any]:
        return {
            "id": str(uuid.uuid4()).upper(),
            "material_id": "",
            "property_type": prop_type,
            "keyframe_list": [
                {
                    "id": str(uuid.uuid4()).upper(),
                    "curveType": "Line",
                    "time_offset": t0,
                    "left_control": {"x": 0.0, "y": 0.0},
                    "right_control": {"x": 0.0, "y": 0.0},
                    "values": [round(float(v_start), 4)],
                    "string_value": "",
                    "graphID": "",
                },
                {
                    "id": str(uuid.uuid4()).upper(),
                    "curveType": "Line",
                    "time_offset": t1,
                    "left_control": {"x": 0.0, "y": 0.0},
                    "right_control": {"x": 0.0, "y": 0.0},
                    "values": [round(float(v_end), 4)],
                    "string_value": "",
                    "graphID": "",
                },
            ],
        }

    mf = (motion_feel or "").lower().strip()
    sc = max(1.0, float(base_scale or 1.0))
    if mf == "slow_push_in":
        hi = round(sc + zoom_delta, 4)
        return [_kf_track("KFTypeScaleX", sc, hi), _kf_track("KFTypeScaleY", sc, hi)], sc, (0.0, 0.0)
    if mf == "slow_pull_out":
        hi = round(sc + zoom_delta, 4)
        return [_kf_track("KFTypeScaleX", hi, sc), _kf_track("KFTypeScaleY", hi, sc)], hi, (0.0, 0.0)
    if mf in ("pan_left", "pan_right"):
        # Safe 1.18x zoom gives ±0.18 travel room; ±0.082 is clearly visible yet keeps zero black edges!
        pan_sc = max(sc, 1.18)
        travel = min(0.085, max(0.055, (pan_sc - 1.0) * 0.45))
        x0, x1 = (travel, -travel) if mf == "pan_left" else (-travel, travel)
        return [
            _kf_track("KFTypePositionX", x0, x1),
            _kf_track("KFTypePositionY", 0.0, 0.0),
        ], round(pan_sc, 3), (round(x0, 4), 0.0)
    if mf in ("tilt_up", "tilt_down"):
        tilt_sc = max(sc, 1.18)
        travel = min(0.085, max(0.055, (tilt_sc - 1.0) * 0.45))
        y0, y1 = (-travel, travel) if mf == "tilt_up" else (travel, -travel)
        return [
            _kf_track("KFTypePositionX", 0.0, 0.0),
            _kf_track("KFTypePositionY", y0, y1),
        ], round(tilt_sc, 3), (0.0, round(y0, 4))
    return [], sc, (0.0, 0.0)


def apply_3layer_sound_design(
    video_segments: List[Dict[str, Any]],
    text_segments: List[Dict[str, Any]],
    sfx_events: List[Dict[str, Any]],
    mode: str = "review",
) -> List[Dict[str, Any]]:
    """
    3-Layer Sound Design Engine (for Review / Recap / Vlog; respects food_silent empty-SFX policy):
      Layer 1 (Transition Whoosh/Snap): Subtle -12dB (vol 0.35) accent on dynamic transitions (pull_in/zoom_slide/slide).
      Layer 2 (Text Pop Spacing): Prevents rapid SFX spam (< 1400ms apart) and balances volume (0.55..0.72).
      Layer 3 (Hook Reveal): Ensures opening hook has a clean subtle accent if none exists.
    """
    if mode == "food_silent" and not sfx_events:
        return []

    events: List[Dict[str, Any]] = [dict(ev) for ev in sfx_events]

    def _has_sfx_near(t_ms: int, window_ms: int = 350) -> bool:
        for ev in events:
            raw_t = ev.get("start_ms") if ev.get("start_ms") is not None else ev.get("timeline_start_ms", ev.get("time_ms", 0))
            if abs(int(raw_t or 0) - t_ms) <= window_ms:
                return True
        return False

    # Layer 1: Collect real CapCut transition cuts and center transition SFX (swish/whoosh) right on t_cut!
    # Text-coupled SFX (_coupled=True) are NEVER shifted.
    _TRANSITION_SFX_TYPES = {"swish", "whoosh", "swoosh", "transition_sfx"}
    transition_cuts: List[int] = []
    for seg in video_segments:
        if not seg.get("_transition_applied"):
            continue
        tr = str(seg.get("transition") or "").lower().strip()
        st = int(seg.get("timeline_start_ms", 0))
        if tr and tr not in ("none", "null") and st > 0:
            transition_cuts.append(st)

    # Snap explicit AI transition SFX (not coupled to text) within +-450ms of a real transition cut to exact t_cut
    for ev in events:
        if ev.get("_coupled"):
            continue
        sfx_t = str(ev.get("sfx_type") or "").lower().strip()
        if sfx_t not in _TRANSITION_SFX_TYPES:
            continue
        raw_t = ev.get("start_ms") if ev.get("start_ms") is not None else ev.get("timeline_start_ms", ev.get("time_ms", 0))
        t_val = int(raw_t or 0)
        nearest = min(transition_cuts, key=lambda c: abs(c - t_val), default=None)
        if nearest is not None and abs(nearest - t_val) <= 450:
            ev["start_ms"] = nearest
            ev["_center_on_cut"] = True

    # Auto-add subtle centered Swish ONLY when a dynamic CapCut transition was applied & AI didn't place one
    for seg in video_segments:
        if not seg.get("_transition_applied"):
            continue
        tr = str(seg.get("transition") or "").lower().strip()
        if tr and tr not in ("none", "null", "mix", "black_fade", "fade_wipe", "glide_fade"):
            st = int(seg.get("timeline_start_ms", 0))
            if st > 0 and not _has_sfx_near(st, window_ms=450):
                events.append({"sfx_type": "swish", "start_ms": st, "volume": 0.28, "_center_on_cut": True})

    # Layer 2: Sort cleanly & preserve EVERY explicit AI Cloud SFX without silently dropping or crushing volume!
    def _ev_time(e: Dict[str, Any]) -> int:
        raw = e.get("start_ms") if e.get("start_ms") is not None else e.get("timeline_start_ms", e.get("time_ms", 0))
        return int(raw or 0)

    events.sort(key=_ev_time)
    cleaned: List[Dict[str, Any]] = []
    for ev in events:
        t = _ev_time(ev)
        vol = float(ev.get("volume", 0.45) or 0.45)
        ev["start_ms"] = max(0, t)
        ev["volume"] = round(max(0.10, min(1.0, vol)), 2)
        cleaned.append(ev)
    return cleaned


# ---------------------------------------------------------------------------
# 3B. WORD-LEVEL SEMANTIC TEXT & MOTION AUTO-SYNC (FORCED ALIGNER)
# ---------------------------------------------------------------------------

_SYNC_STOPWORDS = {
    "thì", "là", "mà", "nhưng", "nên", "của", "và", "với", "cho", "để", "về",
    "mình", "tôi", "bạn", "các", "anh", "em", "này", "đó", "đang", "có", "cũng",
    "rất", "đều", "lại", "rồi", "sẽ", "đã", "cái", "nó", "nhé", "nhá", "không",
    "hay", "hoặc", "từ", "khi", "vì", "bởi", "được", "hơn", "nhất",
}


def _norm_sync_tokens(text: str) -> List[str]:
    clean = re.sub(r"\*\*", "", text or "")
    clean = re.sub(r"[^\w\s]", " ", clean.lower())
    return [w for w in clean.split() if len(w) >= 2 and w not in _SYNC_STOPWORDS]


def _load_word_timelines_for_videos(video_segments: List[Dict[str, Any]]) -> Dict[str, List[Tuple[int, int, str]]]:
    """
    Auto-load word-level timestamps [[start_ms, end_ms, word], ...] from Analysis_Cache/analysis_*.json
    next to the A-Roll footage files. Returns {file_path: [(src_start_ms, src_end_ms, lower_word), ...]}.
    """
    cache_dirs = set()
    for seg in video_segments:
        fp = seg.get("file_path")
        if fp:
            p = Path(fp).parent / "Analysis_Cache"
            if p.exists():
                cache_dirs.add(p)

    by_file: Dict[str, List[Tuple[int, int, str]]] = {}
    for cdir in cache_dirs:
        for cf in sorted(cdir.glob("analysis_*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                data = json.loads(cf.read_text(encoding="utf-8"))
            except Exception:
                continue
            for clip in data.get("clips") or []:
                fpath = clip.get("file_path") or (clip.get("metadata") or {}).get("path")
                if not fpath or fpath in by_file:
                    continue
                wlist: List[Tuple[int, int, str]] = []
                for s in clip.get("speech_segments") or []:
                    raw_w = s.get("words") or []
                    if raw_w:
                        for item in raw_w:
                            if isinstance(item, list) and len(item) >= 3:
                                wlist.append((int(item[0]), int(item[1]), str(item[2]).lower().strip()))
                    else:
                        # Fallback linear word interpolation if cache predates word-level export
                        toks = str(s.get("text") or "").split()
                        if toks:
                            s0, s1 = int(s.get("start_ms", 0)), int(s.get("end_ms", 0))
                            step = max(1, (s1 - s0) / len(toks))
                            for ti, tok in enumerate(toks):
                                ws = int(round(s0 + ti * step))
                                we = int(round(ws + step))
                                wlist.append((ws, we, tok.lower().strip()))
                if wlist:
                    by_file[fpath] = wlist
    return by_file


def sync_overlays_to_speech_words(
    video_segments: List[Dict[str, Any]],
    text_segments: List[Dict[str, Any]],
    motion_overlays: Optional[List[Dict[str, Any]]] = None,
    sfx_events: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, int]:
    """
    Snap text callouts and motion overlays to the EXACT millisecond the speaker utters
    the matching keyword (using Qwen3-ForcedAligner word timestamps mapped through A-Roll cuts):
    - Confines search strictly to the SAME A-Roll cut containing `approx_ms` (±400ms margin) so a caption
      is NEVER pulled backward into a previous A-Roll clip!
    - Co-shifts any paired `sfx_events` within ±350ms of the original timestamp so sound & text
      NEVER drift apart ("sound đi trước, chữ theo sau")!
    """
    stats = {"text_word_synced": 0, "motion_word_synced": 0, "sfx_co_shifted": 0}
    word_map = _load_word_timelines_for_videos(video_segments)
    if not word_map:
        return stats

    # Project source words onto the edited timeline AND record each A-Roll clip's timeline bounds
    timeline_words: List[Tuple[int, int, str]] = []
    aroll_bounds: List[Tuple[int, int]] = []
    for seg in video_segments:
        if seg.get("track", "a_roll") == "b_roll":
            continue
        fp = seg.get("file_path", "")
        in_ms = int(seg.get("in_ms", 0))
        out_ms = int(seg.get("out_ms", 0))
        tl_start = int(seg.get("timeline_start_ms", 0))
        spd = max(0.25, float(seg.get("speed", 1.0) or 1.0))
        tl_end = tl_start + int(round(max(0, out_ms - in_ms) / spd))
        aroll_bounds.append((tl_start, tl_end))

        src_words = word_map.get(fp)
        if not src_words:
            continue
        for ws, we, wtxt in src_words:
            if we <= in_ms or ws >= out_ms:
                continue
            clipped_s = max(in_ms, ws)
            clipped_e = min(out_ms, we)
            tl_s = tl_start + int(round((clipped_s - in_ms) / spd))
            tl_e = tl_start + int(round((clipped_e - in_ms) / spd))
            clean_w = re.sub(r"[^\w]", "", wtxt)
            if clean_w:
                timeline_words.append((tl_s, tl_e, clean_w))

    if not timeline_words:
        return stats
    timeline_words.sort(key=lambda x: x[0])

    # Track already-shifted SFX indices so each SFX only follows its primary paired overlay once
    shifted_sfx_indices = set()

    def _co_shift_paired_sfx(old_ms: int, new_ms: int) -> None:
        if not sfx_events or old_ms == new_ms:
            return
        delta = new_ms - old_ms
        for si, ev in enumerate(sfx_events):
            if si in shifted_sfx_indices:
                continue
            raw_t = ev.get("start_ms") if ev.get("start_ms") is not None else ev.get("timeline_start_ms", ev.get("time_ms", 0))
            st_sfx = int(raw_t or 0)
            if abs(st_sfx - old_ms) <= 350:
                ev["start_ms"] = max(0, st_sfx + delta)
                shifted_sfx_indices.add(si)
                stats["sfx_co_shifted"] += 1

    def _clip_window_for(approx_ms: int) -> Tuple[int, int]:
        # Strictly confine word search to the A-Roll cut containing `approx_ms` (±400ms tolerance)
        for b0, b1 in aroll_bounds:
            if b0 - 300 <= approx_ms <= b1 + 300:
                return max(0, b0 - 400), b1 + 400
        return max(0, approx_ms - 3000), approx_ms + 3000

    def _find_best_match_ms(query_text: str, approx_ms: int) -> Optional[int]:
        q_tokens = _norm_sync_tokens(query_text)
        if not q_tokens:
            return None
        # Keep opening hook at ~0ms if Gemini placed it at the very start
        if approx_ms <= 600:
            return None

        lo, hi = _clip_window_for(approx_ms)
        cand_indices = [idx for idx, w in enumerate(timeline_words) if lo <= w[0] <= hi]
        if not cand_indices:
            return None

        best_score = 0.0
        best_ms: Optional[int] = None
        best_dist = 10**9
        q_set = set(q_tokens)
        span_len = max(3, len(q_tokens) + 3)

        for ci in cand_indices:
            w_slice = timeline_words[ci : min(len(timeline_words), ci + span_len)]
            s_words = [x[2] for x in w_slice]
            matched_positions: List[int] = []
            for qt in q_set:
                for pi, sw in enumerate(s_words):
                    if sw == qt or (len(qt) >= 4 and (qt in sw or sw in qt)):
                        matched_positions.append(pi)
                        break
            if not matched_positions:
                continue
            # Require at least 2 matched tokens when query has >= 3 tokens (prevents single-word false pulls!)
            if len(q_set) >= 3 and len(matched_positions) < 2:
                continue
            score = len(matched_positions) / max(1, len(q_set))
            if 0 in matched_positions:
                score += 0.20
            cand_ms = w_slice[min(matched_positions)][0]
            dist = abs(cand_ms - approx_ms)
            if score > best_score + 0.01 or (abs(score - best_score) <= 0.01 and dist < best_dist):
                best_score = score
                best_ms = cand_ms
                best_dist = dist

        if best_ms is not None and best_score >= 0.65 and abs(best_ms - approx_ms) >= 160:
            return max(0, best_ms - 100)
        return None

    for t in text_segments:
        approx = int(t.get("start_ms", 0))
        synced = _find_best_match_ms(str(t.get("text") or ""), approx)
        if synced is not None:
            _co_shift_paired_sfx(approx, synced)
            t["start_ms"] = synced
            t["_word_synced"] = True
            stats["text_word_synced"] += 1

    if motion_overlays:
        for m in motion_overlays:
            approx = int(m.get("start_ms", 0))
            q = " ".join([
                str(m.get("sync_keyword") or ""),
                str(m.get("title") or ""),
                str(m.get("left_title") or ""),
                str(m.get("right_title") or ""),
            ])
            synced = _find_best_match_ms(q, approx)
            if synced is not None:
                _co_shift_paired_sfx(approx, synced)
                m["start_ms"] = synced
                stats["motion_word_synced"] += 1

    return stats


# ---------------------------------------------------------------------------
# 4. PRE-EXPORT QUALITY CONTROL SUMMARY
# ---------------------------------------------------------------------------

def build_qc_summary(
    text_count: int,
    wrapped_count: int,
    sandwich_stats: Dict[str, int],
    polish_stats: Dict[str, Any],
    zoom_clips_count: int,
    sync_stats: Optional[Dict[str, int]] = None,
    motion_count: int = 0,
) -> str:
    parts = [f"✓ {text_count} lớp chữ cân khung"]
    if sync_stats and sync_stats.get("text_word_synced", 0) > 0:
        parts.append(f"{sync_stats['text_word_synced']} chữ khớp đúng nhịp thoại")
    if motion_count > 0:
        parts.append(f"{motion_count} đồ họa động (Alpha)")
    if sandwich_stats.get("sandwiches_placed", 0) > 0:
        parts.append(f"{sandwich_stats['sandwiches_placed']} cụm chữ né chủ thể")
    if polish_stats.get("transitions_kept", 0) > 0:
        parts.append(f"{polish_stats['transitions_kept']} chuyển cảnh chọn lọc")
    if zoom_clips_count > 0:
        parts.append(f"{zoom_clips_count} cảnh zoom mượt")
    return " · ".join(parts)
