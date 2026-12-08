"""
html_motion_renderer.py - Broadcast-Grade Futuristic Tech UI Infographic & Kinetic Motion Renderer.
Full Combo Features:
  1. `custom_html` Bespoke Scene Mode (Claude Code / HyperFrames style: runs any self-contained HTML5/SVG + window.__setTime)
  2. 3 Frameless / Cinema Archetypes: `callout_pointer` (target dot + SVG elbow line), `curve_chart` (animated dual-curve comparison),
     and `full_cutaway` (full-screen Deep Navy-to-Black vignette kinetic infographic).
  3. Structured Zero-Guesswork Cards: `kpi_cards` (with live count-up numbers!), `vs_compare`, `step_flow`, `spec_card`, `progress_bar`, `price_tag`.
  4. After Effects Physics: spring bounce (`easeOutBack`), live number count-up, SVG `stroke-dashoffset` line draw,
     and silky sinusoidal idle breathing float so graphics stay alive on screen.
Renders 100% in RAM via macOS Google Chrome (Playwright `omit_background=True`) -> FFmpeg ProRes 4444 Alpha (.mov).
"""

from __future__ import annotations

import html
import io
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from media_inspector import find_binary
from platform_compat import get_browser_candidates

try:
    from PIL import Image  # type: ignore
except ImportError:
    Image = None  # type: ignore

CHROME_PATHS = get_browser_candidates()

# Crisp inline SVG tech icons
_SVG_ICONS = [
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/><line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/><line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/></svg>',
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/></svg>',
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
]


def find_system_chrome() -> Optional[str]:
    for p in CHROME_PATHS:
        if Path(p).is_file():
            return p
    return None


def _parse_pipe_pair(raw: str) -> Tuple[str, str]:
    s = raw.strip()
    if "|" in s:
        a, b = s.split("|", 1)
        return a.strip(), b.strip()
    if ":" in s and len(s.split(":", 1)[0]) <= 26:
        a, b = s.split(":", 1)
        return a.strip(), b.strip()
    return s, ""


def _extract_kpi_pair(raw: str, idx: int) -> Tuple[str, str]:
    if "|" in raw:
        v, l = raw.split("|", 1)
        return v.strip().upper(), l.strip()
    if "=" in raw:
        l, v = raw.split("=", 1)
        m = re.search(r"(\d+(?:[.,]\d+)?\s*(?:phút|tiếng|giờ|ngày|năm|giây|mah|w|hz|mp|gb|tb|mm|kg|củ|triệu|k\b|%))", v, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip().upper(), l.strip()
        return v.strip().upper(), l.strip()
    m = re.search(r"(\d+(?:[.,]\d+)?\s*(?:phút|tiếng|giờ|ngày|năm|giây|mah|w|hz|mp|gb|tb|mm|kg|củ|triệu|k\b|%))", raw, flags=re.IGNORECASE)
    if m:
        hero = m.group(1).strip().upper()
        before = raw[: m.start()].strip(" :-–—=,()")
        before = re.sub(r"\b(?:chỉ|cần|khoảng|tới|đến|trong|vòng)\b$", "", before, flags=re.IGNORECASE).strip()
        after = raw[m.end() :].strip(" :-–—=,()")
        label = before if len(before) >= 3 else (after if len(after) >= 3 else raw)
        words = label.split()
        if len(words) > 4:
            label = " ".join(words[:4])
        return hero, label
    return f"0{idx + 1}", raw.strip()


def _split_countup(hero_val: str) -> Tuple[Optional[float], str, str]:
    """Split '90 PHÚT' -> (90.0, '', ' PHÚT') for live count-up animation."""
    m = re.match(r"^([^\d]*)(\d+(?:\.\d+)?)(.*)$", hero_val.strip())
    if m:
        try:
            return float(m.group(2)), m.group(1), m.group(3)
        except ValueError:
            pass
    return None, "", hero_val


def _build_callout_pointer_html(spec: Dict[str, Any], width: int, height: int) -> str:
    """Frameless Neon Cyan Tech Callout Pointer: pulsing target dot + animated SVG elbow line + floating pill."""
    title = html.escape(str(spec.get("title") or "ĐIỂM NỔI BẬT").strip())
    sub = html.escape(str(spec.get("subtitle") or (spec.get("items")[0] if spec.get("items") else "")).strip())
    cyan = "#00E5FF"
    accent = str(spec.get("accent_color") or "#38BDF8").strip()

    # Target point (normalized 0..1) and label side
    tx = float(spec.get("target_x", 0.50) or 0.50)
    ty = float(spec.get("target_y", 0.50) or 0.50)
    px = int(max(width * 0.22, min(width * 0.78, width * tx)))
    py = int(max(height * 0.28, min(height * 0.72, height * ty)))
    # Elbow rises up-right (or up-left if target is on right half)
    go_left = px > width * 0.56
    ex = px - 120 if go_left else px + 120
    ey = max(int(height * 0.16), py - 150)
    hx = ex - 220 if go_left else ex + 220
    pill_left = max(48, hx - 160) if go_left else min(width - 520, ex + 12)
    pill_top = max(80, ey - 96)

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px; height: {height}px;
    background: transparent !important; overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  svg.overlay {{ position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }}
  .pill {{
    position: absolute; left: {pill_left}px; top: {pill_top}px;
    min-width: 320px; max-width: 500px;
    padding: 18px 26px; border-radius: 20px;
    background: linear-gradient(155deg, rgba(6, 15, 32, 0.94), rgba(3, 8, 18, 0.92));
    border: 1.5px solid rgba(0, 229, 255, 0.78);
    box-shadow: 0 18px 38px rgba(0,0,0,0.60), inset 0 1px 0 rgba(186,230,253,0.45);
    opacity: 0; transform: translateY(16px) scale(0.92);
  }}
  .p-title {{ font-size: 30px; font-weight: 850; color: #FFFFFF; line-height: 1.18; }}
  .p-sub {{ font-size: 22px; font-weight: 600; color: {cyan}; margin-top: 6px; line-height: 1.25; }}
</style>
</head>
<body>
  <svg class="overlay" viewBox="0 0 {width} {height}">
    <defs>
      <filter id="glow"><feGaussianBlur stdDeviation="4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
    </defs>
    <circle id="ring" cx="{px}" cy="{py}" r="14" fill="none" stroke="{cyan}" stroke-width="2.5" opacity="0" />
    <circle id="dot" cx="{px}" cy="{py}" r="9" fill="#FFFFFF" stroke="{cyan}" stroke-width="4" filter="url(#glow)" opacity="0" />
    <path id="line" d="M {px} {py} L {ex} {ey} L {hx} {ey}" fill="none" stroke="{cyan}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" filter="url(#glow)" stroke-dasharray="600" stroke-dashoffset="600" />
  </svg>
  <div class="pill" id="pill">
    <div class="p-title">{title}</div>
    {f'<div class="p-sub">{sub}</div>' if sub else ''}
  </div>
<script>
  function easeOutCubic(t) {{ t = Math.max(0, Math.min(1, t)); return 1 - Math.pow(1 - t, 3); }}
  function easeOutBack(t) {{ t = Math.max(0, Math.min(1, t)); const s = 1.5; return 1 + (s+1)*Math.pow(t-1,3) + s*Math.pow(t-1,2); }}
  window.__setTime = function(t, dur) {{
    const exit = t > dur - 0.28 ? easeOutCubic((dur - t) / 0.28) : 1.0;
    const dotP = easeOutBack(t / 0.24);
    const dot = document.getElementById('dot');
    const ring = document.getElementById('ring');
    const line = document.getElementById('line');
    const pill = document.getElementById('pill');

    dot.setAttribute('opacity', (Math.min(1, dotP) * exit).toFixed(3));
    dot.setAttribute('r', (9 * Math.min(1.15, dotP)).toFixed(1));
    const pulse = (t % 1.1) / 1.1;
    ring.setAttribute('r', (14 + pulse * 30).toFixed(1));
    ring.setAttribute('opacity', ((1 - pulse) * 0.75 * exit).toFixed(3));

    const lP = easeOutCubic((t - 0.10) / 0.36);
    line.setAttribute('stroke-dashoffset', (600 * (1 - lP)).toFixed(1));
    line.setAttribute('opacity', exit.toFixed(3));

    const pEnter = easeOutBack((t - 0.26) / 0.32);
    const floatY = t > 0.6 ? Math.sin((t - 0.6) * 3.0) * 3.5 : 0;
    pill.style.opacity = (easeOutCubic((t - 0.24) / 0.20) * exit).toFixed(3);
    pill.style.transform = `translateY(${{((1 - pEnter) * 16 + floatY).toFixed(1)}}px) scale(${{(0.92 + 0.08 * pEnter).toFixed(4)}})`;
  }};
</script>
</body>
</html>"""


def _build_curve_chart_html(spec: Dict[str, Any], width: int, height: int) -> str:
    """Animated Dual-Curve Neon Tech Comparison Chart (Steady Cyan Curve vs Dropping Red Curve)."""
    title = html.escape(str(spec.get("title") or "SO SÁNH ĐỘ ỔN ĐỊNH").strip())
    good_lbl = html.escape(str(spec.get("right_title") or spec.get("good_label") or "FLYCO FS988VN · Ổn định").strip())
    bad_lbl = html.escape(str(spec.get("left_title") or spec.get("bad_label") or "Máy giá rẻ · Tụt hiệu năng").strip())
    cyan = "#00E5FF"
    is_portrait = height > width
    card_w = int(width * (0.90 if is_portrait else 0.58))
    y_pos = float(spec.get("y_pos", -0.50) or -0.50)
    top_pct = max(18.0, min(78.0, (1.0 - y_pos) * 50.0))

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px; height: {height}px;
    background: transparent !important; overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .stage {{ position: absolute; left: 50%; top: {top_pct:.1f}%; transform: translate(-50%, -50%); width: {card_w}px; }}
  .card {{
    position: relative; padding: 28px 34px 30px; border-radius: 26px;
    background: radial-gradient(ellipse 90% 55% at 15% 0%, rgba(12, 48, 96, 0.96), transparent 68%),
                linear-gradient(160deg, rgba(6, 13, 28, 0.96), rgba(3, 7, 17, 0.95));
    border: 1.5px solid rgba(56, 189, 248, 0.72);
    box-shadow: 0 22px 48px rgba(0,0,0,0.65), inset 0 1px 0 rgba(186,230,253,0.45);
    overflow: hidden; opacity: 0;
  }}
  .hud-top {{ display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }}
  .hud-dot {{ width: 9px; height: 9px; border-radius: 50%; background: {cyan}; box-shadow: 0 0 10px {cyan}; }}
  .hud-tag {{ font-size: 16px; font-weight: 800; letter-spacing: 1.8px; color: #7DD3FC; }}
  .hud-line {{ flex: 1; height: 1.5px; background: linear-gradient(90deg, rgba(56,189,248,0.55), transparent); }}
  .title {{ font-size: 36px; font-weight: 850; color: #FFFFFF; margin-bottom: 16px; }}
  .legend {{ display: flex; justify-content: space-between; gap: 16px; margin-top: 12px; font-size: 22px; font-weight: 700; }}
  .lg-good {{ color: {cyan}; }}
  .lg-bad {{ color: #FCA5A5; }}
</style>
</head>
<body>
  <div class="stage">
    <div class="card" id="card">
      <div class="hud-top"><span class="hud-dot"></span><span class="hud-tag">BIỂU ĐỒ HIỆU NĂNG</span><span class="hud-line"></span></div>
      <div class="title">{title}</div>
      <svg viewBox="0 0 800 240" width="100%" height="230">
        <defs>
          <filter id="cglow"><feGaussianBlur stdDeviation="4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
        </defs>
        <g stroke="rgba(56,189,248,0.18)" stroke-width="1">
          <line x1="20" y1="40" x2="780" y2="40"/><line x1="20" y1="100" x2="780" y2="100"/>
          <line x1="20" y1="160" x2="780" y2="160"/><line x1="20" y1="220" x2="780" y2="220"/>
        </g>
        <path id="badPath" d="M 30 62 C 190 66, 330 92, 480 148 C 610 194, 700 206, 770 212" fill="none" stroke="#F87171" stroke-width="5.5" stroke-linecap="round" stroke-dasharray="900" stroke-dashoffset="900" />
        <path id="goodPath" d="M 30 58 C 210 54, 410 58, 590 55 C 680 54, 730 56, 770 55" fill="none" stroke="{cyan}" stroke-width="6.5" stroke-linecap="round" filter="url(#cglow)" stroke-dasharray="900" stroke-dashoffset="900" />
        <circle id="goodDot" cx="770" cy="55" r="9" fill="#FFFFFF" stroke="{cyan}" stroke-width="4" opacity="0" />
        <circle id="badDot" cx="770" cy="212" r="8" fill="#FEE2E2" stroke="#F87171" stroke-width="4" opacity="0" />
      </svg>
      <div class="legend">
        <span class="lg-good">● {good_lbl}</span>
        <span class="lg-bad">● {bad_lbl}</span>
      </div>
    </div>
  </div>
<script>
  function easeOutCubic(t) {{ t = Math.max(0, Math.min(1, t)); return 1 - Math.pow(1 - t, 3); }}
  function easeOutBack(t) {{ t = Math.max(0, Math.min(1, t)); const s = 1.45; return 1 + (s+1)*Math.pow(t-1,3) + s*Math.pow(t-1,2); }}
  window.__setTime = function(t, dur) {{
    const card = document.getElementById('card');
    const enter = easeOutBack(t / 0.36);
    const exit = t > dur - 0.28 ? easeOutCubic((dur - t) / 0.28) : 1.0;
    const floatY = t > 0.5 ? Math.sin((t - 0.5) * 2.6) * 3.2 : 0;
    card.style.opacity = (easeOutCubic(t / 0.22) * exit).toFixed(3);
    card.style.transform = `translateY(${{((1 - enter) * 36 + floatY).toFixed(1)}}px) scale(${{(0.93 + 0.07 * enter).toFixed(4)}})`;

    const drawP = easeOutCubic((t - 0.22) / 0.95);
    document.getElementById('goodPath').setAttribute('stroke-dashoffset', (900 * (1 - drawP)).toFixed(1));
    document.getElementById('badPath').setAttribute('stroke-dashoffset', (900 * (1 - drawP)).toFixed(1));
    const dotOp = drawP > 0.92 ? easeOutCubic((drawP - 0.92) / 0.08) : 0;
    document.getElementById('goodDot').setAttribute('opacity', dotOp.toFixed(3));
    document.getElementById('badDot').setAttribute('opacity', dotOp.toFixed(3));
  }};
</script>
</body>
</html>"""


def _build_liquid_glass_html(spec: Dict[str, Any], width: int, height: int) -> str:
    # 1. Bespoke Claude/HyperFrames custom_html mode (full creative freedom when Gemini provides HTML5/SVG!)
    custom_html = str(spec.get("custom_html") or "").strip()
    if custom_html and "window.__setTime" in custom_html and "<html" in custom_html.lower():
        # Block any accidental external http/https script/link fetches for offline RAM safety
        if "http://" not in custom_html.lower() and "https://" not in custom_html.lower():
            return custom_html

    template = str(spec.get("template") or "spec_card").lower().strip()
    if template == "callout_pointer":
        return _build_callout_pointer_html(spec, width, height)
    if template == "curve_chart":
        return _build_curve_chart_html(spec, width, height)

    is_full_cutaway = (template == "full_cutaway")
    raw_title = str(spec.get("title") or "THÔNG SỐ NỔI BẬT").strip()
    title = html.escape(raw_title)
    items = [str(x).strip() for x in (spec.get("items") or []) if str(x).strip()][:5]
    accent = str(spec.get("accent_color") or "#38BDF8").strip()
    if not accent.startswith("#") or len(accent) != 7:
        accent = "#38BDF8"
    cyan = "#00E5FF"

    is_portrait = height > width
    card_w = int(width * (0.90 if is_portrait else 0.56))
    y_pos = 0.0 if is_full_cutaway else float(spec.get("y_pos", -0.52) or -0.52)
    top_pct = 50.0 if is_full_cutaway else max(16.0, min(79.0, (1.0 - y_pos) * 50.0))

    badge_map = {
        "vs_compare": "SO SÁNH TRỰC TIẾP",
        "step_flow": "QUY TRÌNH THỰC HIỆN",
        "flowchart": "QUY TRÌNH THỰC HIỆN",
        "steps": "QUY TRÌNH THỰC HIỆN",
        "kpi_cards": "THÔNG SỐ NỔI BẬT",
        "metric_bar": "HIỆU NĂNG & THÔNG SỐ",
        "progress_bar": "CHỈ SỐ ĐÁNH GIÁ",
        "stat_meter": "HIỆU NĂNG & THÔNG SỐ",
        "spec_card": "THÔNG SỐ KỸ THUẬT",
        "pro_con_card": "ƯU & NHƯỢC ĐIỂM",
        "price_tag": "MỨC GIÁ THAM KHẢO",
        "full_cutaway": "CƠ CHẾ CÔNG NGHỆ",
    }
    hud_badge = html.escape(str(spec.get("badge") or badge_map.get(template, "TECH INFOGRAPHIC")).upper())

    body_html = ""
    show_main_title = True

    if template in ("step_flow", "flowchart", "steps") or (is_full_cutaway and spec.get("steps")):
        raw_steps = spec.get("steps") if isinstance(spec.get("steps"), list) and spec.get("steps") else items
        step_objs: List[Tuple[str, str]] = []
        for s in raw_steps[:4]:
            if isinstance(s, dict):
                st_t = str(s.get("title") or "").strip()
                st_d = str(s.get("desc") or s.get("subtitle") or "").strip()
            else:
                st_t, st_d = _parse_pipe_pair(str(s).lstrip("0123456789.-•→> ").strip())
            if st_t:
                step_objs.append((st_t, st_d))
        if not step_objs:
            step_objs = [("Bước 1", ""), ("Bước 2", ""), ("Bước 3", "")]

        use_vertical = is_portrait and len(step_objs) >= 4
        parts: List[str] = []
        for idx, (st_t, st_d) in enumerate(step_objs):
            ico_svg = _SVG_ICONS[idx % len(_SVG_ICONS)]
            desc_html = f'<div class="flow-desc">{html.escape(st_d)}</div>' if st_d else ""
            if use_vertical:
                parts.append(
                    f'<div class="vflow-row" data-idx="{idx}">'
                    f'  <div class="flow-circle sm"><div class="flow-ico">{ico_svg}</div><div class="flow-num">0{idx + 1}</div></div>'
                    f'  <div class="vflow-txt"><div class="flow-label">{html.escape(st_t)}</div>{desc_html}</div>'
                    f'</div>'
                )
            else:
                parts.append(
                    f'<div class="flow-step" data-idx="{idx}">'
                    f'  <div class="flow-circle">'
                    f'    <div class="flow-ring"></div>'
                    f'    <div class="flow-ico">{ico_svg}</div>'
                    f'    <div class="flow-num">0{idx + 1}</div>'
                    f'  </div>'
                    f'  <div class="flow-label">{html.escape(st_t)}</div>'
                    f'  {desc_html}'
                    f'</div>'
                )
                if idx < len(step_objs) - 1:
                    parts.append(
                        f'<div class="flow-conn" data-idx="{idx}">'
                        f'  <div class="flow-conn-track"><div class="flow-conn-fill"></div></div>'
                        f'</div>'
                    )
        cls_wrap = "vflow-wrap" if use_vertical else "flow-wrap"
        body_html = f'<div class="{cls_wrap}">{"".join(parts)}</div>'

    elif template == "vs_compare":
        left_title = str(spec.get("left_title") or "").strip()
        right_title = str(spec.get("right_title") or "").strip()
        if not left_title or not right_title:
            vs_m = re.split(r"\s+(?:vs\.?|với|và|/)\s+", raw_title, maxsplit=1, flags=re.IGNORECASE)
            if len(vs_m) == 2:
                left_title = left_title or vs_m[0].strip()
                right_title = right_title or vs_m[1].strip()
                show_main_title = False
            else:
                left_title = left_title or "CÁCH CŨ / GIÁ RẺ"
                right_title = right_title or "PHIÊN BẢN MỚI"
        elif re.search(r"\bvs\.?\b", raw_title, flags=re.IGNORECASE):
            show_main_title = False

        left_items = [str(x).lstrip("-✕• ").strip() for x in (spec.get("left_items") or []) if str(x).strip()]
        right_items = [str(x).lstrip("+✓• ").strip() for x in (spec.get("right_items") or []) if str(x).strip()]
        if not left_items and not right_items:
            left_items = [x.lstrip("-✕• ").strip() for x in items if x.startswith(("-", "✕"))]
            right_items = [x.lstrip("+✓• ").strip() for x in items if not x.startswith(("-", "✕"))]
            if not left_items and len(items) >= 2:
                mid = len(items) // 2
                left_items = items[:mid]
                right_items = items[mid:]

        l_rows = "".join(
            f'<div class="vs-row bad" data-idx="{i}"><span class="vs-ico">✕</span><span>{html.escape(x)}</span></div>'
            for i, x in enumerate(left_items[:3])
        )
        r_rows = "".join(
            f'<div class="vs-row good" data-idx="{i}"><span class="vs-ico">✓</span><span>{html.escape(x)}</span></div>'
            for i, x in enumerate(right_items[:3])
        )
        body_html = (
            f'<div class="vs-wrap">'
            f'  <div class="vs-col left">'
            f'    <div class="vs-head bad">{html.escape(left_title.upper())}</div>'
            f'    {l_rows}'
            f'  </div>'
            f'  <div class="vs-badge">VS</div>'
            f'  <div class="vs-col right">'
            f'    <div class="vs-head good">{html.escape(right_title.upper())}</div>'
            f'    {r_rows}'
            f'  </div>'
            f'</div>'
        )

    elif template in ("kpi_cards", "metric_bar", "progress_bar", "stat_meter") or (is_full_cutaway and spec.get("metrics")):
        raw_metrics = spec.get("metrics") if isinstance(spec.get("metrics"), list) and spec.get("metrics") else None
        use_pct_bars = False
        bar_entries: List[Tuple[str, int]] = []
        if raw_metrics and all(isinstance(m, dict) and m.get("pct") is not None for m in raw_metrics[:3]):
            use_pct_bars = True
            for m in raw_metrics[:3]:
                bar_entries.append((str(m.get("label") or "").strip(), max(5, min(100, int(m["pct"])))))
        elif not raw_metrics and items:
            pct_matches = [re.search(r"(\d{1,3})\s*%", it) for it in items[:3]]
            if all(m is not None for m in pct_matches):
                use_pct_bars = True
                for it, m in zip(items[:3], pct_matches):
                    lbl = re.sub(r"\s*[:\-–—|]?\s*\d{1,3}\s*%", "", it).strip() or it
                    bar_entries.append((lbl, max(5, min(100, int(m.group(1))))))  # type: ignore

        if use_pct_bars and bar_entries:
            bars_html = []
            for idx, (lbl, pct) in enumerate(bar_entries):
                bars_html.append(
                    f'<div class="m-row" data-idx="{idx}">'
                    f'  <div class="m-head">'
                    f'    <span class="m-label">{html.escape(lbl)}</span>'
                    f'    <span class="m-pct" data-pct="{pct}">0%</span>'
                    f'  </div>'
                    f'  <div class="m-track">'
                    f'    <div class="m-fill" data-pct="{pct}"><span class="m-orb"></span></div>'
                    f'  </div>'
                    f'</div>'
                )
            body_html = "".join(bars_html)
        else:
            kpi_pairs: List[Tuple[str, str]] = []
            if raw_metrics:
                for idx, m in enumerate(raw_metrics[:3]):
                    if isinstance(m, dict):
                        kpi_pairs.append((str(m.get("value") or f"0{idx+1}").strip().upper(), str(m.get("label") or "").strip()))
                    else:
                        kpi_pairs.append(_extract_kpi_pair(str(m), idx))
            else:
                for idx, it in enumerate(items[:3]):
                    kpi_pairs.append(_extract_kpi_pair(it, idx))
            cols = max(1, min(3, len(kpi_pairs)))
            cards_html = []
            for idx, (val, lbl) in enumerate(kpi_pairs):
                c_num, c_pre, c_suf = _split_countup(val)
                num_attrs = (
                    f'data-target="{c_num}" data-pre="{html.escape(c_pre)}" data-suf="{html.escape(c_suf)}"'
                    if c_num is not None else ""
                )
                cards_html.append(
                    f'<div class="kpi-box" data-idx="{idx}">'
                    f'  <div class="kpi-val" {num_attrs}>{html.escape(val)}</div>'
                    f'  <div class="kpi-bar"><div class="kpi-bar-fill"></div></div>'
                    f'  <div class="kpi-lbl">{html.escape(lbl)}</div>'
                    f'</div>'
                )
            body_html = f'<div class="kpi-grid cols-{cols}">{"".join(cards_html)}</div>'

    elif template == "price_tag":
        val = str(spec.get("price") or (items[0] if items else "")).strip()
        sub = str(spec.get("subtitle") or (items[1] if len(items) > 1 else "")).strip()
        body_html = (
            f'<div class="price-box">'
            f'  <div class="price-main">{html.escape(val)}</div>'
            + (f'  <div class="price-sub">{html.escape(sub)}</div>' if sub else "")
            + f'</div>'
        )

    else:
        raw_specs = spec.get("specs") if isinstance(spec.get("specs"), list) and spec.get("specs") else items
        rows: List[str] = []
        for idx, entry in enumerate(raw_specs[:4]):
            if isinstance(entry, dict):
                k_txt = str(entry.get("label") or "").strip()
                v_txt = str(entry.get("value") or "").strip()
                rows.append(
                    f'<div class="kv-row" data-idx="{idx}">'
                    f'  <span class="kv-key">{html.escape(k_txt)}</span>'
                    f'  <span class="kv-val">{html.escape(v_txt)}</span>'
                    f'</div>'
                )
            else:
                s_entry = str(entry).strip()
                is_con = s_entry.startswith("-")
                is_pro = s_entry.startswith("+")
                clean = s_entry.lstrip("+-• ").strip()
                k_txt, v_txt = _parse_pipe_pair(clean)
                if v_txt and not is_con and not is_pro:
                    rows.append(
                        f'<div class="kv-row" data-idx="{idx}">'
                        f'  <span class="kv-key">{html.escape(k_txt)}</span>'
                        f'  <span class="kv-val">{html.escape(v_txt)}</span>'
                        f'</div>'
                    )
                else:
                    badge = "✕" if is_con else ("✓" if is_pro else "◈")
                    cls = "con" if is_con else ("pro" if is_pro else "spec")
                    rows.append(
                        f'<div class="item-row {cls}" data-idx="{idx}">'
                        f'  <span class="dot">{badge}</span>'
                        f'  <span class="txt">{html.escape(clean)}</span>'
                        f'</div>'
                    )
        body_html = "".join(rows)

    title_block = f'<div class="title" id="title">{title}</div>' if show_main_title else ""
    cutaway_backdrop = (
        '<div class="cutaway-bg" id="cutawayBg"><div class="cutaway-grid"></div><div class="cutaway-aura"></div></div>'
        if is_full_cutaway else ""
    )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px; height: {height}px;
    background: transparent !important;
    overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .cutaway-bg {{
    position: absolute; inset: 0; opacity: 0;
    background: radial-gradient(ellipse 85% 65% at 50% 42%, #0B1F3F 0%, #050D1E 55%, #010308 100%);
  }}
  .cutaway-grid {{
    position: absolute; inset: 0; opacity: 0.16;
    background-image: linear-gradient(rgba(56,189,248,0.35) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(56,189,248,0.35) 1px, transparent 1px);
    background-size: 48px 48px;
  }}
  .cutaway-aura {{
    position: absolute; left: 50%; top: 45%; transform: translate(-50%, -50%);
    width: 780px; height: 780px; border-radius: 50%;
    background: radial-gradient(circle, rgba(0, 229, 255, 0.22), transparent 68%);
    filter: blur(36px);
  }}
  .stage {{
    position: absolute; left: 50%; top: {top_pct:.1f}%;
    transform: translate(-50%, -50%);
    width: {card_w}px;
  }}
  .card {{
    position: relative;
    padding: 28px 34px 32px;
    border-radius: 26px;
    background:
      radial-gradient(ellipse 90% 55% at 15% 0%, rgba(12, 48, 96, 0.96), transparent 68%),
      linear-gradient(160deg, rgba(6, 13, 28, 0.96), rgba(3, 7, 17, 0.95));
    border: 1.5px solid rgba(56, 189, 248, 0.72);
    box-shadow:
      0 22px 48px rgba(0, 0, 0, 0.65),
      inset 0 1px 0 rgba(186, 230, 253, 0.45),
      inset 0 0 28px rgba(0, 229, 255, 0.08);
    overflow: hidden;
    opacity: 0;
    transform: translateY(38px) scale(0.93);
  }}
  .grid-bg {{
    position: absolute; inset: 0; pointer-events: none; opacity: 0.09;
    background-image:
      linear-gradient(rgba(56, 189, 248, 0.45) 1px, transparent 1px),
      linear-gradient(90deg, rgba(56, 189, 248, 0.45) 1px, transparent 1px);
    background-size: 30px 30px;
  }}
  .sheen {{
    position: absolute; top: 0; left: -120%; width: 55%; height: 100%;
    background: linear-gradient(115deg, transparent, rgba(125, 211, 252, 0.14), transparent);
    pointer-events: none;
  }}
  .hud-top {{ position: relative; display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }}
  .hud-dot {{ width: 9px; height: 9px; border-radius: 50%; background: {cyan}; box-shadow: 0 0 10px {cyan}; }}
  .hud-tag {{ font-size: 16px; font-weight: 800; letter-spacing: 1.8px; color: #7DD3FC; }}
  .hud-line {{ flex: 1; height: 1.5px; background: linear-gradient(90deg, rgba(56, 189, 248, 0.55), transparent); }}
  .title {{
    position: relative; font-size: 38px; font-weight: 800; letter-spacing: 0.2px;
    color: #FFFFFF; line-height: 1.18; margin-bottom: 20px;
    opacity: 0; transform: translateY(14px);
  }}
  .kpi-grid {{ position: relative; display: grid; gap: 14px; }}
  .kpi-grid.cols-3 {{ grid-template-columns: repeat(3, 1fr); }}
  .kpi-grid.cols-2 {{ grid-template-columns: repeat(2, 1fr); }}
  .kpi-grid.cols-1 {{ grid-template-columns: 1fr; }}
  .kpi-box {{
    padding: 20px 14px 18px; border-radius: 18px; text-align: center;
    background: rgba(12, 28, 56, 0.78); border: 1.5px solid rgba(56, 189, 248, 0.42);
    opacity: 0; transform: translateY(18px) scale(0.90);
  }}
  .kpi-val {{
    font-size: 40px; font-weight: 900; color: {cyan}; line-height: 1.08;
    letter-spacing: -0.5px; text-shadow: 0 0 16px rgba(0, 229, 255, 0.42); margin-bottom: 12px;
  }}
  .kpi-bar {{ width: 64%; height: 4px; margin: 0 auto 12px; border-radius: 99px; background: rgba(56, 189, 248, 0.22); overflow: hidden; }}
  .kpi-bar-fill {{ width: 0%; height: 100%; border-radius: 99px; background: linear-gradient(90deg, {accent}, {cyan}); }}
  .kpi-lbl {{ font-size: 22px; font-weight: 700; color: #E2F1FF; line-height: 1.24; }}
  .vs-wrap {{ position: relative; display: grid; grid-template-columns: 1fr 1fr; gap: 16px; align-items: stretch; }}
  .vs-badge {{
    position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%) scale(0.5);
    width: 50px; height: 50px; border-radius: 50%; z-index: 5;
    display: flex; align-items: center; justify-content: center;
    font-size: 18px; font-weight: 900; color: #020817;
    background: linear-gradient(135deg, #FFFFFF, {cyan}); border: 3px solid #040B18;
    box-shadow: 0 0 18px rgba(0, 229, 255, 0.55); opacity: 0;
  }}
  .vs-col {{ padding: 18px 20px 20px; border-radius: 18px; display: flex; flex-direction: column; gap: 12px; }}
  .vs-col.left {{ background: rgba(239, 68, 68, 0.11); border: 1.5px solid rgba(248, 113, 113, 0.42); }}
  .vs-col.right {{ background: rgba(0, 229, 255, 0.11); border: 1.5px solid rgba(0, 229, 255, 0.58); }}
  .vs-head {{ font-size: 22px; font-weight: 900; letter-spacing: 0.4px; padding-bottom: 10px; border-bottom: 1px solid rgba(255,255,255,0.12); }}
  .vs-head.bad {{ color: #FCA5A5; }}
  .vs-head.good {{ color: {cyan}; }}
  .vs-row {{ display: flex; align-items: flex-start; gap: 10px; font-size: 24px; font-weight: 650; color: #F8FAFC; line-height: 1.28; opacity: 0; transform: translateY(12px); }}
  .vs-row.bad .vs-ico {{ color: #F87171; font-weight: 900; flex-shrink: 0; }}
  .vs-row.good .vs-ico {{ color: {cyan}; font-weight: 900; flex-shrink: 0; }}
  .flow-wrap {{ position: relative; display: flex; align-items: flex-start; justify-content: space-between; gap: 6px; padding-top: 4px; }}
  .flow-step {{ flex: 1; display: flex; flex-direction: column; align-items: center; text-align: center; opacity: 0; transform: translateY(18px) scale(0.86); }}
  .flow-circle {{
    position: relative; width: 74px; height: 74px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    background: radial-gradient(circle at 30% 25%, rgba(56, 189, 248, 0.34), rgba(6, 20, 44, 0.94));
    border: 2px solid {cyan}; box-shadow: 0 0 18px rgba(0, 229, 255, 0.40);
    margin-bottom: 14px; flex-shrink: 0;
  }}
  .flow-circle.sm {{ width: 58px; height: 58px; margin-bottom: 0; }}
  .flow-ring {{ position: absolute; inset: -6px; border-radius: 50%; border: 1.5px solid rgba(56, 189, 248, 0.32); }}
  .flow-ico {{ width: 32px; height: 32px; color: #E0F7FF; }}
  .flow-circle.sm .flow-ico {{ width: 26px; height: 26px; }}
  .flow-num {{ position: absolute; top: -5px; right: -7px; padding: 2px 7px; border-radius: 99px; background: linear-gradient(135deg, {accent}, {cyan}); color: #020817; font-size: 13px; font-weight: 900; }}
  .flow-label {{ font-size: 23px; font-weight: 800; color: #FFFFFF; line-height: 1.22; }}
  .flow-desc {{ font-size: 19px; font-weight: 500; color: #BAE6FD; margin-top: 4px; line-height: 1.25; }}
  .flow-conn {{ flex: 0.42; padding-top: 35px; display: flex; align-items: center; }}
  .flow-conn-track {{ width: 100%; height: 4px; border-radius: 99px; background: rgba(56, 189, 248, 0.22); overflow: hidden; }}
  .flow-conn-fill {{ width: 0%; height: 100%; border-radius: 99px; background: linear-gradient(90deg, {accent}, {cyan}); }}
  .vflow-wrap {{ position: relative; display: flex; flex-direction: column; gap: 14px; }}
  .vflow-row {{ display: flex; align-items: center; gap: 16px; padding: 12px 16px; border-radius: 16px; background: rgba(12, 28, 56, 0.68); border: 1px solid rgba(56, 189, 248, 0.34); opacity: 0; transform: translateX(-18px); }}
  .vflow-txt {{ display: flex; flex-direction: column; }}
  .kv-row {{ position: relative; display: flex; justify-content: space-between; align-items: center; gap: 16px; padding: 14px 18px; margin-top: 10px; border-radius: 14px; background: rgba(12, 28, 56, 0.72); border: 1px solid rgba(56, 189, 248, 0.30); opacity: 0; transform: translateX(-18px); }}
  .kv-row:first-child {{ margin-top: 0; }}
  .kv-key {{ font-size: 24px; font-weight: 600; color: #93C5FD; }}
  .kv-val {{ font-size: 27px; font-weight: 800; color: #FFFFFF; text-align: right; }}
  .item-row {{ position: relative; display: flex; align-items: center; gap: 14px; margin-top: 11px; padding: 12px 16px; border-radius: 14px; background: rgba(12, 28, 56, 0.68); border: 1px solid rgba(56, 189, 248, 0.30); font-size: 26px; font-weight: 650; color: #F0F9FF; line-height: 1.28; opacity: 0; transform: translateX(-18px); }}
  .dot {{ width: 34px; height: 34px; border-radius: 10px; flex-shrink: 0; display: flex; align-items: center; justify-content: center; font-size: 18px; font-weight: 900; background: rgba(0, 229, 255, 0.16); color: {cyan}; border: 1px solid rgba(0, 229, 255, 0.45); }}
  .item-row.pro .dot {{ background: rgba(52, 211, 153, 0.18); color: #34D399; border-color: rgba(52, 211, 153, 0.45); }}
  .item-row.con .dot {{ background: rgba(248, 113, 113, 0.18); color: #F87171; border-color: rgba(248, 113, 113, 0.45); }}
  .m-row {{ position: relative; margin-top: 14px; }}
  .m-row:first-child {{ margin-top: 0; }}
  .m-head {{ display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 9px; }}
  .m-label {{ font-size: 26px; font-weight: 700; color: #E0F2FE; }}
  .m-pct {{ font-size: 26px; font-weight: 900; color: {cyan}; }}
  .m-track {{ width: 100%; height: 14px; border-radius: 99px; background: rgba(56, 189, 248, 0.18); border: 1px solid rgba(56, 189, 248, 0.32); position: relative; }}
  .m-fill {{ position: relative; width: 0%; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #0284C7, {accent}, {cyan}); }}
  .m-orb {{ position: absolute; right: -5px; top: 50%; transform: translateY(-50%); width: 16px; height: 16px; border-radius: 50%; background: #FFFFFF; box-shadow: 0 0 12px {cyan}; }}
  .price-box {{ position: relative; padding: 6px 0; }}
  .price-main {{ font-size: 48px; font-weight: 900; color: {cyan}; line-height: 1.1; }}
  .price-sub {{ font-size: 24px; font-weight: 600; color: #BAE6FD; margin-top: 8px; }}
</style>
</head>
<body>
  {cutaway_backdrop}
  <div class="stage">
    <div class="card" id="card">
      <div class="grid-bg"></div>
      <div class="sheen" id="sheen"></div>
      <div class="hud-top">
        <span class="hud-dot"></span>
        <span class="hud-tag">{hud_badge}</span>
        <span class="hud-line"></span>
      </div>
      {title_block}
      {body_html}
    </div>
  </div>
<script>
  function easeOutBack(t, s) {{
    t = Math.max(0, Math.min(1, t));
    s = s || 1.55;
    return 1 + (s + 1) * Math.pow(t - 1, 3) + s * Math.pow(t - 1, 2);
  }}
  function easeOutCubic(t) {{
    t = Math.max(0, Math.min(1, t));
    return 1 - Math.pow(1 - t, 3);
  }}
  window.__setTime = function(t, dur) {{
    const card = document.getElementById('card');
    const title = document.getElementById('title');
    const sheen = document.getElementById('sheen');
    const cutBg = document.getElementById('cutawayBg');

    const enter = easeOutBack(t / 0.36, 1.45);
    const exit = t > dur - 0.28 ? easeOutCubic((dur - t) / 0.28) : 1.0;
    const op = Math.max(0, Math.min(1, easeOutCubic(t / 0.22) * exit));
    // Silky After Effects idle breathing float after entrance
    const floatY = t > 0.50 ? Math.sin((t - 0.50) * 2.8) * 3.5 : 0;
    const ty = (1 - enter) * 38 + (1 - exit) * 24 + floatY;
    const sc = 0.93 + 0.07 * enter;
    card.style.opacity = op.toFixed(3);
    card.style.transform = `translateY(${{ty.toFixed(1)}}px) scale(${{sc.toFixed(4)}})`;
    if (cutBg) cutBg.style.opacity = op.toFixed(3);

    if (title) {{
      const tPop = easeOutCubic((t - 0.06) / 0.26);
      title.style.opacity = tPop.toFixed(3);
      title.style.transform = `translateY(${{((1 - tPop) * 14).toFixed(1)}}px)`;
    }}

    const sheenP = (t - 0.30) / 0.80;
    sheen.style.left = (sheenP >= 0 && sheenP <= 1.25 ? (-120 + sheenP * 260) : -120).toFixed(1) + '%';

    document.querySelectorAll('.kpi-box').forEach((box) => {{
      const idx = parseInt(box.getAttribute('data-idx') || '0', 10);
      const p = easeOutBack((t - (0.14 + idx * 0.14)) / 0.32, 1.55);
      const opK = easeOutCubic((t - (0.12 + idx * 0.14)) / 0.20);
      box.style.opacity = opK.toFixed(3);
      box.style.transform = `translateY(${{((1 - p) * 18).toFixed(1)}}px) scale(${{(0.90 + 0.10 * p).toFixed(4)}})`;
      const bFill = box.querySelector('.kpi-bar-fill');
      if (bFill) bFill.style.width = (easeOutCubic((t - (0.24 + idx * 0.14)) / 0.36) * 100).toFixed(1) + '%';
      const valEl = box.querySelector('.kpi-val[data-target]');
      if (valEl) {{
        const tgt = parseFloat(valEl.getAttribute('data-target') || '0');
        const pre = valEl.getAttribute('data-pre') || '';
        const suf = valEl.getAttribute('data-suf') || '';
        const cp = easeOutCubic((t - (0.18 + idx * 0.14)) / 0.55);
        const curV = Number.isInteger(tgt) ? Math.round(tgt * cp) : (tgt * cp).toFixed(1);
        valEl.textContent = pre + curV + suf;
      }}
    }});

    const vsB = document.querySelector('.vs-badge');
    if (vsB) {{
      const pB = easeOutBack((t - 0.14) / 0.34, 1.7);
      vsB.style.opacity = easeOutCubic((t - 0.12) / 0.20).toFixed(3);
      vsB.style.transform = `translate(-50%, -50%) scale(${{(0.5 + 0.5 * pB).toFixed(4)}})`;
    }}
    document.querySelectorAll('.vs-row').forEach((el) => {{
      const idx = parseInt(el.getAttribute('data-idx') || '0', 10);
      const p = easeOutCubic((t - (0.18 + idx * 0.12)) / 0.28);
      el.style.opacity = p.toFixed(3);
      el.style.transform = `translateY(${{((1 - p) * 12).toFixed(1)}}px)`;
    }});

    document.querySelectorAll('.flow-step').forEach((el) => {{
      const idx = parseInt(el.getAttribute('data-idx') || '0', 10);
      const p = easeOutBack((t - (0.14 + idx * 0.24)) / 0.32, 1.65);
      el.style.opacity = easeOutCubic((t - (0.12 + idx * 0.24)) / 0.20).toFixed(3);
      el.style.transform = `translateY(${{((1 - p) * 18).toFixed(1)}}px) scale(${{(0.86 + 0.14 * p).toFixed(4)}})`;
    }});
    document.querySelectorAll('.flow-conn').forEach((el) => {{
      const idx = parseInt(el.getAttribute('data-idx') || '0', 10);
      const p = easeOutCubic((t - (0.26 + idx * 0.24)) / 0.22);
      const fill = el.querySelector('.flow-conn-fill');
      if (fill) fill.style.width = (p * 100).toFixed(1) + '%';
    }});
    document.querySelectorAll('.vflow-row, .kv-row, .item-row').forEach((el) => {{
      const idx = parseInt(el.getAttribute('data-idx') || '0', 10);
      const p = easeOutCubic((t - (0.16 + idx * 0.11)) / 0.28);
      el.style.opacity = p.toFixed(3);
      el.style.transform = `translateX(${{((1 - p) * -18).toFixed(1)}}px)`;
    }});

    document.querySelectorAll('.m-row').forEach((row, idx) => {{
      const fill = row.querySelector('.m-fill');
      const pctEl = row.querySelector('.m-pct');
      const pct = parseFloat((fill && fill.getAttribute('data-pct')) || '85');
      const p = easeOutCubic((t - (0.16 + idx * 0.14)) / 0.52);
      const cur = pct * p;
      if (fill) fill.style.width = cur.toFixed(1) + '%';
      if (pctEl) pctEl.textContent = Math.round(cur) + '%';
    }});
  }};
</script>
</body>
</html>"""


def render_html_motion_batch(
    specs: List[Dict[str, Any]],
    out_dir: Path,
    canvas_dims: Tuple[int, int] = (1080, 1920),
    fps: int = 30,
    log_fn: Optional[Callable[[str, str], None]] = None,
) -> Optional[List[Optional[Path]]]:
    """
    Render all motion_overlays in a single headless Chrome session -> ProRes 4444 Alpha (.mov) in RAM.
    Returns None if Playwright or system Chrome is unavailable (caller falls back cleanly to Pillow).
    """
    chrome_path = find_system_chrome()
    ffmpeg_bin = find_binary("ffmpeg")
    if not chrome_path or not ffmpeg_bin or Image is None or not specs:
        return None
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        return None

    w, h = canvas_dims
    out_dir.mkdir(parents=True, exist_ok=True)
    results: List[Optional[Path]] = []

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=chrome_path,
                headless=True,
                args=["--disable-gpu-sandbox", "--hide-scrollbars"],
            )
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
            for idx, spec in enumerate(specs, start=1):
                dur_ms = max(1200, min(6000, int(spec.get("duration_ms") or 2800)))
                dur_s = dur_ms / 1000.0
                n_frames = max(15, int(round(dur_s * fps)))
                tpl = str(spec.get("template") or "spec_card").lower().strip()
                out_mov = out_dir / f"motion_html_{tpl}_{idx}.mov"

                if log_fn:
                    log_fn("PROGRESS", f"{idx - 1}/{len(specs)} Đang render đồ họa Tech UI ({tpl})...")

                html_doc = _build_liquid_glass_html(spec, w, h)
                page.set_content(html_doc, wait_until="load")
                # Safety check: if custom_html failed to define window.__setTime, fall back cleanly to structured template!
                has_fn = page.evaluate("typeof window.__setTime === 'function'")
                if not has_fn and spec.get("custom_html"):
                    fallback_spec = {k: v for k, v in spec.items() if k != "custom_html"}
                    page.set_content(_build_liquid_glass_html(fallback_spec, w, h), wait_until="load")

                cmd = [
                    ffmpeg_bin, "-y", "-nostdin", "-v", "error",
                    "-f", "rawvideo", "-vcodec", "rawvideo",
                    "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(fps),
                    "-i", "-",
                    "-c:v", "prores_ks", "-profile:v", "4444",
                    "-pix_fmt", "yuva444p10le", "-qscale:v", "9",
                    str(out_mov),
                ]
                proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
                assert proc.stdin is not None
                for fi in range(n_frames):
                    t_sec = fi / float(fps)
                    page.evaluate(f"window.__setTime({t_sec:.4f}, {dur_s:.4f})")
                    png_bytes = page.screenshot(type="png", omit_background=True)
                    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
                    if img.size != (w, h):
                        img = img.resize((w, h))
                    proc.stdin.write(img.tobytes())
                proc.stdin.close()
                proc.wait(timeout=30)
                results.append(out_mov if (proc.returncode == 0 and out_mov.exists()) else None)
                if log_fn:
                    log_fn("PROGRESS", f"{idx}/{len(specs)} Xong đồ họa Tech UI ({tpl})")
            browser.close()
        return results
    except Exception as exc:
        if log_fn:
            log_fn("WARN", f"HTML Tech UI renderer fallback to Pillow: {exc}")
        return None
