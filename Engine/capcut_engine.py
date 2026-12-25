#!/usr/bin/env python3
"""
capcut_engine.py - CapCut macOS (v193 / schema 360000) JSON Engine, Pre-Open Gate & Draft Registry Injector.
Clones the verified native CapCut template from Workspace/CapCut_Templates/Sample_Draft/ so generated
projects open cleanly inside CapCut Desktop without corruption errors.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_ENGINE_DIR = Path(__file__).resolve().parent
_BUNDLE_SITE = _ENGINE_DIR.parent / "python_site"
if _BUNDLE_SITE.is_dir() and str(_BUNDLE_SITE) not in sys.path:
    sys.path.insert(0, str(_BUNDLE_SITE))
if str(_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIR))

from audio_vad import analyze_audio_loudness_profile, compute_asmr_auto_gain, compute_segment_auto_gain, extract_audio_pcm_in_memory
from layout_engine import (
    apply_3layer_sound_design,
    apply_editor_polish,
    build_capcut_styled_runs,
    build_cinematic_motion_keyframes,
    build_qc_summary,
    build_subtle_zoom_keyframes,
    compute_sandwich_layout,
    extract_inline_highlights,
    measure_and_wrap_text,
    sync_overlays_to_speech_words,
)
from media_inspector import inspect_media, is_sony_slog3_file
from capcut_transition_puller import CapCutSfxPuller, CapCutTextAnimationPuller, CapCutTransitionPuller, heal_local_effect_path
from srt_helper import write_srt_file
from text_system import build_video_text_palette, resolve_text_design
from theme_packs import auto_select_theme_pack, get_theme_pack_by_id, resolve_or_pull_font
from timeline_compiler import compile_timeline


def _sanitize_human_text_punctuation(text: str) -> str:
    """Core human typography rule: replace long dashes (em/en dash) with '-' and single middle dots/bullets with ':'."""
    if not text:
        return text
    out_lines: List[str] = []
    for line in text.splitlines():
        s = line
        # Numeric ranges like 5-10 stay tight without spaces; word dashes get clean ' - '
        s = re.sub(r"(?<=\d)[\u2014\u2013\u2015](?=\d)", "-", s)
        s = re.sub(r"\s*[\u2014\u2013\u2015]\s*", " - ", s)
        # Leading middle-dot bullet -> '-', mid-line single dot / bullet separator -> ': '
        s = re.sub(r"^\s*[\u00b7\u2022\u2219\u2027]\s*", "- ", s)
        s = re.sub(r"\s*[\u00b7\u2022\u2219\u2027]\s*", ": ", s)
        s = re.sub(r" {2,}", " ", s).strip()
        out_lines.append(s)
    return "\n".join(out_lines)


def log(tag: str, message: str) -> None:
    print(f"[{tag}] {message}", flush=True)


def sanitize_ai_json(raw_text: str) -> Dict[str, Any]:
    """Strip markdown fences or prose chatter and parse the core JSON object."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            cleaned = cleaned[first_brace : last_brace + 1]
    return json.loads(cleaned)


def pre_open_gate(plan: Dict[str, Any], allow_missing_files: bool = False) -> Tuple[bool, List[str]]:
    """
    Pre-Open Gate (Safety Audit):
    Verify every referenced file path exists on disk and every segment satisfies in_ms < out_ms.
    """
    errors: List[str] = []
    timeline = plan.get("timeline", {})
    video_segments = timeline.get("video_segments", [])
    audio_segments = timeline.get("audio_segments", [])

    if not video_segments and not audio_segments:
        errors.append("Timeline is empty: no video_segments or audio_segments found.")

    for idx, seg in enumerate(video_segments):
        path_str = seg.get("file_path", "")
        in_ms = seg.get("in_ms", 0)
        out_ms = seg.get("out_ms", 0)
        if not path_str:
            errors.append(f"video_segments[{idx}]: missing file_path")
        elif not allow_missing_files and not Path(path_str).is_file():
            errors.append(f"video_segments[{idx}]: file not found on disk -> {path_str}")
        if out_ms <= in_ms:
            errors.append(f"video_segments[{idx}]: invalid time range (in_ms={in_ms} >= out_ms={out_ms})")

    for idx, seg in enumerate(audio_segments):
        path_str = seg.get("file_path", "")
        in_ms = seg.get("in_ms", 0)
        out_ms = seg.get("out_ms", 0)
        if not path_str:
            errors.append(f"audio_segments[{idx}]: missing file_path")
        elif not allow_missing_files and not Path(path_str).is_file():
            errors.append(f"audio_segments[{idx}]: file not found on disk -> {path_str}")
        if out_ms <= in_ms:
            errors.append(f"audio_segments[{idx}]: invalid time range (in_ms={in_ms} >= out_ms={out_ms})")

    return len(errors) == 0, errors


def ensure_capcut_closed_live_mode() -> None:
    """Process Check: Safely terminate CapCut before touching live project registry (macOS + Windows)."""
    if sys.platform.startswith("win"):
        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            check = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq CapCut.exe", "/NH"],
                capture_output=True, text=True, check=False, creationflags=cflags,
            )
            if "capcut.exe" in (check.stdout or "").lower():
                log("Process", "CapCut is currently running on Windows. Sending safe close...")
                subprocess.run(
                    ["taskkill", "/IM", "CapCut.exe", "/T", "/F"],
                    capture_output=True, check=False, creationflags=cflags,
                )
                time.sleep(1.5)
                log("Process", "CapCut terminated safely.")
            else:
                log("Process", "CapCut is not running. Safe to write.")
        except Exception as exc:
            log("Process", f"Skip Windows CapCut process check ({exc}).")
        return

    check = subprocess.run(["pgrep", "-x", "CapCut"], capture_output=True, text=True, check=False)
    if check.returncode == 0 and check.stdout.strip():
        log("Process", "CapCut is currently running. Sending safe quit...")
        subprocess.run(["osascript", "-e", 'tell application "CapCut" to quit'], check=False)
        time.sleep(1.5)
        recheck = subprocess.run(["pgrep", "-x", "CapCut"], capture_output=True, text=True, check=False)
        if recheck.returncode == 0:
            subprocess.run(["killall", "-TERM", "CapCut"], check=False)
            time.sleep(1.0)
        log("Process", "CapCut terminated safely.")
    else:
        log("Process", "CapCut is not running. Safe to write.")


def _new_uuid() -> str:
    return str(uuid.uuid4()).upper()


def _probe_video_specs(file_path: str, cache: Dict[str, Tuple[int, int, int]]) -> Tuple[int, int, int]:
    """Return (width, height, duration_us) for a video file."""
    if file_path in cache:
        return cache[file_path]
    p = Path(file_path)
    if p.exists():
        meta = inspect_media(p)
        specs = (meta.width or 1920, meta.height or 1080, max(1_000_000, meta.duration_ms * 1000))
    else:
        specs = (1080, 1920, 10_000_000)
    cache[file_path] = specs
    return specs


def build_capcut_project(
    plan: Dict[str, Any],
    sample_dir: Path,
    output_root: Path,
) -> Tuple[Path, Dict[str, Any]]:
    """
    Build a complete, valid CapCut macOS project folder cloned from Sample_Draft.
    """
    sample_info_path = sample_dir / "draft_info.json"
    sample_meta_path = sample_dir / "draft_meta_info.json"
    if not sample_info_path.exists() or not sample_meta_path.exists():
        raise FileNotFoundError(f"CapCut Sample_Draft templates missing in {sample_dir}")

    sample_info = json.loads(sample_info_path.read_text(encoding="utf-8"))
    sample_meta = json.loads(sample_meta_path.read_text(encoding="utf-8"))

    # Extract reusable object prototypes from the real CapCut draft
    proto_video = copy.deepcopy(sample_info["materials"]["videos"][0])
    proto_speed = copy.deepcopy(sample_info["materials"]["speeds"][0])
    proto_canvas = copy.deepcopy(sample_info["materials"]["canvases"][0])
    proto_scm = copy.deepcopy(sample_info["materials"]["sound_channel_mappings"][0])
    proto_anim = copy.deepcopy(sample_info["materials"]["material_animations"][0])
    proto_placeholder = copy.deepcopy(sample_info["materials"]["placeholder_infos"][0])
    proto_vocal = copy.deepcopy(sample_info["materials"]["vocal_separations"][0])
    proto_color = copy.deepcopy(sample_info["materials"]["material_colors"][0])
    proto_track = copy.deepcopy(sample_info["tracks"][0])
    proto_seg = copy.deepcopy(sample_info["tracks"][0]["segments"][0])

    # Load EROS Signature Oswald-Bold Text Styles & Cached Subtle Text In-Animation
    oswald_styles_path = sample_dir / "eros_oswald_styles.json"
    oswald_styles = json.loads(oswald_styles_path.read_text(encoding="utf-8")) if oswald_styles_path.exists() else {}
    proto_oswald_callout = copy.deepcopy(oswald_styles["oswald_callout"]["text_material"]) if "oswald_callout" in oswald_styles else None
    proto_oswald_caption = copy.deepcopy(oswald_styles["oswald_caption"]["text_material"]) if "oswald_caption" in oswald_styles else None
    proto_oswald_seg = copy.deepcopy(oswald_styles["oswald_caption"]["text_segment"]) if "oswald_caption" in oswald_styles and oswald_styles["oswald_caption"].get("text_segment") else None

    text_anim_path = sample_dir / "eros_text_animations.json"
    text_anims = json.loads(text_anim_path.read_text(encoding="utf-8")) if text_anim_path.exists() else {}
    proto_text_in_anim = copy.deepcopy(text_anims.get("in")) if text_anims.get("in") else None
    if isinstance(proto_text_in_anim, dict):
        healed_proto_anim = heal_local_effect_path(
            str(proto_text_in_anim.get("path") or ""),
            str(proto_text_in_anim.get("resource_id") or ""),
        )
        if healed_proto_anim:
            proto_text_in_anim["path"] = healed_proto_anim
        else:
            # Never inject a broken cross-machine macOS `/Users/...` path into Windows CapCut drafts!
            proto_text_in_anim = None

    # Load harvested native CapCut Tech Text Templates (heal cross-machine artistEffect cache paths!)
    tech_tpl_path = sample_dir / "eros_tech_text_templates.json"
    tech_text_templates: Dict[str, Dict[str, Any]] = {}
    if tech_tpl_path.exists():
        try:
            from platform_compat import get_capcut_cache_root as _get_cc_cache_root
            local_artist_dir = _get_cc_cache_root() / "artistEffect"
            raw_tpls = json.loads(tech_tpl_path.read_text(encoding="utf-8"))
            for tk, tv in raw_tpls.items():
                tt_meta = tv.get("text_template") or {}
                tpath = str(tt_meta.get("path") or "")
                teid = str(tt_meta.get("effect_id") or tt_meta.get("resource_id") or "")
                if tpath and Path(tpath).exists():
                    tech_text_templates[tk] = tv
                elif teid and (local_artist_dir / teid).is_dir():
                    cands = [c for c in sorted((local_artist_dir / teid).iterdir()) if c.is_dir() and not c.name.endswith("_tmp")]
                    if cands:
                        tv_healed = copy.deepcopy(tv)
                        tv_healed["text_template"]["path"] = str(cands[0])
                        tech_text_templates[tk] = tv_healed
        except Exception:
            tech_text_templates = {}

    # Load native Text & Audio prototypes from user's real 1126 edit (exact audio seg & fallback text track)
    ref_1126_path = sample_dir / "reference_1126_draft_info.json"
    proto_text_mat = proto_oswald_callout
    proto_text_track = None
    proto_text_seg = proto_oswald_seg
    proto_audio_track = None
    proto_audio_seg = None
    if ref_1126_path.exists():
        ref_1126 = json.loads(ref_1126_path.read_text(encoding="utf-8"))
        if proto_text_mat is None and ref_1126.get("materials", {}).get("texts"):
            proto_text_mat = copy.deepcopy(ref_1126["materials"]["texts"][0])
        for tr in ref_1126.get("tracks", []):
            if tr.get("type") == "text" and tr.get("segments") and proto_text_track is None:
                proto_text_track = copy.deepcopy(tr)
                if proto_text_seg is None:
                    proto_text_seg = copy.deepcopy(tr["segments"][0])
            elif tr.get("type") == "audio" and tr.get("segments") and proto_audio_track is None:
                proto_audio_track = copy.deepcopy(tr)
                proto_audio_seg = copy.deepcopy(tr["segments"][0])

    # Load user's extracted Native CapCut SFX library
    sfx_lib_path = sample_dir.parent.parent / "Shared_Assets" / "capcut_sfx_library.json"
    sfx_lib_data = json.loads(sfx_lib_path.read_text(encoding="utf-8")) if sfx_lib_path.exists() else {"sfx": {}, "bgm": {}}
    sfx_alias_map = {
        "lightbulb": "Culin. It looks like a light bulb mark is on the head.",
        "cutlin": "Culin. It looks like a light bulb mark is on the head.",
        "culin": "Culin. It looks like a light bulb mark is on the head.",
        "ding": "Ding",
        "bell": 'Bell ring "ding!"',
        "magic_reveal": "Magic reveal",
        "glitter": "Glitter glitter / Glocken beautiful rising sound",
        "alert": "UI Prompt",
        "warning": "UI Prompt",
        "alert_soft": "UI Hint",
        "snap": "UI Hint",
        "finger_snap": "Snap Finger 2",
        "whoosh": "Swish",
        "swoosh": "Swish",
        "swish": "Swish",
        "transition_sfx": "Transition E8",
        "wave": "Wave",
        "camera_shutter": "click (camera shutter sound single shot)(1111055)",
        "mouse_click": "Mouse click 1",
        "pop": "[System sound set 01-popup](17675)",
        "popup": "[System sound set 01-popup](17675)",
        "switch_pop": "Picone! Switch sound 5(945796)",
        "ui_hint": "UI Hint",
        "ui_prompt": "UI Prompt",
        "ui_tips": "UI Tips",
        "typing": "UI Hint",
        "keyboard_typing": "Realistic sound effects for typing on keyboards",
        "cash_register": "Money, coin, cash register, shop, accounting 1",
        "coin": "coin! Get shop item 6",
        "correct": "UI Tips",
        "quiz_correct": "Quiz correct answer (Ping Pong)",
        "wrong": "Wrong Answer",
        "quiz_wrong": "Wrong Answer",
        "wrong_soft": "Boooo (wrong answer, wrong)(1040571)",
        "boo": "Boooo (wrong answer, wrong)(1040571)",
        "punch": "Damage hitting punch",
        "explosion": "Explosion",
        "brass_ending": "A happy brass ending(1366692)",
    }

    # Load Culinary Style (1125_tr + 1126_tr) Native Transitions & Verified Local CapCut Asset Catalog
    food_assets_path = sample_dir / "eros_food_silent_assets.json"
    food_assets = json.loads(food_assets_path.read_text(encoding="utf-8")) if food_assets_path.exists() else {}
    food_transitions_lib = dict(food_assets.get("transitions", {}))
    transition_alias_map = {
        "mix": "Kết hợp",
        "dissolve": "Kết hợp",
        "smooth": "Kết hợp",
        "black_fade": "Black Fade",
        "flare": "Blissful Flare",
        "film_erase": "Film Erase",
        "pull_in": "Kéo vào",
        "zoom": "Kéo vào",
        "tremble_zoom": "Tremble Zoom",
        "echo_shift": "Echo Shift",
        "zoom_slide": "Trượt phóng to",
        "slide": "Trượt thư viện ảnh",
        "gallery_slide": "Trượt thư viện ảnh",
        "flash_zoom": "Flash Zoom",
        "fade_wipe": "Fade Wipe",
        "slow_blur": "Mờ chậm",
        "color_shift": "Chuyển màu",
        "expand_view": "Tầm nhìn mở rộng",
        "fade_zoom": "Giảm dần zoom",
        "film_flash": "Lóe phim",
        "blur_switch": "Đổi mờ",
        "frame_pop": "Bật khung",
        "glitch_flash": "Glitch flash ii",
    }
    catalog_path = sample_dir.parent.parent / "Shared_Assets" / "capcut_catalog.json"
    catalog_transition_ids: Dict[str, str] = {}
    catalog_in_anims: List[Dict[str, Any]] = []
    catalog_out_anims: List[Dict[str, Any]] = []
    if catalog_path.exists():
        try:
            cat_data = json.loads(catalog_path.read_text(encoding="utf-8"))
            for tname, tentry in (cat_data.get("transitions") or {}).items():
                alias_k = str(tentry.get("alias") or "").lower()
                t_eid = str(tentry.get("effect_id") or (tentry.get("material") or {}).get("effect_id") or "").strip()
                t_path = str((tentry.get("material") or {}).get("path") or tentry.get("path") or "").strip()
                if t_eid:
                    catalog_transition_ids.setdefault(tname.lower(), t_eid)
                    if alias_k:
                        catalog_transition_ids.setdefault(alias_k, t_eid)
                healed_tp = heal_local_effect_path(t_path, t_eid)
                if healed_tp:
                    healed_entry = copy.deepcopy(tentry)
                    healed_entry["path"] = healed_tp
                    if isinstance(healed_entry.get("material"), dict):
                        healed_entry["material"]["path"] = healed_tp
                    food_transitions_lib.setdefault(tname, healed_entry)
                    if alias_k:
                        transition_alias_map.setdefault(alias_k, tname)
            for sname, sentry in (cat_data.get("sfx") or {}).items():
                if sentry.get("path_exists"):
                    sfx_lib_data.setdefault("sfx", {}).setdefault(sname, sentry)
                    salias = str(sentry.get("alias") or "").lower()
                    if salias:
                        sfx_alias_map.setdefault(salias, sname)
            for ta in (cat_data.get("text_animations") or []):
                tpath = str(ta.get("path") or "")
                trid = str(ta.get("resource_id") or "")
                ttype = str(ta.get("type") or "").lower()
                healed_ta = heal_local_effect_path(tpath, trid)
                if healed_ta and trid:
                    ta_copy = dict(ta)
                    ta_copy["path"] = healed_ta
                    if ttype == "in":
                        catalog_in_anims.append(ta_copy)
                    elif ttype == "out":
                        catalog_out_anims.append(ta_copy)
            if catalog_in_anims:
                log("Catalog", f"Loaded {len(catalog_in_anims)} verified CapCut 'in' & {len(catalog_out_anims)} 'out' text animations.")
        except Exception:
            pass

    # Auto-detect style mode and load Learned Text DNA (exact colors, strokes, shadows, effectStyle & animations)
    timeline_preview = plan.get("timeline", {})
    text_specs_preview = timeline_preview.get("text_segments", [])
    has_food_arch = any(
        str(t.get("archetype") or t.get("style") or "").lower().startswith("food_")
        for t in text_specs_preview
    )
    detected_mode = str(plan.get("director_mode") or plan.get("mode") or ("food_silent" if has_food_arch else "review")).lower()
    from platform_compat import get_capcut_backups_dir, get_motion_cache_dir, get_style_profiles_dir
    style_profiles_env = os.environ.get("CAEDIT_STYLE_PROFILES_DIR", "").strip()
    shared_sp = get_style_profiles_dir()
    style_profiles_dir = Path(style_profiles_env) if style_profiles_env else (shared_sp if shared_sp.is_dir() else (sample_dir.parent.parent / "Style_Profiles"))
    learned_dna_path = style_profiles_dir / f"learned_text_dna_{detected_mode}.json"
    learned_dna = json.loads(learned_dna_path.read_text(encoding="utf-8")) if learned_dna_path.exists() else {}
    learned_archetypes: Dict[str, Dict[str, Any]] = learned_dna.get("archetypes", {})
    if isinstance(learned_dna.get("transitions"), dict):
        food_transitions_lib.update(learned_dna["transitions"])
    if learned_archetypes:
        log("StyleDNA", f"Loaded learned Text+Animation DNA ({detected_mode}) from {learned_dna_path.name} ({len(learned_archetypes)} archetypes)")

    # Load User Curated Asset Library (`caedit_asset_library.json` from Text - Effect - Sound tab)
    user_video_effects_lib: Dict[str, Dict[str, Any]] = {}
    user_role_templates: Dict[str, List[str]] = {}
    user_curated_text_items: List[Dict[str, Any]] = []
    user_curated_transitions: List[str] = []
    asset_lib_cands = [
        style_profiles_dir / "caedit_asset_library.json",
        get_style_profiles_dir() / "caedit_asset_library.json",
        Path.home() / "Library" / "Application Support" / "CAedit" / "Style_Profiles" / "caedit_asset_library.json",
    ]
    asset_lib_path = next((p for p in asset_lib_cands if p.is_file()), None)
    if asset_lib_path is not None:
        try:
            alib = json.loads(asset_lib_path.read_text(encoding="utf-8"))
            al_counts = {"text_tpl": 0, "text_style": 0, "video_effect": 0, "transition": 0, "sfx": 0}
            fallback_seg_proto = (tech_text_templates.get("movie_titles") or {}).get("segment_proto")
            for item in alib.get("items") or []:
                if not item.get("enabled", True):
                    continue
                modes_list = item.get("modes") or []
                if modes_list and detected_mode not in modes_list:
                    continue
                kind = str(item.get("kind") or "")
                iname = str(item.get("name") or "").strip()
                ai_role = str(item.get("ai_role") or "").strip().lower()
                payload = item.get("capcut_payload") or {}
                if not iname or not isinstance(payload, dict):
                    continue
                if kind == "transition" and isinstance(payload.get("material"), dict):
                    food_transitions_lib[iname] = {
                        "name": iname,
                        "duration_ms": int(payload.get("duration_ms") or 500),
                        "material": payload["material"],
                    }
                    transition_alias_map[iname.lower()] = iname
                    user_curated_transitions.append(iname)
                    al_counts["transition"] += 1
                elif kind == "sfx" and isinstance(payload.get("material"), dict):
                    sfx_lib_data.setdefault("sfx", {})[iname] = {
                        "name": iname,
                        "path": str(item.get("audio_path") or payload["material"].get("path") or ""),
                        "duration_ms": int(item.get("duration_ms") or 1000),
                        "material": payload["material"],
                    }
                    sfx_alias_map[iname.lower()] = iname
                    al_counts["sfx"] += 1
                elif kind == "video_effect" and isinstance(payload.get("material"), dict):
                    user_video_effects_lib[iname.lower()] = payload["material"]
                    al_counts["video_effect"] += 1
                elif kind == "text" and item.get("subtype") == "text_template" and fallback_seg_proto is not None:
                    tpl_mat = payload.get("template_material")
                    child_tmats = payload.get("child_text_materials") or []
                    if isinstance(tpl_mat, dict) and child_tmats and isinstance(child_tmats[0], dict):
                        tkey = iname.lower()
                        tech_text_templates[tkey] = {
                            "text_template": tpl_mat,
                            "text_material": child_tmats[0],
                            "segment_proto": payload.get("segment_proto") if isinstance(payload.get("segment_proto"), dict) else fallback_seg_proto,
                            "extra_materials": list(payload.get("extra_materials") or []),
                            "calibrated_land_scale": payload.get("calibrated_land_scale"),
                            "calibrated_port_scale": payload.get("calibrated_port_scale"),
                            "calibrated_font_size": payload.get("calibrated_font_size"),
                        }
                        if ai_role:
                            user_role_templates.setdefault(ai_role, []).append(tkey)
                        user_curated_text_items.append(item)
                        al_counts["text_tpl"] += 1
                elif kind == "text" and item.get("subtype") == "text_style":
                    if isinstance(payload.get("text_material"), dict):
                        user_curated_text_items.append(item)
                        al_counts["text_style"] += 1
            if sum(al_counts.values()) > 0:
                log("AssetLib", f"Loaded curated Asset Library ({detected_mode}): {al_counts['text_tpl']} TextTpl, {al_counts['text_style']} TextStyle, {al_counts['video_effect']} VFX, {al_counts['transition']} Transition, {al_counts['sfx']} SFX")
        except Exception as al_exc:
            log("WARN", f"Skipped caedit_asset_library.json: {al_exc}")

    # Resolve Active Theme Pack (explicit `theme_pack_id` / env `CAEDIT_THEME_PACK_ID`, or auto-matched after SRT compile!)
    requested_pack_id = str(plan.get("theme_pack_id") or os.environ.get("CAEDIT_THEME_PACK_ID", "auto")).strip()
    active_theme_pack: Optional[Dict[str, Any]] = None
    if requested_pack_id and requested_pack_id != "auto":
        active_theme_pack = get_theme_pack_by_id(requested_pack_id)
        if active_theme_pack is not None:
            log("ThemePack", f"Active Theme Pack: '{active_theme_pack['name']}' (id={active_theme_pack['id']})")

    # Build initial palette (refreshed after SRT compile if pack == "auto"!)
    video_text_palette = build_video_text_palette(
        curated_text_items=user_curated_text_items,
        detected_mode=detected_mode,
        log_fn=log if active_theme_pack is not None else None,
        active_theme_pack=active_theme_pack,
    )

    # Lazy CapCut transition, text animation & SFX auto-pullers (index ressdk_db once on first missing effect)
    transition_puller = CapCutTransitionPuller(catalog_path=catalog_path, log_fn=log)
    text_anim_puller = CapCutTextAnimationPuller(log_fn=log)
    sfx_puller = CapCutSfxPuller(catalog_path=catalog_path, log_fn=log)

    # Clear all material arrays while preserving every required CapCut schema key
    draft_info = copy.deepcopy(sample_info)
    for k, v in draft_info["materials"].items():
        if isinstance(v, list):
            draft_info["materials"][k] = []

    project_id = _new_uuid()
    timeline_id = _new_uuid()
    project_name = plan.get("project_name") or f"EROS_AutoEdit_{int(time.time())}"
    safe_folder_name = re.sub(r"[^A-Za-z0-9_\- ]", "_", project_name).strip()
    project_dir = output_root / safe_folder_name
    project_dir.mkdir(parents=True, exist_ok=True)

    now_sec = int(time.time())
    now_us = int(time.time() * 1_000_000)

    # CRITICAL CapCut v193 invariant: draft_info["id"] MUST match Timelines/project.json main_timeline_id
    draft_info["id"] = timeline_id
    draft_info["name"] = project_name
    draft_info["create_time"] = now_sec
    draft_info["update_time"] = now_sec
    draft_info["path"] = ""
    draft_info["static_cover_image_path"] = ""
    draft_info["tracks"] = []

    # Prepare tracks
    aroll_track = copy.deepcopy(proto_track)
    aroll_track["id"] = _new_uuid()
    aroll_track["type"] = "video"
    aroll_track["flag"] = 0
    aroll_track["attribute"] = 0
    aroll_track["segments"] = []

    broll_track = copy.deepcopy(proto_track)
    broll_track["id"] = _new_uuid()
    broll_track["type"] = "video"
    broll_track["flag"] = 0
    broll_track["attribute"] = 0
    broll_track["segments"] = []

    timeline = plan.get("timeline", {})
    video_segments = timeline.get("video_segments", [])
    probe_cache: Dict[str, Tuple[int, int, int]] = {}
    meta_materials_map: Dict[str, Dict[str, Any]] = {}
    total_duration_us = 0

    # Pre-probe unique video files and determine project aspect ratio via MAJORITY VOTE
    portrait_votes = 0
    landscape_votes = 0
    first_dims: Tuple[int, int] = (1080, 1920)
    seen_vote_paths = set()
    for idx, seg_spec in enumerate(video_segments):
        fp = seg_spec["file_path"]
        w, h, _ = _probe_video_specs(fp, probe_cache)
        if idx == 0:
            first_dims = (1080, 1920) if h > w else (1920, 1080)
        if fp not in seen_vote_paths:
            seen_vote_paths.add(fp)
            if h > w:
                portrait_votes += 1
            else:
                landscape_votes += 1

    # Also allow explicit aspect hint from plan if votes tie
    plan_aspect = str(plan.get("project_aspect_ratio", "")).strip()
    if portrait_votes > landscape_votes:
        is_portrait_project = True
    elif landscape_votes > portrait_votes:
        is_portrait_project = False
    elif plan_aspect == "9:16":
        is_portrait_project = True
    elif plan_aspect == "16:9":
        is_portrait_project = False
    else:
        is_portrait_project = first_dims[1] > first_dims[0]

    canvas_dims = (1080, 1920) if is_portrait_project else (1920, 1080)
    canvas_ratio = "9:16" if is_portrait_project else "16:9"
    log("Canvas", f"Majority vote -> {canvas_ratio} (portrait={portrait_votes}, landscape={landscape_votes}) -> {canvas_dims[0]}x{canvas_dims[1]}")

    # EARLY SFX BINDING (Step 0 — BEFORE ANY Ripple / Repack / SRT / WordSync / Polish!):
    # Bind every SFX event directly onto its owning `text_segment`, `motion_overlay`, or `video_segment`
    # while timestamps are still in Gemini's original coordinate space!
    # Wherever the owner moves during Repack / B-Roll Snap / WordSync / Polish, its SFX travels
    # WITH IT at exact 0ms offset — ZERO drift, ZERO ghost duplicates, and ZERO deleted SFX!
    text_segments_spec = timeline.get("text_segments", [])
    motion_overlays_spec = timeline.get("motion_overlays", []) or []
    raw_sfx_spec = list(timeline.get("sfx_events", []) or [])
    standalone_sfx_spec: List[Dict[str, Any]] = []

    # 1. DETERMINISTIC SINGLE-SOURCE-OF-TRUTH TIMELINE COMPILER:
    #    - Packs A-Roll sequentially (0ms gaps/overlaps) + SmoothCut
    #    - Anchors B-Roll, Text & Motion cleanly via 1-based `srt_from` cue ID, source-ms, or global `sync_keyword`
    #    - Moves paired SFX in exact lock-step (0ms offset) with their owner Text/Motion BEFORE binding
    #    - ZERO duplicate shifts, ZERO +-5000ms refusal, ZERO bogus ripple/repack teleportation!
    compiled = compile_timeline(
        plan,
        detected_mode=detected_mode,
        get_full_dur_ms=lambda fp: (_probe_video_specs(fp, probe_cache)[2] // 1000) if fp else 0,
        log_fn=log,
        max_broll_ms=6500,
    )
    tl_cues = compiled.get("tl_cues") or []
    first_aroll_dir = compiled.get("first_cache_dir")
    if tl_cues and first_aroll_dir:
        srt_out = write_srt_file(tl_cues, first_aroll_dir / f"{safe_folder_name}_timeline.srt")
        if srt_out:
            log("SRT", f"Exported Timeline-Synced SRT ({len(tl_cues)} cues) -> Analysis_Cache/{srt_out.name}")

    # Auto-Select Theme Pack from SRT subtitles & mood when user left Theme Pack on "auto"!
    if detected_mode != "food_silent" and active_theme_pack is None:
        srt_corpus = " ".join(str(c.get("text") or "") for c in tl_cues)
        hints_corpus = f"{project_name} " + " ".join(str(t.get("text") or "") for t in text_segments_spec)
        active_theme_pack, auto_reason = auto_select_theme_pack(
            mode=detected_mode,
            srt_text=srt_corpus,
            hints_text=hints_corpus,
            vibe_text=str(plan.get("detected_vibe") or ""),
        )
        if active_theme_pack is not None:
            log("ThemePack", auto_reason)
        video_text_palette = build_video_text_palette(
            curated_text_items=user_curated_text_items,
            detected_mode=detected_mode,
            log_fn=log,
            active_theme_pack=active_theme_pack,
        )

    # 2. BIND SFX TO OWNER OVERLAYS (runs AFTER Timeline Compiler so paired SFX sit at EXACT 0ms offset!)
    raw_sfx_spec = list(timeline.get("sfx_events", []) or [])
    standalone_sfx_spec = []
    for ev in raw_sfx_spec:
        stype = str(ev.get("sfx_type") or "").lower().strip()
        if not stype:
            continue
        st_raw = ev.get("start_ms") if ev.get("start_ms") is not None else ev.get("timeline_start_ms", ev.get("time_ms", 0))
        ev_ms = max(0, int(st_raw or 0))
        ev_vol = float(ev.get("volume", 0.65) or 0.65)

        best_t = None
        best_t_dist = 751
        for ts in text_segments_spec:
            ts_ms = max(0, int(ts.get("start_ms") if ts.get("start_ms") is not None else ts.get("timeline_start_ms", 0)))
            d = abs(ts_ms - ev_ms)
            if d < best_t_dist:
                best_t_dist = d
                best_t = ts
        if best_t is not None:
            chosen_stype = str(best_t.get("sfx_type") or stype).lower().strip()
            best_t["_bound_sfx"] = {"sfx_type": chosen_stype, "volume": ev_vol}
            continue

        best_m = None
        best_m_dist = 751
        for mo in motion_overlays_spec:
            mo_ms = max(0, int(mo.get("start_ms", 0)))
            d = abs(mo_ms - ev_ms)
            if d < best_m_dist:
                best_m_dist = d
                best_m = mo
        if best_m is not None:
            best_m.setdefault("_bound_sfx", {"sfx_type": stype, "volume": ev_vol})
            continue

        best_v = None
        best_v_dist = 451
        for vs in video_segments:
            vs_ms = max(0, int(vs.get("timeline_start_ms", 0)))
            if vs_ms <= 0:
                continue
            d = abs(vs_ms - ev_ms)
            if d < best_v_dist:
                best_v_dist = d
                best_v = vs
        if best_v is not None:
            best_v.setdefault("_bound_sfx", {"sfx_type": stype, "volume": ev_vol})
            continue

        standalone_sfx_spec.append(ev)

    sfx_events_spec = standalone_sfx_spec

    # Word-level sync was already executed deterministically by `compile_timeline` above!
    # We obey AI Cloud's exact B-Roll in_ms/out_ms/timeline_start_ms (no silent ±850ms stretching/shifting!).
    sync_stats = {
        "text_word_synced": int((compiled.get("stats") or {}).get("text_anchored", 0)),
        "motion_word_synced": int((compiled.get("stats") or {}).get("motion_anchored", 0)),
        "sfx_co_shifted": int((compiled.get("stats") or {}).get("sfx_followed", 0)),
    }
    polish_stats = apply_editor_polish(video_segments, text_segments_spec, mode=detected_mode)
    sandwich_stats = compute_sandwich_layout(
        text_segments_spec,
        video_segments,
        is_portrait=is_portrait_project,
        mode=detected_mode,
        style_profiles_dir=style_profiles_dir,
    )
    zoom_clips_count = 0

    # Resolve Auto-Gain (-16 LUFS) toggle: plan['auto_gain'] > CAEDIT_AUTO_GAIN env > ui_prefs.json > default True
    auto_gain_enabled = True
    if plan.get("auto_gain") is not None:
        auto_gain_enabled = bool(plan.get("auto_gain"))
    elif os.environ.get("CAEDIT_AUTO_GAIN", "").strip() != "":
        auto_gain_enabled = os.environ.get("CAEDIT_AUTO_GAIN", "1").strip().lower() not in ("0", "false", "off", "no")
    else:
        try:
            from platform_compat import get_caedit_data_root
            prefs_f = get_caedit_data_root() / "Cache" / "ui_prefs.json"
            if prefs_f.is_file():
                pdata = json.loads(prefs_f.read_text(encoding="utf-8"))
                if pdata.get("auto_gain") is not None:
                    auto_gain_enabled = bool(pdata.get("auto_gain"))
        except Exception:
            pass

    analysis_clips_by_path: Dict[str, Any] = compiled.get("analysis_clips_by_path") or {}
    analysis_clips_by_name: Dict[str, Any] = {
        Path(k).name.lower(): v for k, v in analysis_clips_by_path.items() if k
    }
    live_audio_profiles: Dict[str, Optional[Dict[str, Any]]] = {}
    aroll_spoken_spans: List[Tuple[int, int]] = []
    for s_sp in video_segments:
        if s_sp.get("track", "a_roll") != "b_roll" and not bool(s_sp.get("mute", False)):
            ts0 = int(s_sp.get("timeline_start_ms", 0) or 0)
            sd_ms = max(0, int(s_sp.get("out_ms", 0) or 0) - int(s_sp.get("in_ms", 0) or 0))
            spd = max(0.25, float(s_sp.get("speed", 1.0) or 1.0))
            aroll_spoken_spans.append((ts0, ts0 + int(round(sd_ms / spd))))
    if auto_gain_enabled:
        log("AudioGain", "Auto-Gain (-16.0 LUFS voice +-3.5dB continuity | ASMR -11/-23 dBFS peak + noise-floor guard) ENABLED")
    else:
        log("AudioGain", "Auto-Gain DISABLED (keeping original 0 dB gain)")

    def _get_audio_profile(fpath: str) -> Optional[Dict[str, Any]]:
        if fpath in live_audio_profiles:
            return live_audio_profiles[fpath]
        cinfo = analysis_clips_by_path.get(fpath) or analysis_clips_by_name.get(Path(fpath).name.lower())
        prof = cinfo.get("audio_profile") if isinstance(cinfo, dict) else None
        if not isinstance(prof, dict) and Path(fpath).is_file():
            try:
                pcm_tmp = extract_audio_pcm_in_memory(fpath, sr=16000)
                if pcm_tmp is not None:
                    prof = analyze_audio_loudness_profile(pcm_tmp, sr=16000, target_lufs=-16.0)
            except Exception:
                prof = None
        live_audio_profiles[fpath] = prof if isinstance(prof, dict) else None
        return live_audio_profiles[fpath]

    for idx, seg_spec in enumerate(video_segments):
        file_path = seg_spec["file_path"]
        w, h, full_dur_us = _probe_video_specs(file_path, probe_cache)

        in_us = max(0, int(seg_spec["in_ms"]) * 1000)
        out_us = int(seg_spec["out_ms"]) * 1000
        if full_dur_us > 0 and out_us > full_dur_us:
            out_us = full_dur_us
        src_dur_us = max(33_333, out_us - in_us)
        clip_speed = float(seg_spec.get("speed", 1.0) or 1.0)
        clip_speed = max(0.25, min(20.0, clip_speed))
        target_dur_us = max(33_333, int(round(src_dur_us / clip_speed)))
        start_us = max(0, int(seg_spec.get("timeline_start_ms", 0)) * 1000)
        total_duration_us = max(total_duration_us, start_us + target_dur_us)

        # Create video material
        vid_id = _new_uuid()
        vmat = copy.deepcopy(proto_video)
        vmat["id"] = vid_id
        vmat["unique_id"] = uuid.uuid4().hex
        vmat["path"] = file_path
        vmat["material_name"] = Path(file_path).name
        vmat["width"] = w
        vmat["height"] = h
        vmat["duration"] = full_dur_us
        draft_info["materials"]["videos"].append(vmat)

        # Register unique source file in draft_meta_info.json
        if file_path not in meta_materials_map:
            meta_materials_map[file_path] = {
                "ai_group_type": "",
                "create_time": now_sec,
                "duration": full_dur_us,
                "enter_from": 0,
                "extra_info": Path(file_path).name,
                "file_Path": file_path,
                "height": h,
                "id": str(uuid.uuid4()),
                "import_time": now_sec,
                "import_time_ms": now_us,
                "item_source": 1,
                "material_color_tag": "",
                "md5": "",
                "metetype": "video",
                "roughcut_time_range": {"duration": full_dur_us, "start": 0},
                "sub_time_range": {"duration": -1, "start": -1},
                "type": 0,
                "width": w,
            }

        # Create required linked extra materials for this segment
        speed_obj = copy.deepcopy(proto_speed)
        speed_obj["id"] = _new_uuid()
        speed_obj["speed"] = clip_speed
        draft_info["materials"]["speeds"].append(speed_obj)

        canvas_obj = copy.deepcopy(proto_canvas)
        canvas_obj["id"] = _new_uuid()
        draft_info["materials"]["canvases"].append(canvas_obj)

        scm_obj = copy.deepcopy(proto_scm)
        scm_obj["id"] = _new_uuid()
        draft_info["materials"]["sound_channel_mappings"].append(scm_obj)

        anim_obj = copy.deepcopy(proto_anim)
        anim_obj["id"] = _new_uuid()
        draft_info["materials"]["material_animations"].append(anim_obj)

        ph_obj = copy.deepcopy(proto_placeholder)
        ph_obj["id"] = _new_uuid()
        draft_info["materials"]["placeholder_infos"].append(ph_obj)

        vocal_obj = copy.deepcopy(proto_vocal)
        vocal_obj["id"] = _new_uuid()
        draft_info["materials"]["vocal_separations"].append(vocal_obj)

        color_obj = copy.deepcopy(proto_color)
        color_obj["id"] = _new_uuid()
        draft_info["materials"]["material_colors"].append(color_obj)

        # Build segment
        seg = copy.deepcopy(proto_seg)
        seg["id"] = _new_uuid()
        seg["material_id"] = vid_id
        seg["speed"] = clip_speed
        seg["source_timerange"] = {"start": in_us, "duration": src_dur_us}
        seg["target_timerange"] = {"start": start_us, "duration": target_dur_us}
        seg["extra_material_refs"] = [
            speed_obj["id"],
            ph_obj["id"],
            canvas_obj["id"],
            scm_obj["id"],
            vocal_obj["id"],
            anim_obj["id"],
            color_obj["id"],
        ]
        # Attach Native CapCut Transition cleanly at the cut boundary (on the PRECEDING adjacent clip on the same track!):
        # - Block transitions on same-file talking-head jump-cuts (prevents face warping mid-sentence).
        # - Allow intentional transitions on scene/file changes (different file_path) OR B-Roll / Recap / Food Silent!
        target_track_segs = broll_track["segments"] if seg_spec.get("track", "a_roll") == "b_roll" else aroll_track["segments"]
        prev_seg_on_track = target_track_segs[-1] if target_track_segs else None
        prev_is_adjacent = False
        prev_same_file = False
        if prev_seg_on_track is not None:
            p_tr = prev_seg_on_track.get("target_timerange") or {}
            p_end_us = int(p_tr.get("start", 0)) + int(p_tr.get("duration", 0))
            prev_is_adjacent = abs(p_end_us - start_us) <= 120_000
            prev_mat_id = prev_seg_on_track.get("material_id")
            prev_mat = next((m for m in draft_info["materials"]["videos"] if m.get("id") == prev_mat_id), None)
            prev_same_file = bool(prev_mat and prev_mat.get("path") == file_path)

        # Obey AI Cloud's explicit transition whenever two clips sit adjacent on the same track!
        raw_trans_req = str(seg_spec.get("transition") or "").lower().strip()
        trans_req = "" if not prev_is_adjacent else raw_trans_req
        if trans_req and trans_req not in ("none", "null") and prev_seg_on_track is not None:
            trans_name = transition_alias_map.get(trans_req, trans_req)
            trans_entry = food_transitions_lib.get(trans_name) or food_transitions_lib.get(trans_req)
            known_eid = catalog_transition_ids.get(trans_req) or catalog_transition_ids.get(trans_name.lower(), "")
            # Verify cached transition folder actually exists on disk; if missing, pull it fresh from CapCut!
            if trans_entry and isinstance(trans_entry.get("material"), dict):
                t_mat_path = str(trans_entry["material"].get("path") or "")
                if not t_mat_path or not os.path.isdir(t_mat_path):
                    known_eid = known_eid or str(trans_entry["material"].get("effect_id") or "")
                    trans_entry = None
            # Auto-pull new/uncached CapCut PRO transitions directly from CapCut CDN (via ressdk_db effect_type=19)
            if trans_entry is None:
                pulled = transition_puller.resolve_or_pull(
                    req_name=trans_req,
                    known_effect_id=known_eid,
                    prefer_free=False,
                )
                if pulled is not None:
                    food_transitions_lib[trans_req] = pulled
                    food_transitions_lib[pulled["name"]] = pulled
                    transition_alias_map[trans_req] = pulled["name"]
                    trans_entry = pulled
            # Offline / unknown fallback to user's verified curated transitions (only if folder exists locally!)
            if not trans_entry and user_curated_transitions:
                valid_curated = [
                    t for t in user_curated_transitions
                    if isinstance((food_transitions_lib.get(t) or {}).get("material"), dict)
                    and os.path.isdir(str(food_transitions_lib[t]["material"].get("path") or ""))
                ]
                if valid_curated:
                    if trans_req in ("mix", "dissolve", "smooth", "black_fade", "fade_wipe"):
                        fallback_t = next((t for t in valid_curated if "kết hợp" in t.lower() or "mix" in t.lower()), valid_curated[0])
                    else:
                        fallback_t = next((t for t in valid_curated if any(k in t.lower() for k in ("swipe", "wipe", "pull"))), valid_curated[0])
                    trans_entry = food_transitions_lib.get(fallback_t)
            if trans_entry and isinstance(trans_entry.get("material"), dict):
                t_obj = copy.deepcopy(trans_entry["material"])
                t_obj["id"] = _new_uuid()
                if t_obj.get("path"):
                    t_obj["path"] = str(t_obj["path"]).replace("\\", "/")
                draft_info["materials"]["transitions"].append(t_obj)
                # CapCut v193 binds the transition between Clip A and Clip B onto Clip A (`prev_seg_on_track`)!
                prev_seg_on_track.setdefault("extra_material_refs", []).append(t_obj["id"])
                seg_spec["_transition_applied"] = True
        is_mute = bool(seg_spec.get("mute", False))
        is_asmr_clip = bool(seg_spec.get("is_asmr", False)) or (
            not is_mute and (
                seg_spec.get("track") == "b_roll"
                or detected_mode in ("food_silent", "recap")
            )
        )
        has_lut = bool(seg_spec.get("pre_lut_id"))
        req_vol = seg_spec.get("volume")
        req_vol_db = seg_spec.get("volume_db")
        vol_offset_db = float(seg_spec.get("volume_offset_db") or 0.0)
        spike_kfs: List[Dict[str, Any]] = []
        if is_mute:
            seg["volume"] = 0.0
            seg["last_nonzero_volume"] = 1.0
        elif req_vol_db is not None:
            # Explicit dB override (e.g. from Director/User) with unlocked +12 dB CapCut ceiling
            db_val = max(-36.0, min(12.0, float(req_vol_db)))
            v_lin = round(10.0 ** (db_val / 20.0), 4)
            seg["volume"] = v_lin
            seg["last_nonzero_volume"] = max(0.1, v_lin)
        elif auto_gain_enabled:
            prof = _get_audio_profile(file_path)
            in_ms_seg = int(seg_spec.get("in_ms", 0) or 0)
            out_ms_seg = int(seg_spec.get("out_ms", 0) or 0)
            tl_ms0 = int(seg_spec.get("timeline_start_ms", 0) or 0)
            tl_ms1 = tl_ms0 + int(round(target_dur_us / 1000.0))
            if is_asmr_clip:
                over_speech = any(not (tl_ms1 <= a0 or tl_ms0 >= a1) for a0, a1 in aroll_spoken_spans)
                ginfo = compute_asmr_auto_gain(
                    prof, in_ms_seg, out_ms_seg,
                    over_speech=over_speech, offset_db=vol_offset_db,
                    max_boost_db=16.0, max_cut_db=-24.0, max_noise_floor_db=-46.0, ceiling_db=-2.0,
                ) if prof else None
                if ginfo:
                    v_lin = float(ginfo["volume"])
                    seg["volume"] = round(v_lin, 4)
                    seg["last_nonzero_volume"] = max(0.1, round(v_lin, 4))
                    log("AudioGain", f"ASMR #{idx+1} ({Path(file_path).name}, {'over-speech' if over_speech else 'solo'}): pk {ginfo['active_peak_db']:.1f} -> {ginfo['target_peak_db']:.1f} dBFS | {ginfo['gain_db']:+.1f} dB (vol={v_lin:.2f}, nf={ginfo['noise_floor_db']:.1f}dB)")
                else:
                    raw_v = float(req_vol) if req_vol is not None else (0.28 if over_speech else 0.45)
                    v_clamped = max(0.15, min(0.80, raw_v))
                    seg["volume"] = round(v_clamped, 3)
                    seg["last_nonzero_volume"] = round(v_clamped, 3)
                fade_us = min(180_000, max(50_000, target_dur_us // 4))
                fade_obj = {
                    "id": _new_uuid(),
                    "type": "audio_fade",
                    "fade_type": 0,
                    "fade_in_duration": int(fade_us),
                    "fade_out_duration": int(fade_us),
                }
                draft_info["materials"].setdefault("audio_fades", []).append(fade_obj)
                seg["extra_material_refs"].append(fade_obj["id"])
            else:
                ginfo = compute_segment_auto_gain(
                    prof, in_ms_seg, out_ms_seg,
                    target_lufs=-16.0, max_boost_db=12.0, max_cut_db=-12.0, ceiling_db=-1.5, offset_db=vol_offset_db,
                ) if prof else None
                if ginfo:
                    v_lin = float(ginfo["volume"])
                    seg["volume"] = round(v_lin, 4)
                    seg["last_nonzero_volume"] = max(0.1, round(v_lin, 4))
                    sp_list = ginfo.get("spikes") or []
                    if sp_list:
                        kf_pts: List[Dict[str, Any]] = []
                        last_t = -1
                        for sp in sp_list:
                            s0_us = int(round(int(sp["in_ms"]) * 1000 / clip_speed))
                            s1_us = int(round(int(sp["out_ms"]) * 1000 / clip_speed))
                            duck_v = float(sp["duck_vol"])
                            for t_off, v_val in (
                                (max(0, s0_us - 80_000), v_lin),
                                (max(0, s0_us), duck_v),
                                (min(target_dur_us, s1_us), duck_v),
                                (min(target_dur_us, s1_us + 150_000), v_lin),
                            ):
                                if t_off <= last_t:
                                    t_off = last_t + 1000
                                if t_off > target_dur_us:
                                    continue
                                last_t = t_off
                                kf_pts.append({
                                    "id": _new_uuid(),
                                    "curveType": "Line",
                                    "time_offset": int(t_off),
                                    "left_control": {"x": 0.0, "y": 0.0},
                                    "right_control": {"x": 0.0, "y": 0.0},
                                    "values": [float(v_val)],
                                    "string_value": "",
                                    "graphID": "",
                                })
                        if len(kf_pts) >= 2:
                            spike_kfs.append({
                                "id": _new_uuid(),
                                "material_id": "",
                                "property_type": "KFTypeVolume",
                                "keyframe_list": kf_pts,
                            })
                    sp_note = f" | {len(sp_list)} spike ducked" if sp_list else ""
                    log("AudioGain", f"Seg #{idx+1} ({Path(file_path).name}): {ginfo['seg_lufs']:.1f} -> {ginfo['target_lufs']:.1f} LUFS | {ginfo['gain_db']:+.1f} dB (vol={v_lin:.2f}){sp_note}")
                elif req_vol is not None:
                    v_clamped = max(0.0, min(3.981, float(req_vol)))
                    seg["volume"] = round(v_clamped, 4)
                    seg["last_nonzero_volume"] = max(0.1, round(v_clamped, 4))
                else:
                    seg["volume"] = 1.0
                    seg["last_nonzero_volume"] = 1.0
        elif is_asmr_clip:
            # Smart ASMR normalization (0.30..0.55) + native CapCut 180ms fade-in/out when Auto-Gain is OFF
            raw_v = float(req_vol) if req_vol is not None else 0.42
            v_clamped = max(0.30, min(0.55, raw_v))
            seg["volume"] = round(v_clamped, 3)
            seg["last_nonzero_volume"] = round(v_clamped, 3)
            fade_us = min(180_000, max(50_000, target_dur_us // 4))
            fade_obj = {
                "id": _new_uuid(),
                "type": "audio_fade",
                "fade_type": 0,
                "fade_in_duration": int(fade_us),
                "fade_out_duration": int(fade_us),
            }
            draft_info["materials"].setdefault("audio_fades", []).append(fade_obj)
            seg["extra_material_refs"].append(fade_obj["id"])
        elif req_vol is not None:
            v_clamped = max(0.0, min(3.981, float(req_vol)))
            seg["volume"] = round(v_clamped, 4)
            seg["last_nonzero_volume"] = max(0.1, round(v_clamped, 4))
        else:
            seg["volume"] = 1.0
            seg["last_nonzero_volume"] = 1.0

        # A-Roll 35ms Micro-Fade: eliminates harsh audio clicks/pops on tight jump-cuts between spoken takes!
        if (
            not is_mute
            and not is_asmr_clip
            and seg_spec.get("track", "a_roll") != "b_roll"
            and detected_mode in ("review", "vlog", "recap")
            and target_dur_us >= 400_000
        ):
            micro_fade_obj = {
                "id": _new_uuid(),
                "type": "audio_fade",
                "fade_type": 0,
                "fade_in_duration": 35_000,
                "fade_out_duration": 35_000,
            }
            draft_info["materials"].setdefault("audio_fades", []).append(micro_fade_obj)
            seg["extra_material_refs"].append(micro_fade_obj["id"])
        seg["enable_lut"] = has_lut
        seg["enable_adjust"] = False
        seg["enable_hsl"] = False
        seg["enable_color_curves"] = False
        seg["enable_hsl_curves"] = False
        seg["enable_color_wheels"] = False
        seg["enable_color_adjust_pro"] = False
        seg["enable_color_match_adjust"] = False
        seg["enable_color_correct_adjust"] = False
        clip_scale = float(seg_spec.get("scale", 1.0) or 1.0)
        clip_scale = max(0.5, min(2.0, clip_scale))
        seg["clip"]["flip"] = {"vertical": False, "horizontal": False}
        seg["clip"]["scale"] = {"x": clip_scale, "y": clip_scale}
        seg["clip"]["transform"] = {"x": 0.0, "y": 0.0}
        seg["clip"]["alpha"] = 1.0
        # Purposeful Cinematic Camera Keyframes (Zoom In/Out, Pan Left/Right, Tilt Up/Down — verified CapCut v193 schema!)
        # Director AI has full creative control over `motion_feel`; never spam robotic keyframes on every cut!
        motion_feel = str(seg_spec.get("motion_feel") or "").lower().strip()
        if motion_feel in ("slow_push_in", "slow_pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down") and target_dur_us >= 1_200_000:
            kfs, eff_scale, (init_tx, init_ty) = build_cinematic_motion_keyframes(
                target_dur_us=target_dur_us,
                motion_feel=motion_feel,
                base_scale=clip_scale,
                source_start_us=in_us,
                source_dur_us=src_dur_us,
            )
            seg["common_keyframes"] = kfs
            seg["clip"]["scale"] = {"x": eff_scale, "y": eff_scale}
            seg["clip"]["transform"] = {"x": init_tx, "y": init_ty}
            zoom_clips_count += 1
        else:
            seg["common_keyframes"] = []
        if spike_kfs:
            seg["common_keyframes"].extend(spike_kfs)

        if seg_spec.get("pre_lut_id"):
            seg["_caedit_pre_lut_id"] = str(seg_spec.get("pre_lut_id")).strip()
        if seg_spec.get("track", "a_roll") == "b_roll":
            seg["render_index"] = 1
            seg["track_render_index"] = 1
            broll_track["segments"].append(seg)
        else:
            seg["render_index"] = 0
            seg["track_render_index"] = 0
            aroll_track["segments"].append(seg)

    draft_info["canvas_config"] = {
        "ratio": canvas_ratio,
        "width": canvas_dims[0],
        "height": canvas_dims[1],
        "background": None,
    }
    draft_info["duration"] = total_duration_us

    # Build 2-layer DeLog Adjust Tracks (Empty Color Grade + .cube LUT for Sony S-Log3, DJI D-Log M, Apple Log, etc.)
    video_path_by_mat_id: Dict[str, str] = {
        str(v.get("id")): str(v.get("path") or "")
        for v in draft_info.get("materials", {}).get("videos", [])
        if isinstance(v, dict) and v.get("id")
    }
    lut_resolve_cache: Dict[Tuple[str, str], str] = {}

    def _find_local_cube_for_profile(profile_hint: str) -> str:
        from platform_compat import get_luts_dir as _get_luts_dir
        hint = (profile_hint or "").strip()
        if not hint:
            return ""
        # Direct path to an existing .cube file
        hp = Path(hint)
        if hp.is_file() and hp.suffix.lower() == ".cube":
            return str(hp)
        luts_dirs = [_get_luts_dir(), sample_dir.parent.parent / "Shared_Assets" / "LUTS"]
        low = hint.lower().replace("-", "_").replace(" ", "_")
        candidates: List[str] = []
        if hint.lower().endswith(".cube"):
            candidates.append(hint)
        if "slog" in low or "sony" in low:
            candidates.extend(["1_SGamut3CineSLog3_To_LC-709.cube", "Sony_SLog3_to_Rec709.cube"])
        elif "dlog" in low or "d_log" in low or "dji" in low:
            candidates.extend(["DJI_DLogM_to_Rec709.cube", "DJI_D-Log_M_to_Rec709.cube"])
        elif "apple" in low:
            candidates.extend(["Apple_Log_to_Rec709.cube", "AppleLog_to_Rec709.cube"])
        else:
            candidates.append(hint.replace(" ", "_") + ".cube")
        for ldir in luts_dirs:
            if not ldir.is_dir():
                continue
            for cname in candidates:
                cand_c = ldir / cname
                if cand_c.is_file():
                    return str(cand_c)
            # Fuzzy fallback by token match inside LUTS dir
            tokens = [t for t in re.split(r"[^a-z0-9]+", low) if len(t) >= 3]
            if tokens:
                for f in sorted(ldir.glob("*.cube")):
                    fn = f.name.lower()
                    if any(t in fn for t in tokens):
                        return str(f)
        return ""

    def _resolve_seg_lut_cube(seg_obj: Dict[str, Any]) -> str:
        pre_lut = str(seg_obj.pop("_caedit_pre_lut_id", "") or "").strip()
        vpath = video_path_by_mat_id.get(str(seg_obj.get("material_id") or ""), "")
        cache_key = (vpath, pre_lut)
        if cache_key in lut_resolve_cache:
            return lut_resolve_cache[cache_key]
        cube = ""
        if pre_lut:
            cube = _find_local_cube_for_profile(pre_lut)
        if not cube and vpath and Path(vpath).is_file():
            if is_sony_slog3_file(Path(vpath)):
                cube = _find_local_cube_for_profile("sony_slog3")
        lut_resolve_cache[cache_key] = cube
        return cube

    def _build_slog3_adjust_track_pair(
        spans_us: List[Tuple[int, int, str]],
        base_track_render_idx: int,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        proto_path = sample_dir / "eros_slog3_adjust_proto.json"
        if not spans_us or not proto_path.exists():
            return None, None
        try:
            adj_proto = json.loads(proto_path.read_text(encoding="utf-8"))
        except Exception as exc:
            log("SLOG3", f"Failed to load adjust prototype: {exc}")
            return None, None

        track_tpl = adj_proto.get("track_template")
        ph_tpl = adj_proto.get("placeholder_template")
        grade_seg_tpl = adj_proto.get("empty_grade_segment_template")
        lut_seg_tpl = adj_proto.get("lut_segment_template")
        lut_eff_tpl = adj_proto.get("lut_effect_template")
        hsl_tpl = adj_proto.get("hsl_template")
        if not (track_tpl and ph_tpl and grade_seg_tpl and lut_seg_tpl and lut_eff_tpl):
            return None, None

        mats = draft_info["materials"]
        mats.setdefault("placeholders", [])
        mats.setdefault("effects", [])
        mats.setdefault("hsl", [])

        grade_track = copy.deepcopy(track_tpl)
        grade_track["id"] = _new_uuid()
        grade_track["segments"] = []

        lut_track = copy.deepcopy(track_tpl)
        lut_track["id"] = _new_uuid()
        lut_track["segments"] = []

        for start_us, dur_us, resolved_cube in spans_us:
            if dur_us <= 0:
                continue
            # Layer 1 (Bottom): Empty Color Grade Adjust Layer (user grades manually later)
            g_ph = copy.deepcopy(ph_tpl)
            g_ph["id"] = _new_uuid()
            mats["placeholders"].append(g_ph)

            g_refs: List[str] = []
            if hsl_tpl:
                g_hsl = copy.deepcopy(hsl_tpl)
                g_hsl["id"] = _new_uuid()
                g_hsl["constant_material_id"] = _new_uuid()
                g_hsl["hue"] = 0
                g_hsl["saturation"] = 0
                g_hsl["lightness"] = 0
                mats["hsl"].append(g_hsl)
                g_refs.append(g_hsl["id"])

            g_seg = copy.deepcopy(grade_seg_tpl)
            g_seg["id"] = _new_uuid()
            g_seg["material_id"] = g_ph["id"]
            g_seg["target_timerange"] = {"start": int(start_us), "duration": int(dur_us)}
            g_seg["extra_material_refs"] = g_refs
            g_seg["track_render_index"] = base_track_render_idx
            g_seg["common_keyframes"] = []
            grade_track["segments"].append(g_seg)

            # Layer 2 (Top): DeLog -> Rec.709 LUT Adjust Layer (val=1.0)
            # Heal hardcoded `/Users/macbookpro-dc9x/...` LUT path to REAL local `.cube` on this Mac/Windows PC!
            l_ph = copy.deepcopy(ph_tpl)
            l_ph["id"] = _new_uuid()
            mats["placeholders"].append(l_ph)

            l_eff = copy.deepcopy(lut_eff_tpl)
            l_eff["id"] = _new_uuid()
            local_cube = resolved_cube or _find_local_cube_for_profile("sony_slog3")
            if local_cube and Path(local_cube).is_file():
                l_eff["name"] = Path(local_cube).name
                local_cube = str(local_cube).replace("\\", "/")
            healed_lut_eff = heal_local_effect_path(
                str(l_eff.get("path") or ""),
                str(l_eff.get("effect_id") or l_eff.get("resource_id") or ""),
            )
            if healed_lut_eff:
                healed_lut_eff = str(healed_lut_eff).replace("\\", "/")
            if local_cube:
                l_eff["path"] = f"{local_cube};{healed_lut_eff}" if healed_lut_eff else local_cube
            elif healed_lut_eff:
                l_eff["path"] = healed_lut_eff
            else:
                raw_lp = str(l_eff.get("path") or "")
                first_part = raw_lp.split(";")[0].strip()
                if not (first_part and Path(first_part).is_file()):
                    l_eff["path"] = ""
            if healed_lut_eff and (Path(healed_lut_eff) / "lumi_hub_path").exists():
                l_eff["lumi_hub_path"] = str(Path(healed_lut_eff) / "lumi_hub_path").replace("\\", "/")
            elif not (l_eff.get("lumi_hub_path") and Path(str(l_eff["lumi_hub_path"])).exists()):
                l_eff["lumi_hub_path"] = ""
            mats["effects"].append(l_eff)

            l_refs: List[str] = [l_eff["id"]]
            if hsl_tpl:
                l_hsl = copy.deepcopy(hsl_tpl)
                l_hsl["id"] = _new_uuid()
                l_hsl["constant_material_id"] = _new_uuid()
                l_hsl["hue"] = 0
                l_hsl["saturation"] = 0
                l_hsl["lightness"] = 0
                mats["hsl"].append(l_hsl)
                l_refs.append(l_hsl["id"])

            l_seg = copy.deepcopy(lut_seg_tpl)
            l_seg["id"] = _new_uuid()
            l_seg["material_id"] = l_ph["id"]
            l_seg["target_timerange"] = {"start": int(start_us), "duration": int(dur_us)}
            l_seg["extra_material_refs"] = l_refs
            l_seg["track_render_index"] = base_track_render_idx + 1
            l_seg["common_keyframes"] = []
            lut_track["segments"].append(l_seg)

        return grade_track, lut_track

    next_track_render_idx = 0
    slog3_aroll_spans_count = 0
    slog3_broll_clips_count = 0

    if aroll_track["segments"]:
        for seg in aroll_track["segments"]:
            seg["track_render_index"] = next_track_render_idx
        draft_info["tracks"].append(aroll_track)
        next_track_render_idx += 1

        aroll_luts = [_resolve_seg_lut_cube(seg) for seg in aroll_track["segments"]]
        if any(aroll_luts):
            if all(aroll_luts) and len(set(aroll_luts)) == 1 and total_duration_us > 0:
                aroll_spans = [(0, int(total_duration_us), aroll_luts[0])]
            else:
                raw_spans: List[Tuple[int, int, str]] = []
                for seg, seg_cube in zip(aroll_track["segments"], aroll_luts):
                    if not seg_cube:
                        continue
                    tr = seg.get("target_timerange") or {}
                    s_us = int(tr.get("start", 0))
                    d_us = int(tr.get("duration", 0))
                    if d_us <= 0:
                        continue
                    if (
                        raw_spans
                        and raw_spans[-1][2] == seg_cube
                        and s_us <= (raw_spans[-1][0] + raw_spans[-1][1] + 50_000)
                    ):
                        prev_s, prev_d, prev_c = raw_spans[-1]
                        new_end = max(prev_s + prev_d, s_us + d_us)
                        raw_spans[-1] = (prev_s, new_end - prev_s, prev_c)
                    else:
                        raw_spans.append((s_us, d_us, seg_cube))
                aroll_spans = raw_spans

            g_trk, l_trk = _build_slog3_adjust_track_pair(aroll_spans, next_track_render_idx)
            if g_trk and l_trk:
                draft_info["tracks"].append(g_trk)
                draft_info["tracks"].append(l_trk)
                next_track_render_idx += 2
                slog3_aroll_spans_count = len(aroll_spans)
                log("DELOG", f"Added 2-layer DeLog Adjust (Empty Grade + LUT) for A-Roll ({slog3_aroll_spans_count} span(s)).")

    if broll_track["segments"]:
        for seg in broll_track["segments"]:
            seg["track_render_index"] = next_track_render_idx
        draft_info["tracks"].append(broll_track)
        next_track_render_idx += 1

        broll_spans: List[Tuple[int, int, str]] = []
        for seg in broll_track["segments"]:
            seg_cube = _resolve_seg_lut_cube(seg)
            if not seg_cube:
                continue
            tr = seg.get("target_timerange") or {}
            s_us = int(tr.get("start", 0))
            d_us = int(tr.get("duration", 0))
            if d_us > 0:
                broll_spans.append((s_us, d_us, seg_cube))

        if broll_spans:
            bg_trk, bl_trk = _build_slog3_adjust_track_pair(broll_spans, next_track_render_idx)
            if bg_trk and bl_trk:
                draft_info["tracks"].append(bg_trk)
                draft_info["tracks"].append(bl_trk)
                next_track_render_idx += 2
                slog3_broll_clips_count = len(broll_spans)
                log("DELOG", f"Added 2-layer DeLog Adjust (Empty Grade + LUT) for {slog3_broll_clips_count} B-Roll clip(s).")

    # HyperFrames motion overlays are temporarily disabled (pure native CapCut effects only)
    motion_clips_count = 0
    if motion_overlays_spec:
        log("INFO", f"Bỏ qua {len(motion_overlays_spec)} motion_overlays (HyperFrames đang tạm tắt để tối ưu — chỉ dùng hiệu ứng CapCut thuần).")
    if False:
        motion_track = copy.deepcopy(proto_track)
        motion_track["id"] = _new_uuid()
        motion_track["type"] = "video"
        motion_track["flag"] = 0
        motion_track["attribute"] = 0
        motion_track["segments"] = []
        motion_cache_env = os.environ.get("CAEDIT_MOTION_CACHE_DIR", "").strip()
        motion_cache_dir = Path(motion_cache_env) if motion_cache_env else get_motion_cache_dir()
        total_m = len(motion_overlays_spec)
        log("PHASE", f"Đang vẽ {total_m} đồ họa động (Motion Overlay)")
        for mi, mspec in enumerate(motion_overlays_spec, start=1):
            m_label = str(mspec.get("title") or mspec.get("left_title") or mspec.get("template") or f"Overlay {mi}")
            log("PROGRESS", f"{mi}/{total_m} {m_label}")
            raw_mov = str(mspec.get("mov_path") or "").strip()
            if raw_mov and Path(raw_mov).is_file():
                mov_path: Optional[Path] = Path(raw_mov)
            else:
                mov_path = render_motion_overlay_mov(
                    spec=mspec,
                    output_dir=motion_cache_dir,
                    canvas_dims=canvas_dims,
                    fps=30,
                    progress_cb=lambda msg: log("Motion", msg),
                )
            if not mov_path or not mov_path.exists():
                continue
            mw, mh, m_full_dur_us = _probe_video_specs(str(mov_path), probe_cache)
            m_start_us = max(0, int(mspec.get("start_ms", 0)) * 1000)
            req_dur_ms = mspec.get("duration_ms")
            if req_dur_ms is not None:
                m_dur_us = min(m_full_dur_us, max(800_000, int(req_dur_ms) * 1000))
            else:
                m_dur_us = max(800_000, m_full_dur_us)
            total_duration_us = max(total_duration_us, m_start_us + m_dur_us)

            m_vid_id = _new_uuid()
            mvmat = copy.deepcopy(proto_video)
            mvmat["id"] = m_vid_id
            mvmat["unique_id"] = uuid.uuid4().hex
            mvmat["path"] = str(mov_path)
            mvmat["material_name"] = mov_path.name
            mvmat["width"] = mw
            mvmat["height"] = mh
            mvmat["duration"] = m_full_dur_us
            draft_info["materials"]["videos"].append(mvmat)

            if str(mov_path) not in meta_materials_map:
                meta_materials_map[str(mov_path)] = {
                    "ai_group_type": "",
                    "create_time": now_sec,
                    "duration": m_full_dur_us,
                    "enter_from": 0,
                    "extra_info": mov_path.name,
                    "file_Path": str(mov_path),
                    "height": mh,
                    "id": str(uuid.uuid4()),
                    "import_time": now_sec,
                    "import_time_ms": now_us,
                    "item_source": 1,
                    "material_color_tag": "",
                    "md5": "",
                    "metetype": "video",
                    "roughcut_time_range": {"duration": m_full_dur_us, "start": 0},
                    "sub_time_range": {"duration": -1, "start": -1},
                    "type": 0,
                    "width": mw,
                }

            ms_speed = copy.deepcopy(proto_speed); ms_speed["id"] = _new_uuid(); ms_speed["speed"] = 1.0
            ms_canvas = copy.deepcopy(proto_canvas); ms_canvas["id"] = _new_uuid()
            ms_scm = copy.deepcopy(proto_scm); ms_scm["id"] = _new_uuid()
            ms_anim = copy.deepcopy(proto_anim); ms_anim["id"] = _new_uuid()
            ms_ph = copy.deepcopy(proto_placeholder); ms_ph["id"] = _new_uuid()
            ms_vocal = copy.deepcopy(proto_vocal); ms_vocal["id"] = _new_uuid()
            ms_color = copy.deepcopy(proto_color); ms_color["id"] = _new_uuid()
            draft_info["materials"]["speeds"].append(ms_speed)
            draft_info["materials"]["canvases"].append(ms_canvas)
            draft_info["materials"]["sound_channel_mappings"].append(ms_scm)
            draft_info["materials"]["material_animations"].append(ms_anim)
            draft_info["materials"]["placeholder_infos"].append(ms_ph)
            draft_info["materials"]["vocal_separations"].append(ms_vocal)
            draft_info["materials"]["material_colors"].append(ms_color)

            mseg = copy.deepcopy(proto_seg)
            mseg["id"] = _new_uuid()
            mseg["material_id"] = m_vid_id
            mseg["speed"] = 1.0
            mseg["source_timerange"] = {"start": 0, "duration": m_dur_us}
            mseg["target_timerange"] = {"start": m_start_us, "duration": m_dur_us}
            mseg["extra_material_refs"] = [
                ms_speed["id"], ms_ph["id"], ms_canvas["id"], ms_scm["id"],
                ms_vocal["id"], ms_anim["id"], ms_color["id"],
            ]
            mseg["volume"] = 0.0
            mseg["last_nonzero_volume"] = 1.0
            mseg["enable_lut"] = False
            mseg["enable_adjust"] = False
            mseg["enable_hsl"] = False
            mseg["enable_color_curves"] = False
            mseg["enable_hsl_curves"] = False
            mseg["enable_color_wheels"] = False
            mseg["enable_color_adjust_pro"] = False
            mseg["enable_color_match_adjust"] = False
            mseg["enable_color_correct_adjust"] = False
            m_sc = max(0.2, min(2.0, float(mspec.get("scale", 1.0) or 1.0)))
            m_tx = max(-1.0, min(1.0, float(mspec.get("x_pos", 0.0) or 0.0)))
            m_ty = max(-1.0, min(1.0, float(mspec.get("y_pos", 0.0) or 0.0)))
            # Only apply y_pos transform if mov_path was pre-rendered (built-in HTML / HyperFrames templates already bake pixel-exact safe zones!)
            if not (raw_mov and Path(raw_mov).is_file()) and not mspec.get("html_path"):
                m_tx, m_ty = 0.0, 0.0
            if mspec.get("hf_template") or str(mspec.get("template") or "").startswith(("vv_yt_", "vv_tt_")):
                m_tx, m_ty = 0.0, 0.0
            mseg["clip"]["flip"] = {"vertical": False, "horizontal": False}
            mseg["clip"]["scale"] = {"x": m_sc, "y": m_sc}
            mseg["clip"]["transform"] = {"x": m_tx, "y": m_ty}
            mseg["clip"]["alpha"] = max(0.0, min(1.0, float(mspec.get("alpha", 1.0) or 1.0)))
            mseg["common_keyframes"] = []
            mseg["render_index"] = 2
            mseg["track_render_index"] = next_track_render_idx
            motion_track["segments"].append(mseg)
            motion_clips_count += 1

        if motion_track["segments"]:
            draft_info["tracks"].append(motion_track)
            next_track_render_idx += 1
            log("Motion", f"Rendered & placed {motion_clips_count} transparent ProRes 4444 motion overlay(s).")
        log("PHASE", "Đang xuất dự án CapCut...")

    # Build native CapCut v193 Text Track using EROS Signature & Learned Multi-Variant Styles
    # Reconstruct SFX from Early-Bound owners (video cuts, motion overlays, text segments) + standalone SFX!
    coupled_sfx_events: List[Dict[str, Any]] = list(sfx_events_spec)
    for vs in video_segments:
        bsfx = vs.get("_bound_sfx")
        if isinstance(bsfx, dict) and bsfx.get("sfx_type"):
            coupled_sfx_events.append({
                "sfx_type": str(bsfx["sfx_type"]),
                "start_ms": max(0, int(vs.get("timeline_start_ms", 0))),
                "volume": float(bsfx.get("volume", 0.55)),
                "_coupled": True,
            })
    for mo in motion_overlays_spec:
        bsfx = mo.get("_bound_sfx")
        if isinstance(bsfx, dict) and bsfx.get("sfx_type"):
            coupled_sfx_events.append({
                "sfx_type": str(bsfx["sfx_type"]),
                "start_ms": max(0, int(mo.get("start_ms", 0))),
                "volume": float(bsfx.get("volume", 0.36)),
                "_coupled": True,
            })
        else:
            # Subtle studio micro-whoosh on every motion graphic entrance (makes UI feel tactile & alive!)
            coupled_sfx_events.append({
                "sfx_type": "swish",
                "start_ms": max(0, int(mo.get("start_ms", 0))),
                "volume": 0.28,
                "_coupled": True,
            })
    archetype_presets = {
        "hook_title": {"style_key": "callout", "size": 15.0, "scale": 1.0, "default_y": 0.60, "default_sfx": "magic_reveal"},
        "chapter_title": {"style_key": "callout", "size": 14.5, "scale": 1.0, "default_y": 0.64, "default_sfx": "popup"},
        "popup_callout": {"style_key": "callout", "size": 13.8, "scale": 1.0, "default_y": 0.48, "default_sfx": "pop"},
        "spec_callout": {"style_key": "callout", "size": 13.5, "scale": 1.0, "default_y": -0.62, "default_sfx": "ui_hint"},
        "stat_metric": {"style_key": "callout", "size": 16.5, "scale": 1.0, "default_y": 0.52, "default_sfx": "ding"},
        "pro_point": {"style_key": "callout", "size": 13.2, "scale": 1.0, "default_y": 0.44, "default_sfx": "ding"},
        "con_warning": {"style_key": "callout", "size": 13.2, "scale": 1.0, "default_y": 0.44, "default_sfx": "wrong_soft"},
        "compare_label": {"style_key": "callout", "size": 13.8, "scale": 1.0, "default_y": 0.60, "default_sfx": "swish"},
        "quote_highlight": {"style_key": "caption", "size": 13.0, "scale": 1.0, "default_y": -0.48, "default_sfx": "ui_hint"},
        "price_highlight": {"style_key": "callout", "size": 15.0, "scale": 1.0, "default_y": 0.56, "default_sfx": "ding"},
        "lower_third": {"style_key": "caption", "size": 12.0, "scale": 1.0, "default_y": -0.68, "default_sfx": None},
        "emphasis_caption": {"style_key": "caption", "size": 13.0, "scale": 1.0, "default_y": -0.60, "default_sfx": "lightbulb"},
        "cta_badge": {"style_key": "callout", "size": 14.5, "scale": 1.0, "default_y": 0.58, "default_sfx": "ding"},
        # Culinary Silent Review Archetypes (trained from 1125_tr, 1126_tr & 1125-01_tr — TikTok 9:16 safe-zone calibrated)
        "food_hook": {"style_key": "caption", "size": 14.0, "scale": 1.0, "default_y": 0.42, "fill": [1.0, 0.96, 0.84], "hex": "#fff6d6ff"},
        "food_dish_price": {"style_key": "caption", "size": 13.5, "scale": 1.0, "default_y": 0.62, "fill": [1.0, 1.0, 0.75], "hex": "#ffffbfff"},
        "food_review_note": {"style_key": "caption", "size": 10.5, "scale": 1.0, "default_y": 0.46, "fill": [1.0, 1.0, 1.0], "hex": "#ffffffff"},
        "food_callout_pill": {"style_key": "caption", "size": 10.5, "scale": 1.0, "default_y": 0.54, "fill": [0.09, 0.21, 0.35], "hex": "#183559ff", "bg": "#FFF2C5FF"},
        "food_location_card": {"style_key": "caption", "size": 11.0, "scale": 1.0, "default_y": 0.16, "fill": [0.07, 0.07, 0.07], "hex": "#111111ff", "bg": "#FBFBFDFF"},
    }

    # Snapshot true video timeline duration BEFORE adding Text so closing texts NEVER extend into black screen!
    video_timeline_end_us = total_duration_us

    wrapped_count = 0
    text_role_stats: Dict[str, int] = {}
    placed_text_starts_ms: List[int] = []
    if text_segments_spec and proto_text_mat is not None and proto_text_track is not None and proto_text_seg is not None:
        text_tracks_list: List[Dict[str, Any]] = []
        arch_use_counts: Dict[str, int] = {}
        pil_font_cache: Dict[Tuple[str, int], Any] = {}

        def _measure_pil_max_line_w(text_val: str, fpath: str, px_size: int = 60) -> float:
            """Measure longest line width in px using PIL.ImageFont (cached, graceful fallback)."""
            lines = [ln for ln in str(text_val or "").splitlines() if ln.strip()] or [str(text_val or "")]
            font_obj = None
            if fpath and Path(fpath).is_file():
                ckey = (fpath, px_size)
                if ckey not in pil_font_cache:
                    try:
                        from PIL import ImageFont  # type: ignore
                        pil_font_cache[ckey] = ImageFont.truetype(fpath, px_size)
                    except Exception:
                        pil_font_cache[ckey] = None
                font_obj = pil_font_cache.get(ckey)
            if font_obj is not None:
                best_w = 0.0
                for ln in lines:
                    try:
                        bb = font_obj.getbbox(ln)
                        w = float(bb[2] - bb[0]) if bb else 0.0
                    except Exception:
                        w = len(ln) * px_size * 0.46
                    if w > best_w:
                        best_w = w
                if best_w > 0:
                    return best_w
            return max(len(ln) for ln in lines) * px_size * 0.46

        def _clamp_x_to_screen(raw_x_pos: float, half_w_norm: float) -> float:
            """Keep text safely inside horizontal frame bounds [-0.92, +0.92] so edges never clip off-screen."""
            safe_margin = max(0.0, 0.92 - max(0.0, min(0.92, half_w_norm)))
            if safe_margin < 0.04:
                return 0.0
            return round(max(-safe_margin, min(safe_margin, raw_x_pos)), 4)

        def _place_text_segment(seg_obj: Dict[str, Any]) -> None:
            """Multi-Track Text Stacking allocator: places simultaneous stacked layers (e.g., Hook + Subtitle,
            or Dish Header + Body Note) onto separate non-overlapping CapCut text tracks cleanly."""
            s_start = seg_obj["target_timerange"]["start"]
            s_end = s_start + seg_obj["target_timerange"]["duration"]
            for tr in text_tracks_list:
                overlaps = any(
                    not (
                        s_end <= x["target_timerange"]["start"]
                        or s_start >= x["target_timerange"]["start"] + x["target_timerange"]["duration"]
                    )
                    for x in tr["segments"]
                )
                if not overlaps:
                    tr["segments"].append(seg_obj)
                    return
            new_tr = copy.deepcopy(proto_text_track)
            new_tr["id"] = _new_uuid()
            new_tr["type"] = "text"
            new_tr["segments"] = [seg_obj]
            text_tracks_list.append(new_tr)

        for idx_t, tspec in enumerate(text_segments_spec):
            txt_str = _sanitize_human_text_punctuation(str(tspec.get("text", "")).strip())
            if not txt_str:
                continue
            t_start_ms = int(tspec.get("start_ms") if tspec.get("start_ms") is not None else tspec.get("timeline_start_ms", 0))
            tdesign = resolve_text_design(
                tspec=tspec,
                palette=video_text_palette,
                is_portrait=is_portrait_project,
                start_ms=t_start_ms,
            )
            arch = tdesign["role"]
            text_role_stats[arch] = text_role_stats.get(arch, 0) + 1
            placed_text_starts_ms.append(t_start_ms)
            preset = dict(archetype_presets.get(arch, archetype_presets["spec_callout"]))

            # Clean dangling unpopulated bracket lines like "⏰ [Giờ mở cửa]" from location cards
            if arch == "food_location_card":
                cleaned_lines = [
                    ln for ln in txt_str.splitlines()
                    if not re.search(r"\[(?:giờ mở cửa|opening hours|thời gian|địa chỉ)\]", ln, flags=re.IGNORECASE)
                ]
                if cleaned_lines:
                    txt_str = "\n".join(cleaned_lines).strip()

            t_start_us = max(0, t_start_ms * 1000)
            raw_dur_ms = tspec.get("duration_ms")
            if raw_dur_ms is None:
                word_cnt = max(1, len(txt_str.split()))
                raw_dur_ms = max(1400, min(3200, word_cnt * 380 + 700))
            # OBEY timeline_compiler's exact SRT/cut-bounded duration_ms! Never inflate short texts back to 2.0–2.4s
            # (which caused texts to bleed past cuts & into black screen after video end!).
            t_dur_us = max(650_000, int(raw_dur_ms) * 1000)
            if video_timeline_end_us > 0:
                if t_start_us >= video_timeline_end_us - 400_000:
                    t_start_us = max(0, video_timeline_end_us - min(t_dur_us, 1_800_000))
                if t_start_us + t_dur_us > video_timeline_end_us:
                    t_dur_us = max(600_000, video_timeline_end_us - t_start_us)
            total_duration_us = max(total_duration_us, t_start_us + t_dur_us)

            is_ph = bool(tspec.get("is_placeholder", False))
            default_x_val = 0.0 if tdesign["is_food"] else float(tdesign.get("default_x", 0.0))
            raw_x = tspec.get("x_pos")
            # OBEY AI Cloud's explicit `x_pos` (chosen visually from `director_contact_sheet.jpg`), even when 0.0!
            # Only fall back to Theme Pack default if AI omitted `x_pos` completely.
            x_pos = float(raw_x) if raw_x is not None else default_x_val
            # Only enforce physical canvas frame bounds (horizontal text-width clamp runs right before placement)
            if is_portrait_project:
                x_pos = max(-0.85, min(0.85, x_pos))
            else:
                x_pos = max(-0.88, min(0.88, x_pos))
            default_y_val = preset["default_y"] if tdesign["is_food"] else tdesign.get("default_y", preset["default_y"])
            raw_y = tspec.get("y_pos")
            # OBEY AI Cloud's explicit `y_pos` (chosen visually from `director_contact_sheet.jpg`) — NO rigid forehead/zone override!
            y_pos = float(raw_y) if raw_y is not None else default_y_val
            y_pos = max(-0.82, min(0.82, y_pos)) if is_portrait_project else max(-0.90, min(0.85, y_pos))
            default_fs_val = preset["size"] if tdesign["is_food"] else tdesign.get("default_size", preset["size"])
            font_size = float(tspec.get("font_size") if tspec.get("font_size") is not None else default_fs_val)
            font_size = max(8.0, min(32.0, font_size))
            text_scale = float(tspec.get("scale") if tspec.get("scale") is not None else preset["scale"])
            text_scale = max(0.5, min(2.0, text_scale))

            # Pick learned Text DNA (with multi-variant rotation for food_silent)
            learned_arch_root = learned_archetypes.get(arch)
            learned_arch = learned_arch_root
            if learned_arch_root:
                variants = learned_arch_root.get("variants") or []
                if isinstance(variants, list) and len(variants) >= 2 and arch != "food_location_card":
                    req_var = tspec.get("variant")
                    if req_var is not None:
                        try:
                            v_idx = int(req_var) % len(variants)
                        except (TypeError, ValueError):
                            v_idx = arch_use_counts.get(arch, 0) % len(variants)
                    else:
                        v_idx = arch_use_counts.get(arch, 0) % len(variants)
                    learned_arch = variants[v_idx]
                arch_use_counts[arch] = arch_use_counts.get(arch, 0) + 1

            # Extract inline **keyword** highlights before pixel-measuring & wrapping
            txt_str, highlight_phrases = extract_inline_highlights(txt_str)

            # LOCKED VIDEO-WIDE TEXT SYSTEM:
            #   - If resolved design is a curated `text_template` -> use that exact locked template (no random rotation!)
            #   - If resolved design is a curated `text_style` -> render exact styled text + its native CapCut animations!
            #   - Otherwise fall back cleanly to built-in CapCut templates (Review/Recap) or learned DNA (Food Silent).
            use_tech_tpl_key: Optional[str] = None
            curated_text_style_item: Optional[Dict[str, Any]] = None
            if not is_ph and not tdesign["is_food"]:
                if tdesign["subtype"] == "text_template" and tdesign["asset_key"] in tech_text_templates:
                    use_tech_tpl_key = tdesign["asset_key"]
                elif tdesign["subtype"] == "text_style" and isinstance(tdesign.get("asset_item"), dict):
                    curated_text_style_item = tdesign["asset_item"]
                elif tdesign["subtype"] == "pack_native":
                    pass  # Honor Theme Pack's native font & Ocean/Cinema styling directly (never hijack into generic templates!)
                elif tech_text_templates and detected_mode in ("review", "recap") and not learned_arch and arch not in ("lower_third", "emphasis_caption"):
                    if arch == "hook_title" and "movie_titles" in tech_text_templates:
                        use_tech_tpl_key = "movie_titles"
                    elif "creative_titles" in tech_text_templates:
                        use_tech_tpl_key = "creative_titles"
                    elif "movie_titles" in tech_text_templates:
                        use_tech_tpl_key = "movie_titles"

            if use_tech_tpl_key and use_tech_tpl_key in tech_text_templates:
                tpl_bundle = tech_text_templates[use_tech_tpl_key]
                tt_obj = copy.deepcopy(tpl_bundle["text_template"])
                tmat = copy.deepcopy(tpl_bundle["text_material"])
                tseg = copy.deepcopy(tpl_bundle["segment_proto"])

                # Smart font_size & scale calibration per template!
                # Priority 1: Exact calibrated scale & font_size extracted from user's real CapCut draft (e.g. 1117 Nothing Phone)!
                tpl_has_bg = (tmat.get("background_style", 0) == 2)
                tpl_low = use_tech_tpl_key.lower()
                cal_land = tpl_bundle.get("calibrated_land_scale")
                cal_port = tpl_bundle.get("calibrated_port_scale")
                cal_fs = tpl_bundle.get("calibrated_font_size")
                if isinstance(cal_land, (int, float)) and cal_land > 0 and isinstance(cal_fs, (int, float)) and cal_fs > 0:
                    wrap_measure_fs = 14.5
                    final_tpl_fs = float(cal_fs)
                    land_sc = float(cal_land)
                    port_sc = float(cal_port) if isinstance(cal_port, (int, float)) and cal_port > 0 else min(0.80, land_sc * 1.78)
                elif "movie titles" in tpl_low or tpl_low == "movie_titles":
                    wrap_measure_fs = 14.5
                    final_tpl_fs = 8.0
                    port_sc = 0.74 if arch == "hook_title" else 0.63
                    land_sc = 0.38 if arch == "hook_title" else 0.33
                elif "sparkle" in tpl_low:
                    wrap_measure_fs = 14.5
                    final_tpl_fs = 15.0 if any(ord(ch) >= 128 for ch in txt_str) else 16.5
                    port_sc = 0.82
                    land_sc = 0.44
                else:
                    orig_child_fs = float(tmat.get("font_size") or 14.0)
                    wrap_measure_fs = max(12.0, min(16.0, orig_child_fs))
                    final_tpl_fs = max(11.5, min(16.0, orig_child_fs))
                    port_sc = 0.68 if arch in ("hook_title", "chapter_title") else 0.60
                    land_sc = 0.42 if arch in ("hook_title", "chapter_title") else 0.36

                is_title_here_tpl = (
                    str(tt_obj.get("effect_id") or "") == "7535788909922405693"
                    or "title here" in tpl_low
                )
                is_movie_titles_tpl = (
                    str(tt_obj.get("effect_id") or "") == "7542738232144842045"
                    or "movie titles" in tpl_low
                    or tpl_low == "movie_titles"
                )
                # Keep `Title Simple EN - Title Here` crisp single-line on landscape up to 38 chars (just like 1117!)
                if is_title_here_tpl and not is_portrait_project and "\n" not in txt_str and len(txt_str) <= 38:
                    did_wrap = False
                else:
                    txt_str, _, did_wrap = measure_and_wrap_text(
                        txt_str,
                        font_path="",
                        font_size=wrap_measure_fs,
                        canvas_width=canvas_dims[0],
                        is_portrait=is_portrait_project,
                        has_bg_pill=tpl_has_bg,
                    )
                if did_wrap:
                    wrapped_count += 1

                # Fresh UUIDs for text_material, text_template, segment, and all extra_materials
                from platform_compat import get_capcut_cache_effect_dir
                local_effect_dir = get_capcut_cache_effect_dir()
                new_tt_id = _new_uuid()
                new_tmat_id = _new_uuid()
                old_to_new_extra: Dict[str, str] = {}
                for ex in tpl_bundle.get("extra_materials") or []:
                    mkey = str(ex.get("material_key") or "")
                    mobj = copy.deepcopy(ex.get("object") or {})
                    old_id = str(mobj.get("id") or "")
                    if not mkey or not old_id:
                        continue
                    new_ex_id = _new_uuid()
                    old_to_new_extra[old_id] = new_ex_id
                    mobj["id"] = new_ex_id
                    # Heal stale cross-machine animation cache paths (e.g. /Users/<old_user>/.../Cache/effect/<rid>/<hash>)
                    if mkey == "material_animations" and isinstance(mobj.get("animations"), list):
                        for a_item in mobj["animations"]:
                            if not isinstance(a_item, dict):
                                continue
                            ap = str(a_item.get("path") or "")
                            arid = str(a_item.get("resource_id") or "")
                            if arid and (not ap or not Path(ap).exists()):
                                rid_dir = local_effect_dir / arid
                                if rid_dir.is_dir():
                                    cands = [p for p in rid_dir.iterdir() if not p.name.endswith("_tmp")]
                                    if cands:
                                        a_item["path"] = str(cands[0])
                    draft_info["materials"].setdefault(mkey, []).append(mobj)

                tmat["id"] = new_tmat_id
                # CRITICAL CapCut text_template invariant: NEVER overwrite tmat["name"]!
                tmat["font_size"] = final_tpl_fs
                # Preserve exact calibrated spacing extracted from real user CapCut drafts (e.g. 1117 Movie Titles: ls=-0.05, linesp=-0.23!)
                if not (isinstance(cal_land, (int, float)) and cal_land > 0):
                    tmat["letter_spacing"] = 0.0
                    tmat["line_spacing"] = -0.10 if is_movie_titles_tpl else 0.04
                tmat["line_max_width"] = 0.88
                tmat["alignment"] = 1

                # Apply user's verified local Oswald-Bold font (keep ZY Starry on pure-ASCII sparkle_creative just like 1123!)
                keep_sparkle_font = (use_tech_tpl_key == "sparkle_creative" and all(ord(ch) < 128 for ch in txt_str))
                oswald_fpath = ""
                oswald_fid = ""
                if not keep_sparkle_font:
                    if proto_oswald_caption is not None:
                        cand_fp = str(proto_oswald_caption.get("font_path") or "")
                        cand_fid = str(proto_oswald_caption.get("font_resource_id") or "")
                        if cand_fp and Path(cand_fp).is_file():
                            oswald_fpath, oswald_fid = cand_fp, cand_fid
                    if not oswald_fpath:
                        pulled_oswald = resolve_or_pull_font("Oswald-Bold", log_fn=log)
                        if pulled_oswald is not None:
                            oswald_fpath, oswald_fid, _ = pulled_oswald
                    if not oswald_fpath:
                        from platform_compat import get_capcut_cache_effect_dir
                        fallback_oswald = get_capcut_cache_effect_dir() / "7182504807289065985/0a5333de6f4d592cb2d2390d68b31efb/Oswald-Bold.ttf"
                        if fallback_oswald.is_file():
                            oswald_fpath = str(fallback_oswald)
                            oswald_fid = "7182504807289065985"
                if oswald_fpath and oswald_fid:
                    tmat["font_path"] = oswald_fpath
                    tmat["font_resource_id"] = oswald_fid
                    tmat["font_title"] = "Oswald-Bold"
                    tmat["fonts"] = [{
                        "id": _new_uuid(),
                        "resource_id": oswald_fid,
                        "third_resource_id": "",
                        "category_id": "",
                        "category_name": "",
                        "source_platform": 1,
                        "path": oswald_fpath,
                        "effect_id": oswald_fid,
                        "title": "Oswald-Bold",
                        "team_id": "",
                        "file_uri": "",
                        "request_id": "",
                    }]

                try:
                    c_obj = json.loads(tmat.get("content", "{}"))
                except Exception:
                    c_obj = {"styles": [{}], "text": txt_str}
                c_obj["text"] = txt_str
                c_styles = c_obj.get("styles") or [{}]
                u16_len = len(txt_str.encode("utf-16-le")) // 2
                c_styles[0]["range"] = [0, u16_len]
                c_styles[0]["size"] = final_tpl_fs
                if oswald_fpath and oswald_fid:
                    c_styles[0]["font"] = {"path": oswald_fpath, "id": oswald_fid}
                # Keep a SINGLE unified style run inside text_templates (just like 1123/1126!)
                # so Movie Titles' 3D effectStyle and Creative Titles' crisp black pill NEVER split/fracture!
                c_obj["styles"] = [c_styles[0]]
                tmat["content"] = json.dumps(c_obj, ensure_ascii=False)
                draft_info["materials"]["texts"].append(tmat)

                tt_obj["id"] = new_tt_id
                # Preserve original `tt_obj["resources"]` template dependencies intact (matches artistEffect/extra.json!);
                # only heal stale cross-machine paths without overwriting the template's own font dependency!
                if isinstance(tt_obj.get("resources"), list):
                    for res_item in tt_obj["resources"]:
                        if not isinstance(res_item, dict):
                            continue
                        rp = str(res_item.get("path") or "")
                        rrid = str(res_item.get("resource_id") or "")
                        if rrid and (not rp or not Path(rp).exists()):
                            rid_dir = local_effect_dir / rrid
                            if rid_dir.is_dir():
                                cands = [p for p in rid_dir.iterdir() if not p.name.endswith("_tmp")]
                                if cands:
                                    res_item["path"] = str(cands[0])
                for r in tt_obj.get("text_info_resources") or []:
                    r["id"] = _new_uuid()
                    r["text_material_id"] = new_tmat_id
                    r["extra_material_refs"] = [old_to_new_extra.get(x, x) for x in (r.get("extra_material_refs") or [])]
                    att = r.get("attach_info")
                    if isinstance(att, dict):
                        st_off = int(att.get("start_time", 0) or 0)
                        if st_off >= t_dur_us - 400_000:
                            att["start_time"] = 0
                            st_off = 0
                        att["duration"] = max(400_000, t_dur_us - st_off)
                for nr in tt_obj.get("non_text_info_resources") or []:
                    nr["extra_material_refs"] = [old_to_new_extra.get(x, x) for x in (nr.get("extra_material_refs") or [])]
                    n_att = nr.get("attach_info")
                    if isinstance(n_att, dict):
                        n_st = int(n_att.get("start_time", 0) or 0)
                        if n_st >= t_dur_us - 300_000:
                            n_att["start_time"] = 0
                            n_st = 0
                        n_att["duration"] = max(300_000, t_dur_us - n_st)

                # EXACT CapCut Text-Template Geometry Auto-Fit:
                # CapCut Desktop does NOT auto-recalculate template box widths when loading draft_info.json from disk!
                # Fit `original_size_width`, `non_text_info_resources` blue-bar boxes, and left icon X mathematically
                # using calibrated PIL font metrics (verified to ±3.5px across all 1117 ground-truth instances!).
                measure_fp = oswald_fpath or str(tmat.get("font_path") or "")
                pil_w_60 = _measure_pil_max_line_w(txt_str, measure_fp, px_size=60)
                t_res_list = tt_obj.get("text_info_resources") or []
                nt_res_list = tt_obj.get("non_text_info_resources") or []
                tpl_half_w_norm = 0.18
                norm_sc = port_sc if is_portrait_project else land_sc
                final_sc = round(norm_sc * text_scale, 4)

                if is_title_here_tpl and t_res_list and len(nt_res_list) >= 3:
                    t_att = t_res_list[0].setdefault("attach_info", {})
                    t_att_sx = float(((t_att.get("clip") or {}).get("scale") or {}).get("x") or 1.46244)
                    text_orig_w = max(120.0, 0.7023 * pil_w_60 + 23.38)
                    box1_w = text_orig_w * t_att_sx + 3.64
                    box2_w = box1_w + 103.35
                    icon_x = -(box1_w / 2.0 + 2.90)
                    t_att["original_size_width"] = round(text_orig_w, 2)
                    nt1_att = nt_res_list[1].setdefault("attach_info", {})
                    nt2_att = nt_res_list[2].setdefault("attach_info", {})
                    nt1_att["original_size_width"] = round(box1_w, 2)
                    nt2_att["original_size_width"] = round(box2_w, 2)
                    # CRITICAL: CapCut renders shape boxes from `shape_param.points` (4-vertex rectangle polygon),
                    # NOT `original_size_width`! Update BOTH so the white/blue boxes expand cleanly AND stay editable!
                    hw1 = round(box1_w / 2.0, 4)
                    hh1 = round(float(nt1_att.get("original_size_height") or 97.8155) / 2.0, 4)
                    nt_res_list[1].setdefault("shape_param", {"shape_type": 4})["points"] = [
                        -hw1, hh1, hw1, hh1, hw1, -hh1, -hw1, -hh1
                    ]
                    hw2 = round(box2_w / 2.0, 4)
                    hh2 = round(float(nt2_att.get("original_size_height") or 113.4796) / 2.0, 4)
                    nt_res_list[2].setdefault("shape_param", {"shape_type": 4})["points"] = [
                        -hw2, hh2, hw2, hh2, hw2, -hh2, -hw2, -hh2
                    ]
                    nt_res_list[0].setdefault("attach_info", {}).setdefault("clip", {}).setdefault("transform", {})["x"] = round(icon_x, 2)
                    # Gently scale down ultra-long titles so the expanded blue box stays comfortably inside frame
                    max_box2_w = 780.0 if is_portrait_project else 1180.0
                    if box2_w > max_box2_w:
                        final_sc = round(final_sc * (max_box2_w / box2_w), 4)
                    tpl_half_w_norm = min(0.86, (box2_w * final_sc * 1.45) / float(canvas_dims[0]))
                elif is_movie_titles_tpl and t_res_list:
                    t_att = t_res_list[0].setdefault("attach_info", {})
                    n_lines = max(1, len(txt_str.splitlines()))
                    text_orig_w = max(140.0, 0.566 * pil_w_60 + 48.5)
                    text_orig_h = 87.5 + (n_lines - 1) * 48.125
                    t_att["original_size_width"] = round(text_orig_w, 2)
                    t_att["original_size_height"] = round(text_orig_h, 2)
                    t_att_sx = float(((t_att.get("clip") or {}).get("scale") or {}).get("x") or 3.6227)
                    tpl_half_w_norm = min(0.84, (text_orig_w * t_att_sx * final_sc) / float(canvas_dims[0]))
                elif t_res_list:
                    t_att = t_res_list[0].get("attach_info") or {}
                    ow = float(t_att.get("original_size_width") or 300.0)
                    t_att_sx = float(((t_att.get("clip") or {}).get("scale") or {}).get("x") or 2.0)
                    tpl_half_w_norm = min(0.84, (ow * t_att_sx * final_sc) / float(canvas_dims[0]))

                draft_info["materials"].setdefault("text_templates", []).append(tt_obj)

                tseg["id"] = _new_uuid()
                tseg["material_id"] = new_tt_id
                tseg["extra_material_refs"] = [old_to_new_extra.get(x, x) for x in (tseg.get("extra_material_refs") or [])]
                tseg["target_timerange"] = {"start": t_start_us, "duration": t_dur_us}
                tseg["source_timerange"] = None
                tseg["render_index"] = 14000 + idx_t
                tseg["track_render_index"] = 1

                safe_tpl_x = _clamp_x_to_screen(x_pos, tpl_half_w_norm)
                tseg.setdefault("clip", {})
                tseg["clip"]["scale"] = {"x": final_sc, "y": final_sc}
                tseg["clip"]["transform"] = {"x": safe_tpl_x, "y": y_pos}
                tseg["clip"]["alpha"] = 1.0
                _place_text_segment(tseg)

                # Attach cohesive role-locked SFX (already cooldown-guarded & silent on lower_third!)
                if tdesign.get("sfx_type"):
                    coupled_sfx_events.append({
                        "sfx_type": str(tdesign["sfx_type"]),
                        "start_ms": t_start_us // 1000,
                        "volume": float(tdesign.get("sfx_vol", 0.38)),
                        "_coupled": True,
                    })
                continue

            # Measure & balance-wrap text using the ACTUAL cached CapCut font file (prevents edge overflow!)
            resolved_font_path = ""
            resolved_font_id = ""
            resolved_font_title = ""
            has_bg_pill = bool(preset.get("bg"))
            pack_native_style: Optional[Dict[str, Any]] = (
                tdesign.get("pack_style")
                if (tdesign.get("subtype") == "pack_native" and isinstance(tdesign.get("pack_style"), dict))
                else None
            )
            curated_style_mat = (
                (curated_text_style_item.get("capcut_payload") or {}).get("text_material")
                if isinstance(curated_text_style_item, dict)
                else None
            )
            if pack_native_style is not None:
                if pack_native_style.get("uppercase"):
                    txt_str = txt_str.upper()
                req_fname = str(pack_native_style.get("font_name") or "Montserrat-Bold")
                pulled_font = resolve_or_pull_font(req_fname, log_fn=log)
                if pulled_font is not None:
                    resolved_font_path, resolved_font_id, resolved_font_title = pulled_font
                has_bg_pill = bool(pack_native_style.get("bg_pill"))
                if tspec.get("font_size") is None and pack_native_style.get("font_size"):
                    font_size = max(9.5, min(20.0, float(pack_native_style["font_size"])))
            elif isinstance(curated_style_mat, dict):
                cs_fp = str(curated_style_mat.get("font_path") or "")
                if cs_fp and Path(cs_fp).is_file():
                    resolved_font_path = cs_fp
                has_bg_pill = (curated_style_mat.get("background_style", 0) == 2)
                # Use curated style's own calibrated font_size unless AI explicitly overrode it
                if tspec.get("font_size") is None and curated_style_mat.get("font_size"):
                    try:
                        c_fs = float(curated_style_mat["font_size"])
                        font_size = max(10.5, min(18.0, c_fs))
                    except Exception:
                        pass
            elif learned_arch:
                l_font = (learned_arch.get("style_dict") or {}).get("font") or {}
                if l_font.get("cache_verified") and l_font.get("path"):
                    resolved_font_path = str(l_font["path"])
                has_bg_pill = bool((learned_arch.get("background") or {}).get("enabled"))
            txt_str, font_size, did_wrap = measure_and_wrap_text(
                txt_str,
                font_path=resolved_font_path,
                font_size=font_size,
                canvas_width=canvas_dims[0],
                is_portrait=is_portrait_project,
                has_bg_pill=has_bg_pill,
            )
            if did_wrap:
                wrapped_count += 1
            if isinstance(curated_style_mat, dict):
                tmat = copy.deepcopy(curated_style_mat)
            else:
                base_mat = proto_oswald_caption if (preset["style_key"] == "caption" and proto_oswald_caption is not None) else proto_text_mat
                tmat = copy.deepcopy(base_mat)
            tmat_id = _new_uuid()
            tmat["id"] = tmat_id
            tmat["name"] = _new_uuid()
            # CRITICAL CapCut v193 fix: Force independent native Text layer (NOT linked subtitle/caption group!)
            tmat["type"] = "text"
            tmat["add_type"] = 0
            tmat["group_id"] = ""
            tmat["font_size"] = font_size
            tmat["line_max_width"] = 0.88
            tmat["line_spacing"] = 0.04
            tmat["letter_spacing"] = 0.0
            tmat["alignment"] = 1

            try:
                content_obj = json.loads(tmat["content"])
            except Exception:
                content_obj = {"styles": [{}], "text": txt_str}

            content_obj["text"] = txt_str
            styles = content_obj.get("styles") or [{}]
            # CRITICAL CapCut UTF-16 fix: emojis like 📍/⏰ are 2 UTF-16 code units (surrogate pairs) in CapCut
            # vs 1 char in Python len(), so using len(txt_str) leaves the final character unstyled (giant)!
            utf16_len = len(txt_str.encode("utf-16-le")) // 2
            styles[0]["range"] = [0, utf16_len]
            styles[0]["size"] = font_size

            def _rgb_to_hex(rgb_list: Any) -> str:
                if isinstance(rgb_list, list) and len(rgb_list) >= 3:
                    r = max(0, min(255, int(round(float(rgb_list[0]) * 255))))
                    g = max(0, min(255, int(round(float(rgb_list[1]) * 255))))
                    b = max(0, min(255, int(round(float(rgb_list[2]) * 255))))
                    return f"#{r:02x}{g:02x}{b:02x}ff"
                return ""

            styles[0]["useLetterColor"] = True
            # Never let a placeholder flag strip the closing food_location_card into raw red subtitle text
            if is_ph and arch != "food_location_card":
                styles[0].setdefault("fill", {"content": {"solid": {"color": [1.0, 0.23, 0.19]}}, "render_type": "solid"})
                styles[0]["fill"]["content"]["solid"]["color"] = [1.0, 0.23, 0.19]
                tmat["text_color"] = "#ff3b30ff"
                tmat["check_flag"] = 47
                tmat["background_color"] = ""
                tmat["background_style"] = 0
                styles[0].pop("effectStyle", None)
            elif pack_native_style is not None:
                # Render Theme Pack native cinematic style (100% Free CapCut native text, zero VIP lock!)
                def _hex_to_rgb01(hstr: str, fallback: List[float]) -> List[float]:
                    hs = str(hstr or "").strip().lstrip("#")
                    if len(hs) >= 6:
                        try:
                            return [
                                round(int(hs[0:2], 16) / 255.0, 4),
                                round(int(hs[2:4], 16) / 255.0, 4),
                                round(int(hs[4:6], 16) / 255.0, 4),
                            ]
                        except Exception:
                            pass
                    return fallback

                rgb01 = _hex_to_rgb01(str(pack_native_style.get("text_color") or "#F4F4F0"), [0.96, 0.96, 0.94])
                hex_full = _rgb_to_hex(rgb01) or "#f4f4f0ff"
                styles[0]["fill"] = {"content": {"solid": {"color": rgb01}}, "render_type": "solid"}
                styles[0].pop("effectStyle", None)
                styles[0].pop("strokes", None)
                tmat["text_color"] = hex_full
                tmat["letter_spacing"] = float(pack_native_style.get("letter_spacing", 0.04) or 0.0)
                if resolved_font_path:
                    styles[0]["font"] = {"path": resolved_font_path, "id": resolved_font_id}
                    tmat["font_path"] = resolved_font_path
                    tmat["font_resource_id"] = resolved_font_id
                    tmat["font_title"] = resolved_font_title or Path(resolved_font_path).stem
                    if resolved_font_id:
                        tmat["fonts"] = [{
                            "id": _new_uuid(),
                            "resource_id": resolved_font_id,
                            "third_resource_id": "",
                            "category_id": "",
                            "category_name": "",
                            "source_platform": 1,
                            "path": resolved_font_path,
                            "effect_id": resolved_font_id,
                            "title": tmat["font_title"],
                            "team_id": "",
                            "file_uri": "",
                            "request_id": "",
                        }]
                    else:
                        # Native macOS/Windows System Font (verified CapCut schema: font_resource_id="", fonts=[])
                        tmat["fonts"] = []
                if pack_native_style.get("bg_pill"):
                    bg_hex = str(pack_native_style.get("bg_color") or "#0E1014CC")
                    if len(bg_hex.lstrip("#")) == 6:
                        bg_hex = bg_hex + "CC"
                    tmat["check_flag"] = 63
                    tmat["background_color"] = bg_hex
                    tmat["background_alpha"] = float(pack_native_style.get("bg_alpha", 0.82) or 0.82)
                    tmat["background_style"] = 2
                    tmat["background_round_radius"] = 0.20
                    tmat["background_height"] = 0.14
                    tmat["background_width"] = 0.18
                    tmat["has_shadow"] = False
                    styles[0].pop("shadows", None)
                else:
                    tmat["check_flag"] = 47
                    tmat["background_color"] = ""
                    tmat["background_style"] = 0
                    if pack_native_style.get("has_shadow", True):
                        tmat["has_shadow"] = True
                        sw_val = float(pack_native_style.get("stroke_width", 0.045) or 0.045)
                        styles[0]["strokes"] = [{
                            "width": sw_val,
                            "mode": 0,
                            "content": {"solid": {"color": [0.0, 0.0, 0.0]}, "render_type": "solid"},
                        }]
                        styles[0]["shadows"] = [{
                            "content": {"solid": {"color": [0.0, 0.0, 0.0]}},
                            "alpha": 0.62,
                            "angle": -45.0,
                            "distance": 4.0,
                            "feather": 0.35,
                        }]
                    else:
                        tmat["has_shadow"] = False
                        styles[0].pop("shadows", None)
                styles = [styles[0]]
            elif isinstance(curated_style_mat, dict):
                # Preserve exact user curated `text_style` colors, strokes, shadows, bg pill & font!
                # Verify font path on disk (fall back cleanly to cached Oswald-Bold if missing on another machine)
                cs_fp = str((styles[0].get("font") or {}).get("path") or tmat.get("font_path") or "")
                if not cs_fp or not Path(cs_fp).is_file():
                    if proto_oswald_caption is not None:
                        os_fp = str(proto_oswald_caption.get("font_path") or "")
                        os_fid = str(proto_oswald_caption.get("font_resource_id") or "")
                        if os_fp and Path(os_fp).is_file():
                            tmat["font_path"] = os_fp
                            tmat["font_resource_id"] = os_fid
                            tmat["font_title"] = "Oswald-Bold"
                            styles[0]["font"] = {"path": os_fp, "id": os_fid}
                styles = [styles[0]]
            elif learned_arch:
                l_style = learned_arch.get("style_dict") or {}
                if l_style.get("fill") is not None:
                    styles[0]["fill"] = copy.deepcopy(l_style["fill"])
                    solid_rgb = ((l_style["fill"] or {}).get("content") or {}).get("solid", {}).get("color")
                    hex_c = _rgb_to_hex(solid_rgb)
                    if hex_c:
                        tmat["text_color"] = hex_c
                if l_style.get("strokes"):
                    styles[0]["strokes"] = copy.deepcopy(l_style["strokes"])
                else:
                    styles[0].pop("strokes", None)
                if l_style.get("shadows"):
                    styles[0]["shadows"] = copy.deepcopy(l_style["shadows"])
                    tmat["has_shadow"] = True
                else:
                    styles[0].pop("shadows", None)
                    tmat["has_shadow"] = False
                if l_style.get("effectStyle") and l_style["effectStyle"].get("cache_verified"):
                    eff_clean = {k: v for k, v in l_style["effectStyle"].items() if k != "cache_verified"}
                    healed_es = heal_local_effect_path(str(eff_clean.get("path") or ""), str(eff_clean.get("id") or ""))
                    if healed_es:
                        eff_clean["path"] = healed_es
                        styles[0]["effectStyle"] = eff_clean
                    else:
                        styles[0].pop("effectStyle", None)
                else:
                    styles[0].pop("effectStyle", None)
                if l_style.get("font") and l_style["font"].get("cache_verified"):
                    font_clean = {k: v for k, v in l_style["font"].items() if k != "cache_verified"}
                    fpath = str(font_clean.get("path") or tmat.get("font_path") or "")
                    fid = str(font_clean.get("id") or "")
                    # Guard against missing cross-machine paths or broken Vietnamese fonts in learned DNA
                    if not fpath or not Path(fpath).is_file():
                        fb_font = resolve_or_pull_font("Montserrat-Bold", log_fn=log)
                        if fb_font is not None:
                            fpath, fid, _ = fb_font
                            font_clean = {"path": fpath, "id": fid}
                    styles[0]["font"] = font_clean
                    ftitle = Path(fpath).stem if fpath else str(learned_arch.get("font_name") or "")
                    tmat["font_path"] = fpath
                    tmat["font_resource_id"] = fid
                    tmat["font_title"] = ftitle
                    if isinstance(tmat.get("fonts"), list) and tmat["fonts"]:
                        tmat["fonts"][0]["path"] = fpath
                        tmat["fonts"][0]["resource_id"] = fid
                        tmat["fonts"][0]["effect_id"] = fid
                        tmat["fonts"][0]["title"] = ftitle
                if learned_arch.get("text_color"):
                    tmat["text_color"] = learned_arch["text_color"]
                l_bg = learned_arch.get("background") or {}
                if l_bg.get("enabled"):
                    # CapCut macOS v193 REQUIRES check_flag=63 (bit 16 ON) and background_style=2 for rounded pill background!
                    tmat["check_flag"] = 63
                    tmat["background_color"] = l_bg.get("background_color", "#FBFBFDFF")
                    tmat["background_alpha"] = float(l_bg.get("background_alpha", 1.0))
                    tmat["background_style"] = 2
                    tmat["background_round_radius"] = min(0.28, float(l_bg.get("background_round_radius", 0.20))) if arch == "food_location_card" else float(l_bg.get("background_round_radius", 0.25))
                    tmat["background_height"] = min(0.24, float(l_bg.get("background_height", 0.16)))
                    tmat["background_width"] = min(0.28, float(l_bg.get("background_width", 0.20)))
                    tmat["line_spacing"] = 0.14 if arch == "food_location_card" else 0.18
                    tmat["has_shadow"] = False
                    styles[0].pop("shadows", None)
                    styles[0].pop("effectStyle", None)
                else:
                    tmat["check_flag"] = int(learned_arch.get("check_flag", 47) or 47)
                    tmat["background_color"] = ""
                    tmat["background_alpha"] = 1.0
                    tmat["background_style"] = 0
            else:
                if preset.get("fill") is not None:
                    styles[0].setdefault("fill", {"content": {"solid": {"color": preset["fill"]}}, "render_type": "solid"})
                    styles[0]["fill"]["content"]["solid"]["color"] = preset["fill"]
                    if preset.get("hex"):
                        tmat["text_color"] = preset["hex"]
                if preset.get("bg"):
                    tmat["check_flag"] = 63
                    tmat["background_color"] = preset["bg"]
                    tmat["background_alpha"] = 1.0
                    tmat["background_style"] = 2
                    tmat["background_round_radius"] = 0.10
                    tmat["background_height"] = 0.13
                    tmat["background_width"] = 0.10
                    tmat["has_shadow"] = False
                    styles[0].pop("shadows", None)
                    styles[0].pop("effectStyle", None)
                else:
                    tmat["check_flag"] = 47
                    tmat["background_color"] = ""
                    tmat["background_style"] = 0
            # Build contiguous UTF-16 style runs (applying high-contrast Inline Keyword Highlights if **...** present)
            if highlight_phrases and not (is_ph and arch != "food_location_card"):
                content_obj["styles"] = build_capcut_styled_runs(
                    final_text=txt_str,
                    base_style=styles[0],
                    highlight_phrases=highlight_phrases,
                    has_bg_pill=(tmat.get("background_style", 0) == 2),
                    preserve_effect_style=(detected_mode == "food_silent"),
                )
            else:
                content_obj["styles"] = styles
            tmat["content"] = json.dumps(content_obj, ensure_ascii=False)
            draft_info["materials"]["texts"].append(tmat)

            tseg = copy.deepcopy(proto_text_seg)
            tseg["id"] = _new_uuid()
            tseg["material_id"] = tmat_id
            tseg["extra_material_refs"] = []
            # Attach at most ONE verified 'in' / 'out' animation (NEVER 'loop' — template-internal loops can hide text!)
            if tspec.get("animate", True):
                # Priority 1: Verified native CapCut animations bundled on user curated `text_style` (e.g. Glitch Echo, Shrink In + Fade Out)!
                curated_native_anims: Dict[str, Dict[str, Any]] = {}
                if isinstance(curated_style_mat, dict):
                    for na in (tdesign.get("native_animations") or []):
                        if not isinstance(na, dict):
                            continue
                        atype = str(na.get("type", "in")).lower()
                        ap = str(na.get("path") or "")
                        if atype in ("in", "out") and atype not in curated_native_anims and ap and os.path.exists(ap):
                            curated_native_anims[atype] = na

                raw_learned_anims = []
                for a in (learned_arch.get("animations", []) if learned_arch else []):
                    if not (a and a.get("cache_verified")):
                        continue
                    healed_la = heal_local_effect_path(str(a.get("path") or ""), str(a.get("resource_id") or ""))
                    if healed_la:
                        a_copy = dict(a)
                        a_copy["path"] = healed_la
                        raw_learned_anims.append(a_copy)
                dedup_by_type: Dict[str, Dict[str, Any]] = dict(curated_native_anims)
                if not dedup_by_type:
                    for la in raw_learned_anims:
                        atype = str(la.get("type", "in")).lower()
                        if atype in ("in", "out") and atype not in dedup_by_type:
                            dedup_by_type[atype] = la
                req_anim_in = str(tdesign.get("anim_in") or tspec.get("anim_in") or "").strip()
                if dedup_by_type and (bool(curated_native_anims) or not (req_anim_in and catalog_in_anims)):
                    anim_container = copy.deepcopy(proto_anim)
                    anim_id = _new_uuid()
                    anim_container["id"] = anim_id
                    built_anims = []
                    for atype, la in dedup_by_type.items():
                        ai = {k: v for k, v in copy.deepcopy(la).items() if k != "cache_verified"}
                        ai["id"] = ""
                        ai["third_resource_id"] = ""
                        ai["panel"] = ""
                        ai["material_type"] = "sticker"
                        raw_adur = int(ai.get("duration", 500_000) or 500_000)
                        if atype == "in":
                            adur = min(raw_adur, max(240_000, int(t_dur_us * 0.35)))
                            ai["start"] = 0
                            ai["duration"] = adur
                        elif atype == "out":
                            adur = min(raw_adur, max(200_000, int(t_dur_us * 0.28)))
                            ai["start"] = max(0, t_dur_us - adur)
                            ai["duration"] = adur
                        else:
                            ai["start"] = 0
                            ai["duration"] = t_dur_us
                        built_anims.append(ai)
                    # Add gentle Fade Out if curated style only defined an 'in' animation (e.g. Glitch Echo)
                    if "out" not in dedup_by_type and catalog_out_anims and t_dur_us >= 1_500_000:
                        chosen_out = catalog_out_anims[0]
                        out_dur = min(300_000, max(200_000, int(t_dur_us * 0.20)))
                        built_anims.append({
                            "category_id": "out",
                            "category_name": "Out",
                            "duration": out_dur,
                            "id": "",
                            "material_type": "sticker",
                            "name": str(chosen_out.get("name") or "Fade Out"),
                            "panel": "",
                            "path": str(chosen_out["path"]).replace("\\", "/"),
                            "platform": "all",
                            "request_id": "",
                            "resource_id": str(chosen_out["resource_id"]),
                            "start": max(0, t_dur_us - out_dur),
                            "third_resource_id": "",
                            "type": "out",
                        })
                    anim_container["animations"] = built_anims
                    draft_info["materials"]["material_animations"].append(anim_container)
                    tseg["extra_material_refs"].append(anim_id)
                elif catalog_in_anims or proto_text_in_anim is not None or text_anim_puller is not None:
                    # Honor explicit / role-locked `anim_in` across 9 decoded semantic CapCut effects!
                    # Never randomly pick undecoded numeric-only animations (zero blind editing).
                    def _pick_catalog_in(arch_name: str, seq_idx: int, req_anim: str = "") -> Optional[Dict[str, Any]]:
                        if not catalog_in_anims:
                            return None
                        semantic_map = {
                            "zoom_pop": ("zoom in", "enlarge in", "phóng to", "mini zoom", "grow"),
                            "mini_zoom": ("mini zoom", "grow", "enlarge in", "zoom in"),
                            "popup": ("bounce in", "mini zoom", "enlarge in"),
                            "bounce_in": ("bounce in", "bounce left"),
                            "slam_in": ("shrink in", "fold"),
                            "typewriter": ("type 1", "type 2"),
                            "wave_in": ("block wave-in", "prairie fire"),
                            "slide_up": ("slide up", "showing up"),
                            "slide_drop": ("showing down", "tiếp xúc xuống"),
                            "wipe_lr": ("wipe in lr", "showing right"),
                            "showing_right": ("showing right", "wipe in lr"),
                            "star_pop": ("star launcher", "bounce in"),
                            "fade_smooth": ("fade in",),
                        }
                        req_key = (req_anim or "").lower().strip()
                        if req_key in semantic_map:
                            for kw in semantic_map[req_key]:
                                for item in catalog_in_anims:
                                    if kw in str(item.get("name", "")).lower():
                                        return item

                        # Role-locked deterministic fallback (NO random cycling for review/vlog!)
                        if arch_name in ("hook_title", "price_highlight", "cta_badge", "food_hook"):
                            order = ("zoom in", "enlarged", "shrink in", "bounce in")
                        elif arch_name == "chapter_title":
                            order = ("showing down", "wipe in lr", "slide up", "fade in")
                        elif arch_name in ("spec_callout", "food_dish_price"):
                            order = ("slide up", "type 1", "wipe in lr", "showing up")
                        elif arch_name == "lower_third":
                            order = ("fade in", "slide up", "showing up")
                        else:
                            order = ("bounce in", "slide up", "fade in", "showing down")
                        for kw in order:
                            for item in catalog_in_anims:
                                if kw in str(item.get("name", "")).lower():
                                    return item
                        named_pref = [it for it in catalog_in_anims if not str(it.get("name", "")).isdigit()] or catalog_in_anims
                        return named_pref[0]

                    chosen_in = _pick_catalog_in(arch, idx_t, req_anim_in)
                    if chosen_in is None and text_anim_puller is not None:
                        chosen_in = text_anim_puller.resolve_or_pull(req_anim_in or "zoom_pop", anim_type="in")
                    anim_container = copy.deepcopy(proto_anim)
                    anim_id = _new_uuid()
                    anim_container["id"] = anim_id
                    built_anims = []

                    if chosen_in is not None and chosen_in.get("path") and os.path.exists(str(chosen_in["path"])):
                        in_item = copy.deepcopy(proto_text_in_anim) if proto_text_in_anim else {
                            "category_id": "in",
                            "category_name": "In",
                            "duration": 500_000,
                            "id": "",
                            "material_type": "sticker",
                            "name": "",
                            "panel": "",
                            "path": "",
                            "platform": "all",
                            "request_id": "",
                            "resource_id": "",
                            "start": 0,
                            "third_resource_id": "",
                            "type": "in",
                        }
                        in_item["id"] = ""
                        in_item["third_resource_id"] = ""
                        in_item["panel"] = ""
                        in_item["material_type"] = "sticker"
                        in_item["type"] = "in"
                        in_item["name"] = str(chosen_in.get("name") or "")
                        in_item["resource_id"] = str(chosen_in["resource_id"])
                        in_item["path"] = str(chosen_in["path"]).replace("\\", "/")
                        in_item["start"] = 0
                        in_item["duration"] = min(500_000, max(280_000, int(t_dur_us * 0.35)))
                        built_anims.append(in_item)
                    elif proto_text_in_anim is not None and os.path.exists(str(proto_text_in_anim.get("path") or "")):
                        anim_item = copy.deepcopy(proto_text_in_anim)
                        anim_item["start"] = 0
                        anim_item["duration"] = min(400_000, max(250_000, t_dur_us // 3))
                        built_anims.append(anim_item)

                    # Pair with smooth verified CapCut 'Fade Out' when clip >= 1.5s so text exits gracefully
                    chosen_out = catalog_out_anims[0] if catalog_out_anims else (
                        text_anim_puller.resolve_or_pull("fade_out", anim_type="out") if text_anim_puller is not None else None
                    )
                    if chosen_out is not None and chosen_out.get("path") and os.path.exists(str(chosen_out["path"])) and t_dur_us >= 1_500_000:
                        out_dur = min(350_000, max(220_000, int(t_dur_us * 0.22)))
                        out_item = {
                            "category_id": "out",
                            "category_name": "Out",
                            "duration": out_dur,
                            "id": "",
                            "material_type": "sticker",
                            "name": str(chosen_out.get("name") or "Fade Out"),
                            "panel": "",
                            "path": str(chosen_out["path"]).replace("\\", "/"),
                            "platform": "all",
                            "request_id": "",
                            "resource_id": str(chosen_out["resource_id"]),
                            "start": max(0, t_dur_us - out_dur),
                            "third_resource_id": "",
                            "type": "out",
                        }
                        built_anims.append(out_item)

                    if built_anims:
                        anim_container["animations"] = built_anims
                        draft_info["materials"]["material_animations"].append(anim_container)
                        tseg["extra_material_refs"].append(anim_id)
            tseg["source_timerange"] = None
            tseg["target_timerange"] = {"start": t_start_us, "duration": t_dur_us}
            tseg["render_index"] = 14000
            tseg["track_render_index"] = 2
            # Calibrate native CapCut text scale on 16:9 landscape (CapCut renders native font_size ~1.78x larger on 1920px vs 1080px!)
            plain_scale = text_scale
            if not is_portrait_project and tspec.get("scale") is None:
                if arch in ("lower_third", "emphasis_caption"):
                    plain_scale = round(text_scale * 0.46, 4)
                else:
                    plain_scale = round(text_scale * 0.50, 4)
            plain_fp = resolved_font_path or str(tmat.get("font_path") or "")
            plain_pil_w = _measure_pil_max_line_w(txt_str, plain_fp, px_size=60)
            capcut_px_factor = (float(canvas_dims[0]) / 1080.0) * (1.22 if has_bg_pill else 1.08)
            plain_rendered_w = plain_pil_w * (font_size / 10.0) * plain_scale * capcut_px_factor
            plain_half_w_norm = min(0.88, plain_rendered_w / float(canvas_dims[0]))
            safe_plain_x = _clamp_x_to_screen(x_pos, plain_half_w_norm)
            safe_plain_y = max(-0.84, min(0.82, y_pos)) if not is_portrait_project else y_pos
            tseg["clip"]["scale"] = {"x": plain_scale, "y": plain_scale}
            tseg["clip"]["transform"] = {"x": safe_plain_x, "y": safe_plain_y}
            _place_text_segment(tseg)

            # Text-SFX Coupling: use role-locked SFX (silent for lower_third, cooldown-guarded!)
            if tdesign.get("sfx_type"):
                coupled_sfx_events.append({
                    "sfx_type": str(tdesign["sfx_type"]),
                    "start_ms": t_start_ms,
                    "volume": float(tdesign.get("sfx_vol", 0.38)),
                    "_coupled": True,
                })

        if text_tracks_list:
            for idx_tr, tr in enumerate(text_tracks_list):
                for s in tr["segments"]:
                    s["render_index"] = 14000 + idx_tr
                    s["track_render_index"] = 2 + idx_tr
                draft_info["tracks"].append(tr)
            draft_info["duration"] = total_duration_us
            log("TextStack", f"Allocated {len(text_tracks_list)} layered text track(s) for stacked typography.")
        if placed_text_starts_ms:
            sorted_ts = sorted(placed_text_starts_ms)
            vid_sec = max(1.0, total_duration_us / 1_000_000.0)
            avg_spacing = vid_sec / len(sorted_ts)
            max_gap_s = max(
                [sorted_ts[0] / 1000.0]
                + [(sorted_ts[k] - sorted_ts[k - 1]) / 1000.0 for k in range(1, len(sorted_ts))]
                + [max(0.0, vid_sec - sorted_ts[-1] / 1000.0)]
            )
            role_summary = ", ".join(f"{k}={v}" for k, v in sorted(text_role_stats.items()))
            log("TextQC", f"Placed {len(sorted_ts)} texts across {vid_sec/60:.1f}m (~1 text/{avg_spacing:.0f}s, max_gap={max_gap_s:.0f}s) | {role_summary}")
            if detected_mode != "food_silent" and vid_sec >= 180 and (avg_spacing > 75 or max_gap_s > 150):
                log("WARN", f"Text density sparse ({len(sorted_ts)} texts / {vid_sec/60:.1f}m, max text-free gap={max_gap_s:.0f}s) -> Re-copy prompt with new Text Blueprint for balanced chapter coverage!")

    polish_stats["transitions_kept"] = len(draft_info["materials"].get("transitions", []))
    qc_line = build_qc_summary(
        text_count=len(draft_info["materials"]["texts"]),
        wrapped_count=wrapped_count,
        sandwich_stats=sandwich_stats,
        polish_stats=polish_stats,
        zoom_clips_count=zoom_clips_count,
        sync_stats=sync_stats,
        motion_count=motion_clips_count,
    )
    log("QC", qc_line)

    # Build 3-Layer Sound Design (preserving 100% of Early-Bound SFX at their exact owner timestamps!)
    coupled_sfx_events = apply_3layer_sound_design(video_segments, text_segments_spec, coupled_sfx_events, mode=detected_mode)
    audio_segments_spec = list(timeline.get("audio_segments", []))
    if (coupled_sfx_events or audio_segments_spec) and proto_audio_track is not None and proto_audio_seg is not None:
        audio_tracks_list: List[Dict[str, Any]] = []

        def _place_audio_segment(seg_obj: Dict[str, Any]) -> None:
            s_start = seg_obj["target_timerange"]["start"]
            s_end = s_start + seg_obj["target_timerange"]["duration"]
            for tr in audio_tracks_list:
                overlaps = any(
                    not (s_end <= x["target_timerange"]["start"] or s_start >= x["target_timerange"]["start"] + x["target_timerange"]["duration"])
                    for x in tr["segments"]
                )
                if not overlaps:
                    tr["segments"].append(seg_obj)
                    return
            new_tr = copy.deepcopy(proto_audio_track)
            new_tr["id"] = _new_uuid()
            new_tr["type"] = "audio"
            new_tr["segments"] = [seg_obj]
            audio_tracks_list.append(new_tr)

        def _attach_audio_extras() -> List[str]:
            sp = copy.deepcopy(proto_speed); sp["id"] = _new_uuid(); draft_info["materials"]["speeds"].append(sp)
            ph = copy.deepcopy(proto_placeholder); ph["id"] = _new_uuid(); draft_info["materials"]["placeholder_infos"].append(ph)
            sc = copy.deepcopy(proto_scm); sc["id"] = _new_uuid(); draft_info["materials"]["sound_channel_mappings"].append(sc)
            vc = copy.deepcopy(proto_vocal); vc["id"] = _new_uuid(); draft_info["materials"]["vocal_separations"].append(vc)
            return [sp["id"], ph["id"], sc["id"], vc["id"]]

        # 1. Native CapCut SFX events (lightbulb, ding, magic_reveal, alert, snap)
        from platform_compat import get_caedit_data_root, get_capcut_cache_root
        local_music_dir = get_capcut_cache_root() / "music"
        sfx_custom_dirs = [
            get_caedit_data_root() / "Shared_Assets" / "SFX",
            sample_dir.parent.parent / "Shared_Assets" / "SFX",
        ]
        # Index local CapCut music cache & custom Shared_Assets/SFX once (fast, zero macOS dead paths!)
        local_sfx_by_name: Dict[str, str] = {}
        local_sfx_by_stem: Dict[str, str] = {}
        for scan_dir in [local_music_dir] + sfx_custom_dirs:
            if scan_dir.is_dir():
                for af in scan_dir.rglob("*"):
                    if af.is_file() and af.suffix.lower() in (".mp3", ".wav", ".m4a", ".aac", ".ogg"):
                        local_sfx_by_name.setdefault(af.name.lower(), str(af))
                        norm_st = re.sub(r"[^a-z0-9]+", "_", af.stem.lower()).strip("_")
                        if norm_st:
                            local_sfx_by_stem.setdefault(norm_st, str(af))

        def _resolve_local_sfx_file(amat_obj: Dict[str, Any], sfx_alias: str, rname: str) -> Optional[str]:
            raw_p = str(amat_obj.get("path") or "").strip()
            if raw_p and Path(raw_p).is_file():
                return raw_p
            if raw_p:
                bname = Path(raw_p.replace("\\", "/")).name.lower()
                if bname in local_sfx_by_name:
                    return local_sfx_by_name[bname]
            for cid in (amat_obj.get("effect_id"), amat_obj.get("music_id"), amat_obj.get("resource_id")):
                cs = str(cid or "").strip().lower()
                if cs:
                    for fn, fp in local_sfx_by_name.items():
                        if cs in fn:
                            return fp
            for cand_k in (sfx_alias, re.sub(r"[^a-z0-9]+", "_", rname.lower()).strip("_")):
                if cand_k and cand_k in local_sfx_by_stem:
                    return local_sfx_by_stem[cand_k]
            return None

        sfx_dict = sfx_lib_data.get("sfx", {})
        seen_sfx_keys = set()
        skipped_missing_sfx = 0
        for ev in coupled_sfx_events:
            alias = str(ev.get("sfx_type", "")).lower().strip()
            raw_t = ev.get("start_ms")
            if raw_t is None:
                raw_t = ev.get("timeline_start_ms")
            if raw_t is None:
                raw_t = ev.get("time_ms", 0)
            t_start_ms = int(raw_t or 0)
            dedup_key = (alias, t_start_ms // 100)
            if dedup_key in seen_sfx_keys:
                continue
            seen_sfx_keys.add(dedup_key)

            real_name = sfx_alias_map.get(alias, alias)
            entry = sfx_dict.get(real_name)
            if not entry:
                # Try case-insensitive partial lookup
                for k, v in sfx_dict.items():
                    if alias and alias in k.lower():
                        entry = v
                        break
            known_sfx_eid = ""
            resolved_sfx_path: Optional[str] = None
            if entry and isinstance(entry.get("material"), dict):
                known_sfx_eid = str(entry["material"].get("effect_id") or "").strip()
                resolved_sfx_path = _resolve_local_sfx_file(entry["material"], alias, real_name)

            if not resolved_sfx_path:
                # Allow direct custom SFX file drop in Documents/CAedit_Data/Shared_Assets/SFX/<alias>.mp3|.wav
                custom_fp = local_sfx_by_stem.get(alias)
                if custom_fp:
                    base_mat = copy.deepcopy(next(iter(sfx_dict.values()))["material"]) if sfx_dict else {
                        "id": "", "type": "sound", "name": Path(custom_fp).stem, "duration": 1200000,
                        "path": custom_fp, "app_id": 1775, "source_platform": 0, "check_flag": 1,
                        "effect_id": "", "resource_id": "", "music_id": "", "category_id": "7313824503480503042",
                    }
                    base_mat["name"] = Path(custom_fp).stem
                    base_mat["path"] = custom_fp
                    base_mat["effect_id"] = ""
                    base_mat["resource_id"] = ""
                    base_mat["music_id"] = ""
                    entry = {"material": base_mat, "duration_ms": 1200, "default_volume": 0.45}
                    resolved_sfx_path = custom_fp

            if not resolved_sfx_path:
                # Auto-pull real CapCut SFX directly from CapCut CDN via ressdk_db (/lv/v1/get_collection_songs_*)
                pulled_sfx = sfx_puller.resolve_or_pull(
                    req_name=alias or real_name,
                    known_effect_id=known_sfx_eid,
                )
                if pulled_sfx is not None and isinstance(pulled_sfx.get("material"), dict):
                    entry = pulled_sfx
                    resolved_sfx_path = str(pulled_sfx["material"].get("path") or "")
                    if alias:
                        sfx_dict[alias] = pulled_sfx
                    if real_name:
                        sfx_dict[real_name] = pulled_sfx

            if not entry or not resolved_sfx_path or not Path(resolved_sfx_path).is_file():
                # Never write stale cross-machine macOS `/Users/...` SFX paths into CapCut drafts!
                skipped_missing_sfx += 1
                continue

            amat = copy.deepcopy(entry["material"])
            amat["path"] = resolved_sfx_path
            amat_id = _new_uuid()
            amat["id"] = amat_id
            draft_info["materials"]["audios"].append(amat)

            dur_us = int(amat.get("duration", entry.get("duration_ms", 1500) * 1000))
            start_us = max(0, t_start_ms * 1000)
            vol = max(0.05, min(1.0, float(ev.get("volume", entry.get("default_volume", 0.45)))))

            aseg = copy.deepcopy(proto_audio_seg)
            aseg["id"] = _new_uuid()
            aseg["material_id"] = amat_id
            aseg["source_timerange"] = {"start": 0, "duration": dur_us}
            aseg["target_timerange"] = {"start": start_us, "duration": dur_us}
            aseg["volume"] = vol
            aseg["last_nonzero_volume"] = max(0.1, vol)
            aseg["extra_material_refs"] = _attach_audio_extras()
            aseg["track_render_index"] = 3
            _place_audio_segment(aseg)
        if skipped_missing_sfx > 0:
            log(
                "WARN",
                f"Đã bỏ qua {skipped_missing_sfx} SFX chưa có file cục bộ trên máy (tránh lỗi Media Lost trong CapCut). "
                f"Bạn có thể thả file .mp3/.wav (pop.mp3, ding.mp3, swish.mp3, wrong_soft.mp3...) vào {get_caedit_data_root() / 'Shared_Assets' / 'SFX'}!",
            )

        # 2. Auto BGM Library (Opt-In): if user placed music tracks in Workspace/Shared_Assets/BGM/
        #    and plan has no explicit audio_segments, auto-pick a mood-matched BGM track with smooth
        #    300ms fade-in, 1500ms fade-out, and automatic volume ducking during golden ASMR moments!
        bgm_root = sample_dir.parent.parent / "Shared_Assets" / "BGM"
        if not audio_segments_spec and bgm_root.is_dir() and total_duration_us > 1_500_000:
            mood_dir_map = {"food_silent": "chill", "vlog": "chill", "recap": "upbeat", "review": "tech"}
            pref_sub = bgm_root / mood_dir_map.get(detected_mode, "chill")
            audio_exts = {".mp3", ".wav", ".m4a", ".aac", ".flac"}
            bgm_cands = []
            if pref_sub.is_dir():
                bgm_cands = sorted([p for p in pref_sub.iterdir() if p.is_file() and p.suffix.lower() in audio_exts])
            if not bgm_cands:
                bgm_cands = sorted([p for p in bgm_root.rglob("*") if p.is_file() and p.suffix.lower() in audio_exts])
            if bgm_cands:
                chosen_bgm = bgm_cands[0]
                bgm_meta = inspect_media(chosen_bgm)
                bgm_full_ms = max(3000, int(bgm_meta.duration_ms or 60_000))
                use_dur_ms = min(bgm_full_ms, total_duration_us // 1000)
                base_bgm_vol = 0.14 if detected_mode in ("review", "vlog") else 0.48
                audio_segments_spec = [{
                    "file_path": str(chosen_bgm.resolve()),
                    "in_ms": 0,
                    "out_ms": use_dur_ms,
                    "timeline_start_ms": 0,
                    "volume": base_bgm_vol,
                    "_auto_bgm": True,
                }]
                log("AutoBGM", f"Auto-selected mood BGM '{chosen_bgm.name}' (vol={base_bgm_vol}, fade-out 1.5s)")

        # 3. External BGM / VO audio segments (with native fade-in/out & ASMR ducking for Auto BGM)
        asmr_windows_us: List[Tuple[int, int]] = []
        for seg_v in video_segments:
            if not bool(seg_v.get("mute", False)) and (bool(seg_v.get("is_asmr", False)) or detected_mode in ("food_silent", "recap")):
                vs = max(0, int(seg_v.get("timeline_start_ms", 0))) * 1000
                vspd = max(0.25, float(seg_v.get("speed", 1.0) or 1.0))
                vdur = int(round(max(100, int(seg_v.get("out_ms", 0)) - int(seg_v.get("in_ms", 0))) / vspd)) * 1000
                asmr_windows_us.append((vs, vs + vdur))

        sample_audio_proto = next(iter(sfx_dict.values()))["material"] if sfx_dict else None
        for aspec in audio_segments_spec:
            fpath = aspec.get("file_path", "")
            if not fpath or sample_audio_proto is None:
                continue
            in_us = int(aspec.get("in_ms", 0)) * 1000
            out_us = int(aspec.get("out_ms", 5000)) * 1000
            dur_us = max(100_000, out_us - in_us)
            start_us = int(aspec.get("timeline_start_ms", 0)) * 1000
            vol = float(aspec.get("volume", 0.5))

            amat = copy.deepcopy(sample_audio_proto)
            amat_id = _new_uuid()
            amat["id"] = amat_id
            amat["name"] = Path(fpath).name
            amat["path"] = fpath
            amat["type"] = "music"
            amat["duration"] = dur_us
            amat["music_id"] = ""
            amat["resource_id"] = ""
            draft_info["materials"]["audios"].append(amat)

            aseg = copy.deepcopy(proto_audio_seg)
            aseg["id"] = _new_uuid()
            aseg["material_id"] = amat_id
            aseg["source_timerange"] = {"start": in_us, "duration": dur_us}
            aseg["target_timerange"] = {"start": start_us, "duration": dur_us}
            aseg["volume"] = vol
            aseg["last_nonzero_volume"] = max(0.1, vol)
            extra_refs = _attach_audio_extras()
            if aspec.get("_auto_bgm"):
                bgm_fade = {
                    "id": _new_uuid(),
                    "type": "audio_fade",
                    "fade_type": 0,
                    "fade_in_duration": min(300_000, dur_us // 5),
                    "fade_out_duration": min(1_500_000, dur_us // 3),
                }
                draft_info["materials"].setdefault("audio_fades", []).append(bgm_fade)
                extra_refs.append(bgm_fade["id"])
                if asmr_windows_us:
                    # Smooth volume ducking during golden ASMR moments
                    kf_pts = []
                    duck_v = round(max(0.10, vol * 0.45), 3)
                    for aw0, aw1 in sorted(asmr_windows_us):
                        t_rel0 = max(0, aw0 - start_us)
                        t_rel1 = min(dur_us, aw1 - start_us)
                        if t_rel1 <= t_rel0 + 200_000:
                            continue
                        for t_off, v_val in (
                            (max(0, t_rel0 - 150_000), vol),
                            (t_rel0, duck_v),
                            (t_rel1, duck_v),
                            (min(dur_us, t_rel1 + 200_000), vol),
                        ):
                            kf_pts.append({
                                "id": _new_uuid(),
                                "curveType": "Line",
                                "time_offset": int(t_off),
                                "left_control": {"x": 0.0, "y": 0.0},
                                "right_control": {"x": 0.0, "y": 0.0},
                                "values": [float(v_val)],
                                "string_value": "",
                                "graphID": "",
                            })
                    if kf_pts:
                        aseg["common_keyframes"] = [{
                            "id": _new_uuid(),
                            "material_id": "",
                            "property_type": "KFTypeVolume",
                            "keyframe_list": kf_pts,
                        }]
            aseg["extra_material_refs"] = extra_refs
            aseg["track_render_index"] = 3
            _place_audio_segment(aseg)

        for idx_tr, tr in enumerate(audio_tracks_list):
            for s in tr["segments"]:
                s["track_render_index"] = 3 + idx_tr
            draft_info["tracks"].append(tr)

    # Build draft_meta_info.json from real CapCut sample
    draft_meta = copy.deepcopy(sample_meta)
    draft_meta["draft_id"] = project_id
    draft_meta["draft_name"] = project_name
    draft_meta["draft_fold_path"] = str(project_dir.resolve())
    draft_meta["draft_root_path"] = str(output_root.resolve())
    draft_meta["tm_draft_create"] = now_us
    draft_meta["tm_draft_modified"] = now_us
    draft_meta["tm_duration"] = total_duration_us
    draft_meta["draft_materials_copied_info"] = []
    draft_meta["draft_timeline_materials_size_"] = sum(
        os.path.getsize(p) for p in meta_materials_map if os.path.exists(p)
    )
    for bucket in draft_meta.get("draft_materials", []):
        if bucket.get("type") == 0:
            bucket["value"] = list(meta_materials_map.values())
        else:
            bucket["value"] = []

    # Apply any learned Video Effects (`video_effect` field on video_segments) onto a dedicated CapCut `effect` track
    if user_video_effects_lib:
        vfx_track_segs: List[Dict[str, Any]] = []
        for vseg in video_segments:
            req_vfx = str(vseg.get("video_effect") or "").strip().lower()
            if not req_vfx or req_vfx in ("null", "none"):
                continue
            vfx_mat_proto = user_video_effects_lib.get(req_vfx)
            if not vfx_mat_proto:
                continue
            v_st_us = max(0, int(vseg.get("timeline_start_ms", 0)) * 1000)
            v_spd = max(0.25, float(vseg.get("speed", 1.0) or 1.0))
            v_dur_us = max(33_333, int(round(max(100, int(vseg.get("out_ms", 0)) - int(vseg.get("in_ms", 0))) / v_spd)) * 1000)
            ve_mat = copy.deepcopy(vfx_mat_proto)
            ve_id = _new_uuid()
            ve_mat["id"] = ve_id
            draft_info["materials"].setdefault("video_effects", []).append(ve_mat)
            vfx_track_segs.append({
                "id": _new_uuid(),
                "material_id": ve_id,
                "target_timerange": {"start": v_st_us, "duration": v_dur_us},
                "source_timerange": None,
                "enable_adjust": True,
                "enable_color_curves": True,
                "enable_color_wheels": True,
                "enable_lut": True,
                "enable_smart_color_adjust": False,
                "extra_material_refs": [],
                "group_id": "",
                "hdr_settings": None,
                "intensifies_audio": False,
                "is_placeholder": False,
                "is_tone_modify": False,
                "keyframe_refs": [],
                "last_nonzero_volume": 1.0,
                "render_index": 11000,
                "reverse": False,
                "speed": 1.0,
                "template_id": "",
                "template_scene": "default",
                "track_attribute": 0,
                "track_render_index": 0,
                "uniform_scale": None,
                "visible": True,
                "volume": 1.0,
            })
        if vfx_track_segs:
            draft_info["tracks"].append({
                "attribute": 0,
                "flag": 0,
                "id": _new_uuid(),
                "is_default_name": True,
                "name": "",
                "segments": vfx_track_segs,
                "type": "effect",
            })
            log("VideoFX", f"Applied {len(vfx_track_segs)} learned CapCut Video Effect(s) from Asset Library.")

    # Write main CapCut JSON files (both draft_info.json for macOS/v5+ and draft_content.json for CapCut Windows!)
    info_json_str = json.dumps(draft_info, ensure_ascii=False)
    (project_dir / "draft_info.json").write_text(info_json_str, encoding="utf-8")
    (project_dir / "draft_info.json.bak").write_text(info_json_str, encoding="utf-8")
    if sys.platform.startswith("win"):
        (project_dir / "draft_content.json").write_text(info_json_str, encoding="utf-8")
        (project_dir / "draft_content.json.bak").write_text(info_json_str, encoding="utf-8")
    (project_dir / "template-2.tmp").write_text(info_json_str, encoding="utf-8")
    (project_dir / "draft_meta_info.json").write_text(json.dumps(draft_meta, ensure_ascii=False), encoding="utf-8")

    # Save lightweight origin snapshot for future diff-based 'Learn from My Edit' self-improvement
    try:
        snapshots_dir = style_profiles_dir / ".snapshots"
        snapshots_dir.mkdir(parents=True, exist_ok=True)
        (snapshots_dir / f"{safe_folder_name}.origin.json").write_text(info_json_str, encoding="utf-8")
    except Exception:
        pass

    # Write draft_settings (platform-aware: windows vs mac)
    platform_tag = "windows" if sys.platform.startswith("win") else "mac"
    draft_settings_text = (
        "[General]\n"
        f"cloud_last_modify_platform={platform_tag}\n"
        f"draft_create_time={now_sec}\n"
        f"draft_last_edit_time={now_sec}\n"
        "real_edit_keys=1\n"
        "real_edit_seconds=1\n"
    )
    (project_dir / "draft_settings").write_text(draft_settings_text, encoding="utf-8")

    # Copy required companion config files from Sample_Draft
    companion_files = [
        "draft_agency_config.json",
        "draft_biz_config.json",
        "attachment_pc_common.json",
        "attachment_editing.json",
        "performance_opt_info.json",
        "key_value.json",
        "draft.extra",
    ]
    for fname in companion_files:
        src = sample_dir / fname
        if src.exists():
            shutil.copy2(src, project_dir / fname)

    # Write draft_virtual_store.json referencing imported media IDs
    virtual_store = {
        "draft_materials": [],
        "draft_virtual_store": [
            {
                "type": 0,
                "value": [
                    {
                        "creation_time": 0,
                        "display_name": "",
                        "filter_type": 0,
                        "id": "",
                        "import_time": 0,
                        "import_time_us": 0,
                        "material_color_tag": "",
                        "sort_sub_type": 0,
                        "sort_type": 0,
                        "subdraft_filter_type": 0,
                    }
                ],
            },
            {
                "type": 1,
                "value": [{"child_id": m["id"], "parent_id": ""} for m in meta_materials_map.values()],
            },
            {"type": 2, "value": []},
        ],
    }
    (project_dir / "draft_virtual_store.json").write_text(json.dumps(virtual_store, ensure_ascii=False), encoding="utf-8")

    # Build CapCut v193 Multi-Timeline directory (Timelines/project.json + Timelines/<timeline_id>/draft_info.json)
    timelines_root = project_dir / "Timelines"
    timeline_sub = timelines_root / timeline_id
    timeline_sub.mkdir(parents=True, exist_ok=True)
    (timeline_sub / "attachment" / "patch").mkdir(parents=True, exist_ok=True)

    sample_common_att = sample_dir / "common_attachment"
    if sample_common_att.exists():
        shutil.copytree(sample_common_att, project_dir / "common_attachment", dirs_exist_ok=True)
        shutil.copytree(sample_common_att, timeline_sub / "common_attachment", dirs_exist_ok=True)
    else:
        (project_dir / "common_attachment").mkdir(exist_ok=True)
        (timeline_sub / "common_attachment").mkdir(exist_ok=True)

    timelines_project = {
        "config": {
            "color_space": -1,
            "hdr_vivid": False,
            "mixed_track_mode_on": False,
            "render_index_track_mode_on": False,
            "use_float_render": False,
        },
        "create_time": now_us,
        "id": _new_uuid(),
        "main_timeline_id": timeline_id,
        "timelines": [
            {
                "create_time": now_us,
                "id": timeline_id,
                "is_marked_delete": False,
                "name": "Timeline 01",
                "update_time": now_us,
            }
        ],
        "update_time": now_us,
        "version": 0,
    }
    tp_str = json.dumps(timelines_project, ensure_ascii=False)
    (timelines_root / "project.json").write_text(tp_str, encoding="utf-8")
    (timelines_root / "project.json.bak").write_text(tp_str, encoding="utf-8")

    # Write timeline-scoped draft_info.json & companions inside Timelines/<timeline_id>/
    (timeline_sub / "draft_info.json").write_text(info_json_str, encoding="utf-8")
    (timeline_sub / "draft_info.json.bak").write_text(info_json_str, encoding="utf-8")
    if sys.platform.startswith("win"):
        (timeline_sub / "draft_content.json").write_text(info_json_str, encoding="utf-8")
    (timeline_sub / "template-2.tmp").write_text(info_json_str, encoding="utf-8")
    for fname in ("attachment_editing.json", "attachment_pc_common.json", "draft.extra"):
        src = sample_dir / fname
        if src.exists():
            shutil.copy2(src, timeline_sub / fname)

    timeline_layout = {
        "dockItems": [{"dockIndex": 0, "ratio": 1, "timelineIds": [timeline_id], "timelineNames": ["Timeline 01"]}],
        "layoutOrientation": 1,
    }
    (project_dir / "timeline_layout.json").write_text(json.dumps(timeline_layout, ensure_ascii=False), encoding="utf-8")

    # Create standard CapCut empty subdirs
    for sub in ("Resources", "adjust_mask", "common_attachment", "matting", "qr_upload", "smart_crop", "subdraft"):
        (project_dir / sub).mkdir(exist_ok=True)

    return project_dir, draft_meta


def update_root_meta_info(output_root: Path, project_dir: Path, draft_meta: Dict[str, Any]) -> None:
    """
    Backup ONLY the lightweight CapCut database file (root_meta_info.json — never the whole folder!)
    into Workspace/CapCut_Backups/ with timestamp rotation (keeping last 20 versions for instant rollback),
    then register the new draft using CapCut macOS native format.
    """
    root_meta_path = output_root / "root_meta_info.json"
    if root_meta_path.exists():
        # 1. Local side-by-side backup
        backup_path = Path(f"{root_meta_path}.backup")
        shutil.copy2(root_meta_path, backup_path)

        # 2. Versioned lightweight DB-only backup inside Documents/CAedit_Data/Cache/CapCut_Backups/ (keep last 20)
        try:
            from platform_compat import get_capcut_backups_dir
            ws_backups = get_capcut_backups_dir()
            ws_backups.mkdir(parents=True, exist_ok=True)
            ts_tag = time.strftime("%Y%m%d_%H%M%S")
            ver_backup = ws_backups / f"root_meta_info_{ts_tag}.json"
            shutil.copy2(root_meta_path, ver_backup)
            # Prune old backups beyond 20 to keep SSD spotless
            all_baks = sorted(ws_backups.glob("root_meta_info_*.json"), reverse=True)
            for old in all_baks[20:]:
                old.unlink(missing_ok=True)
            log("Backup", f"Saved CapCut DB snapshot -> {ver_backup.name} (total {min(len(all_baks), 20)} backups)")
        except Exception as exc:
            log("WARN", f"Versioned DB backup skipped: {exc}")

        root_data = json.loads(root_meta_path.read_text(encoding="utf-8"))
    else:
        root_data = {"all_draft_store": [], "draft_ids": 0, "root_path": str(output_root.resolve())}

    entry = {
        "cloud_draft_cover": False,
        "cloud_draft_sync": False,
        "draft_cloud_last_action_download": False,
        "draft_cloud_purchase_info": "",
        "draft_cloud_template_id": "",
        "draft_cloud_tutorial_info": "",
        "draft_cloud_videocut_purchase_info": "",
        "draft_cover": str((project_dir / "draft_cover.jpg").resolve()),
        "draft_fold_path": str(project_dir.resolve()),
        "draft_id": draft_meta["draft_id"],
        "draft_is_ai_shorts": False,
        "draft_is_cloud_temp_draft": False,
        "draft_is_infinite_canvas_draft": False,
        "draft_is_invisible": False,
        "draft_is_pippit_draft": False,
        "draft_is_web_article_video": False,
        "draft_json_file": str((project_dir / ("draft_content.json" if sys.platform.startswith("win") else "draft_info.json")).resolve()),
        "draft_name": draft_meta["draft_name"],
        "draft_new_version": "",
        "draft_root_path": str(output_root.resolve()),
        "draft_timeline_materials_size": draft_meta.get("draft_timeline_materials_size_", 0),
        "draft_type": "",
        "draft_web_article_video_enter_from": "",
        "pippit_avatar_url": "",
        "pippit_extra_info": "",
        "pippit_id": "",
        "pippit_user_name": "",
        "streaming_edit_draft_ready": True,
        "tm_draft_cloud_completed": "",
        "tm_draft_cloud_entry_id": -1,
        "tm_draft_cloud_modified": 0,
        "tm_draft_cloud_parent_entry_id": -1,
        "tm_draft_cloud_space_id": -1,
        "tm_draft_cloud_user_id": -1,
        "tm_draft_create": draft_meta["tm_draft_create"],
        "tm_draft_modified": draft_meta["tm_draft_modified"],
        "tm_draft_removed": 0,
        "tm_duration": draft_meta["tm_duration"],
    }

    store = [e for e in root_data.get("all_draft_store", []) if e.get("draft_fold_path") != entry["draft_fold_path"]]
    store.append(entry)
    root_data["all_draft_store"] = store
    root_data["draft_ids"] = len(store)
    root_meta_path.write_text(json.dumps(root_data, ensure_ascii=False), encoding="utf-8")
    log("Registry", f"Registered '{draft_meta['draft_name']}' in root_meta_info.json")


def main() -> None:
    parser = argparse.ArgumentParser(description="CapCut macOS Native JSON Engine & Draft Registry Injector")
    parser.add_argument("--plan", required=True, help="Path to AI JSON plan file")
    parser.add_argument("--template", required=True, help="Path to template file or Sample_Draft dir")
    parser.add_argument("--output-root", required=True, help="Root folder for generated CapCut draft")
    parser.add_argument("--live", action="store_true", help="Enable live CapCut process check")
    parser.add_argument("--allow-missing", action="store_true", help="Allow dry-run testing without physical media files")
    args = parser.parse_args()

    raw_text = Path(args.plan).read_text(encoding="utf-8")
    try:
        plan = sanitize_ai_json(raw_text)
    except Exception as exc:
        log("ERROR", f"JSON validation failed: {exc}")
        sys.exit(1)

    ok, errors = pre_open_gate(plan, allow_missing_files=args.allow_missing)
    if not ok:
        for err in errors:
            log("PreOpenGate", f"BLOCKED: {err}")
        sys.exit(2)
    log("PreOpenGate", "PASSED: All file paths and In < Out time ranges verified.")

    if args.live:
        ensure_capcut_closed_live_mode()
    else:
        log("Sandbox", "Sandbox Mode active — live CapCut app and registry will NOT be touched.")

    tpl_path = Path(args.template)
    sample_dir = tpl_path if tpl_path.is_dir() else tpl_path.parent / "Sample_Draft"

    output_root = Path(args.output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    from agent_live import emit_agent_live
    proj_lbl = str(plan.get("project_name") or "CAedit_Project")
    from_gui = os.environ.get("CAEDIT_LIVE_FROM_GUI", "") == "1"
    if args.live:
        emit_agent_live(
            "export",
            4,
            f"AI Agent đang xuất dự án CapCut: {proj_lbl}",
            "Biên dịch timeline · DeLog · Text · Hiệu ứng CapCut",
            progress=0.80,
            project_name=proj_lbl,
            plan_path=str(Path(args.plan).resolve()),
        )

    project_dir, draft_meta = build_capcut_project(plan, sample_dir, output_root)
    log("Engine", f"Wrote native CapCut v193 draft_info.json & draft_meta_info.json -> {project_dir}")

    update_root_meta_info(output_root, project_dir, draft_meta)
    log("DONE", f"CapCut project ready at: {project_dir}")
    if args.live:
        emit_agent_live(
            "export",
            4,
            f"Đã ghi xong dự án CapCut: {draft_meta.get('draft_name', proj_lbl)}",
            "Đã xuất xong sang CapCut Desktop!" if from_gui else "Đang chuyển sang bước hậu kiểm QC tự động...",
            progress=1.0 if from_gui else 0.90,
            active=not from_gui,
            project_name=str(draft_meta.get("draft_name") or proj_lbl),
            plan_path=str(Path(args.plan).resolve()),
        )


if __name__ == "__main__":
    main()
