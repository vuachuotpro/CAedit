"""
style_extractor.py - Extracts real editing DNA (pacing, B-Roll ratio, zoom punch-in,
text layout & native CapCut SFX library) from CapCut v193 draft_info.json projects.
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Dict, List, Set, Tuple


def jaccard_similarity(set_a: Set[str], set_b: Set[str]) -> float:
    if not set_a and not set_b:
        return 1.0
    union = set_a | set_b
    return round(len(set_a & set_b) / len(union), 4) if union else 0.0


def extract_style_and_sfx_from_capcut_root(
    capcut_drafts_root: Path,
    out_style_path: Path,
    out_sfx_lib_path: Path,
) -> Tuple[Dict[str, object], Dict[str, object]]:
    sfx_counter: Counter = Counter()
    sfx_templates: Dict[str, dict] = {}
    bgm_templates: Dict[str, dict] = {}
    text_y_positions: List[float] = []
    text_durations: List[int] = []
    aroll_cut_durs: List[float] = []
    broll_ratios: List[float] = []
    zoom_scales: List[float] = []
    projects_scanned = 0

    for proj in sorted(capcut_drafts_root.iterdir()):
        if not proj.is_dir() or proj.name.startswith(".") or proj.name.startswith("EROS_"):
            continue
        di = proj / "draft_info.json"
        if not di.exists():
            continue
        try:
            info = json.loads(di.read_text(encoding="utf-8"))
        except Exception:
            continue
        projects_scanned += 1
        mats = info.get("materials", {})
        amap = {a["id"]: a for a in mats.get("audios", [])}

        for tr in info.get("tracks", []):
            ttype = tr.get("type")
            for s in tr.get("segments", []):
                if ttype == "audio":
                    a = amap.get(s.get("material_id"))
                    if not a:
                        continue
                    name = (a.get("name") or Path(a.get("path", "")).name or "unknown").strip()
                    dur_ms = int(a.get("duration", 0)) // 1000
                    vol = round(float(s.get("volume", 1.0)), 3)
                    path = a.get("path", "")
                    if dur_ms <= 12000:
                        sfx_counter[name] += 1
                        if name not in sfx_templates and path and Path(path).exists():
                            sfx_templates[name] = {"material": a, "default_volume": vol, "duration_ms": dur_ms, "count": 0}
                    elif name not in bgm_templates and path and Path(path).exists():
                        bgm_templates[name] = {"material": a, "default_volume": vol, "duration_ms": dur_ms}
                elif ttype == "text":
                    dur_ms = int((s.get("target_timerange") or {}).get("duration", 0)) // 1000
                    if dur_ms > 0:
                        text_durations.append(dur_ms)
                    pos = (s.get("clip") or {}).get("transform") or {}
                    if "y" in pos:
                        text_y_positions.append(round(float(pos["y"]), 3))

        vtracks = [t for t in info.get("tracks", []) if t.get("type") == "video" and t.get("segments")]
        if vtracks:
            main_dur = sum(int((s.get("target_timerange") or {}).get("duration", 0)) for s in vtracks[0]["segments"])
            for s in vtracks[0]["segments"]:
                d = int((s.get("target_timerange") or {}).get("duration", 0)) / 1_000_000.0
                if 0.3 <= d <= 30.0:
                    aroll_cut_durs.append(d)
                sc = ((s.get("clip") or {}).get("scale") or {}).get("x", 1.0)
                if 1.01 <= sc <= 1.5:
                    zoom_scales.append(round(float(sc), 3))
            if len(vtracks) > 1 and main_dur > 0:
                broll_dur = sum(int((s.get("target_timerange") or {}).get("duration", 0)) for tr in vtracks[1:] for s in tr["segments"])
                broll_ratios.append(min(1.0, broll_dur / main_dur))

    for name, cnt in sfx_counter.items():
        if name in sfx_templates:
            sfx_templates[name]["count"] = cnt

    sfx_payload = {"sfx": sfx_templates, "bgm": bgm_templates}
    out_sfx_lib_path.parent.mkdir(parents=True, exist_ok=True)
    out_sfx_lib_path.write_text(json.dumps(sfx_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    style_payload = {
        "profile_name": "EROS_Real_Style_Extracted",
        "projects_analyzed": projects_scanned,
        "mode": "review",
        "pacing": {
            "avg_cut_seconds": round(sum(aroll_cut_durs) / len(aroll_cut_durs), 2) if aroll_cut_durs else 3.2,
            "hook_duration_seconds": 5.0,
            "jump_cut_punch_in_scale": round(sum(zoom_scales) / len(zoom_scales), 3) if zoom_scales else 1.12,
        },
        "broll": {
            "default_density": round(sum(broll_ratios) / len(broll_ratios), 2) if broll_ratios else 0.50,
            "prefer_usable_segments": True,
        },
        "typography": {
            "default_y": round(sum(text_y_positions) / len(text_y_positions), 3) if text_y_positions else 0.60,
            "avg_duration_ms": int(sum(text_durations) / len(text_durations)) if text_durations else 2400,
            "highlight_color_hex": "#FFD60A",
            "placeholder_color_hex": "#FF3B30",
        },
        "audio": {
            "bgm_ducking_db": -15.0,
            "bgm_normal_db": 0.0,
            "duck_ramp_ms": 250,
            "top_sfx": [{"name": n, "count": c, "cached": n in sfx_templates} for n, c in sfx_counter.most_common(10)],
        },
    }
    out_style_path.parent.mkdir(parents=True, exist_ok=True)
    out_style_path.write_text(json.dumps(style_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return style_payload, sfx_payload
