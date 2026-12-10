"""
motion_renderer.py - Local Mini-HyperFrames Motion Graphics Overlay Renderer (In-Memory RGBA Pipe -> ProRes 4444 Alpha .mov)
Zero temp frame files on SSD: renders 2x supersampled vector/glassmorphism motion cards in RAM via Pillow
and pipes raw RGBA frames straight to FFmpeg `prores_ks` (yuva444p10le) for native CapCut Track Overlay!
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont  # type: ignore
except ImportError:
    Image = None  # type: ignore
    ImageDraw = None  # type: ignore
    ImageFilter = None  # type: ignore
    ImageFont = None  # type: ignore

from media_inspector import find_binary


# ---------------------------------------------------------------------------
# Easing curves (GSAP-inspired spring / cubic curves)
# ---------------------------------------------------------------------------

def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _ease_out_cubic(t: float) -> float:
    t = _clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def _ease_out_back(t: float, s: float = 1.55) -> float:
    t = _clamp01(t)
    return 1.0 + (s + 1.0) * ((t - 1.0) ** 3) + s * ((t - 1.0) ** 2)


def _ease_in_cubic(t: float) -> float:
    t = _clamp01(t)
    return t ** 3


# ---------------------------------------------------------------------------
# Vietnamese-safe Cross-Platform Font Loader (macOS + Windows)
# ---------------------------------------------------------------------------
from platform_compat import get_system_font_candidates

_FONT_CANDIDATES_BOLD = get_system_font_candidates(bold=True)
_FONT_CANDIDATES_REG = get_system_font_candidates(bold=False)

_FONT_CACHE: Dict[Tuple[bool, int], Any] = {}


def _get_font(size: int, bold: bool = True) -> Any:
    key = (bold, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REG
    for path in candidates:
        if Path(path).exists():
            try:
                f = ImageFont.truetype(path, size=size)
                _FONT_CACHE[key] = f
                return f
            except Exception:
                continue
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _parse_hex_rgba(hex_str: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    s = (hex_str or "#38BDF8").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha)
        except Exception:
            pass
    return (56, 189, 248, alpha)


def _wrap_text(draw: Any, text: str, font: Any, max_w: int, max_lines: int = 2) -> List[str]:
    words = (text or "").strip().split()
    if not words:
        return []
    lines: List[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = cur + " " + w
        if draw.textlength(cand, font=font) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines - 1:
                break
    remaining_idx = sum(len(l.split()) for l in lines)
    tail = " ".join(words[remaining_idx:])
    if tail:
        lines.append(tail)
    return lines[:max_lines]


def _draw_glass_card(
    img: Any,
    box: Tuple[int, int, int, int],
    radius: int,
    fill_rgba: Tuple[int, int, int, int],
    border_rgba: Tuple[int, int, int, int],
    border_w: int = 3,
    alpha_mul: float = 1.0,
) -> None:
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0 or alpha_mul <= 0.01:
        return
    draw = ImageDraw.Draw(img, "RGBA")
    f_col = (fill_rgba[0], fill_rgba[1], fill_rgba[2], int(fill_rgba[3] * alpha_mul))
    b_col = (border_rgba[0], border_rgba[1], border_rgba[2], int(border_rgba[3] * alpha_mul))
    # Subtle drop shadow
    sh_pad = 10
    draw.rounded_rectangle(
        [x0 + 4, y0 + 10, x1 + 4, y1 + 10],
        radius=radius + 2,
        fill=(0, 0, 0, int(95 * alpha_mul)),
    )
    draw.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=radius,
        fill=f_col,
        outline=b_col,
        width=border_w,
    )
    # Top glass specular highlight
    draw.line(
        [(x0 + radius, y0 + border_w), (x1 - radius, y0 + border_w)],
        fill=(255, 255, 255, int(90 * alpha_mul)),
        width=max(2, border_w - 1),
    )


# ---------------------------------------------------------------------------
# Frame Renderer for 6 Motion Archetypes
# ---------------------------------------------------------------------------

def _render_frame(
    spec: Dict[str, Any],
    t_sec: float,
    dur_sec: float,
    width: int,
    height: int,
) -> Any:
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, "RGBA")

    template = str(spec.get("template") or "spec_card").lower().strip()
    title = str(spec.get("title") or "").strip()
    subtitle = str(spec.get("subtitle") or "").strip()
    items = spec.get("items") or []
    accent = _parse_hex_rgba(str(spec.get("accent_color") or "#38BDF8"), 255)
    y_norm = float(spec.get("y_pos", 0.55) if spec.get("y_pos") is not None else 0.55)
    # Convert CapCut y_pos (+1 top, -1 bottom) -> pixel center Y
    center_y = int(round(height * (0.5 - y_norm * 0.44)))
    center_y = max(int(height * 0.16), min(int(height * 0.84), center_y))

    in_dur = min(0.45, dur_sec * 0.25)
    out_dur = min(0.32, dur_sec * 0.20)
    p_in = _ease_out_back(t_sec / max(0.05, in_dur))
    p_in_smooth = _ease_out_cubic(t_sec / max(0.05, in_dur))
    if t_sec > dur_sec - out_dur:
        p_out = 1.0 - _ease_in_cubic((t_sec - (dur_sec - out_dur)) / max(0.05, out_dur))
    else:
        p_out = 1.0
    alpha = _clamp01(p_in_smooth * p_out)
    if alpha <= 0.01:
        return img

    is_portrait = height > width
    card_w = int(width * (0.86 if is_portrait else 0.46))
    cx = width // 2
    slide_y = int((1.0 - p_in) * 48)

    if template == "vs_compare":
        # Two side-by-side glass cards sliding in from left & right + bouncing VS badge
        left_title = str(spec.get("left_title") or (items[0].get("label") if items and isinstance(items[0], dict) else "Option A"))
        right_title = str(spec.get("right_title") or (items[1].get("label") if len(items) > 1 and isinstance(items[1], dict) else "Option B"))
        left_sub = str(spec.get("left_subtitle") or (items[0].get("value") if items and isinstance(items[0], dict) else ""))
        right_sub = str(spec.get("right_subtitle") or (items[1].get("value") if len(items) > 1 and isinstance(items[1], dict) else ""))

        half_w = (card_w - 28) // 2
        card_h = 210 if is_portrait else 185
        y0 = center_y - card_h // 2
        y1 = y0 + card_h
        dx = int((1.0 - p_in) * 90)

        # Left card
        lx0 = cx - 14 - half_w - dx
        lx1 = cx - 14 - dx
        _draw_glass_card(img, (lx0, y0, lx1, y1), 26, (18, 22, 34, 225), accent, 3, alpha)
        # Right card
        rx0 = cx + 14 + dx
        rx1 = cx + 14 + half_w + dx
        accent_r = (251, 146, 60, 255)
        _draw_glass_card(img, (rx0, y0, rx1, y1), 26, (28, 20, 24, 225), accent_r, 3, alpha)

        f_title = _get_font(36 if is_portrait else 32, bold=True)
        f_sub = _get_font(25 if is_portrait else 22, bold=False)

        for bx0, bx1, bt, bs, col in [
            (lx0, lx1, left_title, left_sub, accent),
            (rx0, rx1, right_title, right_sub, accent_r),
        ]:
            bcx = (bx0 + bx1) // 2
            t_lines = _wrap_text(draw, bt, f_title, half_w - 32, 2)
            ty = y0 + 34
            for ln in t_lines:
                tw = draw.textlength(ln, font=f_title)
                draw.text((bcx - tw / 2, ty), ln, font=f_title, fill=(255, 255, 255, int(255 * alpha)))
                ty += 42
            if bs:
                s_lines = _wrap_text(draw, bs, f_sub, half_w - 32, 2)
                sy = ty + 8
                for ln in s_lines:
                    sw = draw.textlength(ln, font=f_sub)
                    draw.text((bcx - sw / 2, sy), ln, font=f_sub, fill=(col[0], col[1], col[2], int(235 * alpha)))
                    sy += 30

        # Center VS badge
        vs_scale = _ease_out_back(max(0.0, (t_sec - 0.12) / 0.35))
        r_vs = int(38 * max(0.05, vs_scale))
        if r_vs > 4:
            draw.ellipse([cx - r_vs, center_y - r_vs, cx + r_vs, center_y + r_vs], fill=(245, 158, 11, int(255 * alpha)), outline=(255, 255, 255, int(230 * alpha)), width=3)
            f_vs = _get_font(max(16, int(30 * vs_scale)), bold=True)
            vw = draw.textlength("VS", font=f_vs)
            draw.text((cx - vw / 2, center_y - int(18 * vs_scale)), "VS", font=f_vs, fill=(15, 18, 28, int(255 * alpha)))

    elif template == "metric_bar":
        # Animated progress bars + counting numbers
        bar_items = items[:3] if items else [{"label": title or "Chỉ số", "value": "85%", "pct": 85}]
        card_h = 105 + len(bar_items) * 76
        x0 = cx - card_w // 2
        x1 = cx + card_w // 2
        y0 = center_y - card_h // 2 + slide_y
        y1 = y0 + card_h
        _draw_glass_card(img, (x0, y0, x1, y1), 28, (16, 20, 30, 228), (255, 255, 255, 65), 2, alpha)

        f_hdr = _get_font(34, bold=True)
        f_lbl = _get_font(26, bold=True)
        f_val = _get_font(26, bold=True)
        if title:
            draw.text((x0 + 34, y0 + 26), title.upper(), font=f_hdr, fill=(accent[0], accent[1], accent[2], int(255 * alpha)))

        ry = y0 + 84
        bar_full_w = card_w - 68
        for idx, it in enumerate(bar_items):
            lbl = str(it.get("label", it) if isinstance(it, dict) else it)
            val_str = str(it.get("value", "") if isinstance(it, dict) else "")
            pct = float(it.get("pct", 75) if isinstance(it, dict) else 75)
            pct = max(5.0, min(100.0, pct))
            prog = _ease_out_cubic((t_sec - 0.15 - idx * 0.14) / 0.65)
            draw.text((x0 + 34, ry), lbl, font=f_lbl, fill=(245, 248, 255, int(250 * alpha)))
            if val_str:
                vw = draw.textlength(val_str, font=f_val)
                draw.text((x1 - 34 - vw, ry), val_str, font=f_val, fill=(accent[0], accent[1], accent[2], int(255 * alpha)))
            by0 = ry + 38
            by1 = by0 + 18
            draw.rounded_rectangle([x0 + 34, by0, x0 + 34 + bar_full_w, by1], radius=9, fill=(255, 255, 255, int(35 * alpha)))
            fill_w = int(bar_full_w * (pct / 100.0) * prog)
            if fill_w > 12:
                draw.rounded_rectangle([x0 + 34, by0, x0 + 34 + fill_w, by1], radius=9, fill=(accent[0], accent[1], accent[2], int(245 * alpha)))
            ry += 74

    elif template == "pro_con_card":
        # Pros (+) in mint green, Cons (-) in coral red, staggered reveal
        rows = items[:4] if items else []
        card_h = 100 + max(1, len(rows)) * 58
        x0 = cx - card_w // 2
        x1 = cx + card_w // 2
        y0 = center_y - card_h // 2 + slide_y
        y1 = y0 + card_h
        _draw_glass_card(img, (x0, y0, x1, y1), 28, (16, 19, 28, 228), (255, 255, 255, 65), 2, alpha)

        f_hdr = _get_font(34, bold=True)
        f_row = _get_font(28, bold=False)
        if title:
            draw.text((x0 + 34, y0 + 26), title, font=f_hdr, fill=(255, 255, 255, int(255 * alpha)))

        ry = y0 + 84
        for idx, it in enumerate(rows):
            raw = str(it.get("label", it) if isinstance(it, dict) else it).strip()
            is_con = raw.startswith("-") or raw.startswith("✕") or raw.startswith("x ")
            clean = raw.lstrip("+-✓✕• ").strip()
            rp = _ease_out_cubic((t_sec - 0.12 - idx * 0.14) / 0.35)
            ra = alpha * rp
            if ra <= 0.02:
                ry += 56
                continue
            r_dx = int((1.0 - rp) * 32)
            dot_col = (248, 113, 113, int(255 * ra)) if is_con else (52, 211, 153, int(255 * ra))
            sym = "✕" if is_con else "✓"
            draw.ellipse([x0 + 34 + r_dx, ry + 4, x0 + 66 + r_dx, ry + 36], fill=(dot_col[0], dot_col[1], dot_col[2], int(50 * ra)), outline=dot_col, width=2)
            draw.text((x0 + 42 + r_dx, ry + 5), sym, font=_get_font(22, bold=True), fill=dot_col)
            draw.text((x0 + 82 + r_dx, ry + 4), clean, font=f_row, fill=(244, 247, 255, int(255 * ra)))
            ry += 56

    elif template == "price_tag":
        # Bold price / verdict spotlight card with sheen sweep
        card_h = 168
        x0 = cx - int(card_w * 0.44)
        x1 = cx + int(card_w * 0.44)
        y0 = center_y - card_h // 2 + slide_y
        y1 = y0 + card_h
        _draw_glass_card(img, (x0, y0, x1, y1), 30, (20, 22, 32, 232), accent, 4, alpha)

        f_big = _get_font(54, bold=True)
        f_sub = _get_font(26, bold=True)
        if subtitle:
            sw = draw.textlength(subtitle.upper(), font=f_sub)
            draw.text((cx - sw / 2, y0 + 24), subtitle.upper(), font=f_sub, fill=(accent[0], accent[1], accent[2], int(245 * alpha)))
        if title:
            tw = draw.textlength(title, font=f_big)
            draw.text((cx - tw / 2, y0 + 66), title, font=f_big, fill=(255, 255, 255, int(255 * alpha)))

        # Subtle animated sheen highlight bar across the card
        sheen_p = _clamp01((t_sec - 0.35) / 0.75)
        if 0.0 < sheen_p < 1.0:
            sx = int(x0 + (x1 - x0) * sheen_p)
            draw.line([(sx - 20, y0 + 8), (sx + 20, y1 - 8)], fill=(255, 255, 255, int(55 * alpha * (1.0 - abs(sheen_p - 0.5) * 2))), width=18)

    else:
        # Default: spec_card / callout_badge (Apple Liquid Glass sleek card)
        rows = items[:4] if items else []
        card_h = (112 + len(rows) * 52) if rows else (130 if subtitle else 96)
        x0 = cx - card_w // 2
        x1 = cx + card_w // 2
        y0 = center_y - card_h // 2 + slide_y
        y1 = y0 + card_h
        _draw_glass_card(img, (x0, y0, x1, y1), 28, (16, 20, 30, 228), (accent[0], accent[1], accent[2], 180), 3, alpha)

        # Left vertical accent pill
        draw.rounded_rectangle([x0 + 18, y0 + 22, x0 + 26, y1 - 22], radius=4, fill=(accent[0], accent[1], accent[2], int(255 * alpha)))

        f_hdr = _get_font(36, bold=True)
        f_sub = _get_font(26, bold=False)
        if title:
            draw.text((x0 + 44, y0 + 24), title, font=f_hdr, fill=(255, 255, 255, int(255 * alpha)))
        if subtitle and not rows:
            draw.text((x0 + 44, y0 + 74), subtitle, font=f_sub, fill=(accent[0], accent[1], accent[2], int(235 * alpha)))

        ry = y0 + 80
        for idx, it in enumerate(rows):
            if isinstance(it, dict):
                lbl = str(it.get("label") or "")
                val = str(it.get("value") or "")
            else:
                lbl = str(it)
                val = ""
            rp = _ease_out_cubic((t_sec - 0.10 - idx * 0.12) / 0.35)
            ra = alpha * rp
            if ra <= 0.02:
                ry += 50
                continue
            r_dx = int((1.0 - rp) * 26)
            draw.text((x0 + 44 + r_dx, ry), f"• {lbl}", font=f_sub, fill=(235, 240, 250, int(245 * ra)))
            if val:
                vw = draw.textlength(val, font=_get_font(26, bold=True))
                draw.text((x1 - 34 - vw, ry), val, font=_get_font(26, bold=True), fill=(accent[0], accent[1], accent[2], int(255 * ra)))
            ry += 50

    return img


# ---------------------------------------------------------------------------
# Public API: Render Motion Overlay directly to ProRes 4444 Alpha .mov (Zero temp PNGs)
# ---------------------------------------------------------------------------

def _find_or_install_hyperframes_cli(
    workspace_root: Path,
    env: Dict[str, str],
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[str, Optional[Path]]:
    """
    Locate HyperFrames CLI (`hyperframes`) in:
      1. `workspace_root/Workspace/Tools/hyperframes/node_modules/.bin/hyperframes`
      2. `~/Documents/CAedit_Data/Tools/hyperframes/node_modules/.bin/hyperframes`
      3. System `PATH`
    If not found and `npm` is available, automatically install `hyperframes` + `gsap`.
    Returns `(hf_bin_path, tools_dir_or_none)`.
    """
    import shutil

    ws_tools = workspace_root / "Workspace" / "Tools" / "hyperframes"
    shared_tools = Path.home() / "Documents" / "CAedit_Data" / "Tools" / "hyperframes"

    for tools_dir in (ws_tools, shared_tools):
        candidate = tools_dir / "node_modules" / ".bin" / "hyperframes"
        if candidate.is_file():
            return str(candidate), tools_dir

    global_hf = shutil.which("hyperframes", path=env.get("PATH", ""))
    if global_hf:
        return global_hf, None

    npm_bin = shutil.which("npm", path=env.get("PATH", ""))
    if not npm_bin:
        if progress_cb:
            progress_cb("HyperFrames CLI chưa được cài và không tìm thấy Node.js/npm để tự cài (cài Node.js bằng `brew install node`).")
        return "", None

    # Use shared data dir when running inside a .app bundle or read-only workspace
    in_app_bundle = ".app/" in str(workspace_root) or str(workspace_root).endswith(".app")
    target_dir = shared_tools if in_app_bundle else ws_tools
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        target_dir = shared_tools
        target_dir.mkdir(parents=True, exist_ok=True)

    # Copy package.json / package-lock.json from workspace if target doesn't have one
    for fname in ("package.json", "package-lock.json"):
        src_pkg = ws_tools / fname
        dst_pkg = target_dir / fname
        if src_pkg.is_file() and not dst_pkg.is_file():
            try:
                shutil.copy2(src_pkg, dst_pkg)
            except Exception:
                pass

    if progress_cb:
        progress_cb(f"Đang tự động cài đặt HyperFrames CLI tại {target_dir}...")

    if (target_dir / "package.json").is_file():
        install_cmd = [npm_bin, "install", "--no-audit", "--no-fund"]
    else:
        install_cmd = [npm_bin, "install", "--no-audit", "--no-fund", "hyperframes", "gsap"]

    try:
        proc = subprocess.run(
            install_cmd,
            cwd=str(target_dir),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=300,
            check=False,
        )
        installed_bin = target_dir / "node_modules" / ".bin" / "hyperframes"
        if proc.returncode == 0 and installed_bin.is_file():
            if progress_cb:
                progress_cb("Đã tự động cài đặt HyperFrames CLI thành công.")
            return str(installed_bin), target_dir
        if progress_cb:
            err_s = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="ignore")[:240]
            progress_cb(f"Tự động cài HyperFrames CLI thất bại (rc={proc.returncode}): {err_s}")
    except Exception as exc:
        if progress_cb:
            progress_cb(f"Lỗi khi tự động cài HyperFrames CLI: {exc}")

    return "", None


def render_hyperframes_mov(
    html_source: Path,
    out_mov: Path,
    fps: int = 30,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Optional[Path]:
    """
    Compile a HyperFrames HTML5/CSS3/GSAP/SVG composition into a transparent ProRes 4444 Alpha `.mov`
    using locally installed `heygen-com/hyperframes` CLI (`--format mov`).
    """
    import os, shutil
    src = Path(html_source)
    if not src.exists():
        return None
    project_dir = src.parent if src.is_file() else src
    if not (project_dir / "index.html").is_file() and src.is_file():
        # HyperFrames expects an entry HTML file or project dir
        target_arg = str(src)
    else:
        target_arg = str(project_dir)

    workspace_root = Path(__file__).resolve().parent.parent
    ws_hf_dir = workspace_root / "Workspace" / "Tools" / "hyperframes"
    shared_hf_dir = Path.home() / "Documents" / "CAedit_Data" / "Tools" / "hyperframes"

    env = dict(os.environ)
    extra_paths = [
        "/opt/homebrew/bin",
        "/usr/local/bin",
        str(ws_hf_dir / "node_modules" / ".bin"),
        str(shared_hf_dir / "node_modules" / ".bin"),
    ]
    env["PATH"] = ":".join(extra_paths + [env.get("PATH", "")])

    hf_bin, resolved_tools_dir = _find_or_install_hyperframes_cli(workspace_root, env, progress_cb)
    if not hf_bin:
        return None

    # Stage gsap.min.js from workspace or resolved HyperFrames tools dir
    gsap_candidates = [ws_hf_dir / "node_modules" / "gsap" / "dist" / "gsap.min.js"]
    if resolved_tools_dir:
        gsap_candidates.append(resolved_tools_dir / "node_modules" / "gsap" / "dist" / "gsap.min.js")
    for local_gsap in gsap_candidates:
        if local_gsap.is_file() and not (project_dir / "gsap.min.js").exists():
            try:
                shutil.copy2(local_gsap, project_dir / "gsap.min.js")
            except Exception:
                pass
            break

    # Auto-stage installed User Panton Vietnamese fonts into project_dir/fonts/ so @font-face works 100% offline!
    user_fonts_dir = Path.home() / "Library" / "Fonts"
    if user_fonts_dir.is_dir():
        panton_files = list(user_fonts_dir.glob("*panton*.otf")) + list(user_fonts_dir.glob("*Panton*.otf")) + list(user_fonts_dir.glob("*panton*.ttf"))
        if panton_files:
            hf_fonts = project_dir / "fonts"
            hf_fonts.mkdir(exist_ok=True)
            for pf in panton_files:
                dst_pf = hf_fonts / pf.name
                if not dst_pf.exists():
                    try:
                        shutil.copy2(pf, dst_pf)
                    except Exception:
                        pass

    cmd = [hf_bin, "render", str(project_dir), "--format", "mov", "--fps", str(fps), "--output", str(out_mov)]
    if src.is_file() and src.name != "index.html":
        cmd.extend(["-c", src.name])

    out_mov.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180, check=False)
        if proc.returncode == 0 and out_mov.is_file() and out_mov.stat().st_size > 8192:
            return out_mov
        if progress_cb:
            err_s = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="ignore")[:240]
            progress_cb(f"HyperFrames render warning (rc={proc.returncode}): {err_s}")
    except Exception as exc:
        if progress_cb:
            progress_cb(f"HyperFrames render error: {exc}")
    return None


def render_motion_overlay_mov(
    spec: Dict[str, Any],
    output_dir: Path,
    canvas_dims: Tuple[int, int] = (1080, 1920),
    fps: int = 30,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Optional[Path]:
    """
    Render a transparent motion graphics overlay clip (Apple ProRes 4444 .mov with alpha).
    Supports:
      0. Pre-rendered HyperFrames `.mov`/`.webm` via `spec["mov_path"]` (zero re-render!)
      1. Custom HyperFrames composition via `spec["html_path"]` -> `hyperframes render --format mov`
      2. Built-in HTML5/Playwright Liquid Glass templates -> Pillow fallback
    """
    raw_mov = str(spec.get("mov_path") or "").strip()
    if raw_mov and Path(raw_mov).is_file() and Path(raw_mov).stat().st_size > 4096:
        return Path(raw_mov)

    raw_html = str(spec.get("html_path") or "").strip()
    if raw_html and Path(raw_html).exists():
        output_dir.mkdir(parents=True, exist_ok=True)
        hsrc = Path(raw_html)
        content_sig = hsrc.read_bytes() if hsrc.is_file() else (hsrc / "index.html").read_bytes() if (hsrc / "index.html").is_file() else str(hsrc).encode()
        hkey = hashlib.md5(content_sig + f"|{fps}".encode()).hexdigest()[:12]
        out_hf = output_dir / f"hf_{hsrc.stem}_{hkey}.mov"
        if out_hf.is_file() and out_hf.stat().st_size > 8192:
            return out_hf
        rendered = render_hyperframes_mov(hsrc, out_hf, fps=fps, progress_cb=progress_cb)
        if rendered is not None:
            return rendered

    # Tier 1.5: Tagged Local Ocean Glass HyperFrames Library (`hf_template` or `template` matching catalog.json!)
    hf_tpl_id = str(spec.get("hf_template") or "").strip()
    if not hf_tpl_id:
        cand_tpl = str(spec.get("template") or "").strip()
        if cand_tpl.startswith(("vv_yt_", "vv_tt_")):
            hf_tpl_id = cand_tpl
    if hf_tpl_id:
        try:
            from hyperframes_library import get_template_meta, instantiate_template
            if get_template_meta(hf_tpl_id) is not None:
                output_dir.mkdir(parents=True, exist_ok=True)
                raw_vars = spec.get("hf_vars") if isinstance(spec.get("hf_vars"), dict) else {}
                merged_vars: Dict[str, Any] = dict(raw_vars)
                if "duration" not in merged_vars and spec.get("duration_ms") is not None:
                    merged_vars["duration"] = round(max(1.2, min(10.0, float(spec["duration_ms"]) / 1000.0)), 2)
                for k in ("title", "eyebrow", "subtitle", "side", "rows", "bars", "pros", "cons",
                          "verdict", "price", "price_value", "price_label", "highlight", "value", "val", "badge",
                          "label", "state", "position", "cta", "chapter_num", "x", "y", "target_x", "target_y",
                          "top_px", "items", "accent_hex", "accent_color",
                          "left_title", "left_sub", "left_items", "right_title", "right_sub", "right_items"):
                    if k not in merged_vars and k in spec and spec[k] is not None:
                        merged_vars[k] = spec[k]
                if "x" not in merged_vars and spec.get("target_x") is not None:
                    merged_vars["x"] = spec["target_x"]
                if "y" not in merged_vars and spec.get("target_y") is not None:
                    merged_vars["y"] = spec["target_y"]
                if "accent_hex" not in merged_vars and spec.get("accent_color"):
                    merged_vars["accent_hex"] = spec["accent_color"]
                hkey = hashlib.md5(
                    json.dumps({"id": hf_tpl_id, "vars": merged_vars, "fps": fps, "v": 3}, sort_keys=True, ensure_ascii=False).encode("utf-8")
                ).hexdigest()[:12]
                out_hf = output_dir / f"hf_{hf_tpl_id}_{hkey}.mov"
                if out_hf.is_file() and out_hf.stat().st_size > 8192:
                    return out_hf
                work_dir = output_dir / f"._work_{hf_tpl_id}_{hkey}"
                instantiate_template(hf_tpl_id, merged_vars, work_dir)
                rendered = render_hyperframes_mov(work_dir, out_hf, fps=fps, progress_cb=progress_cb)
                if rendered is not None:
                    return rendered
        except Exception as exc:
            if progress_cb:
                progress_cb(f"HyperFrames library fallback ({hf_tpl_id}): {exc}")

    if Image is None:
        return None
    ffmpeg_bin = find_binary("ffmpeg")
    if not ffmpeg_bin:
        return None

    output_dir.mkdir(parents=True, exist_ok=True)
    dur_ms = max(1200, min(6500, int(spec.get("duration_ms", 2600) or 2600)))
    dur_sec = dur_ms / 1000.0
    w, h = canvas_dims

    # Deterministic content hash so identical overlays reuse cache instantly (v=2: HTML5 Liquid Glass!)
    sig_obj = {
        "spec": spec,
        "w": w,
        "h": h,
        "fps": fps,
        "v": 2,
    }
    hkey = hashlib.md5(json.dumps(sig_obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    tpl = str(spec.get("template") or "spec_card").lower().strip()
    out_path = output_dir / f"motion_{tpl}_{hkey}.mov"
    if out_path.exists() and out_path.stat().st_size > 8192:
        return out_path

    # Primary Engine: True HyperFrames-grade HTML5/CSS3/SVG Apple Liquid Glass via System Chrome + Playwright
    try:
        from html_motion_renderer import render_html_motion_batch
        html_res = render_html_motion_batch([spec], output_dir, canvas_dims=(w, h), fps=fps)
        if html_res and html_res[0] and html_res[0].exists():
            html_res[0].replace(out_path)
            return out_path
    except Exception as exc:
        if progress_cb:
            progress_cb(f"HTML Liquid Glass fallback -> Pillow: {exc}")

    n_frames = max(15, int(round(dur_sec * fps)))
    cmd = [
        ffmpeg_bin,
        "-y",
        "-v", "error",
        "-f", "rawvideo",
        "-pix_fmt", "rgba",
        "-s", f"{w}x{h}",
        "-r", str(fps),
        "-i", "pipe:0",
        "-c:v", "prores_ks",
        "-profile:v", "4444",
        "-pix_fmt", "yuva444p10le",
        "-qscale:v", "9",
        str(out_path),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        assert proc.stdin is not None
        for fi in range(n_frames):
            t_sec = fi / float(fps)
            frame_img = _render_frame(spec, t_sec, dur_sec, w, h)
            proc.stdin.write(frame_img.tobytes())
        proc.stdin.close()
        _, err = proc.communicate(timeout=45)
        if proc.returncode != 0:
            if progress_cb:
                progress_cb(f"FFmpeg motion render warning: {err.decode('utf-8', errors='ignore')[:160]}")
            return None
        return out_path if out_path.exists() else None
    except Exception:
        proc.kill()
        return None
