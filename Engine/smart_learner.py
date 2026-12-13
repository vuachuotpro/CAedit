#!/usr/bin/env python3
"""
smart_learner.py - Unified 3-in-1 Auto-Learning Orchestrator behind the single 'Learn' button:
  1. CapCut Sample Drafts -> Exact Text Style, Color, Effect, Animation, Transition & Copywriting Voice DNA.
  2. Downloaded Reference Videos (.mp4/.mov, no JSON) -> Reverse-Engineered Blueprint (Scene Pacing,
     Shot Grammar, On-Screen Text Style, Hook Copywriting DNA, BPM/Audio) via OpenCV + Qwen2.5-VL-7B + Librosa.
  3. User-Edited EROS Drafts -> Diff-Based Edit Memory (learns preferred cut lengths, text Y positions,
     and font sizes from manual CapCut tweaks) saved into Workspace/Style_Profiles/eros_edit_memory.json.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from audio_vad import extract_beat_grid
from media_inspector import VIDEO_EXTENSIONS, find_binary, inspect_media
from text_style_learner import _load_plain_capcut_json, learn_text_dna_from_projects
from vision_inmemory import (
    _build_contact_sheet_in_memory,
    _select_representative_keyframes,
    extract_frames_in_memory,
)

try:
    import mlx_vlm  # type: ignore
    from mlx_vlm.prompt_utils import apply_chat_template  # type: ignore
except ImportError:
    mlx_vlm = None
    apply_chat_template = None

from vision_inmemory import VLM_MODEL_REPO


def _detect_scene_cuts_ffmpeg(video_path: str, duration_ms: int, threshold: float = 0.28) -> List[int]:
    """Detect shot cut timestamps (ms) directly in RAM via FFmpeg scdet/select filter."""
    ffmpeg_bin = find_binary("ffmpeg")
    if not ffmpeg_bin:
        return [0, duration_ms]
    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-i", video_path,
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=35, check=False)
        pts = [0]
        for m in re.finditer(r"pts_time:([0-9]+\.?[0-9]*)", proc.stderr or ""):
            t_ms = int(round(float(m.group(1)) * 1000))
            if t_ms - pts[-1] >= 450 and t_ms < duration_ms - 300:
                pts.append(t_ms)
        pts.append(duration_ms)
        return pts
    except Exception:
        return [0, duration_ms]


def _reverse_engineer_video_vlm(video_path: str, duration_ms: int, is_portrait: bool) -> Dict[str, Any]:
    """Use Qwen2.5-VL-7B on an HD Contact Sheet of the reference video to extract Shot Grammar, Hook & Text Style."""
    w, h = (270, 480) if is_portrait else (480, 270)
    frames, ts_ms = extract_frames_in_memory(video_path, duration_ms, width=w, height=h, max_frames=24)
    if not frames:
        return {"shot_grammar": [], "text_style_notes": "", "hook_pattern": "", "copywriting_tone": ""}

    keyframes = _select_representative_keyframes(frames, ts_ms, max_keyframes=8)
    sheet = _build_contact_sheet_in_memory(keyframes, is_portrait=is_portrait)
    if sheet is None or mlx_vlm is None or apply_chat_template is None:
        return {"shot_grammar": [], "text_style_notes": "Local VLM unavailable", "hook_pattern": "", "copywriting_tone": ""}

    ts_list = ", ".join(f"[{t // 60000:02d}:{(t // 1000) % 60:02d}]" for t, _ in keyframes)
    prompt = (
        f"This grid shows sequential frames from a viral reference video ({ts_list}). "
        "Reverse-engineer its editing blueprint concisely in 4 labeled sections:\n"
        "SHOT_ARC: <sequence of shot types WIDE/MEDIUM/CLOSEUP and subjects across timestamps>\n"
        "HOOK_STYLE: <how the first 3 seconds hook viewers visually and with on-screen text>\n"
        "TEXT_DESIGN: <exact text placement (top/mid/bottom), colors, background pill/box style, and line length>\n"
        "COPYWRITING_TONE: <exact writing voice/style of on-screen captions, with 1-2 example phrases visible>"
    )
    try:
        from platform_compat import resolve_local_hf_model
        vlm_target, is_local = resolve_local_hf_model(VLM_MODEL_REPO)
        print(f"[LearnVideo] Analyzing reference video with {VLM_MODEL_REPO} ({'local cache - offline' if is_local else 'downloading from HF'})...", flush=True)
        model, processor = mlx_vlm.load(vlm_target)
        config = mlx_vlm.utils.load_config(vlm_target)
        try:
            formatted = apply_chat_template(processor, config, prompt, num_images=1, enable_thinking=False)
        except TypeError:
            formatted = apply_chat_template(processor, config, prompt, num_images=1)
        out = mlx_vlm.generate(model, processor, formatted, [sheet], max_tokens=320, repetition_penalty=1.12, verbose=False)
        raw = out.text if hasattr(out, "text") else str(out)
        if "</think>" in raw:
            raw = raw.split("</think>", 1)[-1].strip()
        raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        parsed = {"raw_analysis": raw.strip(), "shot_arc": "", "hook_style": "", "text_design": "", "copywriting_tone": ""}
        for line in raw.splitlines():
            s = line.strip()
            for key, prefix in (
                ("shot_arc", "SHOT_ARC:"),
                ("hook_style", "HOOK_STYLE:"),
                ("text_design", "TEXT_DESIGN:"),
                ("copywriting_tone", "COPYWRITING_TONE:"),
            ):
                if s.upper().startswith(prefix):
                    parsed[key] = s.split(":", 1)[1].strip()
        return parsed
    except Exception as exc:
        print(f"[WARN] Video reference VLM analysis skipped: {exc}", flush=True)
        return {"shot_arc": "", "hook_style": "", "text_design": "", "copywriting_tone": ""}


def learn_from_reference_videos(video_paths: List[Path], mode: str, out_path: Path) -> Dict[str, Any]:
    """Reverse-engineer one or more downloaded .mp4/.mov reference videos into a reusable Style Blueprint."""
    existing = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {"mode": mode, "references": []}
    refs: List[Dict[str, Any]] = [r for r in existing.get("references", []) if isinstance(r, dict)]

    for vp in video_paths:
        meta = inspect_media(vp)
        print(f"[LearnVideo] Reverse-engineering '{vp.name}' ({meta.width}x{meta.height}, {meta.duration_ms/1000:.1f}s)...", flush=True)
        cuts = _detect_scene_cuts_ffmpeg(meta.path, meta.duration_ms)
        shot_durs = [round((cuts[i + 1] - cuts[i]) / 1000.0, 2) for i in range(len(cuts) - 1) if cuts[i + 1] > cuts[i]]
        avg_cut = round(sum(shot_durs) / max(1, len(shot_durs)), 2)
        hook_cut = shot_durs[0] if shot_durs else 2.0
        beat_info = extract_beat_grid(meta.path, meta.duration_ms) if meta.has_audio else {}
        vlm_bp = _reverse_engineer_video_vlm(meta.path, meta.duration_ms, is_portrait=(meta.orientation == "portrait"))

        entry = {
            "source_video": vp.name,
            "aspect": "9:16" if meta.orientation == "portrait" else "16:9",
            "duration_sec": round(meta.duration_ms / 1000.0, 2),
            "detected_cuts_count": len(shot_durs),
            "avg_cut_seconds": avg_cut,
            "hook_first_cut_seconds": hook_cut,
            "bpm": beat_info.get("bpm"),
            "blueprint": vlm_bp,
        }
        # Replace if same filename re-learned, keep last 5 references max to stay compact
        refs = [r for r in refs if r.get("source_video") != vp.name]
        refs.append(entry)
        refs = refs[-5:]
        print(f"[LearnVideo]   -> {len(shot_durs)} cuts (avg {avg_cut}s/shot, hook {hook_cut}s) | BPM={beat_info.get('bpm')}", flush=True)

    payload = {
        "mode": mode,
        "reference_count": len(refs),
        "avg_cut_seconds": round(sum(r["avg_cut_seconds"] for r in refs) / max(1, len(refs)), 2),
        "references": refs,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[OK] Saved Video Reference Blueprint -> {out_path.name}", flush=True)
    return payload


def _extract_draft_metrics(draft_info: Dict[str, Any]) -> Dict[str, Any]:
    """Summarize pacing, B-Roll durations, and text layout metrics from a CapCut draft_info.json."""
    aroll_durs, broll_durs, text_ys, text_sizes = [], [], [], []
    mats = draft_info.get("materials", {})
    texts_by_id = {x["id"]: x for x in mats.get("texts", [])}

    vtracks = [t for t in draft_info.get("tracks", []) if t.get("type") == "video" and t.get("segments")]
    if vtracks:
        for s in vtracks[0]["segments"]:
            d = int((s.get("target_timerange") or {}).get("duration", 0)) / 1_000_000.0
            if 0.2 <= d <= 30.0:
                aroll_durs.append(d)
        for tr in vtracks[1:]:
            for s in tr["segments"]:
                d = int((s.get("target_timerange") or {}).get("duration", 0)) / 1_000_000.0
                if 0.2 <= d <= 30.0:
                    broll_durs.append(d)

    per_text_items: List[Dict[str, Any]] = []
    for tr in draft_info.get("tracks", []):
        if tr.get("type") == "text":
            for s in tr.get("segments", []):
                trf = (s.get("clip") or {}).get("transform") or {}
                y_val = round(float(trf["y"]), 3) if "y" in trf else None
                if y_val is not None:
                    text_ys.append(y_val)
                tm = texts_by_id.get(s.get("material_id"))
                if tm:
                    try:
                        co = json.loads(tm.get("content", "{}"))
                        txt = str(co.get("text") or "").strip()
                        sz = (co.get("styles") or [{}])[0].get("size")
                        if sz:
                            text_sizes.append(float(sz))
                        has_bg = bool(tm.get("background_color")) and int(tm.get("background_style", 0) or 0) > 0
                        # Infer archetype for diff-based layout learning
                        low = txt.lower()
                        start_ms = int((s.get("target_timerange") or {}).get("start", 0)) // 1000
                        if any(tok in low for tok in ("📍", "⏰", "chi nhánh")):
                            arch_guess = "food_location_card"
                        elif start_ms <= 1500:
                            arch_guess = "food_hook"
                        elif (re.search(r"\b\d{2,3}\s*k\b", low) or "menu" in low) and len(txt) <= 45 and not has_bg:
                            arch_guess = "food_dish_price"
                        elif has_bg:
                            arch_guess = "food_callout_pill"
                        else:
                            arch_guess = "food_review_note"
                        per_text_items.append({
                            "start_ms": start_ms,
                            "arch": arch_guess,
                            "y": y_val,
                            "size": float(sz) if sz else None,
                            "lines": len(txt.splitlines()),
                        })
                    except Exception:
                        pass

    return {
        "aroll_avg_sec": round(sum(aroll_durs) / len(aroll_durs), 2) if aroll_durs else None,
        "broll_avg_sec": round(sum(broll_durs) / len(broll_durs), 2) if broll_durs else None,
        "text_avg_y": round(sum(text_ys) / len(text_ys), 3) if text_ys else None,
        "text_avg_size": round(sum(text_sizes) / len(text_sizes), 1) if text_sizes else None,
        "text_count": len(text_ys),
        "per_text_items": per_text_items,
    }


def learn_from_edited_eros_draft(
    edited_dir: Path,
    origin_snapshot_path: Path,
    mode: str,
    memory_path: Path,
) -> Optional[Dict[str, Any]]:
    """Diff user's manually edited EROS CapCut draft against its original generated snapshot to accumulate preferences."""
    edited_info, _ = _load_plain_capcut_json(edited_dir)
    if not edited_info or not origin_snapshot_path.exists():
        return None
    origin_info = json.loads(origin_snapshot_path.read_text(encoding="utf-8"))
    orig_m = _extract_draft_metrics(origin_info)
    edit_m = _extract_draft_metrics(edited_info)

    mem = json.loads(memory_path.read_text(encoding="utf-8")) if memory_path.exists() else {"sessions": [], "by_mode": {}}
    by_mode = mem.setdefault("by_mode", {})
    m_entry = by_mode.setdefault(mode, {"samples": 0, "preferred_broll_sec": None, "preferred_aroll_sec": None, "preferred_text_y": None, "preferred_text_size": None, "notes": []})

    n = int(m_entry.get("samples", 0))
    def _blend(old_val: Optional[float], new_val: Optional[float]) -> Optional[float]:
        if new_val is None:
            return old_val
        if old_val is None or n == 0:
            return round(new_val, 3)
        return round((old_val * n + new_val) / (n + 1), 3)

    m_entry["preferred_aroll_sec"] = _blend(m_entry.get("preferred_aroll_sec"), edit_m["aroll_avg_sec"])
    m_entry["preferred_broll_sec"] = _blend(m_entry.get("preferred_broll_sec"), edit_m["broll_avg_sec"])
    m_entry["preferred_text_y"] = _blend(m_entry.get("preferred_text_y"), edit_m["text_avg_y"])
    m_entry["preferred_text_size"] = _blend(m_entry.get("preferred_text_size"), edit_m["text_avg_size"])
    m_entry["samples"] = n + 1

    diff_notes = []
    if orig_m["broll_avg_sec"] and edit_m["broll_avg_sec"]:
        delta = round(edit_m["broll_avg_sec"] - orig_m["broll_avg_sec"], 2)
        if abs(delta) >= 0.2:
            diff_notes.append(f"User prefers B-Roll cuts around {edit_m['broll_avg_sec']}s (adjusted {delta:+.2f}s)")
    if orig_m["text_avg_size"] and edit_m["text_avg_size"] and abs(edit_m["text_avg_size"] - orig_m["text_avg_size"]) >= 0.8:
        diff_notes.append(f"User adjusted font_size to ~{edit_m['text_avg_size']}")
    if orig_m["text_avg_y"] is not None and edit_m["text_avg_y"] is not None and abs(edit_m["text_avg_y"] - orig_m["text_avg_y"]) >= 0.05:
        diff_notes.append(f"User prefers text y_pos around {edit_m['text_avg_y']}")

    # Learn per-archetype Y-position preferences from manual CapCut drags (e.g. moving food_review_note below dish)
    arch_y_prefs: Dict[str, float] = dict(m_entry.get("archetype_y_prefs") or {})
    orig_items = orig_m.get("per_text_items") or []
    edit_items = edit_m.get("per_text_items") or []
    for ed in edit_items:
        if ed.get("y") is None:
            continue
        # Match nearest origin text by start_ms + archetype
        matched = [o for o in orig_items if o.get("arch") == ed.get("arch") and abs(o.get("start_ms", 0) - ed.get("start_ms", 0)) <= 1200]
        if matched and matched[0].get("y") is not None:
            dy = float(ed["y"]) - float(matched[0]["y"])
            if abs(dy) >= 0.08:
                arch_key = str(ed["arch"])
                arch_y_prefs[arch_key] = round(float(ed["y"]), 3)
                diff_notes.append(f"Moved {arch_key} to y={ed['y']} (delta {dy:+.2f})")
    if arch_y_prefs:
        m_entry["archetype_y_prefs"] = arch_y_prefs

    if diff_notes:
        m_entry["notes"] = (m_entry.get("notes", []) + diff_notes)[-6:]

    mem["sessions"] = (mem.get("sessions", []) + [{"project": edited_dir.name, "mode": mode, "edited": edit_m, "diff": diff_notes}])[-20:]
    memory_path.parent.mkdir(parents=True, exist_ok=True)
    memory_path.write_text(json.dumps(mem, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[LearnEdit] Learned from your manual edits in '{edited_dir.name}': {diff_notes or ['Metrics recorded']}", flush=True)
    return mem


def main() -> None:
    parser = argparse.ArgumentParser(description="EROS 3-in-1 Smart Learner (CapCut Drafts + Video Refs + Manual Edit Diffs)")
    parser.add_argument("--mode", choices=["review", "recap", "vlog", "food_silent"], required=True)
    parser.add_argument("--inputs", nargs="+", required=True, help="CapCut draft folders and/or reference video files (.mp4/.mov)")
    parser.add_argument("--profiles-dir", required=True, help="Workspace/Style_Profiles directory")
    args = parser.parse_args()

    profiles_dir = Path(args.profiles_dir)
    snapshots_dir = profiles_dir / ".snapshots"
    memory_path = profiles_dir / "eros_edit_memory.json"

    capcut_dirs: List[Path] = []
    video_files: List[Path] = []
    edited_eros_dirs: List[Tuple[Path, Path]] = []

    for raw in args.inputs:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS:
            video_files.append(p)
        elif p.is_dir():
            capcut_dirs.append(p)
            snap = snapshots_dir / f"{p.name}.origin.json"
            if snap.exists():
                edited_eros_dirs.append((p, snap))

    if capcut_dirs:
        out_dna = profiles_dir / f"learned_text_dna_{args.mode}.json"
        learn_text_dna_from_projects(capcut_dirs, args.mode, out_dna)

    for edited_dir, snap_path in edited_eros_dirs:
        learn_from_edited_eros_draft(edited_dir, snap_path, args.mode, memory_path)

    if video_files:
        out_bp = profiles_dir / f"ref_blueprint_{args.mode}.json"
        learn_from_reference_videos(video_files, args.mode, out_bp)

    if not capcut_dirs and not video_files:
        print("[WARN] No valid CapCut project folders or reference videos selected.", flush=True)


if __name__ == "__main__":
    main()
