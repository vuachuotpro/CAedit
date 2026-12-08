#!/usr/bin/env python3
"""
text_style_learner.py - Automatic CapCut Text Style, Color, Effect & Animation Learner.
Reads any CapCut macOS project (local draft_info.json OR cloud template.json.bak),
extracts exact typography DNA (fill, strokes, shadows, effectStyle, background pill,
font, and native In/Out/Loop text animations), resolves real local CapCut Cache paths,
and saves a ready-to-use learned_text_dna_<mode>.json profile for capcut_engine.py.
"""

from __future__ import annotations

import argparse
from collections import Counter
import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


from platform_compat import get_capcut_cache_effect_dir

CAPCUT_CACHE_EFFECT_DIR = get_capcut_cache_effect_dir()


def resolve_capcut_cache_path(resource_id: str, existing_path: str = "") -> Tuple[str, bool]:
    """
    Resolve a CapCut effect/animation/font resource_id to its real local Cache directory on macOS.
    Returns (resolved_path, exists_on_disk).
    """
    if existing_path and Path(existing_path).exists():
        return existing_path, True

    rid = str(resource_id or "").strip()
    if not rid or not CAPCUT_CACHE_EFFECT_DIR.exists():
        return existing_path or "", False

    base = CAPCUT_CACHE_EFFECT_DIR / rid
    if not base.exists() or not base.is_dir():
        return existing_path or "", False

    # CapCut stores extracted resources inside a hash subfolder (skip *_tmp folders)
    subdirs = [p for p in sorted(base.iterdir()) if p.is_dir() and not p.name.endswith("_tmp")]
    if subdirs:
        return str(subdirs[0]), True
    return str(base), True


def resolve_font_file_in_cache(resource_id: str, existing_path: str = "") -> Tuple[str, bool]:
    """Resolve a font resource_id to an actual .ttf/.otf file inside CapCut's local Cache."""
    if existing_path and Path(existing_path).is_file():
        return existing_path, True
    folder, exists = resolve_capcut_cache_path(resource_id, "")
    if exists and folder:
        p = Path(folder)
        if p.is_file():
            return str(p), True
        for ext in ("*.ttf", "*.otf", "*.ttc"):
            found = list(p.rglob(ext))
            if found:
                return str(found[0]), True
    return existing_path or "", False


def _load_plain_capcut_json(project_dir: Path) -> Tuple[Optional[Dict[str, Any]], str]:
    """Load the first readable plain-JSON draft file (draft_info.json or template.json.bak)."""
    for cand in ("draft_info.json", "template.json.bak", "draft_info.json.bak"):
        fp = project_dir / cand
        if fp.exists():
            try:
                raw = fp.read_bytes()
                if raw.startswith(b"{"):
                    return json.loads(raw.decode("utf-8")), cand
            except Exception:
                continue
    return None, ""


def _extract_segment_animations(
    seg: Dict[str, Any],
    anims_by_id: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Extract at most ONE valid animation per type ('in', 'out', 'loop') normalized to
    CapCut macOS v193 text-track schema (material_type='sticker', verified local Cache path).
    """
    by_type: Dict[str, Dict[str, Any]] = {}
    for ref in seg.get("extra_material_refs") or []:
        ma = anims_by_id.get(ref)
        if not ma:
            continue
        for a in ma.get("animations") or []:
            atype = str(a.get("type") or "").lower().strip()
            rid = str(a.get("resource_id") or a.get("id") or "").strip()
            # Only extract clean 'in' and 'out' animations — skip template-internal 'loop' animations
            if atype not in ("in", "out") or not rid:
                continue
            path, exists = resolve_capcut_cache_path(rid, str(a.get("path") or ""))
            # Prefer a verified cached animation for each type; never emit duplicate 'in' animations!
            if atype in by_type and by_type[atype].get("cache_verified"):
                continue
            dur = int(a.get("duration") or 0)
            if dur <= 0:
                dur = 600_000
            by_type[atype] = {
                "id": "",
                "type": atype,
                "start": 0,
                "duration": dur,
                "path": path,
                "platform": "all",
                "resource_id": rid,
                "third_resource_id": "",
                "source_platform": 1,
                "name": str(a.get("name") or ""),
                "category_id": "",
                "category_name": "",
                "panel": "",
                "material_type": "sticker",
                "anim_adjust_params": None,
                "request_id": "",
                "cache_verified": exists,
            }
    return list(by_type.values())


def _extract_text_record(
    tm: Dict[str, Any],
    seg: Dict[str, Any],
    anims: List[Dict[str, Any]],
    total_dur_us: int,
    project_name: str,
    template_name: str = "",
) -> Optional[Dict[str, Any]]:
    """Parse complete visual + animation DNA from a CapCut text material + timeline segment."""
    try:
        co = json.loads(tm.get("content", "{}"))
    except Exception:
        return None
    text_str = str(co.get("text") or "").strip()
    if not text_str:
        return None

    styles = co.get("styles") or [{}]
    st0 = copy.deepcopy(styles[0]) if styles else {}

    # Resolve effectStyle local cache path if present
    eff_style = st0.get("effectStyle")
    eff_verified = False
    if isinstance(eff_style, dict) and eff_style.get("id"):
        eff_id = str(eff_style["id"])
        ep, eff_verified = resolve_capcut_cache_path(eff_id, str(eff_style.get("path") or ""))
        eff_style["path"] = ep
        eff_style["cache_verified"] = eff_verified
        st0["effectStyle"] = eff_style

    # Resolve font local cache path if present
    font_obj = st0.get("font")
    font_verified = False
    font_name = str(tm.get("font_title") or "")
    if isinstance(font_obj, dict) and font_obj.get("id"):
        fid = str(font_obj["id"])
        fp, font_verified = resolve_font_file_in_cache(fid, str(font_obj.get("path") or tm.get("font_path") or ""))
        font_obj["path"] = fp
        font_obj["cache_verified"] = font_verified
        st0["font"] = font_obj
        if fp:
            font_name = Path(fp).name

    trange = seg.get("target_timerange") or {}
    start_us = int(trange.get("start", 0))
    dur_us = int(trange.get("duration", 2_000_000))
    clip = seg.get("clip") or {}
    transform = clip.get("transform") or {}
    scale = clip.get("scale") or {}

    bg_color = str(tm.get("background_color") or "")
    bg_alpha = float(tm.get("background_alpha", 1.0) or 1.0)
    bg_style = int(tm.get("background_style", 0) or 0)
    has_bg_pill = bool(bg_color and bg_color.lower() not in ("", "#000000", "#00000000", "#000000ff"))

    return {
        "project": project_name,
        "template_name": template_name,
        "sample_text": text_str,
        "start_ms": start_us // 1000,
        "duration_ms": dur_us // 1000,
        "rel_pos": round(start_us / max(1, total_dur_us), 3),
        "x": round(float(transform.get("x", 0.0)), 3),
        "y": round(float(transform.get("y", 0.5)), 3),
        "scale": round(float(scale.get("x", 1.0)), 3),
        "font_size": float(st0.get("size", 14.0) or 14.0),
        "font_name": font_name,
        "font_verified": font_verified,
        "style_dict": {
            "fill": st0.get("fill"),
            "strokes": st0.get("strokes"),
            "shadows": st0.get("shadows"),
            "effectStyle": eff_style if eff_verified else None,
            "font": font_obj if font_verified else None,
            "useLetterColor": st0.get("useLetterColor"),
        },
        "text_color": str(tm.get("text_color") or ""),
        "check_flag": 63 if has_bg_pill else 47,
        "background": {
            "enabled": has_bg_pill,
            "background_color": bg_color,
            "background_alpha": 1.0 if has_bg_pill else bg_alpha,
            "background_style": 2 if has_bg_pill else 0,
            "background_round_radius": float(tm.get("background_round_radius", 0.10) or 0.10),
            "background_height": float(tm.get("background_height", 0.13) or 0.13),
            "background_width": float(tm.get("background_width", 0.10) or 0.10),
        },
        "animations": anims,
        "verified_animations": [a for a in anims if a.get("cache_verified")],
    }


def _classify_food_role(rec: Dict[str, Any]) -> str:
    """Classify a learned culinary text record into one of the 5 Food Silent archetypes."""
    txt = rec["sample_text"].lower()
    tpl = str(rec.get("template_name") or "").lower()
    if (
        any(tok in txt for tok in ("📍", "⏰", "chi nhánh"))
        or "location" in tpl
        or "icon map" in tpl
    ):
        return "food_location_card"
    if rec["start_ms"] <= 1500 and rec["rel_pos"] < 0.08:
        return "food_hook"
    if (re.search(r"\b\d{2,3}\s*k\b", txt) or "menu" in txt) and len(txt) <= 45 and not rec["background"]["enabled"]:
        return "food_dish_price"
    if rec["background"]["enabled"]:
        return "food_callout_pill"
    return "food_review_note"


def _classify_review_role(rec: Dict[str, Any]) -> str:
    """Classify a learned text record into one of the 4 Review/Recap/Vlog archetypes."""
    if rec["start_ms"] <= 2000 and rec["rel_pos"] < 0.08:
        return "hook_title"
    if rec["rel_pos"] >= 0.85:
        return "cta_badge"
    if rec["y"] <= -0.2:
        return "emphasis_caption"
    return "spec_callout"


def _score_candidate(rec: Dict[str, Any], role: str = "") -> Tuple[int, int, int, int, int]:
    """Rank candidates preferring rich verified visual styling (pill for location/callout, effectStyle for hook/note)."""
    has_eff = 1 if rec["style_dict"].get("effectStyle") else 0
    has_bg = 1 if rec["background"]["enabled"] else 0
    has_eff_or_bg = 1 if (has_eff or has_bg or rec["style_dict"].get("strokes")) else 0
    has_ver_anim = 1 if rec["verified_animations"] else 0
    has_ver_font = 1 if rec["font_verified"] else 0
    has_shadow = 1 if rec["style_dict"].get("shadows") else 0
    if role in ("food_location_card", "food_callout_pill"):
        return (has_bg, has_ver_font, has_ver_anim, has_eff_or_bg, has_shadow)
    return (has_eff, has_ver_anim, has_ver_font, has_eff_or_bg, has_shadow)


def learn_text_dna_from_projects(
    project_dirs: List[Path],
    mode: str,
    out_path: Path,
) -> Dict[str, Any]:
    """
    Scan one or more CapCut projects, extract complete Text Style + Animation + Transition DNA,
    resolve local CapCut cache paths, and save learned_text_dna_<mode>.json.
    """
    all_records: List[Dict[str, Any]] = []
    learned_transitions: Dict[str, Dict[str, Any]] = {}
    scanned_projects: List[str] = []

    for proj in project_dirs:
        if not proj.exists() or not proj.is_dir():
            continue
        info, src_file = _load_plain_capcut_json(proj)
        if not info:
            print(f"[Learn] Skipped {proj.name}: no plain JSON found (draft_info.json / template.json.bak)", flush=True)
            continue

        scanned_projects.append(f"{proj.name} ({src_file})")
        total_dur_us = int(info.get("duration", 30_000_000) or 30_000_000)
        mats = info.get("materials", {})
        texts_by_id = {x["id"]: x for x in mats.get("texts", [])}
        tt_by_id = {x["id"]: x for x in mats.get("text_templates", [])}
        anims_by_id = {x["id"]: x for x in mats.get("material_animations", [])}

        # Extract native transitions with resolved cache paths
        for tr in mats.get("transitions", []):
            tname = str(tr.get("name") or "").strip()
            eid = str(tr.get("effect_id") or "").strip()
            if not tname or not eid:
                continue
            tpath, exists = resolve_capcut_cache_path(eid, str(tr.get("path") or ""))
            if tname not in learned_transitions or (exists and not learned_transitions[tname].get("path_exists")):
                tmat = copy.deepcopy(tr)
                if tpath:
                    tmat["path"] = tpath
                learned_transitions[tname] = {
                    "material": tmat,
                    "effect_id": eid,
                    "duration_ms": int(round(int(tr.get("duration", 500_000)) / 1000)),
                    "path_exists": exists,
                }

        # Extract text + animation records from BOTH 'text' tracks and 'sticker' (text_template) tracks
        for track in info.get("tracks", []):
            ttype = track.get("type")
            if ttype not in ("text", "sticker"):
                continue
            for seg in track.get("segments", []):
                mid = seg.get("material_id")
                anims = _extract_segment_animations(seg, anims_by_id)
                if mid in tt_by_id:
                    tt = tt_by_id[mid]
                    res_list = tt.get("text_info_resources") or []
                    if res_list:
                        first_r = res_list[0]
                        tid = first_r.get("text_material_id") if isinstance(first_r, dict) else first_r
                        tm = texts_by_id.get(tid)
                        if tm:
                            tpl_anims = anims
                            if isinstance(first_r, dict) and first_r.get("extra_material_refs"):
                                inner_anims = _extract_segment_animations(first_r, anims_by_id)
                                if inner_anims and not any(a.get("cache_verified") for a in tpl_anims):
                                    tpl_anims = inner_anims
                            rec = _extract_text_record(tm, seg, tpl_anims, total_dur_us, proj.name, str(tt.get("name") or ""))
                            if rec:
                                all_records.append(rec)
                elif mid in texts_by_id:
                    rec = _extract_text_record(texts_by_id[mid], seg, anims, total_dur_us, proj.name, "")
                    if rec:
                        all_records.append(rec)

    # Group by archetype role
    role_buckets: Dict[str, List[Dict[str, Any]]] = {}
    anim_counter: Counter = Counter()
    all_verified_anims: Dict[str, Dict[str, Any]] = {}

    for rec in all_records:
        role = _classify_food_role(rec) if mode == "food_silent" else _classify_review_role(rec)
        role_buckets.setdefault(role, []).append(rec)
        for a in rec["verified_animations"]:
            key = f"{a['type']}:{a['resource_id']}"
            anim_counter[key] += 1
            all_verified_anims[key] = a

    # Pick the single best representative DNA per archetype role
    learned_archetypes: Dict[str, Dict[str, Any]] = {}
    fallback_anim = None
    if anim_counter:
        top_anim_key = anim_counter.most_common(1)[0][0]
        fallback_anim = all_verified_anims[top_anim_key]

    for role, bucket in role_buckets.items():
        # Count template/style frequency inside this role
        sig_counts = Counter(
            (r["template_name"], r["background"]["background_color"], str(r["style_dict"].get("fill")))
            for r in bucket
        )
        bucket.sort(
            key=lambda r: (
                _score_candidate(r, role),
                sig_counts[(r["template_name"], r["background"]["background_color"], str(r["style_dict"].get("fill")))],
            ),
            reverse=True,
        )
        def _build_archetype_entry(rec: Dict[str, Any]) -> Dict[str, Any]:
            by_t: Dict[str, Dict[str, Any]] = {}
            for a in rec["verified_animations"]:
                at = str(a.get("type", "in")).lower()
                if at not in by_t:
                    by_t[at] = a
            if not by_t and fallback_anim:
                by_t[str(fallback_anim.get("type", "in")).lower()] = fallback_anim
            return {
                "source_project": rec["project"],
                "template_name": rec["template_name"],
                "sample_text": rec["sample_text"][:60],
                "default_y": rec["y"],
                "font_size": rec["font_size"],
                "font_name": rec["font_name"],
                "check_flag": rec["check_flag"],
                "style_dict": rec["style_dict"],
                "text_color": rec["text_color"],
                "background": rec["background"],
                "animations": list(by_t.values()),
            }

        best = bucket[0]
        primary_entry = _build_archetype_entry(best)
        # Collect up to 3 visually distinct style variants per archetype so videos have rich editorial variety
        variants: List[Dict[str, Any]] = [copy.deepcopy(primary_entry)]
        seen_sigs = {
            (
                best["template_name"],
                best["font_name"],
                best["background"]["background_color"],
                (best["style_dict"].get("effectStyle") or {}).get("id", ""),
            )
        }
        for cand in bucket[1:]:
            sig = (
                cand["template_name"],
                cand["font_name"],
                cand["background"]["background_color"],
                (cand["style_dict"].get("effectStyle") or {}).get("id", ""),
            )
            if sig in seen_sigs:
                continue
            # Only include rich verified variants (verified font, effectStyle, strokes, shadows, or pill background)
            if not (
                cand["font_verified"]
                or cand["background"]["enabled"]
                or cand["style_dict"].get("effectStyle")
                or cand["style_dict"].get("strokes")
            ):
                continue
            seen_sigs.add(sig)
            variants.append(_build_archetype_entry(cand))
            if len(variants) >= 3:
                break

        primary_entry["variants"] = variants
        learned_archetypes[role] = primary_entry

    # Collect authentic copywriting voice samples per role so Gemini matches the exact tone automatically
    copywriting_samples: Dict[str, List[str]] = {}
    for role, bucket in role_buckets.items():
        seen_txts = set()
        samples: List[str] = []
        for r in bucket:
            t = r["sample_text"].strip()
            if t and t not in seen_txts:
                seen_txts.add(t)
                samples.append(t[:140])
            if len(samples) >= 4:
                break
        if samples:
            copywriting_samples[role] = samples

    payload = {
        "mode": mode,
        "trained_from_projects": scanned_projects,
        "total_text_samples_analyzed": len(all_records),
        "verified_animation_count": len(all_verified_anims),
        "copywriting_voice_samples": copywriting_samples,
        "top_animations": [
            {
                "key": k,
                "count": cnt,
                "type": all_verified_anims[k].get("type"),
                "name": all_verified_anims[k].get("name") or all_verified_anims[k].get("resource_id"),
                "resource_id": all_verified_anims[k].get("resource_id"),
                "duration_ms": int(all_verified_anims[k].get("duration", 500_000)) // 1000,
                "path": all_verified_anims[k].get("path"),
            }
            for k, cnt in anim_counter.most_common(10)
        ],
        "archetypes": learned_archetypes,
        "transitions": learned_transitions,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[Learn] Mode '{mode}': analyzed {len(all_records)} text segments across {len(scanned_projects)} project(s).", flush=True)
    for role, dna in learned_archetypes.items():
        an_desc = ", ".join(f"{a.get('type')}:{a.get('name') or a.get('resource_id')}({int(a.get('duration',0))//1000}ms)" for a in dna["animations"])
        eff_id = (dna["style_dict"].get("effectStyle") or {}).get("id", "none")
        bg_c = dna["background"]["background_color"] if dna["background"]["enabled"] else "none"
        v_cnt = len(dna.get("variants") or [])
        print(f"[Learn]   {role:18s} <- {dna['source_project']} ({dna['template_name'] or 'text'}) | eff={eff_id} bg={bg_c} | variants={v_cnt} | anims=[{an_desc}]", flush=True)
    print(f"[OK] Saved Learned Text DNA -> {out_path.name}", flush=True)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="CapCut Text Style, Color & Animation Auto-Learner")
    parser.add_argument("--mode", choices=["review", "recap", "vlog", "food_silent"], required=True)
    parser.add_argument("--projects", nargs="+", required=True, help="One or more CapCut draft folder paths")
    parser.add_argument("--out", required=True, help="Output learned_text_dna_<mode>.json path")
    args = parser.parse_args()

    learn_text_dna_from_projects(
        project_dirs=[Path(p) for p in args.projects],
        mode=args.mode,
        out_path=Path(args.out),
    )


if __name__ == "__main__":
    main()
