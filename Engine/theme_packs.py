#!/usr/bin/env python3
"""
theme_packs.py - Cross-Platform (macOS + Windows) Cohesive Theme Packs Engine for CAedit v2.

Each Theme Pack bundles a complete, video-wide harmonized post-production kit:
  - 7-Tier Text Hierarchy (`hook_title`, `chapter_title`, `spec_callout`, `price_highlight`,
    `lower_third`, `emphasis_caption`, `cta_badge`): font, color, accent, letter_spacing,
    background pill, shadow, Y-zone, In/Out animation, and optional CapCut template/style link.
  - Sound Design Kit: locked SFX + volume per tier (`lower_third` silent by default) + cooldown.
  - Visual Effects & Transitions Kit: preferred chapter/B-Roll transitions & optional VFX.
  - Auto-Match Metadata: `target_modes`, `mood_tags`, `topic_keywords` so when the user leaves
    Theme Pack on "Tự động", CAedit reads the video's SRT/subtitles & mood and selects the best pack!

Also includes:
  - CapCut `ressdk_db` on-demand Font (`effect_type=10`) & Text Animation (`effect_type=35/37`) puller.
  - Reference Video 4x4 Contact Sheet extractor (`extract-ref-video`) for manual AI Cloud deep learning.
  - CLI (`list`, `seed`, `auto-match`, `save`, `delete`, `extract-ref-video`) called by SwiftUI Tab 1.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tempfile
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.request
import zipfile

from platform_compat import (
    IS_WIN,
    get_capcut_cache_effect_dir,
    get_capcut_cache_root,
    get_ffmpeg_hwaccel_args,
    get_theme_packs_dir_shared,
)


def get_theme_packs_dir() -> Path:
    """Cross-platform persistent storage directory for CAedit Theme Packs (~/Documents/CAedit_Data/Theme_Packs)."""
    p = get_theme_packs_dir_shared()
    p.mkdir(parents=True, exist_ok=True)
    return p


def _slugify(text: str) -> str:
    # Normalize common Vietnamese characters to clean ASCII slug
    vn_map = str.maketrans(
        "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
        "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ",
        "aaaaaaaaaaaaaaaaaeeeeeeeeeeeiiiiiooooooooooooooooouuuuuuuuuuuyyyyyd"
        "AAAAAAAAAAAAAAAAAEEEEEEEEEEEIIIIIOOOOOOOOOOOOOOOOOUUUUUUUUUUUYYYYYD",
    )
    s = str(text or "").translate(vn_map).lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:48] or "custom_pack"


# ---------------------------------------------------------------------------
# 1. BUILT-IN STARTER THEME PACKS (5 PRODUCTION-READY COHESIVE KITS)
# ---------------------------------------------------------------------------

STARTER_PACKS: List[Dict[str, Any]] = [
    {
        "id": "cinema_essay",
        "name": "Điện ảnh Tối giản",
        "subtitle": "Lấy cảm hứng Video Essay (zBWP7z1SbY0) · Chữ trắng ngà giãn chữ, chuyển động mượt",
        "builtin": True,
        "enabled": True,
        "target_modes": ["review", "vlog"],
        "mood_tags": ["cinematic", "editorial", "storytelling", "calm", "minimal", "deep", "essay"],
        "topic_keywords": [
            "điện ảnh", "phim", "bố cục", "ánh sáng", "câu chuyện", "cảm xúc", "tư duy",
            "bài học", "góc quay", "màu sắc", "kể chuyện", "chậm rãi", "tinh tế", "tối giản",
            "kinh nghiệm", "chia sẻ", "tâm sự", "tại sao", "nghệ thuật", "cinematic",
        ],
        "preview_palette": {"bg": "#0D0E10", "primary": "#F4F4F0", "accent": "#E8C07D", "secondary": "#B8B8B2"},
        "recommended_hyperframes": ["vv_yt_chapter_slate", "vv_yt_callout_pointer", "vv_yt_pro_con_verdict", "vv_tt_spec_pill"],
        "copywriting_vibe": "Điện ảnh tối giản & có nhân tính: giữ trọn mạch kể chuyện và các khoảng lặng hành động đắt giá (không cắt cụt giữa câu hay cắt mất cảnh minh họa sau câu dẫn); ưu tiên cắt thẳng sạch trong cùng bối cảnh, chỉ dùng film_blur/glide_fade ở chuyển chương thực sự không bị B-Roll che; chữ trắng ngà giãn chữ nhẹ 2–5 từ neo sát câu nói (có end_keyword tắt đúng nhịp), đặt linh hoạt vào khoảng trống sạch của khung hình, lower_third im lặng.",
        "transitions": {
            "chapter": ["film_blur", "glide_fade", "black_fade"],
            "broll": ["mix", "film_blur"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "minimal_cinematic",
            "sfx_cooldown_ms": 2000,
            "max_volume": 0.34,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "Montserrat-Bold",
                "text_color": "#F4F4F0",
                "accent_color": "#E8C07D",
                "font_size": 15.5,
                "letter_spacing": 0.14,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": 0.08,
                "y_port": 0.58,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "magic_reveal",
                "sfx_vol": 0.30,
                "min_dur_ms": 2000,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "Montserrat-Bold",
                "text_color": "#F4F4F0",
                "accent_color": "#E8C07D",
                "font_size": 13.5,
                "letter_spacing": 0.16,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.74,
                "y_port": 0.65,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "swish",
                "sfx_vol": 0.24,
                "min_dur_ms": 1800,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "Montserrat-Bold",
                "text_color": "#F0F0EC",
                "accent_color": "#E8C07D",
                "font_size": 12.2,
                "letter_spacing": 0.08,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.64,
                "y_port": -0.58,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ui_hint",
                "sfx_vol": 0.24,
                "min_dur_ms": 1600,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "Montserrat-Bold",
                "text_color": "#E8C07D",
                "accent_color": "#F4F4F0",
                "font_size": 14.5,
                "letter_spacing": 0.10,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.58,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.30,
                "min_dur_ms": 1800,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "Philosopher-Regular",
                "text_color": "#E4E4DC",
                "accent_color": "#E8C07D",
                "font_size": 11.2,
                "letter_spacing": 0.06,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.040,
                "bg_pill": False,
                "y_land": -0.70,
                "y_port": -0.63,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1400,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "PlayfairDisplay-Italic",
                "text_color": "#F4F4F0",
                "accent_color": "#E8C07D",
                "font_size": 13.0,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.040,
                "bg_pill": False,
                "y_land": -0.58,
                "y_port": -0.56,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1500,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "Montserrat-Bold",
                "text_color": "#F4F4F0",
                "accent_color": "#E8C07D",
                "font_size": 13.2,
                "letter_spacing": 0.12,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.60,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.28,
                "min_dur_ms": 1800,
            },
        },
    },
    {
        "id": "tech_review_1",
        "name": "Review Công nghệ 1 (Studio)",
        "subtitle": "Học từ dự án 1117 Nothing Phone 4a vs 4b · Movie Titles + Lightbulb · Title Here + Ding · Nhãn trắng im lặng",
        "builtin": True,
        "enabled": True,
        "target_modes": ["review"],
        "mood_tags": ["tech", "review", "informative", "clean", "studio", "unbox", "compare"],
        "topic_keywords": [
            "review", "đánh giá", "mở hộp", "unbox", "micro", "camera", "máy ảnh", "điện thoại",
            "laptop", "tai nghe", "sạc", "pin", "usb-c", "chống ồn", "lọc ồn", "thông số",
            "test", "giá", "ưu điểm", "nhược điểm", "hollyland", "sony", "dji", "iphone",
            "nothing", "màn hình", "hiệu năng", "bluetooth", "nam châm", "hộp sạc", "cổng", "kết nối",
        ],
        "preview_palette": {"bg": "#0F1115", "primary": "#F2F2E6", "accent": "#1B53FA", "secondary": "#FFFFFF"},
        "recommended_hyperframes": ["vv_yt_chapter_slate", "vv_yt_spec_sidebar", "vv_yt_callout_pointer", "vv_yt_ab_audio_meter", "vv_yt_vs_compare", "vv_yt_benchmark_bars", "vv_yt_pro_con_verdict"],
        "copywriting_vibe": "Chuẩn 1117 Nothing Phone Studio: đồng bộ 3 tầng chữ rõ ràng — Movie Titles trắng kem (#F2F2E6) + Lightbulb cho tên máy & thông số; Title Here xanh đậm (#1B53FA) + Ding cho tiêu đề chương/câu chốt; chữ trắng Oswald-Bold viền đen mảnh im lặng cho nhãn trạng thái A/B (Chưa cắm mic -> Đã cắm mic, ANC BẬT/TẮT). Giữ trọn mọi luận điểm & cảnh demo trực quan, luôn đóng chữ đúng lúc bằng end_keyword, đặt (x, y) động né mặt/chủ thể theo contact sheet, không đặt transition/Swish trên điểm cắt đã bị B-Roll phủ kín.",
        "transitions": {
            "chapter": ["film_flash", "zoom_switch", "film_blur"],
            "broll": ["fast_swipe", "pull_in"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "nothing_1117_clean",
            "sfx_cooldown_ms": 1200,
            "max_volume": 1.0,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "asset_or_native",
                "asset_name": "Title EN Movie Titles",
                "font_name": "Oswald-Bold",
                "text_color": "#F2F2E6",
                "accent_color": "#1B53FA",
                "font_size": 15.0,
                "letter_spacing": -0.05,
                "uppercase": True,
                "has_shadow": True,
                "bg_pill": False,
                "x_land": -0.56,
                "y_land": 0.34,
                "y_port": 0.58,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "lightbulb",
                "sfx_vol": 0.56,
                "min_dur_ms": 2000,
            },
            "chapter_title": {
                "render_mode": "asset_or_native",
                "asset_name": "Title Simple EN - Title Here",
                "font_name": "Oswald-Bold",
                "text_color": "#1B53FA",
                "accent_color": "#FFFFFF",
                "font_size": 15.0,
                "letter_spacing": 0.0,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": False,
                "y_land": -0.87,
                "y_port": -0.68,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 1.00,
                "min_dur_ms": 2000,
            },
            "spec_callout": {
                "render_mode": "asset_or_native",
                "asset_name": "Title EN Movie Titles",
                "font_name": "Oswald-Bold",
                "text_color": "#F2F2E6",
                "accent_color": "#1B53FA",
                "font_size": 15.0,
                "letter_spacing": -0.05,
                "uppercase": True,
                "has_shadow": True,
                "bg_pill": False,
                "x_land": -0.56,
                "y_land": 0.30,
                "y_port": 0.56,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "lightbulb",
                "sfx_vol": 0.56,
                "min_dur_ms": 2200,
            },
            "price_highlight": {
                "render_mode": "asset_or_native",
                "asset_name": "Title Simple EN - Title Here",
                "font_name": "Oswald-Bold",
                "text_color": "#1B53FA",
                "accent_color": "#FFFFFF",
                "font_size": 15.0,
                "letter_spacing": 0.0,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": False,
                "y_land": -0.87,
                "y_port": -0.66,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 1.00,
                "min_dur_ms": 2400,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#FFFFFF",
                "accent_color": "#1B53FA",
                "font_size": 12.0,
                "letter_spacing": 0.0,
                "uppercase": True,
                "has_shadow": True,
                "bg_pill": False,
                "x_land": -0.54,
                "y_land": 0.69,
                "y_port": -0.62,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 2000,
            },
            "emphasis_caption": {
                "render_mode": "asset_or_native",
                "asset_name": "Title EN Movie Titles",
                "font_name": "Oswald-Bold",
                "text_color": "#F2F2E6",
                "accent_color": "#1B53FA",
                "font_size": 15.0,
                "letter_spacing": -0.05,
                "uppercase": True,
                "has_shadow": True,
                "bg_pill": False,
                "x_land": -0.56,
                "y_land": 0.28,
                "y_port": 0.54,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "lightbulb",
                "sfx_vol": 0.56,
                "min_dur_ms": 2000,
            },
            "cta_badge": {
                "render_mode": "asset_or_native",
                "asset_name": "Title Simple EN - Title Here",
                "font_name": "Oswald-Bold",
                "text_color": "#1B53FA",
                "accent_color": "#FFFFFF",
                "font_size": 15.0,
                "letter_spacing": 0.0,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": False,
                "y_land": -0.87,
                "y_port": -0.66,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 1.00,
                "min_dur_ms": 2400,
            },
        },
    },
    {
        "id": "recap_tech_event",
        "name": "Recap Sự kiện Công nghệ & Âm thanh",
        "subtitle": "Tiêu đề ALL-CAPS dứt khoát, pill tối cho gian hàng/sản phẩm, nhịp cắt nhanh",
        "builtin": True,
        "enabled": True,
        "target_modes": ["recap", "review"],
        "mood_tags": ["event", "recap", "energetic", "tech", "audio", "launch", "showcase"],
        "topic_keywords": [
            "sự kiện", "triển lãm", "event", "gian hàng", "booth", "hội thảo", "ra mắt",
            "launch", "workshop", "trải nghiệm", "demo", "loa", "âm thanh", "audio",
            "flagship", "series", "sân khấu", "keynote", "xiaomi", "apple", "sony", "jbl",
        ],
        "preview_palette": {"bg": "#0A0C12", "primary": "#FFFFFF", "accent": "#38BDF8", "secondary": "#FFE02E"},
        "recommended_hyperframes": ["vv_yt_chapter_slate", "vv_yt_spec_sidebar", "vv_yt_callout_pointer", "vv_yt_vs_compare", "vv_tt_hook_banner", "vv_tt_spec_pill"],
        "copywriting_vibe": "Recap sự kiện quốc tế nhịp nhanh gãy gọn: chữ ALL-CAPS 2–4 từ dứt khoát bằng iCiel Panton Black & Oswald-Bold trên pill kính tối sâu, đánh dấu tên gian hàng/dòng sản phẩm/thông số nổi bật; phủ B-Roll toàn cảnh & cận cảnh chuẩn từng hành động, cắt sạch giữa các beat (không đặt transition ẩn dưới B-Roll), đóng chữ sát câu bằng end_keyword và giữ lower_third im lặng.",
        "transitions": {
            "chapter": ["fast_swipe", "lumin_flash", "zoom_switch"],
            "broll": ["fast_swipe", "glitch_blur"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "punchy_event",
            "sfx_cooldown_ms": 1200,
            "max_volume": 0.48,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#38BDF8",
                "font_size": 16.5,
                "letter_spacing": 0.06,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.060,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.56,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "magic_reveal",
                "sfx_vol": 0.44,
                "min_dur_ms": 1800,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#38BDF8",
                "font_size": 14.8,
                "letter_spacing": 0.07,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#0A1426D9",
                "bg_alpha": 0.85,
                "y_land": -0.78,
                "y_port": 0.62,
                "anim_in": "wipe_lr",
                "anim_out": "fade_out",
                "sfx_type": "popup",
                "sfx_vol": 0.36,
                "min_dur_ms": 1600,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#E0F2FE",
                "accent_color": "#38BDF8",
                "font_size": 13.5,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": -0.62,
                "y_port": -0.54,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ui_hint",
                "sfx_vol": 0.34,
                "min_dur_ms": 1600,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFE02E",
                "accent_color": "#FFFFFF",
                "font_size": 15.8,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.065,
                "bg_pill": False,
                "y_land": 0.54,
                "y_port": 0.52,
                "anim_in": "slam_in",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.44,
                "min_dur_ms": 1800,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Light",
                "text_color": "#E2E8F0",
                "accent_color": "#38BDF8",
                "font_size": 12.0,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#0F172ACC",
                "bg_alpha": 0.80,
                "y_land": -0.68,
                "y_port": -0.58,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1400,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black Italic",
                "text_color": "#FFFFFF",
                "accent_color": "#38BDF8",
                "font_size": 13.8,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": -0.58,
                "y_port": -0.52,
                "anim_in": "wipe_lr",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1500,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#38BDF8",
                "accent_color": "#FFFFFF",
                "font_size": 14.5,
                "letter_spacing": 0.05,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.54,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.42,
                "min_dur_ms": 1800,
            },
        },
    },
    {
        "id": "travel_vlog",
        "name": "Vlog Du lịch & Đời sống",
        "subtitle": "Font Tiếng Việt mềm mại HFWaydek-Vietnamese & Quicksand, tone kem ấm, nhịp cắt Vlog gọn gàng",
        "builtin": True,
        "enabled": True,
        "target_modes": ["vlog"],
        "mood_tags": ["travel", "vlog", "warm", "lifestyle", "chill", "daily", "story", "food"],
        "topic_keywords": [
            "du lịch", "chuyến đi", "vlog", "biển", "núi", "đà lạt", "phú quốc", "hà nội",
            "sài gòn", "cafe", "cà phê", "khách sạn", "homestay", "check-in", "một ngày",
            "cuối tuần", "hoàng hôn", "bình minh", "đường phố", "sân bay", "hành trình",
            "quán ăn", "ăn thử", "phở", "bún", "cơm", "món ăn", "nước dùng", "đồ ăn", "quán",
        ],
        "preview_palette": {"bg": "#15120E", "primary": "#FFF6E5", "accent": "#F4A261", "secondary": "#E9C46A"},
        "recommended_hyperframes": ["vv_yt_chapter_slate", "vv_yt_pro_con_verdict", "vv_tt_spec_pill", "vv_tt_price_verdict"],
        "copywriting_vibe": "Nhật ký ăn uống & du lịch tự nhiên có nhân tính (học từ bản sửa tay Vlog Phở Kim Liên): giữ trọn mạch kể chuyện đến tận outro và GIỮ các khoảnh khắc hành động ăn thử/trải nghiệm sau câu dẫn (không cắt mất cảnh gắp/húp sau khi Host giới thiệu!); chỉ bỏ vấp, đếm nhịp và chuyện hậu trường; phủ B-Roll (nấu ăn, món ăn, không gian, menu) đúng câu thoại tương ứng, không đặt transition/Swish lên cắt A-Roll đã bị B-Roll phủ kín; dùng font Tiếng Việt mềm mại (HFWaydek-Vietnamese, Quicksand-Bold, HFPoet-Vietnamese — tuyệt đối không dùng Rubik) với nhãn 2–5 từ đóng đúng nhịp bằng end_keyword, lower_third cảm nhận luôn im lặng.",
        "transitions": {
            "chapter": ["film_blur", "glide_fade", "cluster_wipe"],
            "broll": ["mix", "film_blur"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "warm_soft",
            "sfx_cooldown_ms": 1600,
            "max_volume": 0.42,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "Quicksand-Bold",
                "text_color": "#FFF6E5",
                "accent_color": "#F4A261",
                "font_size": 16.0,
                "letter_spacing": 0.06,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.56,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "magic_reveal",
                "sfx_vol": 0.36,
                "min_dur_ms": 1800,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "Quicksand-Bold",
                "text_color": "#FFF6E5",
                "accent_color": "#E9C46A",
                "font_size": 14.5,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.74,
                "y_port": -0.64,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "popup",
                "sfx_vol": 0.32,
                "min_dur_ms": 1600,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "HFWaydek-Vietnamese",
                "text_color": "#FFF6E5",
                "accent_color": "#F4A261",
                "font_size": 14.0,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.64,
                "y_port": -0.62,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ui_hint",
                "sfx_vol": 0.30,
                "min_dur_ms": 1500,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "Quicksand-Bold",
                "text_color": "#E9C46A",
                "accent_color": "#FFF6E5",
                "font_size": 14.5,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.56,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.38,
                "min_dur_ms": 1800,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "HFWaydek-Vietnamese",
                "text_color": "#F3E8D6",
                "accent_color": "#F4A261",
                "font_size": 14.0,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.040,
                "bg_pill": False,
                "y_land": -0.66,
                "y_port": -0.64,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1200,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "HFPoet-Vietnamese",
                "text_color": "#FFF6E5",
                "accent_color": "#F4A261",
                "font_size": 13.5,
                "letter_spacing": 0.03,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.040,
                "bg_pill": False,
                "y_land": -0.58,
                "y_port": -0.58,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1400,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "Quicksand-Bold",
                "text_color": "#FFF6E5",
                "accent_color": "#E9C46A",
                "font_size": 14.0,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.56,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.34,
                "min_dur_ms": 1600,
            },
        },
    },
    {
        "id": "recap_store_opening",
        "name": "Recap Mở bán & Khai trương",
        "subtitle": "Tương phản cao Trắng–Vàng–Cam, nhấn mạnh ưu đãi, mốc giờ & không khí đông vui",
        "builtin": True,
        "enabled": True,
        "target_modes": ["recap"],
        "mood_tags": ["opening", "retail", "hype", "sale", "crowd", "promo", "store"],
        "topic_keywords": [
            "khai trương", "mở bán", "cửa hàng", "store", "showroom", "xếp hàng", "khách hàng",
            "ưu đãi", "giảm giá", "deal", "voucher", "quà tặng", "đông nghẹt", "không khí",
            "ngày đầu", "săn sale", "khuyến mãi", "chi nhánh", "flagship store",
        ],
        "preview_palette": {"bg": "#120D0B", "primary": "#FFFFFF", "accent": "#FFD60A", "secondary": "#FF5A36"},
        "recommended_hyperframes": ["vv_yt_chapter_slate", "vv_yt_pro_con_verdict", "vv_tt_hook_banner", "vv_tt_price_verdict"],
        "copywriting_vibe": "Sôi động, bắt mắt kiểu khai trương/mở bán: nhấn cực rõ mốc giờ, ưu đãi, số lượng khách và tên cửa hàng bằng iCiel Panton Black tương phản cao; cắt nhịp nhanh dứt khoát, không đặt transition ẩn dưới B-Roll, luôn kết thúc chữ gọn đúng câu bằng end_keyword và giữ lower_third địa chỉ/mốc giờ im lặng.",
        "transitions": {
            "chapter": ["fast_swipe", "lumin_flash", "diagonal_wipes"],
            "broll": ["fast_swipe", "pull_in"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "hype_retail",
            "sfx_cooldown_ms": 1200,
            "max_volume": 0.48,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#FFD60A",
                "font_size": 16.8,
                "letter_spacing": 0.05,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.065,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.56,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "magic_reveal",
                "sfx_vol": 0.44,
                "min_dur_ms": 1800,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#FF5A36",
                "font_size": 14.8,
                "letter_spacing": 0.06,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#FF5A36E0",
                "bg_alpha": 0.88,
                "y_land": -0.78,
                "y_port": 0.62,
                "anim_in": "wipe_lr",
                "anim_out": "fade_out",
                "sfx_type": "popup",
                "sfx_vol": 0.38,
                "min_dur_ms": 1600,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#FFD60A",
                "font_size": 13.8,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#111111CC",
                "bg_alpha": 0.82,
                "y_land": -0.62,
                "y_port": -0.54,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ui_hint",
                "sfx_vol": 0.34,
                "min_dur_ms": 1600,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFD60A",
                "accent_color": "#FF5A36",
                "font_size": 16.2,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.070,
                "bg_pill": False,
                "y_land": 0.54,
                "y_port": 0.52,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.44,
                "min_dur_ms": 1800,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Light",
                "text_color": "#F5F5F5",
                "accent_color": "#FFD60A",
                "font_size": 12.2,
                "letter_spacing": 0.03,
                "uppercase": False,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#111111C0",
                "bg_alpha": 0.78,
                "y_land": -0.68,
                "y_port": -0.58,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1400,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black Italic",
                "text_color": "#FFFFFF",
                "accent_color": "#FFD60A",
                "font_size": 14.0,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.060,
                "bg_pill": False,
                "y_land": -0.58,
                "y_port": -0.52,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "lightbulb",
                "sfx_vol": 0.34,
                "min_dur_ms": 1500,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFD60A",
                "accent_color": "#FFFFFF",
                "font_size": 15.0,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#111111D9",
                "bg_alpha": 0.86,
                "y_land": 0.56,
                "y_port": 0.54,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.42,
                "min_dur_ms": 1800,
            },
        },
    },
    {
        "id": "vv_youtube",
        "name": "Review Công nghệ 2 — YouTube 16:9",
        "subtitle": "Style Review Công nghệ 2 (16:9) · Font iCiel Panton · Xanh Đại Dương (#0EA5E9) · Liquid Glass",
        "builtin": True,
        "enabled": True,
        "target_modes": ["review", "recap"],
        "mood_tags": ["tech", "review", "youtube", "ocean", "glass", "modern", "studio", "compare", "water"],
        "topic_keywords": [
            "youtube", "review", "đánh giá", "so sánh", "benchmark", "thông số", "mở hộp", "unbox",
            "trải nghiệm", "điện thoại", "laptop", "micro", "camera", "tai nghe", "phụ kiện",
            "pin", "màn hình", "công nghệ", "ưu điểm", "nhược điểm", "giá bán", "ocean glass",
        ],
        "preview_palette": {"bg": "#081220", "primary": "#F8FAFC", "accent": "#0EA5E9", "secondary": "#38BDF8"},
        "recommended_hyperframes": ["vv_yt_chapter_slate", "vv_yt_spec_sidebar", "vv_yt_callout_pointer", "vv_yt_ab_audio_meter", "vv_yt_vs_compare", "vv_yt_benchmark_bars", "vv_yt_pro_con_verdict"],
        "copywriting_vibe": "Style Review Công nghệ 2 (16:9 ngang) trên bảng màu Mệnh Thủy sang trọng (Xanh Đại Dương #0EA5E9 · Xanh Băng #38BDF8 · Vàng Sâm-panh #FCD34D · Kính mờ Liquid Glass): cắt thoại gãy gọn bỏ vấp nhưng giữ trọn mọi luận điểm và cảnh demo trực quan sau câu dẫn; không đặt transition/Swish trên cắt A-Roll đã bị B-Roll che; dùng font iCiel Panton Black cho tiêu đề/thông số/giá, iCiel Panton Light cho nhãn phụ & trạng thái A/B im lặng (đóng chữ sát câu nói bằng end_keyword); ưu tiên 2–5 HyperFrames Liquid Glass 16:9 (vv_yt_chapter_slate, vv_yt_spec_sidebar, vv_yt_callout_pointer, vv_yt_ab_audio_meter, vv_yt_vs_compare, vv_yt_benchmark_bars, vv_yt_pro_con_verdict).",
        "transitions": {
            "chapter": ["film_blur", "fast_swipe", "zoom_switch"],
            "broll": ["mix", "fast_swipe"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "vv_ocean_studio",
            "sfx_cooldown_ms": 1300,
            "max_volume": 0.44,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#F8FAFC",
                "accent_color": "#38BDF8",
                "font_size": 16.5,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": 0.56,
                "y_port": 0.54,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "magic_reveal",
                "sfx_vol": 0.40,
                "min_dur_ms": 2000,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#F8FAFC",
                "accent_color": "#38BDF8",
                "font_size": 14.5,
                "letter_spacing": 0.06,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#07223CD9",
                "bg_alpha": 0.84,
                "y_land": -0.78,
                "y_port": 0.60,
                "anim_in": "wipe_lr",
                "anim_out": "fade_out",
                "sfx_type": "popup",
                "sfx_vol": 0.34,
                "min_dur_ms": 1800,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#E0F2FE",
                "accent_color": "#0EA5E9",
                "font_size": 14.0,
                "letter_spacing": 0.03,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": -0.64,
                "y_port": 0.52,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ui_hint",
                "sfx_vol": 0.32,
                "min_dur_ms": 1800,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FCD34D",
                "accent_color": "#38BDF8",
                "font_size": 16.0,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.060,
                "bg_pill": False,
                "y_land": 0.54,
                "y_port": 0.52,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.42,
                "min_dur_ms": 2000,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Light",
                "text_color": "#E0F2FE",
                "accent_color": "#38BDF8",
                "font_size": 12.5,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#081628CC",
                "bg_alpha": 0.78,
                "y_land": -0.72,
                "y_port": -0.56,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1400,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black Italic",
                "text_color": "#F8FAFC",
                "accent_color": "#38BDF8",
                "font_size": 14.0,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": -0.60,
                "y_port": -0.48,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "lightbulb",
                "sfx_vol": 0.30,
                "min_dur_ms": 1600,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#F8FAFC",
                "accent_color": "#FCD34D",
                "font_size": 14.5,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#0369A1E0",
                "bg_alpha": 0.88,
                "y_land": 0.56,
                "y_port": 0.52,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.38,
                "min_dur_ms": 2000,
            },
        },
    },
    {
        "id": "vv_tiktok",
        "name": "Review Công nghệ 2 — TikTok 9:16",
        "subtitle": "Style Review Công nghệ 2 dọc 9:16 · Font iCiel Panton · Xanh Đại Dương + Vàng Highlight · Liquid Glass",
        "builtin": True,
        "enabled": True,
        "target_modes": ["review", "vlog", "recap"],
        "mood_tags": ["tiktok", "shorts", "reels", "vertical", "fast", "punchy", "ocean", "glass", "tech", "water"],
        "topic_keywords": [
            "tiktok", "shorts", "reels", "review nhanh", "trên tay nhanh", "mẹo", "bí quyết",
            "top", "so sánh nhanh", "3 giây", "giá rẻ", "đáng mua", "ocean glass",
        ],
        "preview_palette": {"bg": "#061120", "primary": "#FFFFFF", "accent": "#0EA5E9", "secondary": "#FFE047"},
        "recommended_hyperframes": ["vv_tt_hook_banner", "vv_tt_spec_pill", "vv_tt_feature_ring", "vv_tt_ab_state_badge", "vv_tt_price_verdict"],
        "copywriting_vibe": "Style Review Công nghệ 2 dọc 9:16 (TikTok/Reels/Shorts) trên bảng màu Mệnh Thủy sang trọng (Xanh Đại Dương #0EA5E9 · Xanh Băng #38BDF8 · Vàng Điểm Nhấn #FFE047 · Kính mờ Liquid Glass): móc câu 0–3s cực bén bằng Hook iCiel Panton Black viền sắc, nhịp jump-cut gọn sạch nhưng không cắt mất khoảnh khắc hành động/demo, không đặt transition ẩn dưới B-Roll, đóng chữ đúng nhịp nói bằng end_keyword, né tuyệt đối cột nút phải & vùng caption đáy TikTok; ưu tiên HyperFrames 9:16 chuẩn safe-zone (vv_tt_hook_banner, vv_tt_spec_pill, vv_tt_feature_ring, vv_tt_ab_state_badge, vv_tt_price_verdict).",
        "transitions": {
            "chapter": ["zoom_switch", "fast_swipe", "film_blur"],
            "broll": ["fast_swipe", "pull_in"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "vv_tiktok_punchy",
            "sfx_cooldown_ms": 1000,
            "max_volume": 0.48,
            "transition_sfx": "whoosh",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#FFE047",
                "font_size": 17.5,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.075,
                "bg_pill": False,
                "y_land": 0.54,
                "y_port": 0.52,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "magic_reveal",
                "sfx_vol": 0.44,
                "min_dur_ms": 1800,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#38BDF8",
                "font_size": 14.5,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#0284C7E6",
                "bg_alpha": 0.88,
                "y_land": 0.58,
                "y_port": 0.58,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "popup",
                "sfx_vol": 0.38,
                "min_dur_ms": 1500,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#F8FAFC",
                "accent_color": "#38BDF8",
                "font_size": 14.5,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.070,
                "bg_pill": False,
                "y_land": -0.60,
                "y_port": 0.46,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ui_hint",
                "sfx_vol": 0.36,
                "min_dur_ms": 1500,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFE047",
                "accent_color": "#0EA5E9",
                "font_size": 17.0,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.080,
                "bg_pill": False,
                "y_land": 0.50,
                "y_port": 0.48,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.46,
                "min_dur_ms": 1800,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#E0F2FE",
                "accent_color": "#38BDF8",
                "font_size": 12.5,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#081A30D4",
                "bg_alpha": 0.82,
                "y_land": -0.68,
                "y_port": -0.52,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": None,
                "sfx_vol": 0.0,
                "min_dur_ms": 1200,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#FFE047",
                "font_size": 15.5,
                "letter_spacing": 0.02,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.075,
                "bg_pill": False,
                "y_land": -0.54,
                "y_port": -0.46,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "lightbulb",
                "sfx_vol": 0.32,
                "min_dur_ms": 1400,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#FFE047",
                "font_size": 15.0,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": False,
                "bg_pill": True,
                "bg_color": "#0369A1EA",
                "bg_alpha": 0.90,
                "y_land": 0.52,
                "y_port": 0.50,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.42,
                "min_dur_ms": 1800,
            },
        },
    },
]


STARTER_PACK_SCHEMA_VERSION = 10


def ensure_starter_packs(packs_dir: Optional[Path] = None) -> Path:
    """Seed built-in starter packs (upgrades untouched built-ins when schema version advances; never overwrites custom packs)."""
    d = packs_dir or get_theme_packs_dir()
    d.mkdir(parents=True, exist_ok=True)
    legacy_builtin_names = {"VV YouTube (Ocean Glass 16:9)", "VV TikTok (Ocean Glass 9:16)"}
    for pack in STARTER_PACKS:
        fp = d / f"{pack['id']}.json"
        should_write = not fp.is_file()
        if not should_write:
            try:
                cur = json.loads(fp.read_text(encoding="utf-8"))
                if cur.get("builtin") and int(cur.get("pack_version", 1)) < STARTER_PACK_SCHEMA_VERSION:
                    updated = dict(pack)
                    old_name = str(cur.get("name") or "")
                    updated["name"] = pack["name"] if (not old_name or old_name in legacy_builtin_names) else old_name
                    updated["pack_version"] = STARTER_PACK_SCHEMA_VERSION
                    fp.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
                    continue
            except Exception:
                pass
        if should_write:
            out = dict(pack)
            out["pack_version"] = STARTER_PACK_SCHEMA_VERSION
            fp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return d


def load_all_theme_packs(packs_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    d = ensure_starter_packs(packs_dir)
    packs: List[Dict[str, Any]] = []
    for fp in sorted(d.glob("*.json")):
        if fp.name.startswith(".") or fp.name.startswith("_"):
            continue
        try:
            obj = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and obj.get("id") and obj.get("name"):
                packs.append(obj)
        except Exception:
            continue
    # Built-ins first in canonical order, then custom packs alphabetically
    builtin_order = {p["id"]: i for i, p in enumerate(STARTER_PACKS)}
    packs.sort(key=lambda p: (0 if p["id"] in builtin_order else 1, builtin_order.get(p["id"], 999), p["name"].lower()))
    return packs


def get_theme_pack_by_id(pack_id: str, packs_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    pid = str(pack_id or "").strip()
    if not pid or pid == "auto":
        return None
    for p in load_all_theme_packs(packs_dir):
        if p.get("id") == pid:
            return p
    return None


def save_theme_pack(pack_data: Dict[str, Any], packs_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Validate, normalize, and save a new or updated Theme Pack JSON."""
    d = ensure_starter_packs(packs_dir)
    name = str(pack_data.get("name") or "").strip() or "Bộ Chủ Đề Mới"
    pid = str(pack_data.get("id") or "").strip()
    if not pid:
        base_slug = _slugify(name)
        pid = base_slug
        idx = 2
        while (d / f"{pid}.json").exists():
            pid = f"{base_slug}_{idx}"
            idx += 1

    # Merge missing role fields from cinema_essay / tech_review_1 safe defaults so partial AI JSON always works!
    fallback_roles = STARTER_PACKS[0]["text_roles"]
    raw_roles = pack_data.get("text_roles") if isinstance(pack_data.get("text_roles"), dict) else {}
    normalized_roles: Dict[str, Dict[str, Any]] = {}
    for role_key, def_cfg in fallback_roles.items():
        merged = dict(def_cfg)
        user_cfg = raw_roles.get(role_key)
        if isinstance(user_cfg, dict):
            merged.update({k: v for k, v in user_cfg.items() if v is not None})
            if "sfx_type" in user_cfg and user_cfg["sfx_type"] in (None, "", "null", "none", "silent"):
                merged["sfx_type"] = None
        normalized_roles[role_key] = merged

    raw_pal = pack_data.get("preview_palette") if isinstance(pack_data.get("preview_palette"), dict) else {}
    palette = {
        "bg": str(raw_pal.get("bg") or "#0E1014"),
        "primary": str(raw_pal.get("primary") or normalized_roles["hook_title"].get("text_color") or "#FFFFFF"),
        "accent": str(raw_pal.get("accent") or normalized_roles["price_highlight"].get("text_color") or "#FFE02E"),
        "secondary": str(raw_pal.get("secondary") or normalized_roles["lower_third"].get("text_color") or "#B8B8B2"),
    }

    raw_tr = pack_data.get("transitions") if isinstance(pack_data.get("transitions"), dict) else {}
    transitions = {
        "chapter": [str(x) for x in (raw_tr.get("chapter") or ["blur_switch", "mix"]) if x],
        "broll": [str(x) for x in (raw_tr.get("broll") or ["mix"]) if x],
        "preferred_vfx": [str(x) for x in (raw_tr.get("preferred_vfx") or []) if x],
    }

    raw_snd = pack_data.get("sound_profile") if isinstance(pack_data.get("sound_profile"), dict) else {}
    sound_profile = {
        "style": str(raw_snd.get("style") or "balanced"),
        "sfx_cooldown_ms": int(raw_snd.get("sfx_cooldown_ms") or 1400),
        "max_volume": float(raw_snd.get("max_volume") or 0.42),
        "transition_sfx": str(raw_snd.get("transition_sfx") or "swish"),
    }

    clean_pack: Dict[str, Any] = {
        "id": pid,
        "name": name,
        "subtitle": str(pack_data.get("subtitle") or pack_data.get("copywriting_vibe") or "Bộ chủ đề tùy chỉnh học từ video mẫu")[:140],
        "builtin": bool(pack_data.get("builtin", False)),
        "enabled": bool(pack_data.get("enabled", True)),
        "target_modes": [str(m).lower() for m in (pack_data.get("target_modes") or ["review"]) if m],
        "mood_tags": [str(t).lower() for t in (pack_data.get("mood_tags") or []) if t],
        "topic_keywords": [str(k).lower() for k in (pack_data.get("topic_keywords") or []) if k],
        "preview_palette": palette,
        "copywriting_vibe": str(pack_data.get("copywriting_vibe") or ""),
        "transitions": transitions,
        "sound_profile": sound_profile,
        "text_roles": normalized_roles,
    }
    out_fp = d / f"{pid}.json"
    out_fp.write_text(json.dumps(clean_pack, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean_pack


def delete_theme_pack(pack_id: str, packs_dir: Optional[Path] = None) -> bool:
    d = ensure_starter_packs(packs_dir)
    fp = d / f"{pack_id}.json"
    if fp.is_file():
        fp.unlink()
        return True
    return False


# ---------------------------------------------------------------------------
# 2. AUTO-MATCH THEME PACK FROM SRT SUBTITLES & MOOD (WHEN PACK == "auto")
# ---------------------------------------------------------------------------

def auto_select_theme_pack(
    mode: str = "review",
    srt_text: str = "",
    hints_text: str = "",
    vibe_text: str = "",
    packs_dir: Optional[Path] = None,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    Analyze the video's SRT transcript, product/folder hints, detected vibe, and mode to
    automatically pick the best-matching enabled Theme Pack!
    """
    packs = [p for p in load_all_theme_packs(packs_dir) if p.get("enabled", True)]
    if not packs:
        return None, ""
    mode_low = str(mode or "review").lower().strip()
    if mode_low == "food_silent":
        return None, "Food Silent giữ nguyên bộ chữ ẩm thực chuyên dụng"

    corpus = f"{srt_text}\n{hints_text}\n{vibe_text}".lower()
    best_pack = packs[0]
    best_score = -1e9
    best_hits: List[str] = []

    for pack in packs:
        sc = 0.0
        hits: List[str] = []
        tmodes = [str(m).lower() for m in (pack.get("target_modes") or [])]
        if mode_low in tmodes:
            sc += 12.0
            # Slight preference for packs specialized specifically for this mode
            if len(tmodes) == 1:
                sc += 2.0
        else:
            sc -= 5.0

        for kw in pack.get("topic_keywords") or []:
            k = str(kw).lower().strip()
            if len(k) >= 2 and k in corpus:
                cnt = min(4, corpus.count(k))
                sc += 2.8 + 0.6 * cnt
                if len(hits) < 5:
                    hits.append(k)

        for tag in pack.get("mood_tags") or []:
            t = str(tag).lower().strip()
            if len(t) >= 3 and t in corpus:
                sc += 2.0
                if len(hits) < 5 and t not in hits:
                    hits.append(t)

        # Emotional / Vibe tie-breakers
        pid = str(pack.get("id") or "")
        if any(w in vibe_text.lower() for w in ("cinematic", "story", "calm", "emotional", "essay", "điện ảnh", "sâu lắng")):
            if pid == "cinema_essay" or "cinematic" in (pack.get("mood_tags") or []):
                sc += 5.5
        if any(w in vibe_text.lower() for w in ("energetic", "fast", "hype", "sôi động")):
            if pid.startswith("recap_"):
                sc += 3.0

        if sc > best_score:
            best_score = sc
            best_pack = pack
            best_hits = hits

    if best_hits:
        reason = f"Tự động chọn '{best_pack['name']}' (khớp sub/mood: {', '.join(best_hits[:4])})"
    else:
        reason = f"Tự động chọn '{best_pack['name']}' (phù hợp chế độ {mode_low.upper()})"
    return best_pack, reason


# ---------------------------------------------------------------------------
# 3. CAPCUT FONT (`effect_type=10`) & TEXT ANIMATION (`effect_type=35/37`) PULLER
# ---------------------------------------------------------------------------

_FONT_CACHE_MEM: Optional[Dict[str, Tuple[str, str, str]]] = None


def _scan_cached_capcut_fonts() -> Dict[str, Tuple[str, str, str]]:
    """Scan already-cached .ttf/.otf files inside CapCut Cache/effect/ (including generic `font.ttf` via PIL family metadata!)."""
    global _FONT_CACHE_MEM
    if _FONT_CACHE_MEM is not None:
        return _FONT_CACHE_MEM
    out: Dict[str, Tuple[str, str, str]] = {}
    eff_root = get_capcut_cache_effect_dir()
    try:
        from PIL import ImageFont  # type: ignore
    except Exception:
        ImageFont = None  # type: ignore

    if eff_root.is_dir():
        for ext in ("*.ttf", "*.otf"):
            for fp in eff_root.rglob(ext):
                if "_tmp" in str(fp):
                    continue
                stem = fp.stem
                eid = fp.parent.parent.name if fp.parent.parent != eff_root else fp.parent.name
                display_title = stem
                keys_to_index: List[str] = []
                if eid:
                    keys_to_index.append(eid.lower())
                norm_stem = re.sub(r"[^a-z0-9]+", "", stem.lower())
                if norm_stem and norm_stem != "font":
                    keys_to_index.append(norm_stem)
                if ImageFont is not None:
                    try:
                        ft = ImageFont.truetype(str(fp), 24)
                        fam, style = ft.getname()
                        full_fam = f"{fam} {style}".strip() if style and style.lower() != "regular" else (fam or stem)
                        if stem.lower() == "font" and fam:
                            display_title = full_fam
                        for cand in (fam, full_fam):
                            nk = re.sub(r"[^a-z0-9]+", "", str(cand or "").lower())
                            if nk and nk != "font":
                                keys_to_index.append(nk)
                    except Exception:
                        pass
                for k in keys_to_index:
                    out.setdefault(k, (str(fp), eid, display_title))

    # Also scan installed User / System Fonts (macOS ~/Library/Fonts, /Library/Fonts; Windows Fonts)
    # CapCut macOS supports native System Fonts cleanly with `font_resource_id=""` and `fonts=[]`!
    sys_font_dirs: List[Path] = (
        [Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts", Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts"]
        if IS_WIN
        else [Path.home() / "Library" / "Fonts", Path("/Library/Fonts")]
    )
    for sdir in sys_font_dirs:
        if not sdir.is_dir():
            continue
        for ext in ("*.otf", "*.ttf"):
            for fp in sorted(sdir.glob(ext)):
                stem = fp.stem
                display_title = stem
                keys_to_index = []
                norm_stem = re.sub(r"[^a-z0-9]+", "", stem.lower())
                if norm_stem:
                    keys_to_index.append(norm_stem)
                if ImageFont is not None:
                    try:
                        ft = ImageFont.truetype(str(fp), 24)
                        fam, style = ft.getname()
                        full_fam = f"{fam} {style}".strip() if style and style.lower() != "regular" else (fam or stem)
                        if fam:
                            display_title = full_fam
                        for cand in (full_fam, fam):
                            nk = re.sub(r"[^a-z0-9]+", "", str(cand or "").lower())
                            if nk:
                                keys_to_index.append(nk)
                    except Exception:
                        pass
                for k in keys_to_index:
                    out.setdefault(k, (str(fp), "", display_title))

    _FONT_CACHE_MEM = out
    return out


# Fonts known to have broken Vietnamese diacritics (Ơ, Ư, Ế, Ở, Ự) -> redirect cleanly to soft CapCut Vietnamese fonts!
_BROKEN_VN_FONT_FALLBACKS: Dict[str, str] = {
    "rubik": "HFWaydek-Vietnamese",
    "rubikmedium": "HFWaydek-Vietnamese",
    "rubikregular": "HFWaydek-Vietnamese",
    "rubikbold": "Quicksand-Bold",
}


def resolve_or_pull_font(
    font_name: str,
    log_fn: Optional[Callable[[str, str], None]] = None,
) -> Optional[Tuple[str, str, str]]:
    """
    Resolve a font name (e.g. 'HFWaydek-Vietnamese', 'Quicksand-Bold', 'Montserrat-Bold', 'Oswald-Bold')
    to `(font_file_path, effect_id, font_title)`.
    Checks local CapCut Cache/effect/ first (including `font.ttf` Vietnamese fonts); if missing, pulls from CapCut ressdk_db!
    """
    if not font_name:
        return None
    req_norm = re.sub(r"[^a-z0-9]+", "", font_name.lower())
    if req_norm in _BROKEN_VN_FONT_FALLBACKS:
        font_name = _BROKEN_VN_FONT_FALLBACKS[req_norm]
        req_norm = re.sub(r"[^a-z0-9]+", "", font_name.lower())
    cached = _scan_cached_capcut_fonts()

    # 1. Exact or prefix match in local CapCut font cache (instant!)
    if req_norm in cached:
        return cached[req_norm]
    for k, val in cached.items():
        if req_norm in k or k in req_norm:
            return val

    # 2. Search CapCut ressdk_db (`effect_type == 10`) and pull ZIP on demand!
    db_glob = str(get_capcut_cache_root() / "ressdk_db" / "**" / "*.db")
    best_node: Optional[Dict[str, Any]] = None
    best_exp = -1
    for dbf in glob.glob(db_glob, recursive=True):
        try:
            conn = sqlite3.connect(f"file:{dbf}?mode=ro", uri=True)
            cols = [c[1] for c in conn.execute("PRAGMA table_info(http_cache)").fetchall()]
            if "response_body" not in cols:
                conn.close()
                continue
            rows = conn.execute(
                "SELECT response_body FROM http_cache WHERE response_body LIKE '%\"effect_type\":10%'"
            ).fetchall()
            conn.close()
        except Exception:
            continue
        for (raw,) in rows:
            if isinstance(raw, (bytes, bytearray)):
                raw = raw.decode("utf-8", errors="ignore")
            try:
                data = json.loads(raw)
            except Exception:
                continue
            stack: List[Any] = [data]
            while stack:
                n = stack.pop()
                if isinstance(n, dict):
                    if n.get("effect_type") == 10 and n.get("effect_id") and n.get("item_urls"):
                        title = str(n.get("title") or n.get("name") or "")
                        tnorm = re.sub(r"[^a-z0-9]+", "", title.lower())
                        if tnorm and (tnorm == req_norm or req_norm in tnorm or tnorm in req_norm):
                            m = re.search(r"x-expires=(\d+)", str(n["item_urls"][0]))
                            exp = int(m.group(1)) if m else 0
                            if exp > best_exp:
                                best_exp = exp
                                best_node = n
                    else:
                        for v in n.values():
                            if isinstance(v, (dict, list)):
                                stack.append(v)
                elif isinstance(n, list):
                    for v in n:
                        if isinstance(v, (dict, list)):
                            stack.append(v)

    if best_node is None:
        return None

    eid = str(best_node["effect_id"])
    md5 = str(best_node.get("md5") or "")
    title = str(best_node.get("title") or font_name)
    effect_parent = get_capcut_cache_effect_dir() / eid

    # Check if already extracted under eid/
    if effect_parent.is_dir():
        for ext in ("*.ttf", "*.otf"):
            found = list(effect_parent.rglob(ext))
            if found:
                res = (str(found[0]), eid, title)
                cached[req_norm] = res
                return res

    # Download ZIP from CapCut CDN
    ctx = ssl._create_unverified_context()
    blob: Optional[bytes] = None
    for url in best_node.get("item_urls") or []:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CapCut/5.0"})
            with urllib.request.urlopen(req, context=ctx, timeout=18) as resp:
                data = resp.read()
            if data and zipfile.is_zipfile(io.BytesIO(data)):
                blob = data
                break
        except Exception:
            continue

    if blob is None:
        return None

    if not md5:
        md5 = hashlib.md5(blob).hexdigest()
    target_dir = effect_parent / md5
    try:
        effect_parent.mkdir(parents=True, exist_ok=True)
        tmp_dir = Path(tempfile.mkdtemp(prefix=".fontpull_", dir=str(effect_parent)))
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                tmp_res = tmp_dir.resolve()
                for m_info in zf.infolist():
                    dest = (tmp_dir / m_info.filename).resolve()
                    if str(dest).startswith(str(tmp_res)):
                        zf.extract(m_info, tmp_dir)
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)
            os.replace(str(tmp_dir), str(target_dir))
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise
        for ext in ("*.ttf", "*.otf"):
            found = list(target_dir.rglob(ext))
            if found:
                res = (str(found[0]), eid, title)
                cached[req_norm] = res
                if log_fn:
                    log_fn("FontPull", f"Pulled CapCut font '{title}' ({eid}) -> {found[0].name}")
                return res
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------------
# 4. REFERENCE VIDEO 4x4 CONTACT SHEET EXTRACTOR (FOR AI CLOUD DEEP LEARNING)
# ---------------------------------------------------------------------------

def extract_reference_video_sheet(video_path: str) -> Dict[str, Any]:
    """
    Sample 16 clean frames across a user-chosen reference video (in memory via FFmpeg -> single
    4x4 JPEG contact sheet) so the user can attach 1 image + 1 prompt to AI Cloud to learn its
    complete Theme Pack (Text + Animation + Transition + Sound Vibe)!
    """
    vp = Path(video_path)
    if not vp.is_file():
        return {"ok": False, "error": f"Không tìm thấy video: {video_path}"}

    # Probe duration via ffprobe
    dur_sec = 0.0
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(vp),
            ],
            text=True,
            timeout=15,
        ).strip()
        dur_sec = max(1.0, float(out or 0.0))
    except Exception:
        dur_sec = 60.0

    # Pick 16 timestamps: emphasize intro (1.5s, 4s, 8s) + evenly spread through the video
    if dur_sec <= 20.0:
        stamps = [round(dur_sec * (i + 0.5) / 16.0, 2) for i in range(16)]
    else:
        early = [min(dur_sec - 0.5, t) for t in (1.5, 4.0, 8.0)]
        rest_n = 13
        span_start = min(dur_sec * 0.12, 12.0)
        span_end = max(span_start + 1.0, dur_sec - 1.5)
        rest = [round(span_start + (span_end - span_start) * i / max(1, rest_n - 1), 2) for i in range(rest_n)]
        stamps = early + rest

    tmp_learn_dir = get_theme_packs_dir() / "_learn_cache"
    tmp_learn_dir.mkdir(parents=True, exist_ok=True)
    sheet_path = tmp_learn_dir / f"ref_sheet_{_slugify(vp.stem)}.jpg"

    try:
        from PIL import Image, ImageDraw  # type: ignore
    except ImportError:
        return {"ok": False, "error": "Thiếu thư viện Pillow (PIL) trong .venv"}

    tiles: List[Tuple[float, Any]] = []
    hw_args = get_ffmpeg_hwaccel_args()
    for ts in stamps:
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            *hw_args,
            "-ss", f"{ts:.2f}", "-i", str(vp),
            "-frames:v", "1", "-vf", "scale=480:-2",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "4", "pipe:1",
        ]
        try:
            raw = subprocess.check_output(cmd, timeout=10)
            if not raw:
                raise RuntimeError("empty frame")
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            tiles.append((ts, img))
        except Exception:
            # CPU fallback without hwaccel
            try:
                cmd_cpu = [
                    "ffmpeg", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{ts:.2f}", "-i", str(vp),
                    "-frames:v", "1", "-vf", "scale=480:-2",
                    "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "4", "pipe:1",
                ]
                raw = subprocess.check_output(cmd_cpu, timeout=10)
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                tiles.append((ts, img))
            except Exception:
                continue

    if not tiles:
        return {"ok": False, "error": "Không trích xuất được khung hình từ video mẫu"}

    tw, th = tiles[0][1].size
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * th), (12, 12, 14))
    draw = ImageDraw.Draw(sheet)
    for idx, (ts, im) in enumerate(tiles):
        if im.size != (tw, th):
            im = im.resize((tw, th))
        r, c = divmod(idx, cols)
        x0, y0 = c * tw, r * th
        sheet.paste(im, (x0, y0))
        mm, ss = divmod(int(ts), 60)
        label = f" {mm:02d}:{ss:02d} "
        draw.rectangle([x0 + 6, y0 + 6, x0 + 78, y0 + 26], fill=(0, 0, 0))
        draw.text((x0 + 10, y0 + 9), label, fill=(255, 255, 255))

    sheet.save(str(sheet_path), format="JPEG", quality=88)
    return {
        "ok": True,
        "video_name": vp.name,
        "duration_sec": round(dur_sec, 1),
        "frames_count": len(tiles),
        "sheet_path": str(sheet_path),
    }


# ---------------------------------------------------------------------------
# 5. CLI INTERFACE FOR SWIFTUI TAB 1 & TOOLS
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="CAedit Theme Packs Manager")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="Seed built-in packs and print all Theme Packs as JSON")
    p_match = sub.add_parser("auto-match", help="Auto-select best Theme Pack from SRT/mood")
    p_match.add_argument("--mode", default="review")
    p_match.add_argument("--srt-file", default="")
    p_match.add_argument("--hints", default="")
    p_match.add_argument("--vibe", default="")

    p_save = sub.add_parser("save", help="Save a Theme Pack JSON from file")
    p_save.add_argument("--json-file", required=True)

    p_del = sub.add_parser("delete", help="Delete a Theme Pack by id")
    p_del.add_argument("--id", required=True)

    p_ref = sub.add_parser("extract-ref-video", help="Extract 4x4 frame sheet from reference video")
    p_ref.add_argument("--video", required=True)

    args = parser.parse_args()
    if args.cmd == "list":
        packs = load_all_theme_packs()
        print(json.dumps({"packs_dir": str(get_theme_packs_dir()), "packs": packs}, ensure_ascii=False))
        return 0

    if args.cmd == "auto-match":
        srt_txt = ""
        if args.srt_file and Path(args.srt_file).is_file():
            srt_txt = Path(args.srt_file).read_text(encoding="utf-8", errors="ignore")
        pack, reason = auto_select_theme_pack(
            mode=args.mode, srt_text=srt_txt, hints_text=args.hints, vibe_text=args.vibe
        )
        print(json.dumps({"pack": pack, "reason": reason}, ensure_ascii=False))
        return 0

    if args.cmd == "save":
        raw = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
        saved = save_theme_pack(raw)
        print(json.dumps({"ok": True, "pack": saved}, ensure_ascii=False))
        return 0

    if args.cmd == "delete":
        ok = delete_theme_pack(args.id)
        print(json.dumps({"ok": ok, "id": args.id}, ensure_ascii=False))
        return 0

    if args.cmd == "extract-ref-video":
        res = extract_reference_video_sheet(args.video)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
