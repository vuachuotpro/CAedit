#!/usr/bin/env python3
"""
hyperframes_library.py - Tagged HyperFrames Motion Graphics Template Library Loader & Instantiator (CAedit v2).

Manages the curated local Ocean Liquid Glass HyperFrames library in `Workspace/HyperFrames_Library/`:
  - `load_catalog()`      : Reads `catalog.json` with all 12 parameterized templates & searchable tags.
  - `list_templates(...)` : Filters templates by aspect (`16:9` / `9:16`), tag, category, or free-text query.
  - `instantiate_template(template_id, variables, out_dir)`:
        Safely fills all template variables with defaults, escapes HTML, computes clean SVG callout geometry
        and TikTok/YouTube safe-zone clamping, writes ready-to-render `index.html`, and stages local `gsap.min.js`.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


from platform_compat import get_hyperframes_library_dir

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
BUNDLED_LIBRARY_DIR = WORKSPACE_ROOT / "Workspace" / "HyperFrames_Library"
LOCAL_GSAP_JS = WORKSPACE_ROOT / "Workspace" / "Tools" / "hyperframes" / "node_modules" / "gsap" / "dist" / "gsap.min.js"


def get_active_library_dir() -> Path:
    """Prefer user-editable ~/Documents/CAedit_Data/HyperFrames_Library if populated, else fall back to workspace/bundle."""
    shared = get_hyperframes_library_dir()
    try:
        if (shared / "catalog.json").is_file():
            return shared
    except OSError:
        pass
    return BUNDLED_LIBRARY_DIR

STATE_STYLE_PRESETS: Dict[str, Tuple[str, str, bool]] = {
    "on": ("#34D399", "rgba(52, 211, 153, 0.58)", True),
    "off": ("#FB7185", "rgba(251, 113, 133, 0.58)", False),
    "warn": ("#FCD34D", "rgba(252, 211, 77, 0.62)", True),
    "ocean": ("#38BDF8", "rgba(56, 189, 248, 0.60)", True),
}

POS_CSS_PRESETS: Dict[str, str] = {
    "top-left": "left: 72px; top: 64px;",
    "top-right": "right: 72px; top: 64px;",
    "bottom-left": "left: 72px; bottom: 84px;",
    "bottom-right": "right: 72px; bottom: 84px;",
}


def load_catalog() -> Dict[str, Any]:
    cat_path = get_active_library_dir() / "catalog.json"
    if not cat_path.is_file():
        return {"version": "1.0", "templates": []}
    return json.loads(cat_path.read_text(encoding="utf-8"))


def get_template_meta(template_id: str) -> Optional[Dict[str, Any]]:
    cat = load_catalog()
    for t in cat.get("templates") or []:
        if t.get("id") == template_id:
            return t
    return None


def list_templates(
    aspect: str = "",
    tag: str = "",
    category: str = "",
    query: str = "",
) -> List[Dict[str, Any]]:
    cat = load_catalog()
    templates = list(cat.get("templates") or [])
    aspect_norm = aspect.strip().lower()
    tag_norm = tag.strip().lower()
    cat_norm = category.strip().lower()
    q_norm = query.strip().lower()

    results: List[Dict[str, Any]] = []
    for t in templates:
        if aspect_norm and str(t.get("aspect") or "").lower() != aspect_norm:
            continue
        if cat_norm and str(t.get("category") or "").lower() != cat_norm:
            continue
        tags_lc = [str(x).lower() for x in (t.get("tags") or [])]
        if tag_norm and not any(tag_norm == x or tag_norm in x for x in tags_lc):
            continue
        if q_norm:
            haystack = " ".join([
                str(t.get("id") or ""),
                str(t.get("name") or ""),
                str(t.get("category") or ""),
                str(t.get("when_to_use") or ""),
                " ".join(tags_lc),
            ]).lower()
            if q_norm not in haystack:
                continue
        results.append(t)
    return results


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def _norm_coord(raw: Any, axis_len: int, default_px: int) -> int:
    if raw is None or raw == "":
        return default_px
    try:
        v = float(raw)
    except Exception:
        return default_px
    if 0.0 <= v <= 1.0:
        return int(round(v * axis_len))
    return int(round(max(24.0, min(float(axis_len - 24), v))))


def _render_spec_rows(rows: Any) -> str:
    if not isinstance(rows, list) or not rows:
        return ""
    parts: List[str] = []
    for item in rows[:6]:
        if isinstance(item, dict):
            lbl = _esc(item.get("label") or item.get("k") or "")
            val = _esc(item.get("value") or item.get("v") or "")
            hl = str(item.get("highlight") or "").strip().lower()
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            lbl = _esc(item[0])
            val = _esc(item[1])
            hl = str(item[2]).strip().lower() if len(item) >= 3 else ""
        elif isinstance(item, str) and item.strip():
            s = item.strip()
            if "|" in s:
                k, v = s.split("|", 1)
                lbl, val = _esc(k.strip()), _esc(v.strip())
            elif ":" in s and len(s.split(":", 1)[0]) <= 24:
                k, v = s.split(":", 1)
                lbl, val = _esc(k.strip()), _esc(v.strip())
            else:
                lbl, val = _esc(s), ""
            hl = ""
        else:
            continue
        cls = "val"
        if hl in ("accent", "gold"):
            cls += f" {hl}"
        val_html = f'<span class="{cls}">{val}</span>' if val else ""
        parts.append(f'<div class="row"><span class="lbl">{lbl}</span>{val_html}</div>')
    return "\n        ".join(parts)


def _render_benchmark_bars(bars: Any) -> Tuple[str, str]:
    if not isinstance(bars, list) or not bars:
        return "", "[]"
    max_val = max((float(b.get("value") or 0) for b in bars if isinstance(b, dict)), default=1.0)
    if max_val <= 0:
        max_val = 1.0

    html_parts: List[str] = []
    meta_list: List[Dict[str, Any]] = []
    for idx, b in enumerate(bars[:5]):
        if not isinstance(b, dict):
            continue
        name = _esc(b.get("name") or f"Item {idx + 1}")
        val = float(b.get("value") or 0)
        unit = str(b.get("unit") or "")
        decimals = int(b.get("decimals") or (1 if (val != int(val)) else 0))
        pct = float(b.get("pct")) if b.get("pct") is not None else round((val / max_val) * 96.0, 1)
        pct = max(8.0, min(100.0, pct))
        is_lead = bool(b.get("lead", idx == 0))
        lead_cls = " is-lead" if is_lead else ""
        html_parts.append(
            f'<div class="bar-item{lead_cls}">'
            f'<div class="bar-head"><span class="bar-name">{name}</span>'
            f'<span id="num-{idx}" class="bar-num">0</span></div>'
            f'<div class="track"><div id="fill-{idx}" class="fill" style="width:0%"></div></div>'
            f'</div>'
        )
        meta_list.append({
            "pct": pct,
            "value": val,
            "unit": unit,
            "decimals": decimals,
        })
    return "\n        ".join(html_parts), json.dumps(meta_list, ensure_ascii=False)


def _render_pro_con_items(items: Any, icon: str) -> str:
    if not isinstance(items, list):
        return ""
    parts: List[str] = []
    for it in items[:4]:
        txt = _esc(it)
        if txt:
            parts.append(f'<div class="item"><span class="ic">{icon}</span><span>{txt}</span></div>')
    return "\n          ".join(parts)


def _compute_yt_callout_geometry(tx: int, ty: int, direction: str) -> Dict[str, str]:
    pill_w, pill_h = 410, 118
    dir_norm = direction.strip().lower()
    if dir_norm not in ("left", "right"):
        go_right = tx < 1180
    else:
        go_right = dir_norm == "right"

    go_up = ty > 360
    ex = tx + (110 if go_right else -110)
    ey = ty + (-95 if go_up else 95)
    ey = max(110, min(920, ey))

    if go_right:
        hx = min(1920 - pill_w - 72, ex + 90)
        hx = max(tx + 90, hx)
        pill_left = min(1920 - pill_w - 64, hx)
    else:
        hx = max(pill_w + 72, ex - 90)
        hx = min(tx - 90, hx)
        pill_left = max(64, hx - pill_w)

    pill_top = max(64, min(1080 - pill_h - 64, ey - pill_h // 2))
    return {
        "TX": str(tx),
        "TY": str(ty),
        "EX": str(int(ex)),
        "EY": str(int(ey)),
        "HX": str(int(hx)),
        "PILL_LEFT": str(int(pill_left)),
        "PILL_TOP": str(int(pill_top)),
    }


def _compute_tt_ring_geometry(tx: int, ty: int) -> Dict[str, str]:
    # Strict TikTok 9:16 UI safe zone: left >= 48, right <= 1080 - 162 = 918, top >= 185, bottom <= 1520
    pill_w, pill_h = 460, 132
    go_up = ty > 720
    ey = ty + (-165 if go_up else 165)
    ey = max(250, min(1360, ey))

    # Place pill cleanly within [48 .. 918 - pill_w] = [48 .. 458]
    if tx <= 540:
        ex = min(720, tx + 90)
        pill_left = max(48, min(458, ex - 60))
        hx = pill_left
    else:
        ex = max(280, tx - 90)
        pill_left = max(48, min(458, ex - pill_w + 80))
        hx = pill_left + pill_w

    pill_top = max(190, min(1380, ey - pill_h // 2))
    return {
        "TX": str(tx),
        "TY": str(ty),
        "EX": str(int(ex)),
        "EY": str(int(ey)),
        "HX": str(int(hx)),
        "PILL_LEFT": str(int(pill_left)),
        "PILL_TOP": str(int(pill_top)),
    }


def instantiate_template(
    template_id: str,
    variables: Optional[Dict[str, Any]],
    out_dir: str | Path,
) -> Path:
    meta = get_template_meta(template_id)
    if meta is None:
        available = [t["id"] for t in (load_catalog().get("templates") or [])]
        raise ValueError(f"Unknown HyperFrames template '{template_id}'. Available: {', '.join(available)}")

    src_html = get_active_library_dir() / str(meta["entry"])
    if not src_html.is_file():
        src_html = BUNDLED_LIBRARY_DIR / str(meta["entry"])
    if not src_html.is_file():
        raise FileNotFoundError(f"Template HTML not found: {src_html}")

    # Structural/layout defaults only (NEVER inject fake product strings like "38 GIỜ" or "Snapdragon 8 Elite"!)
    structural_keys = {
        "duration", "side", "top_px", "accent_hex", "state",
        "position", "active_wave", "direction", "x", "y", "tx", "ty", "chapter_num",
    }
    raw_vars_meta = meta.get("variables") or {}
    merged: Dict[str, Any] = {}
    for k, vmeta in raw_vars_meta.items():
        if k in structural_keys and "default" in vmeta:
            merged[k] = vmeta.get("default")
    if variables:
        for k, val in variables.items():
            if val is not None:
                merged[k] = val

    # Map common aliases so AI payloads never drop data or hit empty fields unexpectedly
    if not merged.get("accent_hex") and merged.get("accent_color"):
        merged["accent_hex"] = merged["accent_color"]
    if template_id == "vv_tt_spec_pill":
        if not merged.get("value"):
            merged["value"] = merged.get("val") or merged.get("badge") or ""
        # If AI passed `items` (e.g. ["Pin 38 giờ", "Sạc nhanh"]), map cleanly when value/subtitle missing
        if not merged.get("value") and isinstance(merged.get("items"), list) and merged["items"]:
            first_it = str(merged["items"][0]).strip()
            if "|" in first_it:
                p1, p2 = [x.strip() for x in first_it.split("|", 1)]
                if not merged.get("eyebrow"):
                    merged["eyebrow"] = p1
                merged["value"] = p2
            else:
                merged["value"] = first_it
    elif template_id == "vv_tt_hook_banner":
        if not merged.get("highlight") and merged.get("subtitle"):
            merged["highlight"] = merged["subtitle"]
    elif template_id == "vv_tt_price_verdict":
        if not merged.get("price") and merged.get("price_value"):
            merged["price"] = merged["price_value"]
        if not merged.get("verdict") and merged.get("subtitle"):
            merged["verdict"] = merged["subtitle"]
    elif template_id == "vv_yt_spec_sidebar":
        if not merged.get("rows") and isinstance(merged.get("items"), list):
            merged["rows"] = merged["items"]
    elif template_id == "vv_yt_pro_con_verdict":
        if not merged.get("price_value") and merged.get("price"):
            merged["price_value"] = merged["price"]
        if not merged.get("pros") and not merged.get("cons") and isinstance(merged.get("items"), list):
            merged["pros"] = [x for x in merged["items"] if not str(x).strip().startswith("-")]
            merged["cons"] = [str(x).lstrip("- ").strip() for x in merged["items"] if str(x).strip().startswith("-")]

    duration = float(merged.get("duration") or meta.get("default_duration") or 3.2)
    duration = max(1.0, min(15.0, duration))

    subs: Dict[str, str] = {
        "DURATION": f"{duration:.2f}".rstrip("0").rstrip("."),
        "ACCENT_HEX": _esc(merged.get("accent_hex") or "#0EA5E9"),
    }

    if template_id == "vv_yt_chapter_slate":
        subs.update({
            "CHAPTER_NUM": _esc(merged.get("chapter_num") or "01"),
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "TITLE": _esc(merged.get("title") or ""),
            "SUBTITLE": _esc(merged.get("subtitle") or ""),
        })

    elif template_id == "vv_yt_spec_sidebar":
        side = str(merged.get("side") or "right").strip().lower()
        if side not in ("left", "right"):
            side = "right"
        subs.update({
            "SIDE": side,
            "SIDE_CSS": "left: 72px;" if side == "left" else "right: 72px;",
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "TITLE": _esc(merged.get("title") or ""),
            "SPEC_ROWS_HTML": _render_spec_rows(merged.get("rows")),
        })

    elif template_id == "vv_yt_callout_pointer":
        tx = _norm_coord(merged.get("x", merged.get("tx")), 1920, 960)
        ty = _norm_coord(merged.get("y", merged.get("ty")), 1080, 540)
        geom = _compute_yt_callout_geometry(tx, ty, str(merged.get("direction") or "auto"))
        subs.update(geom)
        subs.update({
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "TITLE": _esc(merged.get("title") or ""),
            "SUBTITLE": _esc(merged.get("subtitle") or ""),
        })

    elif template_id in ("vv_yt_ab_audio_meter", "vv_tt_ab_state_badge"):
        st = str(merged.get("state") or "ocean").strip().lower()
        color, border, default_wave = STATE_STYLE_PRESETS.get(st, STATE_STYLE_PRESETS["ocean"])
        if "active_wave" in (variables or {}):
            active_wave = bool(merged.get("active_wave"))
        else:
            active_wave = default_wave
        pos = str(merged.get("position") or "top-left").strip().lower()
        subs.update({
            "POS_CSS": POS_CSS_PRESETS.get(pos, POS_CSS_PRESETS["top-left"]),
            "STATE_COLOR": color,
            "STATE_BORDER": border,
            "ACTIVE_WAVE": "true" if active_wave else "false",
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "LABEL": _esc(merged.get("label") or ""),
        })

    elif template_id == "vv_yt_vs_compare":
        subs.update({
            "LEFT_SUB": _esc(merged.get("left_sub") or ""),
            "LEFT_TITLE": _esc(merged.get("left_title") or ""),
            "LEFT_ITEMS_HTML": _render_spec_rows(merged.get("left_items")),
            "RIGHT_SUB": _esc(merged.get("right_sub") or ""),
            "RIGHT_TITLE": _esc(merged.get("right_title") or ""),
            "RIGHT_ITEMS_HTML": _render_spec_rows(merged.get("right_items")),
        })

    elif template_id == "vv_yt_benchmark_bars":
        side = str(merged.get("side") or "right").strip().lower()
        if side not in ("left", "right"):
            side = "right"
        bars_html, bars_json = _render_benchmark_bars(merged.get("bars"))
        subs.update({
            "SIDE": side,
            "SIDE_CSS": "left: 72px;" if side == "left" else "right: 72px;",
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "TITLE": _esc(merged.get("title") or ""),
            "BARS_HTML": bars_html,
            "BARS_JSON": bars_json,
        })

    elif template_id == "vv_yt_pro_con_verdict":
        subs.update({
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "TITLE": _esc(merged.get("title") or ""),
            "PROS_HTML": _render_pro_con_items(merged.get("pros"), "✓"),
            "CONS_HTML": _render_pro_con_items(merged.get("cons"), "✕"),
            "VERDICT": _esc(merged.get("verdict") or ""),
            "PRICE_LABEL": _esc(merged.get("price_label") or ""),
            "PRICE_VALUE": _esc(merged.get("price_value") or ""),
        })

    elif template_id == "vv_tt_hook_banner":
        subs.update({
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "TITLE": _esc(merged.get("title") or ""),
            "HIGHLIGHT": _esc(merged.get("highlight") or ""),
        })

    elif template_id == "vv_tt_spec_pill":
        try:
            top_px = int(round(float(merged.get("top_px") or 340)))
        except Exception:
            top_px = 340
        top_px = max(185, min(1380, top_px))
        subs.update({
            "TOP_PX": str(top_px),
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "TITLE": _esc(merged.get("title") or ""),
            "VALUE": _esc(merged.get("value") or ""),
        })

    elif template_id == "vv_tt_feature_ring":
        tx = _norm_coord(merged.get("x", merged.get("tx")), 1080, 540)
        ty = _norm_coord(merged.get("y", merged.get("ty")), 1920, 920)
        geom = _compute_tt_ring_geometry(tx, ty)
        subs.update(geom)
        subs.update({
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "TITLE": _esc(merged.get("title") or ""),
            "SUBTITLE": _esc(merged.get("subtitle") or ""),
        })

    elif template_id == "vv_tt_price_verdict":
        subs.update({
            "EYEBROW": _esc(merged.get("eyebrow") or ""),
            "PRICE": _esc(merged.get("price") or ""),
            "VERDICT": _esc(merged.get("verdict") or ""),
            "CTA": _esc(merged.get("cta") or ""),
        })

    raw_html = src_html.read_text(encoding="utf-8")
    rendered = raw_html
    for key, val in subs.items():
        rendered = rendered.replace("{{" + key + "}}", val)

    leftover = re.findall(r"\{\{[A-Z0-9_]+\}\}", rendered)
    if leftover:
        raise ValueError(f"Unresolved placeholders in '{template_id}': {sorted(set(leftover))}")

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    out_html = out_path / "index.html"
    out_html.write_text(rendered, encoding="utf-8")

    # Stage local GSAP for 100% offline deterministic HyperFrames compilation
    if LOCAL_GSAP_JS.is_file():
        dst_gsap = out_path / "gsap.min.js"
        if not dst_gsap.is_file():
            shutil.copy2(LOCAL_GSAP_JS, dst_gsap)

    # Best-effort stage installed Panton Vietnamese fonts if readable
    try:
        user_fonts = Path.home() / "Library" / "Fonts"
        if user_fonts.is_dir():
            panton_files = list(user_fonts.glob("*panton*.otf")) + list(user_fonts.glob("*Panton*.otf"))
            if panton_files:
                fdir = out_path / "fonts"
                fdir.mkdir(parents=True, exist_ok=True)
                for fp in panton_files:
                    dst_f = fdir / fp.name
                    if not dst_f.is_file():
                        shutil.copy2(fp, dst_f)
    except Exception:
        pass

    return out_html
