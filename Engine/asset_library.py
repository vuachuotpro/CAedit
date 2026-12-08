#!/usr/bin/env python3
"""
asset_library.py - Cross-Platform (macOS + Windows) CapCut Text, Effect, Transition & Sound Library Extractor.
Reads any user-created CapCut project (`draft_info.json` / `template.json.bak`), extracts:
  1. Text & Text Templates (exact user-customized fill/B&W/stroke/shadow/pill/font/animations + `tmat["name"]`)
     and renders a crisp PNG visual preview thumbnail + combined `text_styles_sheet.png` for AI Cloud!
  2. Video Effects (`materials.video_effects` with exact user-customized `adjust_params`!).
  3. Transitions (`materials.transitions` with exact duration & verified cache path).
  4. Sound Effects (`materials.audios` <= 15s with real local path for instant preview & export).
"""

from __future__ import annotations

import argparse
import copy
import glob as _glob
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3 as _sqlite3
import ssl as _ssl
from typing import Any, Dict, List, Optional, Tuple
import urllib.request

from platform_compat import (
    find_first_system_font,
    get_capcut_cache_root,
    get_capcut_drafts_root,
)
from text_style_learner import (
    _extract_segment_animations,
    _load_plain_capcut_json,
    resolve_capcut_cache_path,
    resolve_font_file_in_cache,
)

try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore
except ImportError:
    Image = None  # type: ignore
    ImageDraw = None  # type: ignore
    ImageFont = None  # type: ignore

ALL_MODES = ["review", "recap", "vlog", "food_silent"]


def _hex_to_rgb(hex_str: str, fallback: Tuple[int, int, int] = (255, 255, 255)) -> Tuple[int, int, int]:
    s = str(hex_str or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except Exception:
            pass
    return fallback


def _rgb01_to_rgb255(arr: Any, fallback: Tuple[int, int, int] = (255, 255, 255)) -> Tuple[int, int, int]:
    if isinstance(arr, (list, tuple)) and len(arr) >= 3:
        try:
            return (
                max(0, min(255, int(round(float(arr[0]) * 255.0)))),
                max(0, min(255, int(round(float(arr[1]) * 255.0)))),
                max(0, min(255, int(round(float(arr[2]) * 255.0)))),
            )
        except Exception:
            pass
    return fallback


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _resolve_audio_path(raw_path: str, music_id: str = "", resource_id: str = "") -> Tuple[str, bool]:
    if raw_path and Path(raw_path).is_file():
        return raw_path, True
    music_dir = get_capcut_cache_root() / "music"
    if music_dir.is_dir():
        for cid in (music_id, resource_id):
            c = str(cid or "").strip()
            if not c:
                continue
            for p in music_dir.glob(f"*{c}*"):
                if p.is_file():
                    return str(p), True
    return raw_path or "", False


def _short_hash(seed: str) -> str:
    return hashlib.sha1(seed.encode("utf-8", errors="ignore")).hexdigest()[:10]


def _url_expires_ts(url: str) -> int:
    m = re.search(r"x-expires=(\d+)", url)
    return int(m.group(1)) if m else 0


def _build_ressdk_preview_index() -> Dict[str, Dict[str, Tuple[int, str]]]:
    """
    Scan CapCut's local `ressdk_db/**/*.db` once to map `effect_id` -> freshest (highest x-expires!)
    animated `.gif`/`.awebp` and static `.png`/`.webp` preview cover URLs.
    """
    index: Dict[str, Dict[str, Tuple[int, str]]] = {}
    db_glob = str(get_capcut_cache_root() / "ressdk_db" / "**" / "*.db")
    for dbf in _glob.glob(db_glob, recursive=True):
        try:
            conn = _sqlite3.connect(f"file:{dbf}?mode=ro", uri=True)
            cur = conn.cursor()
            tbls = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            if "http_cache" not in tbls:
                conn.close()
                continue
            for row in cur.execute("SELECT * FROM http_cache").fetchall():
                for cell in row:
                    if isinstance(cell, (bytes, bytearray)):
                        s = cell.decode("utf-8", errors="ignore")
                    elif isinstance(cell, str):
                        s = cell
                    else:
                        continue
                    if "cover_url" not in s and "icon_url" not in s:
                        continue
                    for m in re.finditer(r'"(?:effect_id|resource_id)"\s*:\s*"(\d{10,24})"', s):
                        eid = m.group(1)
                        window = s[m.start() : m.start() + 1400]
                        entry = index.setdefault(eid, {})
                        for u_m in re.finditer(r'"(https?://[^"]+)"', window):
                            url = u_m.group(1).replace("\\u0026", "&")
                            low_u = url.lower()
                            exp = _url_expires_ts(url)
                            slot = None
                            if ".gif" in low_u:
                                slot = "gif"
                            elif ".awebp" in low_u or ".webp" in low_u:
                                slot = "webp"
                            elif ".png" in low_u or ".jpg" in low_u or ".jpeg" in low_u:
                                slot = "static"
                            if slot:
                                prev = entry.get(slot)
                                if prev is None or exp > prev[0]:
                                    entry[slot] = (exp, url)
            conn.close()
        except Exception:
            continue
    return index


def _fetch_capcut_preview_file(
    effect_id: str,
    thumbs_dir: Path,
    iid: str,
    preview_index: Dict[str, Dict[str, Tuple[int, str]]],
) -> Optional[str]:
    """
    Resolve an animated GIF / WebP / PNG preview for a CapCut `effect_id`:
      1. Reuse already-cached preview file in `thumbs_dir` if present.
      2. Check CapCut's local `Cache/image/` by MD5 hash of the URL (100% offline).
      3. Download the freshest (highest x-expires) animated `.gif`/`.awebp` from CapCut's `cover_url`.
    """
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    for ext in (".gif", ".webp", ".png"):
        existing = thumbs_dir / f"{iid}_capcut{ext}"
        if existing.is_file() and existing.stat().st_size > 200:
            return str(existing)

    entry = preview_index.get(str(effect_id or "").strip())
    if not entry:
        return None

    # Prefer freshest GIF, then animated WebP (converted to GIF), then static PNG
    ordered_urls: List[Tuple[str, str]] = []
    if entry.get("gif"):
        ordered_urls.append((".gif", entry["gif"][1]))
    if entry.get("webp"):
        ordered_urls.append((".webp", entry["webp"][1]))
    if entry.get("static"):
        ordered_urls.append((".png", entry["static"][1]))

    img_cache_dir = get_capcut_cache_root() / "image"
    for ext, url in ordered_urls:
        # Check offline CapCut Cache/image first
        for u_cand in (url, url.split("?")[0]):
            md5_hex = hashlib.md5(u_cand.encode("utf-8")).hexdigest()
            for fn in (md5_hex, f"{md5_hex}.image", f"{md5_hex}{ext}"):
                local_p = img_cache_dir / fn
                if local_p.is_file() and local_p.stat().st_size > 200:
                    dst = thumbs_dir / f"{iid}_capcut{ext}"
                    try:
                        dst.write_bytes(local_p.read_bytes())
                        return str(dst)
                    except Exception:
                        pass

        # Download compact 200x200 preview once and cache permanently in Asset_Thumbs/
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            ssl_ctx = _ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=5, context=ssl_ctx) as resp:
                data = resp.read()
                if data and len(data) > 200:
                    # If CapCut returned animated WebP, convert to GIF so macOS NSImageView animates smoothly!
                    if ext == ".webp" and Image is not None:
                        try:
                            import io as _io
                            im = Image.open(_io.BytesIO(data))
                            if getattr(im, "n_frames", 1) > 1:
                                dst_gif = thumbs_dir / f"{iid}_capcut.gif"
                                frames = []
                                durs = []
                                for fi in range(min(40, im.n_frames)):
                                    im.seek(fi)
                                    frames.append(im.convert("RGBA"))
                                    durs.append(int(im.info.get("duration", 80) or 80))
                                if frames:
                                    frames[0].save(
                                        str(dst_gif),
                                        save_all=True,
                                        append_images=frames[1:],
                                        duration=durs,
                                        loop=0,
                                        disposal=2,
                                    )
                                    return str(dst_gif)
                        except Exception:
                            pass
                    dst = thumbs_dir / f"{iid}_capcut{ext}"
                    dst.write_bytes(data)
                    return str(dst)
        except Exception:
            continue
    return None


def list_local_capcut_projects(drafts_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    root = drafts_root or get_capcut_drafts_root()
    if not root.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for p in root.iterdir():
        if not p.is_dir() or p.name.startswith("."):
            continue
        has_json = any((p / fn).is_file() for fn in ("draft_info.json", "template.json.bak", "draft_info.json.bak"))
        if not has_json:
            continue
        try:
            mtime = p.stat().st_mtime
        except Exception:
            mtime = 0.0
        out.append({
            "name": p.name,
            "path": str(p),
            "mtime": mtime,
        })
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


# ---------------------------------------------------------------------------
# Visual Thumbnail Renderer for Learned Text Styles (Cross-Platform PIL)
# ---------------------------------------------------------------------------

def render_text_style_thumbnail(
    out_path: Path,
    name: str,
    sample_text: str,
    fill_rgb: Tuple[int, int, int],
    stroke_rgb: Optional[Tuple[int, int, int]],
    stroke_width: float,
    bg_rgb: Optional[Tuple[int, int, int]],
    bg_alpha: float,
    font_path: str,
    is_template: bool = False,
) -> Optional[str]:
    if Image is None or ImageDraw is None or ImageFont is None:
        return None
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        w, h = 360, 150
        img = Image.new("RGBA", (w, h), (16, 20, 30, 255))
        draw = ImageDraw.Draw(img)

        # Subtle grid background so black/white/translucent text styles both read clearly
        for gx in range(0, w, 24):
            draw.line([(gx, 0), (gx, h)], fill=(255, 255, 255, 10), width=1)
        for gy in range(0, h, 24):
            draw.line([(0, gy), (w, gy)], fill=(255, 255, 255, 10), width=1)

        # Top badge showing exact CapCut / Auto name
        lbl_font_path = find_first_system_font(bold=True)
        lbl_font = ImageFont.truetype(lbl_font_path, 12) if lbl_font_path else ImageFont.load_default()
        draw.rectangle([0, 0, w, 26], fill=(10, 14, 22, 220))
        badge = f"{'TEMPLATE · ' if is_template else ''}{name}"[:38]
        draw.text((10, 6), badge, fill=(96, 210, 255, 255), font=lbl_font)

        # Main preview text using exact learned font (fallback to system bold)
        chosen_font_path = font_path if (font_path and Path(font_path).is_file()) else lbl_font_path
        preview = (sample_text or name or "CAedit Text").strip()
        preview = re.sub(r"\s+", " ", preview)[:26]

        font_size = 34 if len(preview) <= 14 else (28 if len(preview) <= 20 else 22)
        try:
            main_font = ImageFont.truetype(chosen_font_path, font_size) if chosen_font_path else ImageFont.load_default()
        except Exception:
            main_font = ImageFont.load_default()

        bbox = draw.textbbox((0, 0), preview, font=main_font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        cx, cy = w // 2, 26 + (h - 26) // 2
        tx, ty = int(cx - tw / 2), int(cy - th / 2) - 2

        # Background pill if learned (ensure contrast if dark text sits on dark pill!)
        fill_luma = (fill_rgb[0] + fill_rgb[1] + fill_rgb[2]) / 3.0
        if bg_rgb is not None and bg_alpha > 0.05:
            pad_x, pad_y = 16, 10
            a255 = max(30, min(255, int(round(bg_alpha * 255))))
            bg_luma = (bg_rgb[0] + bg_rgb[1] + bg_rgb[2]) / 3.0
            pill_rgb = (232, 236, 244) if (fill_luma < 45 and bg_luma < 45) else bg_rgb
            draw.rounded_rectangle(
                [tx - pad_x, ty - pad_y, tx + tw + pad_x, ty + th + pad_y + 4],
                radius=12,
                fill=(pill_rgb[0], pill_rgb[1], pill_rgb[2], a255),
            )
        elif fill_luma < 45:
            pad_x, pad_y = 16, 10
            draw.rounded_rectangle(
                [tx - pad_x, ty - pad_y, tx + tw + pad_x, ty + th + pad_y + 4],
                radius=12,
                fill=(232, 236, 244, 235),
            )

        # Subtle drop shadow
        draw.text((tx + 2, ty + 2), preview, fill=(0, 0, 0, 170), font=main_font)

        # Text with exact stroke & fill
        sw = max(0, min(4, int(round(stroke_width * 22)))) if stroke_rgb else 0
        if stroke_rgb and sw > 0:
            draw.text(
                (tx, ty),
                preview,
                fill=(fill_rgb[0], fill_rgb[1], fill_rgb[2], 255),
                font=main_font,
                stroke_width=sw,
                stroke_fill=(stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], 255),
            )
        else:
            draw.text((tx, ty), preview, fill=(fill_rgb[0], fill_rgb[1], fill_rgb[2], 255), font=main_font)

        img.convert("RGB").save(str(out_path), format="PNG", optimize=True)
        return str(out_path)
    except Exception:
        return None


def rebuild_text_styles_sheet(library: Dict[str, Any], out_dir: Path) -> Dict[str, str]:
    """
    Build visual contact sheets of enabled Text Styles (`text_styles_sheet_all.png` + per-mode sheets)
    so AI Cloud can literally SEE every learned text style and assign the right role (Hook / Caption / Spec)!
    """
    if Image is None or ImageDraw is None or ImageFont is None:
        return {}
    out_dir.mkdir(parents=True, exist_ok=True)
    text_items = [
        it for it in (library.get("items") or [])
        if it.get("kind") == "text" and it.get("enabled", True) and it.get("thumbnail_path") and Path(str(it["thumbnail_path"])).is_file()
    ]
    sheets: Dict[str, str] = {}
    lbl_font_path = find_first_system_font(bold=True)
    hdr_font = ImageFont.truetype(lbl_font_path, 16) if lbl_font_path else ImageFont.load_default()

    targets: List[Tuple[str, List[Dict[str, Any]]]] = [("all", text_items)]
    for m in ALL_MODES:
        m_items = [it for it in text_items if m in (it.get("modes") or [])]
        if m_items:
            targets.append((m, m_items))

    for tag, items in targets:
        if not items:
            continue
        tile_w, tile_h = 360, 150
        cols = min(3, len(items))
        rows = math.ceil(len(items) / cols)
        pad = 12
        hdr_h = 40
        canvas = Image.new("RGB", (cols * tile_w + (cols + 1) * pad, hdr_h + rows * tile_h + (rows + 1) * pad), (10, 14, 22))
        draw = ImageDraw.Draw(canvas)
        draw.text((pad, 10), f"CAedit TEXT STYLE PALETTE ({tag.upper()}) — Pick exact style name by visual role", fill=(56, 189, 248), font=hdr_font)

        for idx, it in enumerate(items):
            r, c = divmod(idx, cols)
            x0 = pad + c * (tile_w + pad)
            y0 = hdr_h + pad + r * (tile_h + pad)
            try:
                raw_im = Image.open(str(it["thumbnail_path"]))
                n_fr = getattr(raw_im, "n_frames", 1)
                if n_fr > 1:
                    raw_im.seek(n_fr // 2)
                tile = raw_im.convert("RGB").resize((tile_w, tile_h))
                canvas.paste(tile, (x0, y0))
                raw_im.close()
                tile.close()
            except Exception:
                continue
        out_file = out_dir / f"text_styles_sheet_{tag}.png"
        canvas.save(str(out_file), format="PNG", optimize=True)
        sheets[tag] = str(out_file)

    return sheets


# ---------------------------------------------------------------------------
# Project Extractor (Text, Text Templates, Video Effects, Transitions, SFX)
# ---------------------------------------------------------------------------

def _parse_text_visual_dna(tmat: Dict[str, Any]) -> Dict[str, Any]:
    """Parse exact user-modified colors, stroke, background pill, font, and text from a CapCut text material."""
    fill_rgb = (255, 255, 255)
    stroke_rgb: Optional[Tuple[int, int, int]] = None
    stroke_w = 0.0
    bg_rgb: Optional[Tuple[int, int, int]] = None
    bg_alpha = 0.0
    sample_text = ""
    font_size = float(tmat.get("font_size") or 12.0)

    raw_content = tmat.get("content")
    if isinstance(raw_content, str) and raw_content.strip().startswith("{"):
        try:
            cobj = json.loads(raw_content)
            sample_text = str(cobj.get("text") or "").strip()
            styles = cobj.get("styles") or []
            if styles and isinstance(styles[0], dict):
                st0 = styles[0]
                if st0.get("size"):
                    font_size = float(st0["size"])
                fill_obj = st0.get("fill") or {}
                solid = (fill_obj.get("content") or {}).get("solid") or {}
                if solid.get("color"):
                    fill_rgb = _rgb01_to_rgb255(solid["color"], fill_rgb)
                strokes = st0.get("strokes") or []
                if strokes and isinstance(strokes[0], dict):
                    s_solid = ((strokes[0].get("content") or {}).get("solid") or {})
                    if s_solid.get("color"):
                        stroke_rgb = _rgb01_to_rgb255(s_solid["color"], (0, 0, 0))
                        stroke_w = float(strokes[0].get("width") or 0.08)
        except Exception:
            pass
    elif isinstance(raw_content, str):
        sample_text = raw_content.strip()

    if tmat.get("text_color") and fill_rgb == (255, 255, 255):
        fill_rgb = _hex_to_rgb(str(tmat.get("text_color")), fill_rgb)
    if tmat.get("background_alpha") and float(tmat.get("background_alpha") or 0) > 0.05:
        bg_alpha = float(tmat.get("background_alpha") or 0)
        bg_rgb = _hex_to_rgb(str(tmat.get("background_color") or "#000000"), (0, 0, 0))

    font_rid = str(tmat.get("font_resource_id") or "")
    font_path_raw = str(tmat.get("font_path") or "")
    # Also inspect `content` JSON styles[0].font & `fonts[]` (CapCut often leaves top-level font_title="none"!)
    if isinstance(raw_content, str) and raw_content.strip().startswith("{"):
        try:
            cobj2 = json.loads(raw_content)
            styles2 = cobj2.get("styles") or []
            if styles2 and isinstance(styles2[0], dict):
                fobj = styles2[0].get("font") or {}
                if isinstance(fobj, dict):
                    if not font_path_raw and fobj.get("path"):
                        font_path_raw = str(fobj.get("path"))
                    if not font_rid and fobj.get("id"):
                        font_rid = str(fobj.get("id"))
        except Exception:
            pass
    fonts_arr = tmat.get("fonts") or []
    fonts_title = ""
    if fonts_arr and isinstance(fonts_arr[0], dict):
        fonts_title = str(fonts_arr[0].get("title") or "").strip()
        if not font_path_raw and fonts_arr[0].get("path"):
            font_path_raw = str(fonts_arr[0].get("path"))
        if not font_rid and fonts_arr[0].get("resource_id"):
            font_rid = str(fonts_arr[0].get("resource_id"))

    font_path, _ = resolve_font_file_in_cache(font_rid, font_path_raw)
    raw_ft = str(tmat.get("font_title") or "").strip()
    if raw_ft.lower() in ("", "none", "null"):
        raw_ft = fonts_title or (Path(font_path).stem if font_path else "Default")
    font_title = raw_ft or "Default"

    return {
        "sample_text": sample_text,
        "fill_rgb": fill_rgb,
        "fill_hex": _rgb_to_hex(fill_rgb),
        "stroke_rgb": stroke_rgb,
        "stroke_hex": _rgb_to_hex(stroke_rgb) if stroke_rgb else None,
        "stroke_width": stroke_w,
        "bg_rgb": bg_rgb,
        "bg_hex": _rgb_to_hex(bg_rgb) if bg_rgb else None,
        "bg_alpha": bg_alpha,
        "font_path": font_path,
        "font_resource_id": font_rid,
        "font_title": font_title,
        "font_size": font_size,
    }


def _extract_single_project_into_map(
    project_dir: Path,
    existing_by_id: Dict[str, Dict[str, Any]],
    thumbs_dir: Path,
    modes_init: List[str],
    counters: Dict[str, int],
    preview_index: Optional[Dict[str, Dict[str, str]]] = None,
) -> Tuple[str, Dict[str, int], int]:
    """
    Extract all Text/Template, Video Effects, Transitions & SFX from one CapCut project
    into `existing_by_id` with strict cross-project deduplication.
    Returns (src_file, added_counts, skipped_duplicates).
    """
    info, src_file = _load_plain_capcut_json(project_dir)
    if not info:
        return "", {"text": 0, "video_effect": 0, "transition": 0, "sfx": 0}, 0

    mats = info.get("materials") or {}
    anims_by_id = {str(a.get("id")): a for a in (mats.get("material_animations") or []) if a.get("id")}
    texts_by_id = {str(t.get("id")): t for t in (mats.get("texts") or []) if t.get("id")}
    templates_by_id = {str(t.get("id")): t for t in (mats.get("text_templates") or []) if t.get("id")}

    # Map material_id -> (y_pos, animations) from tracks
    mat_track_meta: Dict[str, Dict[str, Any]] = {}
    for tr in info.get("tracks") or []:
        for seg in tr.get("segments") or []:
            mid = str(seg.get("material_id") or "")
            if not mid:
                continue
            y_val = float(((seg.get("clip") or {}).get("transform") or {}).get("y") or 0.0)
            anims = _extract_segment_animations(seg, anims_by_id)
            mat_track_meta[mid] = {"y_pos": y_val, "animations": anims}

    added_counts = {"text": 0, "video_effect": 0, "transition": 0, "sfx": 0}
    skipped_dups = 0

    def _upsert(item: Dict[str, Any]) -> None:
        nonlocal skipped_dups
        iid = str(item["id"])
        kind = str(item["kind"])
        if iid in existing_by_id:
            # Strict deduplication: keep existing item (with user's modes/enabled/name) and count as duplicate
            skipped_dups += 1
            return
        existing_by_id[iid] = item
        added_counts[kind] += 1

    # 1A. Text Templates (`materials.text_templates` — preserving exact `tmat["name"]` & child text styling!)
    handled_text_ids = set()
    for tpl_id, tpl in templates_by_id.items():
        child_tmats: List[Dict[str, Any]] = []
        for entry in (tpl.get("text_info_resources") or []):
            if isinstance(entry, dict):
                cid = str(entry.get("text_material_id") or "")
                if cid and cid in texts_by_id:
                    handled_text_ids.add(cid)
                    child_tmats.append(texts_by_id[cid])
        primary_tmat = child_tmats[0] if child_tmats else {}
        dna = _parse_text_visual_dna(primary_tmat) if primary_tmat else _parse_text_visual_dna({})
        rid = str(tpl.get("effect_id") or tpl.get("resource_id") or tpl_id)
        # Strict deduplication: 1 clean card per CapCut Text Template `effect_id`!
        iid = f"text_tpl_{_short_hash(rid)}"

        if iid in existing_by_id:
            skipped_dups += 1
            continue

        raw_name = str(tpl.get("name") or "").strip()
        if not raw_name or re.fullmatch(r"[0-9a-fA-F\-]{16,}", raw_name):
            raw_name = f"Title {counters['title']}"
            counters["title"] += 1

        tpath, _ = resolve_capcut_cache_path(rid, str(tpl.get("path") or ""))
        capcut_anim = _fetch_capcut_preview_file(rid, thumbs_dir, iid, preview_index or {})
        thumb_path = capcut_anim or render_text_style_thumbnail(
            out_path=thumbs_dir / f"{iid}.png",
            name=raw_name,
            sample_text=dna["sample_text"] or raw_name,
            fill_rgb=dna["fill_rgb"],
            stroke_rgb=dna["stroke_rgb"],
            stroke_width=dna["stroke_width"],
            bg_rgb=dna["bg_rgb"],
            bg_alpha=dna["bg_alpha"],
            font_path=dna["font_path"],
            is_template=True,
        )

        tpl_copy = copy.deepcopy(tpl)
        if tpath:
            tpl_copy["path"] = tpath
        summary_parts = ["Template", dna["font_title"], f"Màu {dna['fill_hex']}"]
        if dna["stroke_hex"]:
            summary_parts.append(f"Viền {dna['stroke_hex']}")
        if dna["bg_hex"]:
            summary_parts.append(f"Nền {dna['bg_hex']}")

        _upsert({
            "id": iid,
            "kind": "text",
            "subtype": "text_template",
            "name": raw_name,
            "source_project": project_dir.name,
            "enabled": True,
            "modes": list(modes_init),
            "thumbnail_path": thumb_path or "",
            "summary": " · ".join(summary_parts),
            "capcut_payload": {
                "template_material": tpl_copy,
                "child_text_materials": [copy.deepcopy(c) for c in child_tmats],
                "visual_dna": {k: v for k, v in dna.items() if not k.endswith("_rgb")},
                "animations": mat_track_meta.get(tpl_id, {}).get("animations", []),
            },
        })

    # 1B. Regular Styled Texts (`materials.texts`, capturing exact user color/B&W/stroke/pill/font/animations)
    for tid, tmat in texts_by_id.items():
        if tid in handled_text_ids:
            continue
        dna = _parse_text_visual_dna(tmat)
        tmeta = mat_track_meta.get(tid, {})
        y_pos = float(tmeta.get("y_pos", 0.0))
        anims = tmeta.get("animations", [])
        anim_names = sorted(a.get("name", "") for a in anims if a.get("name"))

        # Dedup by core visual look (font + fill + stroke + background presence/color)
        # so identical white-on-black pills with slightly different alpha/anim NEVER spam 8 duplicate cards!
        has_bg = "1" if (dna["bg_hex"] and dna["bg_alpha"] > 0.05) else "0"
        sig = f"{dna['font_title'].lower()}|{dna['fill_hex']}|{dna['stroke_hex'] or 'none'}|{dna['bg_hex'] if has_bg == '1' else 'nobg'}"
        iid = f"text_sty_{_short_hash(sig)}"
        if iid in existing_by_id:
            skipped_dups += 1
            continue

        cap_name = str(tmat.get("name") or "").strip()
        is_ugly_name = (not cap_name) or bool(re.fullmatch(r"[0-9a-fA-F\-]{12,}", cap_name)) or cap_name.lower() in ("text", "default text", "chữ mặc định")
        if not is_ugly_name:
            display_name = cap_name
        elif y_pos <= -0.25 or dna["font_size"] <= 11.0:
            display_name = f"Lower Third {counters['lower']}"
            counters["lower"] += 1
        else:
            display_name = f"Title {counters['title']}"
            counters["title"] += 1

        thumb_path = render_text_style_thumbnail(
            out_path=thumbs_dir / f"{iid}.png",
            name=display_name,
            sample_text=dna["sample_text"] or display_name,
            fill_rgb=dna["fill_rgb"],
            stroke_rgb=dna["stroke_rgb"],
            stroke_width=dna["stroke_width"],
            bg_rgb=dna["bg_rgb"],
            bg_alpha=dna["bg_alpha"],
            font_path=dna["font_path"],
            is_template=False,
        )

        summary_parts = [dna["font_title"], f"Màu {dna['fill_hex']}"]
        if dna["stroke_hex"]:
            summary_parts.append(f"Viền {dna['stroke_hex']}")
        if dna["bg_hex"]:
            summary_parts.append(f"Nền {dna['bg_hex']}")
        if anim_names:
            summary_parts.append(f"Anim: {'/'.join(anim_names[:2])}")

        tmat_copy = copy.deepcopy(tmat)
        if dna["font_path"]:
            tmat_copy["font_path"] = dna["font_path"]

        _upsert({
            "id": iid,
            "kind": "text",
            "subtype": "text_style",
            "name": display_name,
            "source_project": project_dir.name,
            "enabled": True,
            "modes": list(modes_init),
            "thumbnail_path": thumb_path or "",
            "summary": " · ".join(summary_parts),
            "capcut_payload": {
                "text_material": tmat_copy,
                "visual_dna": {k: v for k, v in dna.items() if not k.endswith("_rgb")},
                "animations": anims,
            },
        })

    # 2. Video Effects (`materials.video_effects` — deduped by effect_id + normalized adjust_params!)
    for ve in mats.get("video_effects") or []:
        ename = str(ve.get("name") or "").strip()
        eid = str(ve.get("effect_id") or ve.get("resource_id") or "").strip()
        if not ename and not eid:
            continue
        if not ename:
            ename = f"Effect {eid[:6]}"
        params = ve.get("adjust_params") or []
        param_desc = sorted(
            f"{p['name']}={round(float(p['value']), 2)}"
            for p in params
            if isinstance(p, dict) and p.get("name") is not None and p.get("value") is not None
        )
        iid = f"vfx_{_short_hash(eid + '|' + ','.join(param_desc))}"
        if iid in existing_by_id:
            skipped_dups += 1
            continue

        epath, _ = resolve_capcut_cache_path(eid, str(ve.get("path") or ""))
        ve_preview = _fetch_capcut_preview_file(eid, thumbs_dir, iid, preview_index or {}) or ""
        ve_copy = copy.deepcopy(ve)
        if epath:
            ve_copy["path"] = epath

        _upsert({
            "id": iid,
            "kind": "video_effect",
            "subtype": str(ve.get("category_name") or "Video Effect"),
            "name": ename,
            "source_project": project_dir.name,
            "enabled": True,
            "modes": list(modes_init),
            "thumbnail_path": ve_preview,
            "summary": "Video Effect" + (f" · {', '.join(param_desc[:3])}" if param_desc else ""),
            "capcut_payload": {
                "effect_id": eid,
                "material": ve_copy,
            },
        })

    # 3. Transitions (`materials.transitions` — deduped strictly by effect_id)
    for tr in mats.get("transitions") or []:
        tname = str(tr.get("name") or "").strip()
        eid = str(tr.get("effect_id") or tr.get("resource_id") or "").strip()
        if not tname or not eid:
            continue
        iid = f"trn_{_short_hash(eid)}"
        if iid in existing_by_id:
            skipped_dups += 1
            continue

        tpath, _ = resolve_capcut_cache_path(eid, str(tr.get("path") or ""))
        tr_preview = _fetch_capcut_preview_file(eid, thumbs_dir, iid, preview_index or {}) or ""
        dur_ms = int(round(int(tr.get("duration", 500_000) or 500_000) / 1000))
        tr_copy = copy.deepcopy(tr)
        if tpath:
            tr_copy["path"] = tpath

        _upsert({
            "id": iid,
            "kind": "transition",
            "subtype": "Transition",
            "name": tname,
            "source_project": project_dir.name,
            "enabled": True,
            "modes": list(modes_init),
            "thumbnail_path": tr_preview,
            "summary": f"Chuyển cảnh · {dur_ms}ms",
            "capcut_payload": {
                "effect_id": eid,
                "duration_ms": dur_ms,
                "material": tr_copy,
            },
        })

    # 4. Sound Effects (`materials.audios` <= 15s — deduped by resource/music_id or filename+duration)
    for au in mats.get("audios") or []:
        aname = str(au.get("name") or "").strip()
        dur_us = int(au.get("duration") or 0)
        if not aname or dur_us <= 0 or dur_us > 15_000_000:
            continue
        music_id = str(au.get("music_id") or "").strip()
        res_id = str(au.get("resource_id") or "").strip()
        apath, exists = _resolve_audio_path(str(au.get("path") or ""), music_id, res_id)
        if not exists:
            continue
        dedup_key = music_id or res_id or f"{Path(apath).name}|{dur_us // 100_000}"
        iid = f"sfx_{_short_hash(dedup_key)}"
        if iid in existing_by_id:
            skipped_dups += 1
            continue

        dur_s = round(dur_us / 1_000_000.0, 1)
        au_copy = copy.deepcopy(au)
        au_copy["path"] = apath

        _upsert({
            "id": iid,
            "kind": "sfx",
            "subtype": str(au.get("category_name") or "SFX"),
            "name": aname,
            "source_project": project_dir.name,
            "enabled": True,
            "modes": list(modes_init),
            "thumbnail_path": "",
            "audio_path": apath,
            "duration_ms": int(round(dur_us / 1000)),
            "summary": f"Âm thanh · {dur_s}s",
            "capcut_payload": {
                "material": au_copy,
            },
        })

    return src_file, added_counts, skipped_dups


def _load_existing_library(library_path: Path) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]], Dict[str, int]]:
    library: Dict[str, Any] = {"version": 2, "items": [], "text_sheets": {}}
    if library_path.is_file():
        try:
            loaded = json.loads(library_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("items"), list):
                library = loaded
        except Exception:
            pass
    existing_by_id: Dict[str, Dict[str, Any]] = {
        str(it.get("id")): it for it in library.get("items", []) if it.get("id")
    }
    # Continue sequential numbering cleanly past existing Title N / Lower Third N
    max_title = 0
    max_lower = 0
    for it in existing_by_id.values():
        nm = str(it.get("name") or "")
        mt = re.match(r"^Title\s+(\d+)$", nm)
        ml = re.match(r"^Lower Third\s+(\d+)$", nm)
        if mt:
            max_title = max(max_title, int(mt.group(1)))
        if ml:
            max_lower = max(max_lower, int(ml.group(1)))
    return library, existing_by_id, {"title": max_title + 1, "lower": max_lower + 1}


def extract_assets_from_project(
    project_dir: Path,
    library_path: Path,
    thumbs_dir: Path,
    default_modes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    modes_init = list(default_modes) if default_modes else list(ALL_MODES)
    library, existing_by_id, counters = _load_existing_library(library_path)

    preview_index = _build_ressdk_preview_index()
    src_file, added_counts, skipped_dups = _extract_single_project_into_map(
        project_dir, existing_by_id, thumbs_dir, modes_init, counters, preview_index=preview_index
    )
    if not src_file:
        raise RuntimeError(f"Không đọc được draft_info.json từ {project_dir}")

    library["version"] = 2
    library["items"] = list(existing_by_id.values())
    library["text_sheets"] = rebuild_text_styles_sheet(library, thumbs_dir)

    library_path.parent.mkdir(parents=True, exist_ok=True)
    library_path.write_text(json.dumps(library, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "source_project": project_dir.name,
        "source_file": src_file,
        "added": added_counts,
        "skipped_duplicates": skipped_dups,
        "total_items": len(library["items"]),
        "text_sheets": library["text_sheets"],
    }


def extract_assets_from_all_projects(
    library_path: Path,
    thumbs_dir: Path,
    drafts_root: Optional[Path] = None,
    default_modes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """One-click manual scan across ALL local CapCut projects with strict deduplication."""
    modes_init = list(default_modes) if default_modes else list(ALL_MODES)
    library, existing_by_id, counters = _load_existing_library(library_path)
    projects = list_local_capcut_projects(drafts_root=drafts_root)

    total_added = {"text": 0, "video_effect": 0, "transition": 0, "sfx": 0}
    total_dups = 0
    scanned = 0

    preview_index = _build_ressdk_preview_index()
    for proj in projects:
        src_file, added, dups = _extract_single_project_into_map(
            Path(proj["path"]), existing_by_id, thumbs_dir, modes_init, counters, preview_index=preview_index
        )
        if src_file:
            scanned += 1
            for k in total_added:
                total_added[k] += added[k]
            total_dups += dups

    library["version"] = 2
    library["items"] = list(existing_by_id.values())
    library["text_sheets"] = rebuild_text_styles_sheet(library, thumbs_dir)

    library_path.parent.mkdir(parents=True, exist_ok=True)
    library_path.write_text(json.dumps(library, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "scanned_projects": scanned,
        "added": total_added,
        "skipped_duplicates": total_dups,
        "total_items": len(library["items"]),
        "text_sheets": library["text_sheets"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="CAedit Cross-Platform CapCut Asset Library Manager")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-projects", help="List local CapCut projects sorted by last modified")

    p_ext = sub.add_parser("extract", help="Extract Text, Effects, Transitions & SFX from one CapCut project")
    p_ext.add_argument("--project", required=True, help="Path to CapCut project directory")
    p_ext.add_argument("--library", required=True, help="Path to caedit_asset_library.json")
    p_ext.add_argument("--thumbs-dir", required=True, help="Directory for rendered PNG thumbnails & sheets")

    p_all = sub.add_parser("extract-all", help="Manually scan ALL local CapCut projects with deduplication")
    p_all.add_argument("--library", required=True, help="Path to caedit_asset_library.json")
    p_all.add_argument("--thumbs-dir", required=True, help="Directory for rendered PNG thumbnails & sheets")

    p_reb = sub.add_parser("rebuild-sheets", help="Rebuild visual Text Style Palette sheets")
    p_reb.add_argument("--library", required=True)
    p_reb.add_argument("--thumbs-dir", required=True)

    args = parser.parse_args()
    if args.cmd == "list-projects":
        print(json.dumps(list_local_capcut_projects(), ensure_ascii=False))
    elif args.cmd == "extract":
        res = extract_assets_from_project(
            project_dir=Path(args.project),
            library_path=Path(args.library),
            thumbs_dir=Path(args.thumbs_dir),
        )
        print(json.dumps(res, ensure_ascii=False))
    elif args.cmd == "extract-all":
        res = extract_assets_from_all_projects(
            library_path=Path(args.library),
            thumbs_dir=Path(args.thumbs_dir),
        )
        print(json.dumps(res, ensure_ascii=False))
    elif args.cmd == "rebuild-sheets":
        lib_p = Path(args.library)
        if lib_p.is_file():
            lib = json.loads(lib_p.read_text(encoding="utf-8"))
            lib["text_sheets"] = rebuild_text_styles_sheet(lib, Path(args.thumbs_dir))
            lib_p.write_text(json.dumps(lib, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(lib["text_sheets"], ensure_ascii=False))
        else:
            print("{}")


if __name__ == "__main__":
    main()
