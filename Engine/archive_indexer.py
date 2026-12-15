#!/usr/bin/env python3
"""
archive_indexer.py - Scalable Streaming Indexer, Crash-Resume Checkpoint,
Per-Folder Contact Sheets, 30-min VO Chapter Splitter, Semantic Clip Retriever,
and Multi-Chapter Plan Merger for Large Archives (100+ folders / 500GB-2TB+).

Design goals:
  1. Constant RAM footprint: process ONE event subfolder (and max 24 clips/batch) at a time,
     write compact per-folder JSON + contact_sheet.jpg immediately, then gc.collect().
  2. Full Crash-Resume: already-indexed folders with unchanged file list/mtimes are skipped in 0ms.
  3. Context Compression: produces a tiny Master Catalog (vo_chapters + folder_summaries) so
     Antigravity / Claude / Gemini understand the entire 950GB archive without context overflow,
     then retrieve Top-K clips per chapter cluster via `search_archive()` / `build_chapter_bundle()`.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import gc
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from audio_vad import (
    classify_roll_and_vad_with_pcm,
    detect_asmr_peaks,
    detect_silent_action_demos,
    extract_beat_grid,
    unload_asr_models,
)
from media_inspector import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS, inspect_media
from vision_inmemory import (
    VLM_MODEL_REPO,
    prepare_clip_vision_in_memory,
    run_vlm_on_prepared_clip,
    unload_vlm_model,
)

# Trigger Archive Mode automatically when source_dir has >=4 media subfolders OR >80 media files
ARCHIVE_CLIP_THRESHOLD = 80
ARCHIVE_FOLDER_THRESHOLD = 4
MAX_RAM_BATCH_SIZE = 24


def _ascii_norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFD", str(text or "").lower())
    stripped = "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", stripped).strip()


def _tokenize(text: str) -> List[str]:
    norm = _ascii_norm(text)
    return [t for t in norm.split() if len(t) >= 2]


def _slugify(rel_path: str) -> str:
    norm = _ascii_norm(rel_path).replace(" ", "_")
    norm = re.sub(r"_+", "_", norm).strip("_")
    return (norm or "root")[:64]


def group_media_by_folder(source_dir: Path, files: List[Path]) -> Dict[str, List[Path]]:
    """Group media files by their relative event subfolder (excluding Analysis_Cache)."""
    groups: Dict[str, List[Path]] = {}
    for fp in files:
        try:
            rel = fp.relative_to(source_dir)
        except ValueError:
            continue
        if "Analysis_Cache" in rel.parts:
            continue
        folder_key = str(rel.parent).replace("\\", "/")
        if folder_key in ("", "."):
            folder_key = "_root"
        groups.setdefault(folder_key, []).append(fp)
    return dict(sorted(groups.items(), key=lambda kv: kv[0].lower()))


def should_use_archive_mode(source_dir: Path, files: List[Path]) -> Tuple[bool, Dict[str, List[Path]]]:
    groups = group_media_by_folder(source_dir, files)
    non_root_folders = [k for k in groups.keys() if k != "_root"]
    use_archive = (len(files) > ARCHIVE_CLIP_THRESHOLD) or (len(non_root_folders) >= ARCHIVE_FOLDER_THRESHOLD)
    return use_archive, groups


def _file_fingerprint(fp: Path) -> List[Any]:
    try:
        st = fp.stat()
        return [fp.name, int(st.st_size), int(st.st_mtime)]
    except OSError:
        return [fp.name, 0, 0]


def _folder_fingerprint(folder_files: List[Path]) -> List[List[Any]]:
    return [_file_fingerprint(f) for f in sorted(folder_files, key=lambda p: p.name.lower())]


def _compute_archive_ram_budget() -> Tuple[int, int]:
    """
    Return (batch_size, workers) scaled safely to host RAM so 16GB / CPU-only machines
    never overflow memory during 950GB archive indexing.
    """
    from platform_compat import get_system_ram_gb
    ram_gb = get_system_ram_gb()
    cpu_n = os.cpu_count() or 4
    if ram_gb <= 18.0:
        return 4, 2
    if ram_gb <= 28.0:
        return 8, min(4, max(2, cpu_n // 2))
    return 16, (min(4, max(2, cpu_n // 2)) if sys.platform == "win32" else min(6, max(4, cpu_n)))


def _resolve_brief_vo_targets(custom_brief: str, groups: Dict[str, List[Path]]) -> List[Tuple[str, Path]]:
    """
    Parse explicit VO / A-Roll filenames mentioned in `custom_brief` (e.g. 'VO: Recap_2026.wav'
    or 'A-Roll: C0015.MP4') and match them deterministically against the archive tree.
    When matched, Pass 1 transcribes ONLY these designated files so event audio/music never confuses the spine.
    """
    brief = (custom_brief or "").strip()
    if not brief:
        return []

    # Collect explicit filename tokens with known media extensions or quoted/labeled targets
    all_exts = sorted(VIDEO_EXTENSIONS | AUDIO_EXTENSIONS)
    ext_pat = "|".join(re.escape(e.lstrip(".")) for e in all_exts)
    explicit_names: List[str] = []
    for m in re.finditer(rf'["\']?([^\s"\'<>|,;()\[\]]+\.(?:{ext_pat}))["\']?', brief, flags=re.IGNORECASE):
        token = m.group(1).replace("\\", "/").strip()
        if token:
            explicit_names.append(token.lower())

    if not explicit_names:
        return []

    matched: List[Tuple[str, Path]] = []
    seen_paths: Set[str] = set()
    for fkey, flist in groups.items():
        for fp in flist:
            fname_low = fp.name.lower()
            rel_low = f"{fkey}/{fp.name}".replace("\\", "/").lower()
            for target in explicit_names:
                t_base = target.rsplit("/", 1)[-1]
                if fname_low == t_base or rel_low.endswith(target):
                    resolved = str(fp.resolve())
                    if resolved not in seen_paths:
                        seen_paths.add(resolved)
                        matched.append((fkey, fp))
                    break
    return matched


def _extract_folder_date(folder_key: str) -> str:
    """Infer YYYY-MM-DD or YYYY-MM date hint from event folder names (e.g. '2026-03_Dalat', '20260315_Event', 'T03_Tet')."""
    s = str(folder_key or "")
    m_ymd = re.search(r"(20\d{2})[-_.]?([01]\d)[-_.]?([0-3]\d)", s)
    if m_ymd:
        return f"{m_ymd.group(1)}-{m_ymd.group(2)}-{m_ymd.group(3)}"
    m_ym = re.search(r"(20\d{2})[-_.]?([01]\d)(?!\d)", s)
    if m_ym:
        return f"{m_ym.group(1)}-{m_ym.group(2)}"
    m_thang = re.search(r"(?:thang|t)\s*0?([1-9]|1[0-2])\b", _ascii_norm(s))
    if m_thang:
        return f"month-{int(m_thang.group(1)):02d}"
    return ""


def _is_voiceover_candidate(fp: Path, folder_key: str) -> bool:
    ext = fp.suffix.lower()
    if ext in AUDIO_EXTENSIONS:
        return True
    low = (fp.name + " " + folder_key).lower()
    return any(tok in low for tok in ("voiceover", "voice_over", "vo_", "_vo", "aroll", "a_roll", "host", "narration", "thu_am", "doc_thoai"))


def split_transcript_into_chapters(
    vo_clips: List[Dict[str, Any]],
    target_chapter_sec: int = 150,
    min_chapter_sec: int = 75,
) -> List[Dict[str, Any]]:
    """
    Segment long Voiceover / A-Roll transcripts (e.g. 30-min year-in-review VO)
    into clean ~2-3 minute Story Chapters at natural pauses/sentences so AI Agent & AI Chat
    can resolve one cluster at a time without losing global narrative context.
    """
    all_segs: List[Dict[str, Any]] = []
    for c in vo_clips:
        meta = c.get("metadata") or {}
        fn = str(meta.get("filename") or "VO")
        fp = str(meta.get("path") or "")
        for seg in c.get("speech_segments") or []:
            if str(seg.get("take_status", "KEEP")).upper() == "DROP_BAD_TAKE":
                continue
            txt = str(seg.get("text") or "").strip()
            if not txt:
                continue
            all_segs.append({
                "source_file": fn,
                "source_path": fp,
                "start_ms": int(seg.get("start_ms", 0)),
                "end_ms": int(seg.get("end_ms", 0)),
                "text": txt,
            })

    if not all_segs:
        return []

    chapters: List[Dict[str, Any]] = []
    cur_segs: List[Dict[str, Any]] = []
    cur_start = all_segs[0]["start_ms"]
    target_ms = target_chapter_sec * 1000
    min_ms = min_chapter_sec * 1000

    def _flush_chapter(segs: List[Dict[str, Any]], idx: int) -> Dict[str, Any]:
        st_ms = segs[0]["start_ms"]
        en_ms = segs[-1]["end_ms"]
        full_text = " ".join(s["text"] for s in segs)
        toks = _tokenize(full_text)
        freq: Dict[str, int] = {}
        stop = {
            "the", "and", "for", "that", "this", "with", "from", "have", "are", "was", "were",
            "cua", "cho", "voi", "nhung", "cac", "mot", "trong", "nay", "khi", "nhu", "den", "tu",
            "la", "va", "co", "duoc", "khong", "rat", "nhieu", "cung", "minh", "chung", "ta", "nam",
        }
        for t in toks:
            if t not in stop and len(t) >= 3:
                freq[t] = freq.get(t, 0) + 1
        top_kw = [k for k, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:14]]
        return {
            "chapter_id": f"ch_{idx:02d}",
            "index": idx,
            "source_file": segs[0]["source_file"],
            "source_path": segs[0]["source_path"],
            "start_ms": st_ms,
            "end_ms": en_ms,
            "duration_sec": round(max(1.0, (en_ms - st_ms) / 1000.0), 1),
            "segment_count": len(segs),
            "word_count": len(full_text.split()),
            "keywords": top_kw,
            "preview_text": full_text[:320] + ("..." if len(full_text) > 320 else ""),
            "full_text": full_text,
        }

    for i, seg in enumerate(all_segs):
        if cur_segs and seg["source_file"] != cur_segs[0]["source_file"]:
            chapters.append(_flush_chapter(cur_segs, len(chapters) + 1))
            cur_segs = [seg]
            cur_start = seg["start_ms"]
            continue

        cur_segs.append(seg)
        span_ms = seg["end_ms"] - cur_start
        next_gap = (all_segs[i + 1]["start_ms"] - seg["end_ms"]) if (i + 1 < len(all_segs) and all_segs[i + 1]["source_file"] == seg["source_file"]) else 9999
        ends_sentence = seg["text"].endswith((".", "!", "?", "..."))
        if span_ms >= target_ms or (span_ms >= min_ms and (next_gap >= 750 or ends_sentence)):
            chapters.append(_flush_chapter(cur_segs, len(chapters) + 1))
            cur_segs = []
            if i + 1 < len(all_segs):
                cur_start = all_segs[i + 1]["start_ms"]

    if cur_segs:
        chapters.append(_flush_chapter(cur_segs, len(chapters) + 1))

    return chapters


def _summarize_folder_index(
    folder_id: str,
    folder_key: str,
    clips: List[Dict[str, Any]],
    sheet_paths: List[Path],
    index_path: Path,
) -> Dict[str, Any]:
    dates = sorted({str((c.get("metadata") or {}).get("creation_time") or "")[:10] for c in clips if (c.get("metadata") or {}).get("creation_time")})
    log_profiles = sorted({
        str((c.get("metadata") or {}).get("log_profile") or "")
        for c in clips
        if (c.get("metadata") or {}).get("color_space") == "LOG" and (c.get("metadata") or {}).get("log_profile")
    })
    ocrs: List[str] = []
    descs: List[str] = []
    tags: Set[str] = set()
    for c in clips:
        u = c.get("usable_segment") or {}
        for t in u.get("detected_text") or []:
            if t and t not in ocrs:
                ocrs.append(str(t))
        for tg in u.get("tags") or []:
            if tg:
                tags.add(str(tg))
        d = str(u.get("visual_description") or "").strip()
        if d and d not in ("Visual B-Roll clip", "A-Roll Host clip", "Visual B-roll segment") and len(descs) < 6:
            descs.append(d[:140])

    inferred_date = _extract_folder_date(folder_key)
    date_range = f"{dates[0]}..{dates[-1]}" if len(dates) >= 2 else (dates[0] if dates else inferred_date)
    return {
        "folder_id": folder_id,
        "folder_name": folder_key,
        "folder_date": inferred_date,
        "clip_count": len(clips),
        "date_range": date_range,
        "log_profiles": log_profiles,
        "ocr_texts": ocrs[:12],
        "tags": sorted(tags)[:10],
        "sample_descriptions": descs,
        "contact_sheets": [str(p) for p in sheet_paths],
        "index_path": str(index_path),
    }


def score_folders_for_query(
    folder_summaries: List[Dict[str, Any]],
    query_text: str,
    top_n: int = 6,
) -> List[Dict[str, Any]]:
    q_toks = set(_tokenize(query_text))
    if not q_toks:
        return folder_summaries[:top_n]

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for fs in folder_summaries:
        name_toks = set(_tokenize(fs.get("folder_name") or ""))
        ocr_toks = set(_tokenize(" ".join(fs.get("ocr_texts") or [])))
        desc_toks = set(_tokenize(" ".join(fs.get("sample_descriptions") or [])))
        tag_toks = set(_tokenize(" ".join(fs.get("tags") or [])))
        date_toks = set(_tokenize(fs.get("date_range") or ""))
        score = (
            len(q_toks & name_toks) * 4.5
            + len(q_toks & ocr_toks) * 3.5
            + len(q_toks & desc_toks) * 2.0
            + len(q_toks & date_toks) * 2.5
            + len(q_toks & tag_toks) * 1.0
        )
        scored.append((score, fs))
    scored.sort(key=lambda x: (-x[0], -int(x[1].get("clip_count") or 0)))
    return [item for _, item in scored[:top_n]]


def search_archive_clips(
    analysis_path: Path,
    query: str = "",
    folder_filter: Optional[List[str]] = None,
    top_k: int = 35,
    min_duration_ms: int = 800,
) -> Dict[str, Any]:
    """
    Search across all per-folder `folder_index.json` files referenced by an Archive analysis JSON
    and return ONLY the Top-K matching B-Roll clips + their folder Contact Sheet paths.
    """
    if not analysis_path.is_file():
        return {"ok": False, "error": f"Analysis file not found: {analysis_path}"}

    data = json.loads(analysis_path.read_text(encoding="utf-8"))
    folder_summaries: List[Dict[str, Any]] = data.get("folder_summaries") or []
    if not folder_summaries:
        # Fallback for normal single-folder analysis JSON
        clips = data.get("clips") or []
        return {
            "ok": True,
            "archive_mode": False,
            "query": query,
            "matched_count": len(clips),
            "clips": clips[:top_k],
            "contact_sheets": [],
        }

    q_toks = set(_tokenize(query))
    filter_norm = {_ascii_norm(f) for f in (folder_filter or []) if f.strip()}

    candidates: List[Tuple[float, Dict[str, Any], str, List[str]]] = []
    for fs in folder_summaries:
        fid = str(fs.get("folder_id") or "")
        fname = str(fs.get("folder_name") or "")
        if filter_norm:
            if not any(flt in _ascii_norm(fname) or flt == _ascii_norm(fid) for flt in filter_norm):
                continue

        idx_path = Path(str(fs.get("index_path") or ""))
        if not idx_path.is_file():
            continue
        try:
            f_obj = json.loads(idx_path.read_text(encoding="utf-8"))
        except Exception:
            continue

        folder_toks = set(_tokenize(fname))
        folder_sheets = list(fs.get("contact_sheets") or [])
        for clip in f_obj.get("clips") or []:
            meta = clip.get("metadata") or {}
            dur_ms = int(meta.get("duration_ms") or 0)
            if dur_ms < min_duration_ms:
                continue
            usable = clip.get("usable_segment") or {}
            desc = str(usable.get("visual_description") or "")
            ocr_str = " ".join(str(x) for x in (usable.get("detected_text") or []))
            fn_str = str(meta.get("filename") or "")
            clip_toks = set(_tokenize(f"{fn_str} {desc} {ocr_str}"))
            qual = float(usable.get("visual_quality_score") or 70.0)
            rec = str(usable.get("recommended_use") or "USABLE")
            rec_bonus = 1.5 if rec == "TOP_PICK" else (0.5 if rec == "USABLE" else -1.0)

            if q_toks:
                lex_score = (
                    len(q_toks & clip_toks) * 3.5
                    + len(q_toks & folder_toks) * 2.5
                )
            else:
                lex_score = 1.0

            total_score = lex_score + (qual / 100.0) + rec_bonus
            candidates.append((total_score, clip, fname, folder_sheets))

    candidates.sort(key=lambda x: -x[0])
    # Ensure diversity across folders (avoid returning 35 clips from only 1 folder unless filtered)
    per_folder_cap = top_k if filter_norm else max(8, math.ceil(top_k / 3))
    per_folder_used: Dict[str, int] = {}
    selected: List[Dict[str, Any]] = []
    sheets_out: List[str] = []

    for sc, clip, fname, fsheets in candidates:
        if len(selected) >= top_k:
            break
        if per_folder_used.get(fname, 0) >= per_folder_cap:
            continue
        per_folder_used[fname] = per_folder_used.get(fname, 0) + 1
        meta = clip.get("metadata") or {}
        usable = clip.get("usable_segment") or {}
        selected.append({
            "score": round(sc, 2),
            "event_folder": fname,
            "filename": meta.get("filename"),
            "path": meta.get("path"),
            "duration_ms": meta.get("duration_ms"),
            "orientation": meta.get("orientation"),
            "color_space": meta.get("color_space"),
            "log_profile": meta.get("log_profile"),
            "roll_type": clip.get("roll_type"),
            "visual_quality_score": usable.get("visual_quality_score"),
            "best_window_ms": usable.get("best_window_ms"),
            "usable_in_ms": usable.get("in_ms"),
            "usable_out_ms": usable.get("out_ms"),
            "visual_description": usable.get("visual_description"),
            "detected_text": usable.get("detected_text") or [],
            "asmr_peaks_ms": clip.get("asmr_peaks_ms") or [],
        })
        for sp in fsheets:
            if sp not in sheets_out:
                sheets_out.append(sp)

    return {
        "ok": True,
        "archive_mode": True,
        "query": query,
        "matched_count": len(selected),
        "total_scanned_candidates": len(candidates),
        "contact_sheets": sheets_out[:6],
        "clips": selected,
    }


def build_chapter_bundle(
    analysis_path: Path,
    chapter_id: str,
    top_k: int = 35,
    extra_folders: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Export a compact self-contained cluster bundle for one VO chapter (ideal for AI Agent or Gemini Web)."""
    if not analysis_path.is_file():
        return {"ok": False, "error": f"Analysis file not found: {analysis_path}"}

    data = json.loads(analysis_path.read_text(encoding="utf-8"))
    chapters: List[Dict[str, Any]] = data.get("vo_chapters") or []
    ch = next((c for c in chapters if c.get("chapter_id") == chapter_id), None)
    if ch is None:
        return {"ok": False, "error": f"Chapter '{chapter_id}' not found. Available: {[c.get('chapter_id') for c in chapters]}"}

    query = " ".join(ch.get("keywords") or []) + " " + str(ch.get("preview_text") or "")
    matched = search_archive_clips(
        analysis_path=analysis_path,
        query=query,
        folder_filter=extra_folders,
        top_k=top_k,
    )
    out_dir = analysis_path.parent / "chapters"
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / f"bundle_{chapter_id}.json"

    bundle = {
        "chapter": ch,
        "project_aspect_ratio": data.get("project_aspect_ratio", "16:9"),
        "project_canvas": data.get("project_canvas", {"width": 1920, "height": 1080}),
        "director_mode": data.get("director_mode", "recap"),
        "candidate_broll_clips": matched.get("clips") or [],
        "relevant_contact_sheets": matched.get("contact_sheets") or [],
    }
    bundle_path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "chapter_id": chapter_id,
        "bundle_path": str(bundle_path),
        "candidate_clip_count": len(bundle["candidate_broll_clips"]),
        "relevant_contact_sheets": bundle["relevant_contact_sheets"],
    }


def inspect_folder_detail(
    analysis_path: Path,
    folder_query: str,
    limit: int = 60,
) -> Dict[str, Any]:
    """
    Level 2 Progressive Drill-Down: open ONLY the requested event folder's `folder_index.json`
    and return a token-compact breakdown of its clips, quality, best windows, ASMR, LOG profiles & Contact Sheets.
    """
    if not analysis_path.is_file():
        return {"ok": False, "error": f"Analysis file not found: {analysis_path}"}

    data = json.loads(analysis_path.read_text(encoding="utf-8"))
    folder_summaries: List[Dict[str, Any]] = data.get("folder_summaries") or []
    q_norm = _ascii_norm(folder_query)
    if not q_norm:
        return {"ok": False, "error": "Missing --folder query."}

    target_fs: Optional[Dict[str, Any]] = None
    for fs in folder_summaries:
        fid = _ascii_norm(fs.get("folder_id") or "")
        fname = _ascii_norm(fs.get("folder_name") or "")
        if q_norm == fid or q_norm == fname:
            target_fs = fs
            break
    if target_fs is None:
        for fs in folder_summaries:
            fid = _ascii_norm(fs.get("folder_id") or "")
            fname = _ascii_norm(fs.get("folder_name") or "")
            if q_norm in fname or q_norm in fid:
                target_fs = fs
                break
    if target_fs is None:
        return {
            "ok": False,
            "error": f"Event folder not found matching '{folder_query}'.",
            "available_folders": [fs.get("folder_name") for fs in folder_summaries[:30]],
        }

    idx_path = Path(str(target_fs.get("index_path") or ""))
    if not idx_path.is_file():
        return {"ok": False, "error": f"Folder index file missing: {idx_path}"}

    f_obj = json.loads(idx_path.read_text(encoding="utf-8"))
    raw_clips = list(f_obj.get("clips") or [])
    # Rank best quality clips first while keeping compact per-clip fields to minimize AI Agent tokens
    def _clip_rank(c: Dict[str, Any]) -> Tuple[int, float]:
        u = c.get("usable_segment") or {}
        rec = str(u.get("recommended_use") or "USABLE")
        r_ord = 2 if rec == "TOP_PICK" else (1 if rec == "USABLE" else 0)
        return (r_ord, float(u.get("visual_quality_score") or 70.0))

    raw_clips.sort(key=_clip_rank, reverse=True)
    clips_out: List[Dict[str, Any]] = []
    for cl in raw_clips[: max(1, int(limit))]:
        meta = cl.get("metadata") or {}
        u = cl.get("usable_segment") or {}
        clips_out.append({
            "filename": meta.get("filename"),
            "path": meta.get("path"),
            "duration_sec": round(float(meta.get("duration_ms") or 0) / 1000.0, 1),
            "orientation": meta.get("orientation"),
            "color_space": meta.get("color_space"),
            "log_profile": meta.get("log_profile"),
            "quality": round(float(u.get("visual_quality_score") or 70.0), 1),
            "recommended_use": u.get("recommended_use") or "USABLE",
            "best_window_ms": u.get("best_window_ms"),
            "visual_description": str(u.get("visual_description") or "")[:180],
            "ocr": (u.get("detected_text") or [])[:5],
            "asmr_peaks_count": len(cl.get("asmr_peaks_ms") or []),
        })

    return {
        "ok": True,
        "folder_id": target_fs.get("folder_id"),
        "folder_name": target_fs.get("folder_name"),
        "folder_date": target_fs.get("folder_date") or target_fs.get("date_range") or "",
        "total_clips_in_folder": len(raw_clips),
        "returned_clips": len(clips_out),
        "log_profiles": target_fs.get("log_profiles") or [],
        "contact_sheets": target_fs.get("contact_sheets") or [],
        "clips": clips_out,
    }


def merge_chapter_plans(plan_paths: List[Path], out_path: Path, project_name: str = "") -> Dict[str, Any]:
    """
    Merge multiple chapter Director Plan JSONs (ch_01..ch_N) sequentially into ONE unified CapCut plan JSON
    using canonical `video_segments` (`track`: `a_roll` / `b_roll`) + `audio_segments`,
    shifting timeline timestamps cleanly for B-Roll, Audio, Text, and SFX events.
    """
    merged_aroll: List[Dict[str, Any]] = []
    merged_broll: List[Dict[str, Any]] = []
    merged_audio: List[Dict[str, Any]] = []
    merged_text: List[Dict[str, Any]] = []
    merged_sfx: List[Dict[str, Any]] = []
    base_meta: Dict[str, Any] = {}
    cursor_ms = 0

    def _shift_timeline_fields(item: Dict[str, Any], offset_ms: int) -> Dict[str, Any]:
        cloned = dict(item)
        for ts_field in ("start_ms", "timeline_start_ms", "end_ms", "timeline_end_ms"):
            if ts_field in cloned and isinstance(cloned[ts_field], (int, float)):
                cloned[ts_field] = int(cloned[ts_field]) + offset_ms
        return cloned

    for idx, p in enumerate(plan_paths):
        obj = json.loads(p.read_text(encoding="utf-8"))
        if idx == 0:
            base_meta = {
                "project_name": project_name or obj.get("project_name") or "CAedit_Master_Archive",
                "project_aspect_ratio": obj.get("project_aspect_ratio", "16:9"),
                "theme_pack_id": obj.get("theme_pack_id", "auto"),
            }
            if obj.get("mode"):
                base_meta["mode"] = obj["mode"]
        tl = obj.get("timeline") or {}

        # Support both canonical `video_segments` (with `track`) and legacy `a_roll_segments` / `b_roll_segments`
        raw_vsegs = list(tl.get("video_segments") or [])
        arolls: List[Dict[str, Any]] = []
        brolls: List[Dict[str, Any]] = []
        if raw_vsegs:
            for seg in raw_vsegs:
                trk = str(seg.get("track") or "a_roll").lower()
                if trk == "b_roll":
                    brolls.append(seg)
                else:
                    arolls.append(seg)
        else:
            arolls = list(tl.get("a_roll_segments") or [])
        if tl.get("b_roll_segments"):
            brolls.extend(tl.get("b_roll_segments") or [])

        ch_dur_ms = 0
        for seg in arolls:
            cloned = dict(seg)
            cloned["track"] = str(cloned.get("track") or "a_roll")
            s_in = int(cloned.get("in_ms", cloned.get("source_in_ms", 0)))
            s_out = int(cloned.get("out_ms", cloned.get("source_out_ms", s_in + 1000)))
            spd = float(cloned.get("speed") or 1.0)
            dur = max(100, int(round((s_out - s_in) / max(0.25, spd))))
            if "timeline_start_ms" in cloned and isinstance(cloned["timeline_start_ms"], (int, float)):
                cloned["timeline_start_ms"] = int(cloned["timeline_start_ms"]) + cursor_ms
            else:
                cloned["timeline_start_ms"] = cursor_ms + ch_dur_ms
            ch_dur_ms += dur
            merged_aroll.append(cloned)

        # Fallback chapter duration for VO-audio-driven chapters (audio_segments without video a_roll)
        raw_audios = list(tl.get("audio_segments") or [])
        if ch_dur_ms == 0 and raw_audios:
            audio_span = 0
            for aseg in raw_audios:
                a_in = int(aseg.get("in_ms", 0))
                a_out = int(aseg.get("out_ms", a_in))
                a_start = int(aseg.get("timeline_start_ms", aseg.get("start_ms", 0)))
                audio_span = max(audio_span, a_start + max(0, a_out - a_in))
            ch_dur_ms = audio_span

        for seg in brolls:
            cloned = _shift_timeline_fields(seg, cursor_ms)
            cloned["track"] = "b_roll"
            merged_broll.append(cloned)

        for key_list, target_list in (
            (raw_audios, merged_audio),
            (tl.get("text_segments") or [], merged_text),
            (tl.get("sfx_events") or [], merged_sfx),
        ):
            for item in key_list:
                target_list.append(_shift_timeline_fields(item, cursor_ms))

        cursor_ms += ch_dur_ms

    master = {
        **base_meta,
        "timeline": {
            "video_segments": merged_aroll + merged_broll,
            "audio_segments": merged_audio,
            "text_segments": merged_text,
            "sfx_events": merged_sfx,
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(master, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "out_path": str(out_path),
        "chapters_merged": len(plan_paths),
        "total_duration_sec": round(cursor_ms / 1000.0, 1),
        "a_roll_count": len(merged_aroll),
        "b_roll_count": len(merged_broll),
        "audio_count": len(merged_audio),
        "text_count": len(merged_text),
        "sfx_count": len(merged_sfx),
    }


def run_archive_pipeline(
    source_dir: Path,
    groups: Dict[str, List[Path]],
    mode: str,
    broll_density: float,
    style_profile_path: Path,
    output_context_path: Path,
    luts_dir: Path,
    custom_brief: str = "",
    speech_lang: str = "auto",
    log_fn: Optional[Callable[[str, str], None]] = None,
    build_contact_sheet_fn: Optional[Callable[..., List[Path]]] = None,
) -> None:
    """
    Zero-RAM-Overflow Streaming Indexer for large multi-folder archives (100+ folders / 950GB+):
      - Pass 1: Transcribe standalone Voiceover / Audio / explicit A-Roll files -> split into Chapters.
      - Pass 2: Index each event subfolder sequentially with full Crash-Resume checkpointing,
                generating per-folder `folder_index.json` + per-folder `contact_sheet.jpg`,
                flushing RAM after every batch & folder!
      - Pass 3: Write compact Master Archive Catalog (`analysis_<mode>.json` + `archive_catalog.json`).
    """
    def _log(tag: str, msg: str) -> None:
        if log_fn:
            log_fn(tag, msg)
        else:
            print(f"[{tag}] {msg}", flush=True)

    def _emit_live(stage: str, step_idx: int, title: str, detail: str = "", progress: float = 0.0) -> None:
        try:
            from agent_live import emit_agent_live
            emit_agent_live(stage, step_idx, title, detail, progress=progress, active=True)
        except Exception:
            pass

    total_files = sum(len(v) for v in groups.values())
    total_folders = len(groups)
    cache_root = output_context_path.parent
    folders_cache_root = cache_root / "folders"
    folders_cache_root.mkdir(parents=True, exist_ok=True)

    batch_size, workers = _compute_archive_ram_budget()
    _log(
        "ARCHIVE",
        f"Large Archive Mode enabled: {total_files} files across {total_folders} folders "
        f"(RAM-safe batch={batch_size}, workers={workers}, per-clip Resume)",
    )
    _emit_live(
        "archive_init",
        1,
        f"Khởi động Archive Engine ({total_folders} thư mục · {total_files} tệp)",
        f"batch={batch_size} · workers={workers}",
        progress=0.03,
    )

    detected_log_profiles: Set[str] = set()
    missing_luts: Set[str] = set()
    vo_clips: List[Dict[str, Any]] = []
    audio_assets: List[Dict[str, Any]] = []
    beat_grid: Dict[str, Any] = {}
    portrait_count = 0
    landscape_count = 0

    # --- PASS 1: Voiceover / Audio / Explicit A-Roll (Brief-designated first, else heuristic fallback) ---
    brief_vo = _resolve_brief_vo_targets(custom_brief, groups)
    if brief_vo:
        vo_candidates = brief_vo
        _log("ARCHIVE", f"Brief-designated VO/A-Roll locked ({len(vo_candidates)}): {', '.join(fp.name for _, fp in vo_candidates)}")
    else:
        vo_candidates = []
        for fkey, flist in groups.items():
            for fp in flist:
                if _is_voiceover_candidate(fp, fkey):
                    vo_candidates.append((fkey, fp))

    if vo_candidates and mode != "food_silent":
        _log("PHASE", f"1/2 Nhận diện Voiceover / A-Roll ({len(vo_candidates)} tệp)")
        for idx, (fkey, fp) in enumerate(vo_candidates, start=1):
            _log("PROGRESS", f"{idx}/{len(vo_candidates)} {fp.name}")
            _emit_live(
                "archive_vo",
                1,
                f"Pass 1/3: Nhận diện VO / A-Roll ({idx}/{len(vo_candidates)})",
                fp.name,
                progress=0.04 + 0.11 * (idx / max(1, len(vo_candidates))),
            )
            try:
                meta = inspect_media(fp, luts_dir=luts_dir)
                if meta.color_space == "LOG" and meta.log_profile:
                    detected_log_profiles.add(meta.log_profile)
                    if meta.lut_missing:
                        missing_luts.add(meta.log_profile)
                if meta.media_type == "audio":
                    audio_assets.append(meta.to_dict())
                    if not beat_grid and mode == "recap":
                        beat_grid = extract_beat_grid(meta.path, meta.duration_ms)
                    # Transcribe standalone audio VO!
                    roll_type, speech_segs, _ = classify_roll_and_vad_with_pcm(
                        media_path=meta.path,
                        filename=meta.filename,
                        duration_ms=meta.duration_ms,
                        has_audio=True,
                        initial_prompt=custom_brief or source_dir.name,
                        speech_lang=speech_lang,
                    )
                    if speech_segs:
                        vo_clips.append({
                            "metadata": meta.to_dict(),
                            "event_folder": fkey,
                            "roll_type": "a_roll",
                            "speech_segments": [s.to_dict() for s in speech_segs],
                            "usable_segment": {"in_ms": 0, "out_ms": meta.duration_ms, "visual_description": "Voiceover audio track"},
                        })
                else:
                    if meta.orientation == "portrait":
                        portrait_count += 1
                    else:
                        landscape_count += 1
                    roll_type, speech_segs, pcm_audio = classify_roll_and_vad_with_pcm(
                        media_path=meta.path,
                        filename=meta.filename,
                        duration_ms=meta.duration_ms,
                        has_audio=meta.has_audio,
                        initial_prompt=custom_brief or fkey,
                        speech_lang=speech_lang,
                    )
                    silent_demos = detect_silent_action_demos(meta.path, speech_segs, pcm=pcm_audio) if roll_type == "a_roll" else []
                    pcm_audio = None
                    if roll_type == "a_roll" and speech_segs:
                        vo_clips.append({
                            "metadata": meta.to_dict(),
                            "event_folder": fkey,
                            "roll_type": "a_roll",
                            "speech_segments": [s.to_dict() for s in speech_segs],
                            "silent_action_demos": silent_demos,
                            "usable_segment": {"in_ms": 0, "out_ms": meta.duration_ms, "visual_description": "A-Roll Host clip"},
                        })
            except Exception as exc:
                _log("WARN", f"VO/A-Roll skipped {fp.name}: {exc}")

    # Free ASR models completely before visual folder indexing
    unload_asr_models()
    gc.collect()

    vo_chapters = split_transcript_into_chapters(vo_clips)
    if vo_chapters:
        _log("ARCHIVE", f"Split Voiceover/A-Roll into {len(vo_chapters)} Story Chapters (~2-3 min each)")

    # --- PASS 2: Folder-by-Folder Visual Indexing with Crash-Resume & Per-Folder Contact Sheets ---
    _log("PHASE", f"2/2 Lập chỉ mục {total_folders} thư mục sự kiện (Chống tràn RAM + Resume)")
    folder_summaries: List[Dict[str, Any]] = []
    vo_paths_done = {str((c.get("metadata") or {}).get("path") or "") for c in vo_clips}

    for f_idx, (fkey, flist) in enumerate(groups.items(), start=1):
        video_files = [p for p in flist if p.suffix.lower() in VIDEO_EXTENSIONS and str(p.resolve()) not in vo_paths_done]
        if not video_files:
            continue

        f_slug = _slugify(fkey)
        f_dir = folders_cache_root / f_slug
        f_dir.mkdir(parents=True, exist_ok=True)
        idx_file = f_dir / "folder_index.json"
        expected_fp = _folder_fingerprint(video_files)

        # Crash-Resume Check: reuse already indexed folder immediately if unchanged!
        if idx_file.is_file():
            try:
                cached = json.loads(idx_file.read_text(encoding="utf-8"))
                if cached.get("fingerprint") == expected_fp and cached.get("clips"):
                    for c in cached["clips"]:
                        m = c.get("metadata") or {}
                        if m.get("orientation") == "portrait":
                            portrait_count += 1
                        else:
                            landscape_count += 1
                        if m.get("color_space") == "LOG" and m.get("log_profile"):
                            detected_log_profiles.add(str(m["log_profile"]))
                            if m.get("lut_missing"):
                                missing_luts.add(str(m["log_profile"]))
                    sheets = [Path(s) for s in (cached.get("contact_sheets") or []) if Path(s).is_file()]
                    folder_summaries.append(_summarize_folder_index(f_slug, fkey, cached["clips"], sheets, idx_file))
                    _log("PROGRESS", f"{f_idx}/{total_folders} [CACHE] {fkey} ({len(cached['clips'])} clips)")
                    _emit_live(
                        "archive_index",
                        2,
                        f"Pass 2/3: Thư mục {f_idx}/{total_folders} [CACHE]",
                        f"{fkey} ({len(cached['clips'])} clips)",
                        progress=0.16 + 0.70 * (f_idx / max(1, total_folders)),
                    )
                    continue
            except Exception:
                pass

        _log("PROGRESS", f"{f_idx}/{total_folders} {fkey} ({len(video_files)} clips)")
        _emit_live(
            "archive_index",
            2,
            f"Pass 2/3: Phân tích thư mục {f_idx}/{total_folders}",
            f"{fkey} ({len(video_files)} clips)",
            progress=0.16 + 0.70 * ((f_idx - 1) / max(1, total_folders)),
        )
        folder_clips: List[Dict[str, Any]] = []

        # Per-clip Crash-Resume checkpoint: reload already-analyzed clips inside an interrupted folder!
        progress_file = f_dir / "folder_progress.jsonl"
        resumed_by_fp: Dict[Tuple[str, int, int], Dict[str, Any]] = {}
        if progress_file.is_file():
            try:
                for line in progress_file.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    rfp = rec.get("fp")
                    rclip = rec.get("clip")
                    if isinstance(rfp, list) and len(rfp) == 3 and isinstance(rclip, dict):
                        resumed_by_fp[(str(rfp[0]), int(rfp[1]), int(rfp[2]))] = rclip
            except Exception:
                resumed_by_fp = {}

        pending_files: List[Path] = []
        for vf in video_files:
            key_fp = tuple(_file_fingerprint(vf))
            cached_clip = resumed_by_fp.get(key_fp)  # type: ignore[arg-type]
            if cached_clip is not None:
                folder_clips.append(cached_clip)
                m = cached_clip.get("metadata") or {}
                if m.get("orientation") == "portrait":
                    portrait_count += 1
                else:
                    landscape_count += 1
                if m.get("color_space") == "LOG" and m.get("log_profile"):
                    detected_log_profiles.add(str(m["log_profile"]))
                    if m.get("lut_missing"):
                        missing_luts.add(str(m["log_profile"]))
            else:
                pending_files.append(vf)

        if resumed_by_fp and pending_files:
            _log("ARCHIVE", f"Resumed {fkey}: {len(folder_clips)}/{len(video_files)} clips from checkpoint, {len(pending_files)} remaining")

        # Process remaining clips in RAM-bounded batches (4 clips on 16GB/CPU-only, up to 16 on 32GB+)
        for b_start in range(0, len(pending_files), batch_size):
            batch_files = pending_files[b_start : b_start + batch_size]

            def _prep_broll(fp: Path) -> Optional[Dict[str, Any]]:
                meta = inspect_media(fp, luts_dir=luts_dir)
                prep = prepare_clip_vision_in_memory(
                    video_path=meta.path,
                    duration_ms=meta.duration_ms,
                    is_log_footage=(meta.color_space == "LOG"),
                    describe_scene=True,
                    orig_width=meta.width,
                    orig_height=meta.height,
                )
                asmr_peaks = detect_asmr_peaks(meta.path, meta.duration_ms) if meta.has_audio else []
                return {"fp_path": fp, "meta": meta, "prep": prep, "asmr_peaks": asmr_peaks}

            batch_preps: List[Dict[str, Any]] = []
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_prep_broll, fp) for fp in batch_files]
                for fut in as_completed(futs):
                    try:
                        res = fut.result()
                        if res:
                            batch_preps.append(res)
                    except Exception as exc:
                        _log("WARN", f"Skipped clip in {fkey}: {exc}")

            # Run Local VLM sequentially on prepared batch, releasing each clip's frames & checkpointing immediately
            with progress_file.open("a", encoding="utf-8") as prog_fh:
                for it in batch_preps:
                    meta = it["meta"]
                    usable = run_vlm_on_prepared_clip(it["prep"], culinary_mode=(mode == "food_silent"))
                    # Free PIL contact sheets / decoded frames immediately after VLM finishes this clip
                    if isinstance(it.get("prep"), dict):
                        it["prep"].clear()
                    if meta.orientation == "portrait":
                        portrait_count += 1
                    else:
                        landscape_count += 1
                    if meta.color_space == "LOG" and meta.log_profile:
                        detected_log_profiles.add(meta.log_profile)
                        if meta.lut_missing:
                            missing_luts.add(meta.log_profile)
                    clip_entry = {
                        "metadata": meta.to_dict(),
                        "event_folder": fkey,
                        "roll_type": "ambient_roll" if meta.has_audio else "b_roll_mute",
                        "speech_segments": [],
                        "asmr_peaks_ms": it["asmr_peaks"],
                        "usable_segment": usable.to_dict(),
                    }
                    folder_clips.append(clip_entry)
                    prog_fh.write(json.dumps({"fp": _file_fingerprint(it["fp_path"]), "clip": clip_entry}, ensure_ascii=False) + "\n")
                    prog_fh.flush()
            batch_preps.clear()
            gc.collect()

        # Generate per-folder Contact Sheet (<= 16 tiles, ~200KB per event folder)
        f_aspect = "9:16" if (sum(1 for c in folder_clips if (c.get("metadata") or {}).get("orientation") == "portrait") > len(folder_clips) / 2) else "16:9"
        f_canvas = {"width": 1080, "height": 1920} if f_aspect == "9:16" else {"width": 1920, "height": 1080}
        sheet_paths: List[Path] = []
        if build_contact_sheet_fn and folder_clips:
            try:
                sheet_paths = build_contact_sheet_fn(
                    clips=folder_clips[:16],
                    out_path=f_dir / "contact_sheet.jpg",
                    project_canvas=f_canvas,
                    project_aspect=f_aspect,
                )
            except Exception:
                sheet_paths = []

        # Persist folder checkpoint to disk and free memory immediately
        idx_payload = {
            "folder_id": f_slug,
            "folder_name": fkey,
            "fingerprint": expected_fp,
            "contact_sheets": [str(p) for p in sheet_paths],
            "clips": folder_clips,
        }
        idx_file.write_text(json.dumps(idx_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        try:
            progress_file.unlink(missing_ok=True)
        except OSError:
            pass
        folder_summaries.append(_summarize_folder_index(f_slug, fkey, folder_clips, sheet_paths, idx_file))
        folder_clips.clear()
        gc.collect()

    unload_vlm_model()
    gc.collect()

    # Attach best-matching event folders to each VO chapter
    for ch in vo_chapters:
        q = " ".join(ch.get("keywords") or []) + " " + str(ch.get("preview_text") or "")
        matched_f = score_folders_for_query(folder_summaries, q, top_n=5)
        ch["suggested_folders"] = [f["folder_name"] for f in matched_f]

    project_aspect = "9:16" if portrait_count > landscape_count else "16:9"
    project_canvas = {"width": 1080, "height": 1920} if project_aspect == "9:16" else {"width": 1920, "height": 1080}

    if detected_log_profiles:
        _log("LOG_DETECTED", ",".join(sorted(detected_log_profiles)))
    if missing_luts:
        _log("LUT_MISSING", ",".join(sorted(missing_luts)))

    style_profile = {}
    if style_profile_path.exists():
        try:
            style_profile = json.loads(style_profile_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    # Export .srt files for Voiceover / A-Roll
    try:
        from srt_helper import build_source_srt_cues, write_srt_file
        for c in vo_clips:
            ssegs = c.get("speech_segments") or []
            if ssegs:
                cues = build_source_srt_cues(ssegs)
                fname = Path(str((c.get("metadata") or {}).get("filename", "vo"))).stem
                write_srt_file(cues, cache_root / f"{fname}.srt")
    except Exception:
        pass

    # Compact Master Context JSON (stays tiny <150KB even for 950GB / 3000+ clips!)
    context_payload = {
        "archive_mode": True,
        "archive_stats": {
            "total_media_files": total_files,
            "total_event_folders": len(folder_summaries),
            "vo_chapter_count": len(vo_chapters),
            "folders_cache_dir": str(folders_cache_root),
        },
        "director_mode": mode,
        "project_aspect_ratio": project_aspect,
        "project_canvas": project_canvas,
        "broll_density": round(broll_density, 2),
        "detected_log_profiles": sorted(detected_log_profiles),
        "missing_luts": sorted(missing_luts),
        "style_profile": style_profile,
        "beat_grid": beat_grid,
        "audio_assets": audio_assets,
        "vo_chapters": vo_chapters,
        "folder_summaries": folder_summaries,
        # Keep only VO/A-Roll clips inline; B-Roll clips live in per-folder indexes and are queried via search-archive!
        "clips": vo_clips,
    }
    output_context_path.parent.mkdir(parents=True, exist_ok=True)
    output_context_path.write_text(json.dumps(context_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    (cache_root / "archive_catalog.json").write_text(
        json.dumps({"vo_chapters": vo_chapters, "folder_summaries": folder_summaries}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Build local two-level Multilingual Vector Index (`vector_index.npz` + `vector_meta.json`)
    _emit_live(
        "archive_vector",
        2,
        "Pass 3/3: Đang tạo chỉ mục Vector đa ngôn ngữ",
        f"{len(folder_summaries)} thư mục sự kiện",
        progress=0.90,
    )
    vec_backend = "none"
    try:
        from vector_store import build_archive_vector_index
        vec_res = build_archive_vector_index(output_context_path, log_fn=_log)
        if vec_res.get("ok"):
            vec_backend = str(vec_res.get("backend") or "vector")
            context_payload["archive_stats"]["vector_index_ready"] = True
            context_payload["archive_stats"]["vector_backend"] = vec_backend
            output_context_path.write_text(json.dumps(context_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        _log("WARN", f"Vector index build skipped: {exc}")

    _emit_live(
        "archive_ready",
        2,
        f"Hoàn tất lập chỉ mục Archive ({len(folder_summaries)} thư mục)",
        f"{len(vo_chapters)} chương VO · Vector: {vec_backend}",
        progress=1.0,
    )

    _log(
        "DONE",
        f"Archive Index complete ({len(folder_summaries)} folders, {len(vo_chapters)} VO chapters, {total_files} files, vector={vec_backend}). "
        f"Use 'archive-overview' -> 'vector-search' -> 'inspect-folder-detail' -> 'merge-plans' -> {output_context_path.name}",
    )
