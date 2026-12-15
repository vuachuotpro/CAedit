#!/usr/bin/env python3
"""
text_system.py - Unified Video-Wide Text Hierarchy, Style Lock & Audio Pairing System (CAedit v2).

Solves three core editorial pain points:
  1. Visual Consistency (No Random Font/Template Chaos):
     Locks ONE curated CapCut style or template from `caedit_asset_library.json` to each of the
     7 canonical roles (`hook_title`, `chapter_title`, `spec_callout`, `price_highlight`,
     `lower_third`, `emphasis_caption`, `cta_badge`) for the ENTIRE video.
  2. Full Support for BOTH `text_template` AND `text_style` Curated Assets:
     Previously `capcut_engine.py` ignored `subtype == "text_style"` items (e.g. `Title 1`,
     `Lower Third 1`, `Lower Third 2` with Glitch Echo, `Lower Third 3` yellow price pop-up).
     Now both templates and styled texts (with their exact colors, fonts, shadows, and native
     CapCut animations) are first-class citizens.
  3. Cohesive Animation + SFX Grammar (Zero Sound Clutter):
     - Primary titles (`hook_title`, `chapter_title`) -> authoritative style + crisp pop/reveal SFX.
     - Tech specs (`spec_callout`) -> callout/lower-third + `slide_up`/`typewriter` + `ui_hint`.
     - Prices / big numbers (`price_highlight`) -> high-contrast yellow/sparkle + `zoom_pop` + `ding`.
     - Auxiliary labels (`lower_third`) -> ultra-clean minimal white + `fade_smooth` + SILENT!
     - Enforces a 1.4s cooldown across text SFX so consecutive texts never double-chime.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Tuple


# 7 Canonical Editorial Roles (Food Silent preserves its own 5 trained `food_*` archetypes)
ROLE_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "hook_title": {
        "style_key": "callout",
        "default_size": 15.0,
        "default_scale": 1.0,
        "default_y_land": 0.60,
        "default_y_port": 0.62,
        "default_anim_in": "zoom_pop",
        "default_anim_out": "fade_out",
        "default_sfx": "magic_reveal",
        "default_sfx_vol": 0.42,
        "allow_sfx": True,
        "min_dur_ms": 2200,
        "max_dur_ms": 4200,
    },
    "chapter_title": {
        "style_key": "callout",
        "default_size": 14.5,
        "default_scale": 1.0,
        "default_y_land": 0.64,
        "default_y_port": 0.65,
        "default_anim_in": "slide_drop",
        "default_anim_out": "fade_out",
        "default_sfx": "popup",
        "default_sfx_vol": 0.36,
        "allow_sfx": True,
        "min_dur_ms": 2000,
        "max_dur_ms": 3600,
    },
    "popup_callout": {
        "style_key": "callout",
        "default_size": 13.8,
        "default_scale": 1.0,
        "default_y_land": -0.58,
        "default_y_port": 0.48,
        "default_anim_in": "bounce_in",
        "default_anim_out": "fade_out",
        "default_sfx": "pop",
        "default_sfx_vol": 0.34,
        "allow_sfx": True,
        "min_dur_ms": 1400,
        "max_dur_ms": 3600,
    },
    "spec_callout": {
        "style_key": "callout",
        "default_size": 13.5,
        "default_scale": 1.0,
        "default_y_land": -0.62,
        "default_y_port": 0.60,
        "default_anim_in": "slide_up",
        "default_anim_out": "fade_out",
        "default_sfx": "ui_hint",
        "default_sfx_vol": 0.36,
        "allow_sfx": True,
        "min_dur_ms": 2200,
        "max_dur_ms": 4200,
    },
    "stat_metric": {
        "style_key": "callout",
        "default_size": 16.5,
        "default_scale": 1.0,
        "default_y_land": 0.42,
        "default_y_port": 0.52,
        "default_anim_in": "zoom_pop",
        "default_anim_out": "fade_out",
        "default_sfx": "ding",
        "default_sfx_vol": 0.34,
        "allow_sfx": True,
        "min_dur_ms": 1600,
        "max_dur_ms": 3800,
    },
    "pro_point": {
        "style_key": "callout",
        "default_size": 13.2,
        "default_scale": 1.0,
        "default_y_land": -0.60,
        "default_y_port": 0.44,
        "default_anim_in": "mini_zoom",
        "default_anim_out": "fade_out",
        "default_sfx": "ding",
        "default_sfx_vol": 0.32,
        "allow_sfx": True,
        "min_dur_ms": 1500,
        "max_dur_ms": 3600,
    },
    "con_warning": {
        "style_key": "callout",
        "default_size": 13.2,
        "default_scale": 1.0,
        "default_y_land": -0.60,
        "default_y_port": 0.44,
        "default_anim_in": "slam_in",
        "default_anim_out": "fade_out",
        "default_sfx": "wrong_soft",
        "default_sfx_vol": 0.32,
        "allow_sfx": True,
        "min_dur_ms": 1500,
        "max_dur_ms": 3600,
    },
    "compare_label": {
        "style_key": "callout",
        "default_size": 13.8,
        "default_scale": 1.0,
        "default_y_land": 0.62,
        "default_y_port": 0.60,
        "default_anim_in": "showing_right",
        "default_anim_out": "fade_out",
        "default_sfx": "swish",
        "default_sfx_vol": 0.26,
        "allow_sfx": True,
        "min_dur_ms": 1500,
        "max_dur_ms": 3600,
    },
    "quote_highlight": {
        "style_key": "caption",
        "default_size": 13.0,
        "default_scale": 1.0,
        "default_y_land": -0.56,
        "default_y_port": -0.48,
        "default_anim_in": "typewriter",
        "default_anim_out": "fade_out",
        "default_sfx": "ui_hint",
        "default_sfx_vol": 0.26,
        "allow_sfx": True,
        "min_dur_ms": 1600,
        "max_dur_ms": 4000,
    },
    "price_highlight": {
        "style_key": "callout",
        "default_size": 15.0,
        "default_scale": 1.0,
        "default_y_land": 0.56,
        "default_y_port": 0.58,
        "default_anim_in": "zoom_pop",
        "default_anim_out": "fade_out",
        "default_sfx": "ding",
        "default_sfx_vol": 0.42,
        "allow_sfx": True,
        "min_dur_ms": 2200,
        "max_dur_ms": 4000,
    },
    "lower_third": {
        "style_key": "caption",
        "default_size": 12.0,
        "default_scale": 1.0,
        "default_y_land": -0.68,
        "default_y_port": -0.62,
        "default_anim_in": "fade_smooth",
        "default_anim_out": "fade_out",
        "default_sfx": None,  # Auxiliary labels stay SILENT by default (zero audio clutter!)
        "default_sfx_vol": 0.22,
        "allow_sfx": False,
        "min_dur_ms": 2000,
        "max_dur_ms": 4800,
    },
    "emphasis_caption": {
        "style_key": "caption",
        "default_size": 13.0,
        "default_scale": 1.0,
        "default_y_land": -0.60,
        "default_y_port": -0.58,
        "default_anim_in": "bounce_in",
        "default_anim_out": "fade_out",
        "default_sfx": "lightbulb",
        "default_sfx_vol": 0.30,
        "allow_sfx": True,
        "min_dur_ms": 1800,
        "max_dur_ms": 3800,
    },
    "cta_badge": {
        "style_key": "callout",
        "default_size": 14.5,
        "default_scale": 1.0,
        "default_y_land": 0.58,
        "default_y_port": 0.62,
        "default_anim_in": "zoom_pop",
        "default_anim_out": "fade_out",
        "default_sfx": "ding",
        "default_sfx_vol": 0.40,
        "allow_sfx": True,
        "min_dur_ms": 2400,
        "max_dur_ms": 4500,
    },
}

ROLE_ALIASES: Dict[str, str] = {
    "hook": "hook_title",
    "title": "hook_title",
    "main_title": "hook_title",
    "chapter": "chapter_title",
    "section": "chapter_title",
    "section_title": "chapter_title",
    "heading": "chapter_title",
    "spec": "spec_callout",
    "callout": "spec_callout",
    "popup": "popup_callout",
    "pop_callout": "popup_callout",
    "stat": "stat_metric",
    "metric": "stat_metric",
    "pro": "pro_point",
    "pros": "pro_point",
    "con": "con_warning",
    "cons": "con_warning",
    "warning": "con_warning",
    "compare": "compare_label",
    "vs": "compare_label",
    "quote": "quote_highlight",
    "feature": "spec_callout",
    "feature_callout": "spec_callout",
    "price": "price_highlight",
    "price_tag": "price_highlight",
    "price_callout": "price_highlight",
    "number_highlight": "price_highlight",
    "score": "price_highlight",
    "sub_note": "lower_third",
    "subtitle": "lower_third",
    "aux_text": "lower_third",
    "label": "lower_third",
    "test_label": "lower_third",
    "speaker": "lower_third",
    "caption": "emphasis_caption",
    "emphasis": "emphasis_caption",
    "verdict": "emphasis_caption",
    "cta": "cta_badge",
    "outro": "cta_badge",
}

PRICE_REGEX = re.compile(
    r"(?:\b\d{1,3}(?:[.,]\d{3})+\s*(?:đ|vnd|vnđ)?\b|\b\d+(?:[.,]\d+)?\s*(?:triệu|tr|củ|k|nghìn)\b|\$\s*\d+|\bgiá\s*(?:chỉ|từ|bán)?\b)",
    re.IGNORECASE,
)


def normalize_text_role(raw_role: str, text_str: str = "", detected_mode: str = "review") -> str:
    """Normalize AI Cloud role aliases cleanly WITHOUT hijacking AI Cloud's chosen role via regex."""
    r = str(raw_role or "").strip().lower()
    if r.startswith("food_") or detected_mode == "food_silent":
        return r if r else "food_review_note"
    canon = ROLE_ALIASES.get(r, r)
    if canon not in ROLE_DEFAULTS:
        canon = "spec_callout"
    return canon


def _item_text_blob(item: Dict[str, Any]) -> str:
    return " ".join([
        str(item.get("name") or ""),
        str(item.get("ai_role") or ""),
        str(item.get("ai_note") or ""),
        str(item.get("summary") or ""),
        " ".join(str(t) for t in (item.get("ai_tags") or [])),
    ]).lower()


def _pick_asset_for_role(
    role: str,
    enabled_items: List[Dict[str, Any]],
    already_used: Dict[str, str],
) -> Optional[Dict[str, Any]]:
    """
    Deterministically select ONE signature curated asset for each role so the video maintains a
    unified visual hierarchy instead of rotating random templates.
    """
    if not enabled_items:
        return None

    def _score(it: Dict[str, Any]) -> float:
        name = str(it.get("name") or "").lower()
        subtype = str(it.get("subtype") or "").lower()
        ai_role = str(it.get("ai_role") or "").lower()
        blob = _item_text_blob(it)
        payload = it.get("capcut_payload") or {}
        vdna = payload.get("visual_dna") or {}
        hex_c = str(vdna.get("text_color") or "").lower()
        anims = payload.get("animations") or []
        sc = 0.0

        if role == "hook_title":
            if ai_role == "hook_title":
                sc += 6.0
            if subtype == "text_template":
                sc += 2.5
            if any(k in name for k in ("movie titles", "title here", "title 1")):
                sc += 2.5
            if "tắt để giảm nhiễu" in blob:
                sc -= 1.5  # Prefer cleaner hook if another exists

        elif role == "chapter_title":
            # Prefer a clean, authoritative heading (NOT flashy Movie Titles or Sparkle)
            if ai_role in ("hook_title", "chapter_title"):
                sc += 4.5
            if "title 1" in name or "title here" in name or "heading" in blob or "uy tín" in blob:
                sc += 4.5
            if subtype == "text_style" and "title" in name:
                sc += 2.0
            if "movie titles" in name or "sparkle" in name:
                sc -= 4.0
            if name == already_used.get("hook_title", "").lower():
                sc -= 2.5  # Keep chapter title visually distinct from opening hook

        elif role == "spec_callout":
            if ai_role == "spec_callout":
                sc += 6.0
            if any(k in name for k in ("callout", "lower third 2")) or "glitch" in blob or "trỏ thẳng" in blob:
                sc += 4.0
            if "vàng" in blob or "#ffe02e" in blob or "giá bán" in blob:
                sc -= 2.0  # Reserve yellow price style for price_highlight!

        elif role == "price_highlight":
            if any(k in blob for k in ("giá", "price", "#ffe02e", "vàng")):
                sc += 10.0
            elif any(k in blob for k in ("sparkle", "nổi bật", "bắt mắt")):
                sc += 6.0
            if hex_c in ("#ffe02e", "#ffd700", "#ffff00", "#ffea00"):
                sc += 4.0
            if ai_role in ("price_highlight", "spec_callout", "emphasis_caption"):
                sc += 2.0
            if anims:
                sc += 1.0

        elif role == "lower_third":
            # Auxiliary text MUST be clean, readable, minimalist (no heavy sparkle/glitch)
            if ai_role == "lower_third":
                sc += 6.0
            if any(k in blob for k in ("cơ bản", "minimalist", "tối giản", "gọn gàng", "lower third 1", "black and white")):
                sc += 4.5
            if subtype == "text_style" and not anims:
                sc += 2.0  # Calm un-glitchy style for auxiliary notes
            if any(k in blob for k in ("glitch", "sparkle", "vàng", "movie")):
                sc -= 4.0

        elif role == "emphasis_caption":
            if ai_role == "emphasis_caption":
                sc += 6.0
            if "black and white" in name or "minimalist" in blob or "nhấn" in blob:
                sc += 3.0
            if "sparkle" in name:
                sc += 1.5

        elif role == "cta_badge":
            if ai_role in ("cta_badge", "spec_callout", "price_highlight"):
                sc += 4.5
            if any(k in blob for k in ("giá", "vàng", "callout", "title here")):
                sc += 2.5

        return sc

    ranked = sorted(enabled_items, key=_score, reverse=True)
    if ranked and _score(ranked[0]) > 0.0:
        return ranked[0]
    return None


def build_video_text_palette(
    curated_text_items: List[Dict[str, Any]],
    detected_mode: str = "review",
    log_fn: Optional[Callable[[str, str], None]] = None,
    active_theme_pack: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Build a locked video-wide Text Design Palette for `detected_mode`:
      - If `active_theme_pack` is supplied (either user-chosen or auto-matched from SRT/mood),
        EVERY role locks directly to that Pack's harmonized typography, animation & SFX kit!
      - Otherwise falls back cleanly to locking ONE asset per role from `caedit_asset_library.json`.
    """
    enabled_items = [
        it for it in curated_text_items
        if it.get("enabled", True)
        and it.get("kind") == "text"
        and (not (it.get("modes") or []) or detected_mode in (it.get("modes") or []))
    ]
    by_name: Dict[str, Dict[str, Any]] = {}
    for it in enabled_items:
        n = str(it.get("name") or "").strip()
        if n:
            by_name[n.lower()] = it

    # Also index all enabled items regardless of mode so explicit Pack `asset_name` links always resolve
    all_by_name: Dict[str, Dict[str, Any]] = dict(by_name)
    for it in curated_text_items:
        if it.get("enabled", True) and it.get("kind") == "text":
            n = str(it.get("name") or "").strip()
            if n:
                all_by_name.setdefault(n.lower(), it)

    pack_roles = (active_theme_pack.get("text_roles") or {}) if isinstance(active_theme_pack, dict) else {}
    pack_sound = (active_theme_pack.get("sound_profile") or {}) if isinstance(active_theme_pack, dict) else {}
    sfx_cooldown_ms = int(pack_sound.get("sfx_cooldown_ms") or 1400)
    sfx_max_vol = float(pack_sound.get("max_volume") or 0.46)

    role_lock: Dict[str, Dict[str, Any]] = {}
    already_used: Dict[str, str] = {}
    pick_order = [
        "hook_title",
        "price_highlight",
        "popup_callout",
        "spec_callout",
        "stat_metric",
        "pro_point",
        "con_warning",
        "compare_label",
        "quote_highlight",
        "lower_third",
        "chapter_title",
        "emphasis_caption",
        "cta_badge",
    ]
    for role in pick_order:
        spec = dict(ROLE_DEFAULTS[role])
        p_rcfg = pack_roles.get(role) if isinstance(pack_roles.get(role), dict) else None
        if p_rcfg is not None and detected_mode != "food_silent":
            rmode = str(p_rcfg.get("render_mode") or "native_style").lower()
            req_aname = str(p_rcfg.get("asset_name") or "").strip()
            linked_asset = all_by_name.get(req_aname.lower()) if (rmode == "asset_or_native" and req_aname) else None
            p_sfx = p_rcfg.get("sfx_type")
            if p_sfx in ("", "none", "null", "silent"):
                p_sfx = None
            p_sfx_vol = min(sfx_max_vol, float(p_rcfg.get("sfx_vol") if p_rcfg.get("sfx_vol") is not None else spec["default_sfx_vol"]))
            if linked_asset is not None:
                cname = str(linked_asset.get("name") or "").strip()
                payload = linked_asset.get("capcut_payload") or {}
                role_lock[role] = {
                    **spec,
                    "role": role,
                    "asset_name": cname,
                    "asset_key": cname.lower(),
                    "subtype": str(linked_asset.get("subtype") or ""),
                    "asset_item": linked_asset,
                    "native_animations": list(payload.get("animations") or []),
                    "pack_style": p_rcfg,
                    "default_x_land": float(p_rcfg.get("x_land", 0.0)),
                    "default_y_land": float(p_rcfg.get("y_land", spec["default_y_land"])),
                    "default_y_port": float(p_rcfg.get("y_port", spec["default_y_port"])),
                    "default_size": float(p_rcfg.get("font_size", spec["default_size"])),
                    "default_anim_in": str(p_rcfg.get("anim_in") or spec["default_anim_in"]),
                    "default_anim_out": str(p_rcfg.get("anim_out") or spec["default_anim_out"]),
                    "default_sfx": p_sfx,
                    "default_sfx_vol": p_sfx_vol,
                    "allow_sfx": p_sfx is not None,
                    "min_dur_ms": int(p_rcfg.get("min_dur_ms") or spec["min_dur_ms"]),
                }
            else:
                role_lock[role] = {
                    **spec,
                    "role": role,
                    "asset_name": f"{active_theme_pack.get('name', 'Pack')}:{role}",
                    "asset_key": "",
                    "subtype": "pack_native",
                    "asset_item": None,
                    "native_animations": [],
                    "pack_style": p_rcfg,
                    "default_x_land": float(p_rcfg.get("x_land", 0.0)),
                    "default_y_land": float(p_rcfg.get("y_land", spec["default_y_land"])),
                    "default_y_port": float(p_rcfg.get("y_port", spec["default_y_port"])),
                    "default_size": float(p_rcfg.get("font_size", spec["default_size"])),
                    "default_anim_in": str(p_rcfg.get("anim_in") or spec["default_anim_in"]),
                    "default_anim_out": str(p_rcfg.get("anim_out") or spec["default_anim_out"]),
                    "default_sfx": p_sfx,
                    "default_sfx_vol": p_sfx_vol,
                    "allow_sfx": p_sfx is not None,
                    "min_dur_ms": int(p_rcfg.get("min_dur_ms") or spec["min_dur_ms"]),
                }
            continue

        chosen = _pick_asset_for_role(role, enabled_items, already_used)
        if chosen is not None:
            cname = str(chosen.get("name") or "").strip()
            already_used[role] = cname
            payload = chosen.get("capcut_payload") or {}
            role_lock[role] = {
                **spec,
                "role": role,
                "asset_name": cname,
                "asset_key": cname.lower(),
                "subtype": str(chosen.get("subtype") or ""),
                "asset_item": chosen,
                "native_animations": list(payload.get("animations") or []),
                "pack_style": None,
            }
        else:
            role_lock[role] = {
                **spec,
                "role": role,
                "asset_name": "",
                "asset_key": "",
                "subtype": "fallback",
                "asset_item": None,
                "native_animations": [],
                "pack_style": None,
            }

    if log_fn is not None and detected_mode != "food_silent":
        pack_label = f"Pack='{active_theme_pack['name']}'" if isinstance(active_theme_pack, dict) else f"mode={detected_mode}"
        summary_parts = []
        for r in ("hook_title", "chapter_title", "spec_callout", "price_highlight", "lower_third"):
            rl = role_lock[r]
            aname = (rl.get("pack_style") or {}).get("font_name") if rl["subtype"] == "pack_native" else (rl["asset_name"] or "default")
            sfx_s = rl["default_sfx"] or "silent"
            summary_parts.append(f"{r}={aname}({sfx_s})")
        log_fn("TextSystem", f"Locked Video Text Palette ({pack_label}): " + " | ".join(summary_parts))

    pack_asset_keys = set()
    if isinstance(active_theme_pack, dict):
        for rcfg in pack_roles.values():
            if isinstance(rcfg, dict):
                an = str(rcfg.get("asset_name") or "").strip().lower()
                if an:
                    pack_asset_keys.add(an)

    return {
        "mode": detected_mode,
        "theme_pack": active_theme_pack,
        "pack_asset_keys": pack_asset_keys,
        "by_name": all_by_name,
        "role_lock": role_lock,
        "sfx_cooldown_ms": sfx_cooldown_ms,
        "sfx_max_vol": sfx_max_vol,
        "last_sfx_ms": -10_000,
    }


def resolve_text_design(
    tspec: Dict[str, Any],
    palette: Dict[str, Any],
    is_portrait: bool,
    start_ms: int,
) -> Dict[str, Any]:
    """
    Resolve the exact visual asset, animation, position, duration floor, and SFX for one text segment
    using the locked video palette (with explicit AI `text_style_name` override support and 1.4s SFX cooldown).
    """
    mode = str(palette.get("mode") or "review")
    txt_str = str(tspec.get("text") or "").strip()
    raw_role = str(tspec.get("archetype") or tspec.get("style") or "spec_callout")
    role = normalize_text_role(raw_role, text_str=txt_str, detected_mode=mode)

    if role.startswith("food_"):
        return {
            "role": role,
            "is_food": True,
            "asset_item": None,
            "subtype": "food",
            "asset_key": "",
            "anim_in": str(tspec.get("anim_in") or ""),
            "anim_out": "fade_out",
            "native_animations": [],
            "sfx_type": str(tspec.get("sfx_type") or "").strip().lower() or None,
            "sfx_vol": float(tspec.get("sfx_volume") or 0.38),
            "min_dur_ms": 1500,
        }

    role_cfg = (palette.get("role_lock") or {}).get(role) or ROLE_DEFAULTS["spec_callout"]
    by_name: Dict[str, Dict[str, Any]] = palette.get("by_name") or {}
    pack_style = role_cfg.get("pack_style") if isinstance(role_cfg.get("pack_style"), dict) else None
    is_pack_native_lock = (role_cfg.get("subtype") == "pack_native" and pack_style is not None)

    # 1. Visual style/template resolution:
    #    - When a Theme Pack is active, keep visual cohesion with the Pack's own curated templates/styles
    #      (allow AI Cloud to switch freely between assets belonging to the active Theme Pack, but never let
    #      stale/foreign legacy styles like "Title 1" downgrade a Pack's locked template!).
    #    - When NO Theme Pack is active, any valid `text_style_name` in the asset library wins.
    req_style = str(tspec.get("text_style_name") or tspec.get("template") or "").strip().lower()
    active_pack = palette.get("theme_pack")
    pack_asset_keys = palette.get("pack_asset_keys") or set()
    has_pack_role_lock = (active_pack is not None) and (
        is_pack_native_lock or role_cfg.get("asset_item") is not None
    )
    asset_item: Optional[Dict[str, Any]] = None
    if req_style and req_style in by_name:
        cand = by_name[req_style]
        if (not has_pack_role_lock) or (str(cand.get("name") or "").strip().lower() in pack_asset_keys):
            asset_item = cand
    elif req_style:
        req_norm = re.sub(r"[^a-z0-9]+", " ", req_style).strip()
        for kname, it in by_name.items():
            if re.sub(r"[^a-z0-9]+", " ", kname).strip() == req_norm:
                if (not has_pack_role_lock) or (str(it.get("name") or "").strip().lower() in pack_asset_keys):
                    asset_item = it
                break

    if asset_item is not None:
        subtype = str(asset_item.get("subtype") or "fallback")
        asset_key = str(asset_item.get("name") or "").strip().lower()
        native_anims = list(((asset_item.get("capcut_payload") or {}).get("animations") or []))
    elif is_pack_native_lock:
        subtype = "pack_native"
        asset_key = ""
        native_anims = []
    else:
        asset_item = role_cfg.get("asset_item")
        subtype = str(asset_item.get("subtype") or "fallback") if asset_item else "fallback"
        asset_key = str(asset_item.get("name") or "").strip().lower() if asset_item else ""
        native_anims = list(((asset_item.get("capcut_payload") or {}).get("animations") or [])) if asset_item else []

    # 2. Animation resolution: ALWAYS honor AI Cloud's explicit `anim_in`, falling back to Pack/Role default!
    req_anim_in = str(tspec.get("anim_in") or "").strip().lower()
    anim_in = req_anim_in if req_anim_in else str(role_cfg.get("default_anim_in") or "slide_up")
    anim_out = str(role_cfg.get("default_anim_out") or "fade_out")

    # 3. SFX resolution: ALWAYS honor AI Cloud's explicit `sfx_type` (including explicit `null` = silent!).
    #    Only fill in Pack/Role default SFX when AI omitted the `sfx_type` key completely!
    bound_sfx = tspec.get("_bound_sfx")
    has_explicit_key = ("sfx_type" in tspec) or (isinstance(bound_sfx, dict) and bool(bound_sfx.get("sfx_type")))
    explicit_sfx = ""
    explicit_vol: Optional[float] = None
    if isinstance(bound_sfx, dict) and bound_sfx.get("sfx_type"):
        explicit_sfx = str(bound_sfx["sfx_type"]).strip().lower()
        explicit_vol = float(bound_sfx.get("volume", role_cfg.get("default_sfx_vol", 0.38)))
    elif "sfx_type" in tspec:
        s_raw = str(tspec.get("sfx_type") or "").strip().lower()
        if s_raw not in ("", "none", "null", "silent"):
            explicit_sfx = s_raw
            if tspec.get("sfx_volume") is not None:
                explicit_vol = float(tspec["sfx_volume"])

    sfx_max_vol = float(palette.get("sfx_max_vol") or 0.55)
    sfx_cooldown_ms = int(palette.get("sfx_cooldown_ms") or 1200)
    chosen_sfx: Optional[str] = None
    chosen_vol = min(sfx_max_vol, float(role_cfg.get("default_sfx_vol") or 0.36))
    if has_explicit_key:
        # AI explicitly specified either an SFX name or `null` (silent) -> OBEY IT!
        if explicit_sfx:
            chosen_sfx = explicit_sfx
            if explicit_vol is not None:
                chosen_vol = max(0.15, min(1.0, explicit_vol))
        else:
            chosen_sfx = None
    else:
        # AI omitted sfx_type -> apply Pack/Role default with anti-spam cooldown
        if role_cfg.get("allow_sfx", True):
            cand_sfx = role_cfg.get("default_sfx")
            last_sfx_ms = int(palette.get("last_sfx_ms", -10_000))
            if cand_sfx and (start_ms - last_sfx_ms) >= sfx_cooldown_ms:
                chosen_sfx = cand_sfx

    if chosen_sfx:
        palette["last_sfx_ms"] = start_ms

    default_x = 0.0 if is_portrait else float(role_cfg.get("default_x_land", 0.0))
    default_y = float(role_cfg.get("default_y_port" if is_portrait else "default_y_land", -0.62))
    return {
        "role": role,
        "is_food": False,
        "asset_item": asset_item,
        "asset_name": str(asset_item.get("name") or "") if asset_item else str(role_cfg.get("asset_name") or ""),
        "subtype": subtype,
        "asset_key": asset_key,
        "pack_style": pack_style,
        "anim_in": anim_in,
        "anim_out": anim_out,
        "native_animations": native_anims,
        "sfx_type": chosen_sfx,
        "sfx_vol": chosen_vol,
        "default_x": default_x,
        "default_y": default_y,
        "default_size": float(role_cfg.get("default_size") or 13.5),
        "min_dur_ms": int(role_cfg.get("min_dur_ms") or 1800),
    }
