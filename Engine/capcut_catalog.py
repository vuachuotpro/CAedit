#!/usr/bin/env python3
"""
capcut_catalog.py - Automatic CapCut Local Asset Catalog Scanner.
Scans ALL local CapCut projects (draft_info.json + cloud template.json.bak) and resolves
real cached files under ~/Movies/CapCut/User Data/Cache/ so the app can safely use the user's
entire verified library of native CapCut transitions, SFX, and text animations (zero missing-cache errors).
"""

from __future__ import annotations

import argparse
import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from platform_compat import get_capcut_cache_root, get_capcut_drafts_root
from text_style_learner import _load_plain_capcut_json, resolve_capcut_cache_path

CAPCUT_DRAFTS_ROOT = get_capcut_drafts_root()
CAPCUT_CACHE_ROOT = get_capcut_cache_root()


def _categorize_transition(name: str) -> str:
    low = name.lower()
    if any(k in low for k in ("zoom", "phóng", "pull", "kéo")):
        return "zoom"
    if any(k in low for k in ("slide", "trượt", "pan", "lia", "whip", "left", "right", "swipe")):
        return "slide"
    if any(k in low for k in ("flash", "chớp", "glitch", "nháy", "shake", "rung")):
        return "impact"
    return "smooth"


def _categorize_sfx(name: str) -> str:
    low = name.lower()
    if any(k in low for k in ("whoosh", "swoosh", "swish", "wind", "vút", "chuyển")):
        return "whoosh"
    if any(k in low for k in ("pop", "bubble", "click", "tick", "snap", "finger", "bật", "tách")):
        return "pop"
    if any(k in low for k in ("ding", "bell", "chime", "bulb", "light", "cash", "coin", "ting")):
        return "ding"
    if any(k in low for k in ("riser", "rise", "build", "magic", "reveal", "sparkle", "shimmer")):
        return "riser"
    if any(k in low for k in ("alert", "alarm", "impact", "boom", "hit", "punch", "bass", "drop")):
        return "impact"
    if any(k in low for k in ("laugh", "meme", "funny", "wow", "fail", "boing", "comedy")):
        return "funny"
    return "accent"


def _make_alias(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug[:32] if slug else "asset"


def _resolve_audio_cache_path(raw_path: str, music_id: str = "", resource_id: str = "") -> Tuple[str, bool]:
    if raw_path and Path(raw_path).is_file():
        return raw_path, True
    music_dir = CAPCUT_CACHE_ROOT / "music"
    if music_dir.is_dir():
        for cand_id in (music_id, resource_id):
            cid = str(cand_id or "").strip()
            if not cid:
                continue
            for p in music_dir.glob(f"*{cid}*"):
                if p.is_file():
                    return str(p), True
    return raw_path or "", False


def scan_capcut_catalog(
    drafts_root: Path = CAPCUT_DRAFTS_ROOT,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Scan all CapCut projects under drafts_root, collect every verified local transition,
    SFX audio material, and text in/out animation, and save Workspace/Shared_Assets/capcut_catalog.json.
    """
    transitions: Dict[str, Dict[str, Any]] = {}
    sfx_items: Dict[str, Dict[str, Any]] = {}
    text_anims: Dict[str, Dict[str, Any]] = {}
    scanned_projects = 0

    if drafts_root.is_dir():
        for proj in sorted(drafts_root.iterdir()):
            if not proj.is_dir() or proj.name.startswith("."):
                continue
            info, _ = _load_plain_capcut_json(proj)
            if not info:
                continue
            scanned_projects += 1
            mats = info.get("materials") or {}

            # 1. Transitions
            for tr in mats.get("transitions") or []:
                tname = str(tr.get("name") or "").strip()
                eid = str(tr.get("effect_id") or tr.get("resource_id") or "").strip()
                if not tname or not eid:
                    continue
                tpath, exists = resolve_capcut_cache_path(eid, str(tr.get("path") or ""))
                if not exists:
                    continue
                if tname not in transitions:
                    tmat = copy.deepcopy(tr)
                    tmat["path"] = tpath
                    transitions[tname] = {
                        "name": tname,
                        "alias": _make_alias(tname),
                        "category": _categorize_transition(tname),
                        "effect_id": eid,
                        "duration_ms": int(round(int(tr.get("duration", 500_000) or 500_000) / 1000)),
                        "path_exists": True,
                        "material": tmat,
                    }

            # 2. Sound Effects (short audio <= 12s, including CapCut native type == "sound")
            for au in mats.get("audios") or []:
                aname = str(au.get("name") or "").strip()
                dur_us = int(au.get("duration", 0) or 0)
                atype = str(au.get("type") or "").lower()
                if not aname or dur_us <= 0 or dur_us > 12_000_000:
                    continue
                if atype not in ("sound", "sound_effect", "extract_music", "music") and not au.get("music_id"):
                    continue
                apath, exists = _resolve_audio_cache_path(
                    str(au.get("path") or ""),
                    str(au.get("music_id") or ""),
                    str(au.get("resource_id") or ""),
                )
                if not exists:
                    continue
                if aname not in sfx_items:
                    amat = copy.deepcopy(au)
                    amat["path"] = apath
                    sfx_items[aname] = {
                        "name": aname,
                        "alias": _make_alias(aname),
                        "category": _categorize_sfx(aname),
                        "duration_ms": int(round(dur_us / 1000)),
                        "default_volume": 0.85,
                        "path_exists": True,
                        "material": amat,
                    }

            # 3. Clean Text In/Out Animations (never 'loop'!)
            for ma in mats.get("material_animations") or []:
                for a in ma.get("animations") or []:
                    atype = str(a.get("type") or "").lower().strip()
                    rid = str(a.get("resource_id") or a.get("id") or "").strip()
                    if atype not in ("in", "out") or not rid:
                        continue
                    apath, exists = resolve_capcut_cache_path(rid, str(a.get("path") or ""))
                    if not exists:
                        continue
                    key = f"{atype}:{rid}"
                    if key not in text_anims:
                        text_anims[key] = {
                            "type": atype,
                            "name": str(a.get("name") or rid),
                            "resource_id": rid,
                            "duration_ms": max(300, int(round(int(a.get("duration", 600_000) or 600_000) / 1000))),
                            "path": apath,
                        }

    # 3B. Unlock ALL verified cached Transitions directly from Cache/effect + ressdk_db (even if not yet used in old drafts!)
    known_cache_transitions = [
        ("6724845717472416269", "Mix", "mix", "smooth", 500),
        ("6724239388189921806", "Black Fade", "black_fade", "smooth", 500),
        ("7548129971328290101", "Blissful Flare", "flare", "light", 500),
        ("7303835940022129153", "Film Erase", "film_erase", "retro", 500),
        ("6724226861666144779", "Pull in", "pull_in", "zoom", 467),
        ("7262258307128103425", "Tremble Zoom", "tremble_zoom", "zoom", 500),
        ("7622004647137512757", "Echo Shift", "echo_shift", "dynamic", 500),
        ("7622204319881858325", "Gallery Slide", "gallery_slide", "slide", 500),
        ("7631451154253139221", "Flash Zoom", "flash_zoom", "zoom", 467),
        ("7626594431994481927", "Fade Wipe", "fade_wipe", "wipe", 500),
    ]
    proto_trans_mat = next((v["material"] for v in transitions.values() if isinstance(v.get("material"), dict)), None)
    if proto_trans_mat is not None:
        existing_rids = {str(v.get("resource_id") or "") for v in transitions.values()}
        for tr_rid, tr_name, tr_alias, tr_cat, tr_dur_ms in known_cache_transitions:
            tpath, exists = resolve_capcut_cache_path(tr_rid, "")
            if not exists:
                continue
            if tr_rid in existing_rids:
                # Attach clean English alias onto existing localized transition too
                for v in transitions.values():
                    if str(v.get("resource_id") or "") == tr_rid:
                        v["alias"] = tr_alias
                        v["category"] = tr_cat
                continue
            tmat = copy.deepcopy(proto_trans_mat)
            tmat["name"] = tr_name
            tmat["effect_id"] = tr_rid
            tmat["resource_id"] = tr_rid
            tmat["path"] = tpath
            tmat["duration"] = tr_dur_ms * 1000
            transitions[tr_name] = {
                "name": tr_name,
                "alias": tr_alias,
                "category": tr_cat,
                "duration_ms": tr_dur_ms,
                "resource_id": tr_rid,
                "path_exists": True,
                "material": tmat,
            }

    # 4. Auto-decode official human-readable names from CapCut's local ressdk_db (read-only) & Lua scripts!
    # Eliminates blind editing on numeric-only resource_ids!
    try:
        import glob as _glob
        import os
        import sqlite3 as _sqlite3

        rids_needed = {str(v.get("resource_id") or "") for v in text_anims.values() if v.get("resource_id")}
        decoded_names: Dict[str, str] = {}

        def _walk_ressdk_json(obj: Any) -> None:
            if isinstance(obj, dict):
                rid_val = str(obj.get("effect_id") or obj.get("id") or obj.get("resource_id") or "")
                nm_val = obj.get("name") or obj.get("title")
                if rid_val in rids_needed and isinstance(nm_val, str) and nm_val.strip() and rid_val not in decoded_names:
                    decoded_names[rid_val] = nm_val.strip()
                for vv in obj.values():
                    _walk_ressdk_json(vv)
            elif isinstance(obj, list):
                for it in obj:
                    _walk_ressdk_json(it)

        db_glob = str(CAPCUT_CACHE_ROOT / "ressdk_db" / "**" / "*.db")
        for dbf in _glob.glob(db_glob, recursive=True):
            if len(decoded_names) >= len(rids_needed):
                break
            try:
                conn = _sqlite3.connect(f"file:{dbf}?mode=ro", uri=True)
                cur = conn.cursor()
                tbls = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                if "http_cache" in tbls:
                    for row in cur.execute("SELECT * FROM http_cache").fetchall():
                        for col in row:
                            if isinstance(col, str) and col.startswith("{"):
                                if any(r in col for r in rids_needed if r not in decoded_names):
                                    try:
                                        _walk_ressdk_json(json.loads(col))
                                    except Exception:
                                        pass
                conn.close()
            except Exception:
                pass

        # Fallback: decode from Lua script filenames inside effect cache folder (e.g. ShrinkIn.lua -> Shrink In)
        lua_name_map = {
            "ShrinkIn.lua": "Shrink In",
            "EnlargeIn.lua": "Enlarge In",
            "BounceIn.lua": "Bounce In",
            "PrinterOne.lua": "Type 1",
            "PrinterTwo.lua": "Type 2",
            "Appear.lua": "Fade In",
        }
        for item in text_anims.values():
            rid = str(item.get("resource_id") or "")
            if rid in decoded_names:
                item["name"] = decoded_names[rid]
                item["decoded"] = True
            elif str(item.get("name") or "").isdigit():
                ep = str(item.get("path") or "")
                if ep and os.path.isdir(ep):
                    for lfn, nice_name in lua_name_map.items():
                        if os.path.exists(os.path.join(ep, lfn)):
                            item["name"] = nice_name
                            item["decoded"] = True
                            break
    except Exception:
        pass

    payload = {
        "scanned_projects": scanned_projects,
        "summary": {
            "transitions_count": len(transitions),
            "sfx_count": len(sfx_items),
            "text_animations_count": len(text_anims),
            "decoded_text_animations_count": sum(1 for v in text_anims.values() if not str(v.get("name", "")).isdigit()),
        },
        "transitions": transitions,
        "sfx": sfx_items,
        "text_animations": list(text_anims.values()),
    }

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan local CapCut projects & Cache into a verified Asset Catalog.")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parent.parent / "Workspace/Shared_Assets/capcut_catalog.json"),
        help="Output catalog JSON path",
    )
    args = parser.parse_args()
    out_p = Path(args.out)
    data = scan_capcut_catalog(out_path=out_p)
    s = data["summary"]
    print(
        f"[Catalog] Scanned {data['scanned_projects']} CapCut project(s) -> "
        f"{s['transitions_count']} transitions, {s['sfx_count']} SFX, {s['text_animations_count']} text in/out animations -> {out_p.name}",
        flush=True,
    )


if __name__ == "__main__":
    main()
