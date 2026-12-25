#!/usr/bin/env python3
"""
agent_toolkit.py - High-Precision Creative & QC CLI Toolkit for Antigravity / AI Agents (CAedit v2).

Gives AI Agents 4 deterministic superpowers:
  1. `inspect-catalog`  : Lists verified Theme Packs, CapCut Templates/Styles, FULL_VN Fonts, Transitions & SFX.
  2. `extract-frame`    : Extracts a crisp 1080p frame at `--sec` with optional CapCut X/Y coordinate grid overlay.
  3. `render-hyperframe`: Compiles a HyperFrames HTML/CSS/GSAP/SVG composition -> transparent ProRes 4444 `.mov`,
                          AND composites a Visual QC preview PNG over the real footage frame for `read_file` inspection!
  4. `qc-draft`         : Audits an exported CapCut `draft_info.json` against `analysis_*.json` (mid-sentence cuts,
                          broken Vietnamese fonts, template geometry, motion alpha, bounds).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional

_ENGINE_DIR = Path(__file__).resolve().parent
_BUNDLE_SITE = _ENGINE_DIR.parent / "python_site"
if _BUNDLE_SITE.is_dir() and str(_BUNDLE_SITE) not in sys.path:
    sys.path.insert(0, str(_BUNDLE_SITE))
if str(_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIR))

from agent_live import emit_agent_live
from media_inspector import find_binary
from platform_compat import (
    get_caedit_data_root,
    get_capcut_cache_effect_dir,
    get_fonts_dir,
    get_luts_dir,
    get_models_dir,
    get_skills_dir,
    get_style_profiles_dir,
)
from theme_packs import STARTER_PACKS, load_all_theme_packs


def _check_font_full_vn(font_path: Path) -> bool:
    try:
        from PIL import ImageFont  # type: ignore
        ft = ImageFont.truetype(str(font_path), 36)
        m_notdef = bytes(ft.getmask("\u0378"))
        for ch in ("Đ", "Ơ", "Ư", "Ế", "Ở", "Ự", "ệ", "ở", "ữ"):
            if bytes(ft.getmask(ch)) == m_notdef:
                return False
        return True
    except ImportError:
        low = font_path.name.lower()
        return any(k in low for k in ("panton", "oswald", "montserrat", "inter", "quicksand", "bevietnam", "viet"))
    except Exception:
        return False


def cmd_inspect_catalog(_args: argparse.Namespace) -> None:
    emit_agent_live("catalog", 1, "AI Agent đang tra kho tài nguyên & template", "Fonts FULL_VN · Theme Packs · Pure CapCut", progress=0.12)
    ws = Path(__file__).resolve().parent.parent
    try:
        packs = load_all_theme_packs()
    except OSError:
        packs = list(STARTER_PACKS)
    pack_summary = [
        {
            "id": p.get("id"),
            "name": p.get("name"),
            "target_modes": p.get("target_modes"),
            "transitions": p.get("transitions"),
            "copywriting_vibe": p.get("copywriting_vibe"),
        }
        for p in packs
    ]

    # Curated asset library (prefer unified Documents/CAedit_Data/Style_Profiles, fallback to legacy Application Support)
    shared_lib = get_style_profiles_dir() / "caedit_asset_library.json"
    legacy_lib = Path.home() / "Library" / "Application Support" / "CAedit" / "Style_Profiles" / "caedit_asset_library.json"
    app_lib = shared_lib if shared_lib.is_file() else legacy_lib
    lib_items: Dict[str, List[str]] = {"text_template": [], "text_style": [], "sfx": [], "transition": [], "video_effect": []}
    if app_lib.is_file():
        try:
            ldata = json.loads(app_lib.read_text(encoding="utf-8"))
            for it in ldata.get("items") or []:
                if not it.get("enabled", True):
                    continue
                k = str(it.get("kind") or "")
                sub = str(it.get("subtype") or "")
                nm = str(it.get("name") or "")
                if k == "text" and sub in ("text_template", "text_style"):
                    lib_items[sub].append(nm)
                elif k in lib_items:
                    lib_items[k].append(nm)
        except Exception:
            pass

    # Verified FULL_VN cached CapCut fonts
    vn_fonts: List[Dict[str, str]] = []
    eff_dir = get_capcut_cache_effect_dir()
    if eff_dir.is_dir():
        try:
            from PIL import ImageFont  # type: ignore
        except Exception:
            ImageFont = None  # type: ignore
        seen_eids = set()
        for ext in ("*.ttf", "*.otf"):
            for fp in sorted(eff_dir.rglob(ext)):
                if "_tmp" in str(fp):
                    continue
                eid = fp.parent.parent.name
                if eid in seen_eids:
                    continue
                if _check_font_full_vn(fp):
                    seen_eids.add(eid)
                    fam = fp.stem
                    if ImageFont is not None:
                        try:
                            fn, st = ImageFont.truetype(str(fp), 24).getname()
                            fam = f"{fn} {st}".strip() if st and st.lower() != "regular" else fn
                        except Exception:
                            pass
                    vn_fonts.append({"name": fam, "effect_id": eid, "file": fp.name, "source": "capcut_cache"})

    # Also include installed User / System Fonts (Windows Fonts + macOS ~/Library/Fonts)
    sys_font_dirs: List[Path] = (
        [
            Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts",
            Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        ]
        if sys.platform == "win32"
        else [Path.home() / "Library" / "Fonts"]
    )
    try:
        from PIL import ImageFont  # type: ignore
    except Exception:
        ImageFont = None  # type: ignore
    seen_sys_fonts = set()
    for user_fonts_dir in sys_font_dirs:
        if not user_fonts_dir.is_dir():
            continue
        for ext in ("*.otf", "*.ttf"):
            for fp in sorted(user_fonts_dir.glob(ext)):
                low_stem = fp.stem.lower()
                # On Windows C:\Windows\Fonts has hundreds of system fonts; prioritize CAedit preferred fonts
                if sys.platform == "win32" and "windows\\fonts" in str(user_fonts_dir).lower():
                    if not any(k in low_stem for k in ("panton", "oswald", "montserrat", "inter", "quicksand")):
                        continue
                if low_stem in seen_sys_fonts:
                    continue
                if _check_font_full_vn(fp):
                    seen_sys_fonts.add(low_stem)
                    fam = fp.stem
                    if ImageFont is not None:
                        try:
                            fn, st = ImageFont.truetype(str(fp), 24).getname()
                            fam = f"{fn} {st}".strip() if st and st.lower() != "regular" else fn
                        except Exception:
                            pass
                    vn_fonts.append({"name": fam, "effect_id": "", "file": fp.name, "path": str(fp), "source": "system_font"})

    # Cached CapCut transitions & SFX catalog
    cat_path = ws / "Workspace" / "Shared_Assets" / "capcut_catalog.json"
    transitions: List[str] = []
    if cat_path.is_file():
        try:
            cd = json.loads(cat_path.read_text(encoding="utf-8"))
            raw_tr = cd.get("transitions") or {}
            if isinstance(raw_tr, dict):
                transitions = sorted(str(k) for k in raw_tr.keys() if k)
            elif isinstance(raw_tr, list):
                transitions = sorted(str(t.get("name") or "") for t in raw_tr if isinstance(t, dict) and t.get("name"))
        except Exception:
            pass

    out = {
        "caedit_data_dir": str(get_caedit_data_root()),
        "models_dir": str(get_models_dir()),
        "luts_dir": str(get_luts_dir()),
        "fonts_dir": str(get_fonts_dir()),
        "skills_dir": str(get_skills_dir()),
        "hyperframes_enabled": False,
        "hyperframes_notice": "HyperFrames tạm gỡ để tối ưu và sẽ phát hành lại ở bản sau. Chỉ sử dụng hiệu ứng CapCut thuần.",
        "preferred_fonts": ["iCiel Panton Black", "iCiel Panton Black Italic", "iCiel Panton Light", "Oswald-Bold", "Oswald-SemiBold"],
        "preferred_sfx": ["pop", "ding", "cutlin", "swish", "transition_sfx", "camera_shutter", "ui_hint", "ui_prompt", "wrong", "wrong_soft"],
        "theme_packs": pack_summary,
        "curated_assets": lib_items,
        "verified_full_vn_fonts": vn_fonts,
        "cached_capcut_transitions": transitions,
        "auto_pullable_pro_transitions": [
            "film_blur", "film_flash", "lumin_flash", "zoom_switch", "glide_fade",
            "fast_swipe", "cluster_wipe", "color_wipe", "glitch_shift", "subtle_shake",
            "spin_shift", "film_flare", "pull_in", "mix", "black_fade",
        ],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_extract_frame(args: argparse.Namespace) -> None:
    ffmpeg_bin = find_binary("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    vid = Path(args.video)
    out_png = Path(args.out)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if not vid.is_file():
        print(f"[ERROR] Video not found: {vid}", file=sys.stderr)
        sys.exit(1)

    cmd = [
        ffmpeg_bin, "-y", "-v", "error",
        "-ss", f"{max(0.0, float(args.sec)):.3f}",
        "-i", str(vid),
        "-frames:v", "1",
        "-vf", "scale='min(1280,iw)':-2",
        str(out_png),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0 or not out_png.is_file():
        print(f"[ERROR] FFmpeg extract failed: {proc.stderr.decode(errors='ignore')}", file=sys.stderr)
        sys.exit(2)

    if args.grid:
        try:
            from PIL import Image, ImageDraw  # type: ignore
            im = Image.open(out_png).convert("RGBA")
            w, h = im.size
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov, "RGBA")
            cyan = (0, 229, 255, 130)
            label_bg = (0, 0, 0, 170)
            # Draw CapCut Y lines (+0.6, 0.0, -0.6) and X lines (-0.6, 0.0, +0.6)
            for y_val in (0.6, 0.0, -0.6):
                py = int(round(h * (0.5 - y_val * 0.5)))
                dr.line([(0, py), (w, py)], fill=cyan, width=2)
                dr.rectangle([6, max(4, py - 14), 76, py + 4], fill=label_bg)
                dr.text((10, max(5, py - 13)), f"y={y_val:+.1f}", fill=(0, 229, 255, 255))
            for x_val in (-0.6, 0.0, 0.6):
                px = int(round(w * (0.5 + x_val * 0.5)))
                dr.line([(px, 0), (px, h)], fill=cyan, width=2)
                dr.rectangle([max(4, px - 28), 6, min(w - 4, px + 34), 24], fill=label_bg)
                dr.text((max(8, px - 24), 8), f"x={x_val:+.1f}", fill=(0, 229, 255, 255))
            combined = Image.alpha_composite(im, ov).convert("RGB")
            combined.save(out_png)
        except Exception as exc:
            print(f"[WARN] Grid overlay skipped: {exc}", file=sys.stderr)

    print(f"[OK] Extracted frame -> {out_png}")
    emit_agent_live(
        "inspect_frame",
        2,
        f"AI Agent đang soi bố cục khung hình ({vid.name} @ {float(args.sec):.1f}s)",
        "Đo khoảng trống X/Y né mặt & sản phẩm",
        progress=0.35,
        preview_image=str(out_png),
    )


def cmd_render_hyperframe(args: argparse.Namespace) -> None:
    html_src = Path(args.html)
    out_mov = Path(args.out)
    emit_agent_live(
        "hyperframes",
        3,
        f"AI Agent đang vẽ đồ họa HyperFrames ({out_mov.stem})",
        "Biên dịch ProRes 4444 nền trong suốt...",
        progress=0.55,
    )
    res = render_hyperframes_mov(
        html_source=html_src,
        out_mov=out_mov,
        fps=int(args.fps),
        progress_cb=lambda m: print(f"[HyperFrames] {m}", file=sys.stderr),
    )
    if res is None or not res.is_file():
        print("[ERROR] HyperFrames render failed.", file=sys.stderr)
        sys.exit(2)

    ffprobe_bin = find_binary("ffprobe") or "/opt/homebrew/bin/ffprobe"
    ffmpeg_bin = find_binary("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    probe_out = subprocess.check_output(
        [ffprobe_bin, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,pix_fmt,width,height,duration",
         "-of", "json", str(res)],
        text=True,
    )
    info = (json.loads(probe_out).get("streams") or [{}])[0]
    dur_s = float(info.get("duration") or 2.0)

    preview_path: Optional[Path] = None
    if args.preview_png:
        preview_path = Path(args.preview_png)
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        sample_t = round(dur_s * float(args.preview_ratio), 3)
        ov_png = preview_path.parent / f"._ov_{preview_path.name}"
        subprocess.run(
            [ffmpeg_bin, "-y", "-v", "error", "-ss", str(sample_t), "-i", str(res), "-frames:v", "1", str(ov_png)],
            check=False,
        )
        if ov_png.is_file():
            try:
                from PIL import Image  # type: ignore
                ov_im = Image.open(ov_png).convert("RGBA")
                if args.bg_video and Path(args.bg_video).is_file():
                    bg_png = preview_path.parent / f"._bg_{preview_path.name}"
                    subprocess.run(
                        [ffmpeg_bin, "-y", "-v", "error", "-ss", f"{float(args.bg_sec):.3f}",
                         "-i", str(args.bg_video), "-frames:v", "1", str(bg_png)],
                        check=False,
                    )
                    if bg_png.is_file():
                        bg_im = Image.open(bg_png).convert("RGBA").resize(ov_im.size, Image.Resampling.LANCZOS)
                        bg_png.unlink(missing_ok=True)
                    else:
                        bg_im = Image.new("RGBA", ov_im.size, (18, 22, 30, 255))
                else:
                    # Subtle dark studio grid background to inspect transparency cleanly
                    bg_im = Image.new("RGBA", ov_im.size, (22, 26, 34, 255))
                comp = Image.alpha_composite(bg_im, ov_im).convert("RGB")
                comp.thumbnail((1280, 1280))
                comp.save(preview_path, quality=92)
                ov_png.unlink(missing_ok=True)
            except Exception as exc:
                print(f"[WARN] Preview composite failed: {exc}", file=sys.stderr)

    result_obj = {
        "ok": True,
        "mov_path": str(res),
        "codec": info.get("codec_name"),
        "pix_fmt": info.get("pix_fmt"),
        "width": info.get("width"),
        "height": info.get("height"),
        "duration_s": round(dur_s, 2),
        "has_alpha": "a" in str(info.get("pix_fmt") or ""),
        "preview_png": str(preview_path) if (preview_path and preview_path.is_file()) else None,
    }
    print(json.dumps(result_obj, ensure_ascii=False, indent=2))
    emit_agent_live(
        "hyperframes",
        3,
        f"Đã render xong HyperFrames ({out_mov.stem})",
        f"{info.get('width')}x{info.get('height')} · {round(dur_s, 1)}s ProRes 4444",
        progress=0.68,
        preview_image=str(preview_path) if (preview_path and preview_path.is_file()) else "",
    )


def cmd_list_templates(args: argparse.Namespace) -> None:
    items = list_templates(
        aspect=args.aspect or "",
        tag=args.tag or "",
        category=args.category or "",
        query=args.query or "",
    )
    if not args.verbose:
        items = [
            {
                "id": t.get("id"),
                "name": t.get("name"),
                "aspect": t.get("aspect"),
                "size": f"{t.get('width')}x{t.get('height')}",
                "default_duration": t.get("default_duration"),
                "category": t.get("category"),
                "tags": t.get("tags"),
                "when_to_use": t.get("when_to_use"),
                "variables": list((t.get("variables") or {}).keys()),
            }
            for t in items
        ]
    print(json.dumps({"count": len(items), "templates": items}, ensure_ascii=False, indent=2))


def cmd_use_template(args: argparse.Namespace) -> None:
    variables: Dict[str, Any] = {}
    if args.vars_file:
        variables.update(json.loads(Path(args.vars_file).read_text(encoding="utf-8")))
    if args.vars:
        variables.update(json.loads(args.vars))

    work_dir = Path(args.work_dir)
    out_html = instantiate_template(args.id, variables, work_dir)
    meta = get_template_meta(args.id) or {}

    if args.out:
        render_ns = argparse.Namespace(
            html=str(work_dir),
            out=args.out,
            fps=args.fps,
            bg_video=args.bg_video,
            bg_sec=args.bg_sec,
            preview_png=args.preview_png,
            preview_ratio=args.preview_ratio,
        )
        cmd_render_hyperframe(render_ns)
        return

    print(json.dumps({
        "ok": True,
        "template_id": args.id,
        "aspect": meta.get("aspect"),
        "width": meta.get("width"),
        "height": meta.get("height"),
        "work_dir": str(work_dir),
        "html_path": str(out_html),
    }, ensure_ascii=False, indent=2))


def cmd_qc_draft(args: argparse.Namespace) -> None:
    draft_dir = Path(args.draft)
    di_path = draft_dir / "draft_info.json"
    if not di_path.is_file():
        print(f"[ERROR] draft_info.json not found in {draft_dir}", file=sys.stderr)
        sys.exit(1)
    d = json.loads(di_path.read_text(encoding="utf-8"))
    mats = d.get("materials") or {}
    v_by_id = {v["id"]: v for v in mats.get("videos") or []}
    tx_by_id = {t["id"]: t for t in mats.get("texts") or []}
    tt_by_id = {t["id"]: t for t in mats.get("text_templates") or []}
    tr_by_id = {t["id"]: t for t in mats.get("transitions") or []}

    analysis_by_name: Dict[str, Dict[str, Any]] = {}
    if args.analysis and Path(args.analysis).is_file():
        ad = json.loads(Path(args.analysis).read_text(encoding="utf-8"))
        for cl in ad.get("clips") or []:
            fp = cl.get("file_path") or (cl.get("metadata") or {}).get("path") or ""
            if fp:
                analysis_by_name[Path(fp).name] = cl

    warnings: List[str] = []
    aroll_count = 0
    broll_count = 0
    motion_count = 0
    text_count = 0
    transition_count = 0

    aroll_windows: List[tuple] = []
    aroll_trans_cuts: List[tuple] = []
    broll_windows: List[tuple] = []
    video_end_s = 0.0

    for ti, tr in enumerate(d.get("tracks") or []):
        ttype = tr.get("type")
        segs = tr.get("segments") or []
        if ttype == "video":
            if ti == 0:
                aroll_count = len(segs)
                for si, seg in enumerate(segs):
                    v = v_by_id.get(seg.get("material_id"), {})
                    fn = Path(str(v.get("path") or "")).name
                    st = seg.get("source_timerange") or {}
                    tt = seg.get("target_timerange") or {}
                    tl0 = int(tt.get("start", 0)) / 1e6
                    tl1 = (int(tt.get("start", 0)) + int(tt.get("duration", 0))) / 1e6
                    video_end_s = max(video_end_s, tl1)
                    aroll_windows.append((tl0, tl1, fn))
                    in_ms = int(st.get("start", 0)) // 1000
                    out_ms = (int(st.get("start", 0)) + int(st.get("duration", 0))) // 1000
                    if (tl1 - tl0) < 0.95:
                        warnings.append(f"A-Roll[{si}] {fn}: đoạn quá ngắn ({tl1-tl0:.2f}s) dễ nghe bị cụt nhịp")
                    for r in seg.get("extra_material_refs") or []:
                        if r in tr_by_id:
                            transition_count += 1
                            aroll_trans_cuts.append((tl1, tr_by_id[r].get("name", "transition"), si))
                    cl = analysis_by_name.get(fn)
                    if cl:
                        for sp in cl.get("speech_segments") or []:
                            if str(sp.get("take_status") or "KEEP").upper() == "DROP_BAD_TAKE":
                                continue
                            s0, s1 = int(sp["start_ms"]), int(sp["end_ms"])
                            if s1 > in_ms and s0 < out_ms:
                                if s0 < in_ms - 180:
                                    for w in sp.get("words") or []:
                                        if isinstance(w, (list, tuple)) and len(w) >= 3 and int(w[0]) + 40 < in_ms < int(w[1]) - 40:
                                            warnings.append(f"A-Roll[{si}] {fn}: in_ms={in_ms} cắt ngang từ '{w[2]}' ({w[0]}..{w[1]})")
                                if s1 > out_ms + 180:
                                    for w in sp.get("words") or []:
                                        if isinstance(w, (list, tuple)) and len(w) >= 3 and int(w[0]) + 40 < out_ms < int(w[1]) - 40:
                                            warnings.append(f"A-Roll[{si}] {fn}: out_ms={out_ms} cắt ngang từ '{w[2]}' ({w[0]}..{w[1]})")
            else:
                for seg in segs:
                    v = v_by_id.get(seg.get("material_id"), {})
                    vp = Path(str(v.get("path") or ""))
                    tt = seg.get("target_timerange") or {}
                    b0 = int(tt.get("start", 0)) / 1e6
                    b1 = (int(tt.get("start", 0)) + int(tt.get("duration", 0))) / 1e6
                    video_end_s = max(video_end_s, b1)
                    if vp.suffix.lower() in (".mov", ".webm") and ("motion_" in vp.name or "hf_" in vp.name or "hyperframe" in str(vp).lower()):
                        motion_count += 1
                        if not vp.is_file():
                            warnings.append(f"Motion overlay missing on disk: {vp}")
                    else:
                        broll_count += 1
                        broll_windows.append((b0, b1, vp.name))
        elif ttype == "text":
            for seg in segs:
                text_count += 1
                tt_tr = seg.get("target_timerange") or {}
                t0 = int(tt_tr.get("start", 0)) / 1e6
                t1 = (int(tt_tr.get("start", 0)) + int(tt_tr.get("duration", 0))) / 1e6
                mid = seg.get("material_id")
                label_txt = ""
                if mid in tt_by_id:
                    tt = tt_by_id[mid]
                    r0 = (tt.get("text_info_resources") or [{}])[0]
                    tm_c = tx_by_id.get(r0.get("text_material_id"), {})
                    label_txt = json.loads(tm_c.get("content", "{}")).get("text", "")
                    if tt.get("effect_id") == "7535788909922405693":
                        nt = tt.get("non_text_info_resources") or []
                        if len(nt) >= 3:
                            ow1 = float(nt[1].get("attach_info", {}).get("original_size_width") or 0)
                            pts1 = nt[1].get("shape_param", {}).get("points") or []
                            if len(pts1) >= 4 and abs((pts1[2] - pts1[0]) - ow1) > 4.0:
                                warnings.append(f"Title Here shape_param.points mismatch ({pts1[2]-pts1[0]:.1f} vs {ow1:.1f})")
                elif mid in tx_by_id:
                    tm = tx_by_id[mid]
                    label_txt = json.loads(tm.get("content", "{}")).get("text", "")
                    fp = str(tm.get("font_path") or "")
                    if fp and Path(fp).is_file() and not _check_font_full_vn(Path(fp)):
                        warnings.append(f"Text '{label_txt}' dùng font lỗi dấu tiếng Việt: {Path(fp).name}")
                if video_end_s > 0 and t1 > video_end_s + 0.12:
                    warnings.append(f"Text '{label_txt}' ({t0:.2f}..{t1:.2f}s) vượt quá khung hình video cuối ({video_end_s:.2f}s -> màn đen!)")
                for t_cut, tr_name, _ in aroll_trans_cuts:
                    if t0 < t_cut - 0.15 and t1 > t_cut + 0.25:
                        warnings.append(f"Text '{label_txt}' ({t0:.2f}..{t1:.2f}s) tràn qua điểm chuyển cảnh '{tr_name}' @ {t_cut:.2f}s")

    # Flag hidden A-Roll transitions under B-Roll so the Director decides intentionally (either remove hidden transition+SFX or adjust B-Roll!)
    for t_cut, tr_name, a_idx in aroll_trans_cuts:
        for b0, b1, bname in broll_windows:
            if b0 <= t_cut + 0.35 and b1 >= t_cut - 0.35:
                warnings.append(
                    f"B-Roll {bname} ({b0:.2f}..{b1:.2f}s) đang phủ lên điểm chuyển cảnh '{tr_name}' của A-Roll[{a_idx}] @ {t_cut:.2f}s "
                    f"-> Đạo diễn tự chọn: bỏ transition/SFX bị che dưới A-Roll (giữ B-Roll phủ mạch) HOẶC dịch B-Roll nếu muốn thấy chuyển cảnh."
                )

    report = {
        "draft_name": draft_dir.name,
        "duration_s": round(float(d.get("duration") or 0) / 1e6, 2),
        "canvas": d.get("canvas_config"),
        "counts": {
            "a_roll": aroll_count,
            "b_roll": broll_count,
            "motion_overlays": motion_count,
            "texts": text_count,
            "transitions": transition_count,
        },
        "warnings": warnings,
        "qc_passed": len(warnings) == 0,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    qc_ok = len(warnings) == 0
    emit_agent_live(
        "done" if qc_ok else "qc",
        5,
        f"AI Agent hoàn tất & QC {'ĐẠT 100% ✓' if qc_ok else f'cần tinh chỉnh ({len(warnings)} lưu ý)'}",
        f"{draft_dir.name} · {report['duration_s']}s · {text_count} text · {motion_count} motion",
        active=not qc_ok,
        progress=1.0 if qc_ok else 0.92,
        project_name=draft_dir.name,
        qc_passed=qc_ok,
    )


def cmd_archive_chapters(args: argparse.Namespace) -> None:
    analysis_path = Path(args.analysis)
    if not analysis_path.is_file():
        print(json.dumps({"ok": False, "error": f"Analysis file not found: {analysis_path}"}, ensure_ascii=False))
        sys.exit(1)
    data = json.loads(analysis_path.read_text(encoding="utf-8"))
    emit_agent_live(
        "archive_chapters",
        2,
        "AI Agent đang đọc danh sách Chương VO",
        f"{len(data.get('vo_chapters') or [])} chương · {len(data.get('folder_summaries') or [])} thư mục",
        progress=0.25,
    )
    out = {
        "ok": True,
        "archive_mode": bool(data.get("archive_mode")),
        "archive_stats": data.get("archive_stats") or {},
        "vo_chapters": [
            {
                "chapter_id": c.get("chapter_id"),
                "source_file": c.get("source_file"),
                "start_ms": c.get("start_ms"),
                "end_ms": c.get("end_ms"),
                "duration_sec": c.get("duration_sec"),
                "word_count": c.get("word_count"),
                "keywords": c.get("keywords") or [],
                "suggested_folders": c.get("suggested_folders") or [],
                "preview_text": c.get("preview_text") or "",
            }
            for c in (data.get("vo_chapters") or [])
        ],
        "folder_count": len(data.get("folder_summaries") or []),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_search_archive(args: argparse.Namespace) -> None:
    from archive_indexer import search_archive_clips
    folders = [x.strip() for x in (args.folders or "").split(",") if x.strip()]
    res = search_archive_clips(
        analysis_path=Path(args.analysis),
        query=args.query or "",
        folder_filter=folders or None,
        top_k=max(5, int(args.top)),
    )
    emit_agent_live(
        "search_archive",
        2,
        "AI Agent đang lọc B-Roll từ kho Archive",
        f"'{(args.query or '')[:42]}' -> {res.get('matched_count', 0)} clip",
        progress=0.40,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_export_chapter_bundle(args: argparse.Namespace) -> None:
    from archive_indexer import build_chapter_bundle
    folders = [x.strip() for x in (args.folders or "").split(",") if x.strip()]
    res = build_chapter_bundle(
        analysis_path=Path(args.analysis),
        chapter_id=args.chapter,
        top_k=max(5, int(args.top)),
        extra_folders=folders or None,
    )
    sheets = res.get("relevant_contact_sheets") or []
    emit_agent_live(
        "chapter_bundle",
        3,
        f"AI Agent đang đóng gói chương {args.chapter}",
        f"{res.get('candidate_clip_count', 0)} clip ứng viên",
        progress=0.60,
        preview_image=str(sheets[0]) if sheets else "",
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_archive_overview(args: argparse.Namespace) -> None:
    """Level 0 Progressive Drill-Down: compact global overview of VO chapters + all event folders (low tokens)."""
    analysis_path = Path(args.analysis)
    if not analysis_path.is_file():
        print(json.dumps({"ok": False, "error": f"Analysis file not found: {analysis_path}"}, ensure_ascii=False))
        sys.exit(1)
    data = json.loads(analysis_path.read_text(encoding="utf-8"))
    vec_ready = (analysis_path.parent / "vector_index.npz").is_file()
    emit_agent_live(
        "archive_overview",
        2,
        "AI Agent đang đọc tổng quan kho & lập đề xuất tổng",
        f"{len(data.get('vo_chapters') or [])} chương VO · {len(data.get('folder_summaries') or [])} thư mục sự kiện",
        progress=0.22,
    )
    out = {
        "ok": True,
        "archive_mode": bool(data.get("archive_mode")),
        "vector_index_ready": vec_ready,
        "archive_stats": data.get("archive_stats") or {},
        "detected_log_profiles": data.get("detected_log_profiles") or [],
        "vo_chapters": [
            {
                "chapter_id": c.get("chapter_id"),
                "source_file": c.get("source_file"),
                "start_ms": c.get("start_ms"),
                "end_ms": c.get("end_ms"),
                "duration_sec": c.get("duration_sec"),
                "keywords": (c.get("keywords") or [])[:8],
                "suggested_folders": (c.get("suggested_folders") or [])[:5],
                "preview_text": str(c.get("preview_text") or "")[:220],
            }
            for c in (data.get("vo_chapters") or [])
        ],
        "event_folders": [
            {
                "folder_id": fs.get("folder_id"),
                "folder_name": fs.get("folder_name"),
                "folder_date": fs.get("folder_date") or fs.get("date_range") or "",
                "clip_count": fs.get("clip_count") or 0,
                "log_profiles": fs.get("log_profiles") or [],
                "sample_scene": (fs.get("sample_descriptions") or [""])[0][:110],
            }
            for fs in (data.get("folder_summaries") or [])
        ],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_vector_search(args: argparse.Namespace) -> None:
    """Level 1 Progressive Drill-Down: true multilingual semantic vector search over folders & clips."""
    from vector_store import vector_search_archive
    folders = [x.strip() for x in (args.folders or "").split(",") if x.strip()]
    emit_agent_live(
        "vector_search",
        2,
        "AI Agent đang tìm kiếm Vector đa ngôn ngữ",
        f"Query: '{(args.query or '')[:46]}'",
        progress=0.36,
    )
    res = vector_search_archive(
        analysis_path=Path(args.analysis),
        query=args.query or "",
        level=args.level,
        folder_filter=folders or None,
        top_k=max(3, int(args.top)),
    )
    sheets = res.get("contact_sheets") or []
    emit_agent_live(
        "vector_search",
        2,
        "AI Agent tìm Vector hoàn tất",
        f"'{(args.query or '')[:36]}' -> {res.get('matched_clip_count', len(res.get('matched_folders') or []))} kết quả",
        progress=0.42,
        preview_image=str(sheets[0]) if sheets else "",
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_inspect_folder_detail(args: argparse.Namespace) -> None:
    """Level 2 Progressive Drill-Down: inspect clips inside ONE specific event folder on demand."""
    from archive_indexer import inspect_folder_detail
    res = inspect_folder_detail(
        analysis_path=Path(args.analysis),
        folder_query=args.folder,
        limit=max(5, int(args.limit)),
    )
    sheets = res.get("contact_sheets") or []
    emit_agent_live(
        "folder_detail",
        3,
        f"AI Agent đang soi thư mục: {res.get('folder_name') or args.folder}",
        f"{res.get('returned_clips', 0)}/{res.get('total_clips_in_folder', 0)} clips",
        progress=0.52,
        preview_image=str(sheets[0]) if sheets else "",
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_merge_plans(args: argparse.Namespace) -> None:
    from archive_indexer import merge_chapter_plans
    res = merge_chapter_plans(
        plan_paths=[Path(p) for p in args.plans],
        out_path=Path(args.out),
        project_name=args.project_name or "",
    )
    emit_agent_live(
        "merge_plans",
        4,
        f"AI Agent đã gộp {res.get('chapters_merged', len(args.plans))} chương thành Master Plan",
        f"{res.get('total_duration_sec', 0)}s · {res.get('a_roll_count', 0)} A-Roll · {res.get('b_roll_count', 0)} B-Roll",
        progress=0.78,
        project_name=args.project_name or "",
        plan_path=str(args.out),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_agent_status(args: argparse.Namespace) -> None:
    """Explicit lightweight status heartbeat so AI Agent can report chapter/planning progress live to CAedit UI."""
    emit_agent_live(
        args.stage,
        int(args.step),
        args.title,
        args.detail or "",
        active=(not bool(args.done)),
        progress=float(args.progress),
        project_name=args.project_name or "",
        plan_path=args.plan_path or "",
    )
    print(json.dumps({"ok": True, "stage": args.stage, "progress": float(args.progress)}, ensure_ascii=False))


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="CAedit Agent Director Toolkit CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("inspect-catalog", help="List verified Theme Packs, Templates, FULL_VN Fonts, Transitions & SFX")

    p_fr = sub.add_parser("extract-frame", help="Extract crisp video frame with CapCut X/Y coordinate grid")
    p_fr.add_argument("--video", required=True)
    p_fr.add_argument("--sec", type=float, required=True)
    p_fr.add_argument("--out", required=True)
    p_fr.add_argument("--no-grid", dest="grid", action="store_false", default=True)

    p_ac = sub.add_parser("archive-chapters", help="List auto-split VO chapters & matching event folders for Large Archives")
    p_ac.add_argument("--analysis", required=True)

    p_ao = sub.add_parser("archive-overview", help="Level 0: Compact global overview (VO chapters + all event folders) for AI Agent global proposal")
    p_ao.add_argument("--analysis", required=True)

    p_vs = sub.add_parser("vector-search", help="Level 1: Multilingual semantic vector search across folders & clips")
    p_vs.add_argument("--analysis", required=True)
    p_vs.add_argument("--query", required=True)
    p_vs.add_argument("--folders", default="", help="Optional comma-separated event folder names/IDs to restrict search")
    p_vs.add_argument("--level", choices=["both", "folders", "clips"], default="both")
    p_vs.add_argument("--top", type=int, default=25)

    p_fd = sub.add_parser("inspect-folder-detail", help="Level 2: On-demand detailed clip breakdown for ONE relevant event folder")
    p_fd.add_argument("--analysis", required=True)
    p_fd.add_argument("--folder", required=True, help="Event folder ID or name")
    p_fd.add_argument("--limit", type=int, default=60)

    p_sa = sub.add_parser("search-archive", help="Retrieve Top-K matching B-Roll clips from 100+ indexed event folders")
    p_sa.add_argument("--analysis", required=True)
    p_sa.add_argument("--query", default="")
    p_sa.add_argument("--folders", default="", help="Optional comma-separated event folder names to restrict search")
    p_sa.add_argument("--top", type=int, default=35)

    p_eb = sub.add_parser("export-chapter-bundle", help="Export compact cluster JSON + contact sheets for one VO chapter")
    p_eb.add_argument("--analysis", required=True)
    p_eb.add_argument("--chapter", required=True, help="Chapter ID (e.g. ch_01)")
    p_eb.add_argument("--folders", default="")
    p_eb.add_argument("--top", type=int, default=35)

    p_mp = sub.add_parser("merge-plans", help="Merge multiple chapter director plan JSONs into one master CapCut plan")
    p_mp.add_argument("--plans", nargs="+", required=True)
    p_mp.add_argument("--out", required=True)
    p_mp.add_argument("--project-name", default="")

    p_st = sub.add_parser("agent-status", help="Push live chapter/planning progress & log heartbeat to CAedit HUD")
    p_st.add_argument("--stage", default="planning")
    p_st.add_argument("--step", type=int, default=3)
    p_st.add_argument("--progress", type=float, default=0.5)
    p_st.add_argument("--title", required=True)
    p_st.add_argument("--detail", default="")
    p_st.add_argument("--project-name", default="")
    p_st.add_argument("--plan-path", default="")
    p_st.add_argument("--done", action="store_true")

    p_hf = sub.add_parser("render-hyperframe", help="Compile HyperFrames HTML -> transparent ProRes 4444 .mov + visual QC composite PNG")
    p_hf.add_argument("--html", required=True, help="HyperFrames composition folder or .html file")
    p_hf.add_argument("--out", required=True, help="Output transparent ProRes 4444 .mov path")
    p_hf.add_argument("--fps", type=int, default=30)
    p_hf.add_argument("--bg-video", default="", help="Optional video clip to composite preview PNG over")
    p_hf.add_argument("--bg-sec", type=float, default=0.0, help="Timestamp in --bg-video for preview frame")
    p_hf.add_argument("--preview-png", default="", help="Output Visual QC composite PNG path")
    p_hf.add_argument("--preview-ratio", type=float, default=0.45, help="Fraction of motion duration to snapshot (default 0.45)")

    p_lt = sub.add_parser("list-templates", help="Search & list tagged HyperFrames motion graphic templates")
    p_lt.add_argument("--aspect", default="", help="Filter by aspect ratio (16:9 or 9:16)")
    p_lt.add_argument("--tag", default="", help="Filter by tag (e.g. audio_test, benchmark, spec, callout, tiktok, youtube)")
    p_lt.add_argument("--category", default="", help="Filter by category (chapter, specs, callout, audio_test, comparison, benchmark, verdict, hook)")
    p_lt.add_argument("--query", default="", help="Free-text search across names, tags, and descriptions")
    p_lt.add_argument("--verbose", action="store_true", help="Include full variable schemas and defaults")

    p_ut = sub.add_parser("use-template", help="Instantiate a tagged HyperFrames template (and optionally compile to ProRes 4444 .mov)")
    p_ut.add_argument("--id", required=True, help="Template ID from list-templates (e.g. vv_yt_spec_sidebar)")
    p_ut.add_argument("--vars", default="", help="JSON object string of template variables")
    p_ut.add_argument("--vars-file", default="", help="Optional JSON file path of template variables")
    p_ut.add_argument("--work-dir", required=True, help="Directory to write instantiated index.html + gsap.min.js")
    p_ut.add_argument("--out", default="", help="Optional output ProRes 4444 .mov path (triggers immediate render)")
    p_ut.add_argument("--fps", type=int, default=30)
    p_ut.add_argument("--bg-video", default="", help="Optional video clip to composite preview PNG over")
    p_ut.add_argument("--bg-sec", type=float, default=0.0, help="Timestamp in --bg-video for preview frame")
    p_ut.add_argument("--preview-png", default="", help="Output Visual QC composite PNG path")
    p_ut.add_argument("--preview-ratio", type=float, default=0.45)

    p_qc = sub.add_parser("qc-draft", help="Audit exported CapCut draft_info.json against analysis_*.json")
    p_qc.add_argument("--draft", required=True)
    p_qc.add_argument("--analysis", default="")

    args = parser.parse_args()
    if args.cmd == "inspect-catalog":
        cmd_inspect_catalog(args)
    elif args.cmd == "extract-frame":
        cmd_extract_frame(args)
    elif args.cmd == "archive-chapters":
        cmd_archive_chapters(args)
    elif args.cmd == "archive-overview":
        cmd_archive_overview(args)
    elif args.cmd == "vector-search":
        cmd_vector_search(args)
    elif args.cmd == "inspect-folder-detail":
        cmd_inspect_folder_detail(args)
    elif args.cmd == "search-archive":
        cmd_search_archive(args)
    elif args.cmd == "export-chapter-bundle":
        cmd_export_chapter_bundle(args)
    elif args.cmd == "merge-plans":
        cmd_merge_plans(args)
    elif args.cmd == "agent-status":
        cmd_agent_status(args)
    elif args.cmd == "render-hyperframe":
        cmd_render_hyperframe(args)
    elif args.cmd == "list-templates":
        cmd_list_templates(args)
    elif args.cmd == "use-template":
        cmd_use_template(args)
    elif args.cmd == "qc-draft":
        cmd_qc_draft(args)


if __name__ == "__main__":
    main()
