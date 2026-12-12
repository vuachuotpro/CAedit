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

STARTER_PACK_SCHEMA_VERSION = 4

LEGACY_BUILTIN_PACK_IDS = {
    "cinema_essay",
    "tech_review_1",
    "recap_tech_event",
    "travel_vlog",
    "recap_store_opening",
    "vv_youtube",
    "vv_tiktok",
}

STARTER_PACKS: List[Dict[str, Any]] = [
    {
        "id": "review",
        "name": "Review",
        "subtitle": "Đánh giá công nghệ & sản phẩm · Đa dạng 12 mẫu text sạch (ít đóng khung), Popup + âm Pop, Cảnh báo dịu tai",
        "builtin": True,
        "enabled": True,
        "target_modes": ["review"],
        "mood_tags": ["tech", "review", "studio", "modern", "editorial", "informative", "clean"],
        "topic_keywords": [
            "review", "đánh giá", "trên tay", "mở hộp", "unbox", "so sánh", "công nghệ",
            "pin", "sạc", "màn hình", "camera", "chip", "tai nghe", "loa", "laptop", "điện thoại",
            "giá", "ưu điểm", "nhược điểm", "thông số", "hiệu năng", "test", "trải nghiệm",
        ],
        "preview_palette": {"bg": "#0B1320", "primary": "#F4F8FC", "accent": "#38BDF8", "secondary": "#FBBF24"},
        "copywriting_vibe": (
            "Review hiện đại, chống nhạt bằng 12 kiểu text CapCut sạch (hạn chế đóng khung để không lỗi tiếng Việt): "
            "phối nhịp nhàng giữa iCiel Panton (tiêu đề, popup, câu chốt, điểm cộng/trừ) và Oswald-Bold (số liệu, giá, chương, so sánh). "
            "Ưu tiên chữ popup nảy kèm âm pop, nhấn ý bằng ding/culin, chuyển cảnh bằng swish, và dùng âm wrong/ui_prompt dịu tai khi nêu nhược điểm hoặc lỗi sai. "
            "Luôn giữ trọn câu nói & cảnh demo, đóng text chuẩn nhịp bằng end_keyword."
        ),
        "transitions": {
            "chapter": ["pull_in", "slide_zoom", "film_blur", "mix"],
            "broll": ["mix", "film_blur"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "crisp_review",
            "sfx_cooldown_ms": 1400,
            "max_volume": 0.42,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#38BDF8",
                "font_size": 16.0,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": 0.10,
                "y_port": 0.56,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.36,
                "min_dur_ms": 1800,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#38BDF8",
                "accent_color": "#FFFFFF",
                "font_size": 14.5,
                "letter_spacing": 0.08,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": -0.74,
                "y_port": 0.64,
                "anim_in": "wipe_lr",
                "anim_out": "fade_out",
                "sfx_type": "swish",
                "sfx_vol": 0.28,
                "min_dur_ms": 1600,
            },
            "popup_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#38BDF8",
                "font_size": 13.8,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": -0.58,
                "y_port": 0.48,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.34,
                "min_dur_ms": 1400,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#F0F9FF",
                "accent_color": "#38BDF8",
                "font_size": 13.5,
                "letter_spacing": 0.05,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": -0.66,
                "y_port": -0.54,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "cutlin",
                "sfx_vol": 0.30,
                "min_dur_ms": 1500,
            },
            "stat_metric": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#38BDF8",
                "accent_color": "#FFFFFF",
                "font_size": 16.5,
                "letter_spacing": 0.06,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": 0.42,
                "y_port": 0.52,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.34,
                "min_dur_ms": 1600,
            },
            "pro_point": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#34D399",
                "accent_color": "#FFFFFF",
                "font_size": 13.2,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.052,
                "bg_pill": False,
                "y_land": -0.60,
                "y_port": 0.44,
                "anim_in": "mini_zoom",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.32,
                "min_dur_ms": 1500,
            },
            "con_warning": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FB7185",
                "accent_color": "#FFFFFF",
                "font_size": 13.2,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": -0.60,
                "y_port": 0.44,
                "anim_in": "slam_in",
                "anim_out": "fade_out",
                "sfx_type": "wrong",
                "sfx_vol": 0.32,
                "min_dur_ms": 1500,
            },
            "compare_label": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#E2E8F0",
                "accent_color": "#38BDF8",
                "font_size": 13.8,
                "letter_spacing": 0.07,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": 0.62,
                "y_port": 0.60,
                "anim_in": "showing_right",
                "anim_out": "fade_out",
                "sfx_type": "swish",
                "sfx_vol": 0.26,
                "min_dur_ms": 1500,
            },
            "quote_highlight": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black Italic",
                "text_color": "#F8FAFC",
                "accent_color": "#38BDF8",
                "font_size": 13.0,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": -0.56,
                "y_port": -0.48,
                "anim_in": "typewriter",
                "anim_out": "fade_out",
                "sfx_type": "ui_hint",
                "sfx_vol": 0.26,
                "min_dur_ms": 1600,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#FBBF24",
                "accent_color": "#FFFFFF",
                "font_size": 16.0,
                "letter_spacing": 0.05,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.058,
                "bg_pill": False,
                "y_land": 0.50,
                "y_port": 0.56,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.36,
                "min_dur_ms": 1800,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Light",
                "text_color": "#E2E8F0",
                "accent_color": "#38BDF8",
                "font_size": 10.5,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.035,
                "bg_pill": False,
                "y_land": -0.80,
                "y_port": -0.68,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "none",
                "sfx_vol": 0.0,
                "min_dur_ms": 1600,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#FBBF24",
                "font_size": 13.5,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": -0.62,
                "y_port": -0.52,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.32,
                "min_dur_ms": 1300,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#38BDF8",
                "accent_color": "#FFFFFF",
                "font_size": 13.0,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": -0.70,
                "y_port": -0.60,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.32,
                "min_dur_ms": 1600,
            },
        },
    },
    {
        "id": "vlog",
        "name": "Vlog",
        "subtitle": "Đời sống, du lịch & kể chuyện · Chữ iCiel Panton mềm dễ chịu + Oswald cho mốc địa điểm, ít đóng khung",
        "builtin": True,
        "enabled": True,
        "target_modes": ["vlog"],
        "mood_tags": ["vlog", "travel", "lifestyle", "warm", "friendly", "storytelling", "calm"],
        "topic_keywords": [
            "vlog", "du lịch", "đi chơi", "cuộc sống", "một ngày", "trải nghiệm", "quận",
            "sài gòn", "hà nội", "đà lạt", "cà phê", "đi ăn", "kể chuyện", "tâm sự", "chia sẻ",
        ],
        "preview_palette": {"bg": "#151412", "primary": "#F8F5EE", "accent": "#F59E0B", "secondary": "#38BDF8"},
        "copywriting_vibe": (
            "Vlog tự nhiên, gần gũi, tôn trọng mạch kể chuyện và nhịp thở đời thường. "
            "Chữ dùng chủ đạo iCiel Panton mềm mượt (không đóng khung thô) kết hợp Oswald cho mốc địa điểm/giá tiền. "
            "Hiệu ứng chữ nhẹ nhàng (Fade In, Showing Up, Mini Zoom + pop nhẹ), âm thanh tinh tế (culin, pop, swish nhẹ, ui_hint, wrong dịu khi nói tình huống dở khóc dở cười)."
        ),
        "transitions": {
            "chapter": ["film_blur", "mix", "black_fade"],
            "broll": ["mix", "film_blur"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "warm_vlog",
            "sfx_cooldown_ms": 1800,
            "max_volume": 0.34,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFDF7",
                "accent_color": "#F59E0B",
                "font_size": 15.0,
                "letter_spacing": 0.03,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.048,
                "bg_pill": False,
                "y_land": 0.12,
                "y_port": 0.56,
                "anim_in": "mini_zoom",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.30,
                "min_dur_ms": 1800,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#FDE68A",
                "accent_color": "#FFFDF7",
                "font_size": 13.8,
                "letter_spacing": 0.07,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.74,
                "y_port": 0.64,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "swish",
                "sfx_vol": 0.24,
                "min_dur_ms": 1600,
            },
            "popup_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#F59E0B",
                "font_size": 13.0,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.048,
                "bg_pill": False,
                "y_land": -0.58,
                "y_port": 0.48,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.30,
                "min_dur_ms": 1400,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#F8F5EE",
                "accent_color": "#F59E0B",
                "font_size": 12.6,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.64,
                "y_port": -0.54,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "cutlin",
                "sfx_vol": 0.28,
                "min_dur_ms": 1500,
            },
            "con_warning": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black Italic",
                "text_color": "#FDA4AF",
                "accent_color": "#FFFFFF",
                "font_size": 12.6,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.048,
                "bg_pill": False,
                "y_land": -0.60,
                "y_port": 0.44,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "wrong_soft",
                "sfx_vol": 0.28,
                "min_dur_ms": 1400,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#FBBF24",
                "accent_color": "#FFFFFF",
                "font_size": 15.0,
                "letter_spacing": 0.05,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": 0.52,
                "y_port": 0.56,
                "anim_in": "mini_zoom",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.30,
                "min_dur_ms": 1600,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Light",
                "text_color": "#F5F2EB",
                "accent_color": "#F59E0B",
                "font_size": 10.5,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.032,
                "bg_pill": False,
                "y_land": -0.80,
                "y_port": -0.68,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "none",
                "sfx_vol": 0.0,
                "min_dur_ms": 1600,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFDF7",
                "accent_color": "#F59E0B",
                "font_size": 13.0,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.048,
                "bg_pill": False,
                "y_land": -0.62,
                "y_port": -0.52,
                "anim_in": "typewriter",
                "anim_out": "fade_out",
                "sfx_type": "ui_hint",
                "sfx_vol": 0.24,
                "min_dur_ms": 1400,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FDE68A",
                "accent_color": "#FFFFFF",
                "font_size": 12.5,
                "letter_spacing": 0.03,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.70,
                "y_port": -0.60,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.28,
                "min_dur_ms": 1600,
            },
        },
    },
    {
        "id": "recap",
        "name": "Recap",
        "subtitle": "Sự kiện, khai trương & mở bán · Nhịp nhanh năng lượng cao, Oswald-Bold chủ đạo + Popup/Swish/Shutter",
        "builtin": True,
        "enabled": True,
        "target_modes": ["recap"],
        "mood_tags": ["recap", "event", "energetic", "fast", "hype", "launch", "store"],
        "topic_keywords": [
            "sự kiện", "event", "recap", "khai trương", "mở bán", "ra mắt", "workshop",
            "triển lãm", "showroom", "cửa hàng", "khách mời", "check-in", "bùng nổ", "sôi động",
        ],
        "preview_palette": {"bg": "#0B0D14", "primary": "#FFFFFF", "accent": "#38BDF8", "secondary": "#F43F5E"},
        "copywriting_vibe": (
            "Recap sự kiện nhịp nhanh, cắt bám beat, năng lượng cao. "
            "Font Oswald-Bold sắc nét làm chủ đạo cho tiêu đề lớn/mốc sự kiện, phối iCiel Panton Black Italic cho dòng phụ nhấn mạnh. "
            "Hiệu ứng chữ dứt khoát (Zoom In, Bounce In + pop, Block Wave-In, Wipe LR), chuyển cảnh Pull in / Slide Zoom / Flash Zoom kèm Swish, Camera Shutter và Ding."
        ),
        "transitions": {
            "chapter": ["pull_in", "slide_zoom", "flash_zoom", "gallery_slide"],
            "broll": ["pull_in", "mix"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "energetic_recap",
            "sfx_cooldown_ms": 1100,
            "max_volume": 0.46,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#FFFFFF",
                "accent_color": "#38BDF8",
                "font_size": 17.0,
                "letter_spacing": 0.08,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.058,
                "bg_pill": False,
                "y_land": 0.08,
                "y_port": 0.56,
                "anim_in": "zoom_pop",
                "anim_out": "fade_out",
                "sfx_type": "swish",
                "sfx_vol": 0.40,
                "min_dur_ms": 1500,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#38BDF8",
                "accent_color": "#FFFFFF",
                "font_size": 15.0,
                "letter_spacing": 0.09,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.052,
                "bg_pill": False,
                "y_land": -0.72,
                "y_port": 0.64,
                "anim_in": "wave_in",
                "anim_out": "fade_out",
                "sfx_type": "camera_shutter",
                "sfx_vol": 0.36,
                "min_dur_ms": 1400,
            },
            "popup_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFFFF",
                "accent_color": "#F43F5E",
                "font_size": 14.0,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": -0.58,
                "y_port": 0.48,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.38,
                "min_dur_ms": 1200,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#F8FAFC",
                "accent_color": "#38BDF8",
                "font_size": 14.0,
                "letter_spacing": 0.06,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.052,
                "bg_pill": False,
                "y_land": -0.64,
                "y_port": -0.54,
                "anim_in": "showing_right",
                "anim_out": "fade_out",
                "sfx_type": "cutlin",
                "sfx_vol": 0.34,
                "min_dur_ms": 1300,
            },
            "con_warning": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black Italic",
                "text_color": "#FB7185",
                "accent_color": "#FFFFFF",
                "font_size": 13.5,
                "letter_spacing": 0.03,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.052,
                "bg_pill": False,
                "y_land": -0.60,
                "y_port": 0.44,
                "anim_in": "slam_in",
                "anim_out": "fade_out",
                "sfx_type": "wrong",
                "sfx_vol": 0.32,
                "min_dur_ms": 1300,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#FBBF24",
                "accent_color": "#FFFFFF",
                "font_size": 16.0,
                "letter_spacing": 0.06,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.058,
                "bg_pill": False,
                "y_land": 0.50,
                "y_port": 0.56,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.38,
                "min_dur_ms": 1500,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black Italic",
                "text_color": "#E2E8F0",
                "accent_color": "#38BDF8",
                "font_size": 10.8,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.038,
                "bg_pill": False,
                "y_land": -0.80,
                "y_port": -0.68,
                "anim_in": "wipe_lr",
                "anim_out": "fade_out",
                "sfx_type": "none",
                "sfx_vol": 0.0,
                "min_dur_ms": 1400,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#FFFFFF",
                "accent_color": "#38BDF8",
                "font_size": 14.5,
                "letter_spacing": 0.05,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.055,
                "bg_pill": False,
                "y_land": -0.62,
                "y_port": -0.52,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.34,
                "min_dur_ms": 1200,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#38BDF8",
                "accent_color": "#FFFFFF",
                "font_size": 13.5,
                "letter_spacing": 0.04,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.052,
                "bg_pill": False,
                "y_land": -0.70,
                "y_port": -0.60,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.36,
                "min_dur_ms": 1500,
            },
        },
    },
    {
        "id": "am_thuc",
        "name": "Ẩm thực",
        "subtitle": "Quán ăn, nấu nướng & ASMR · Tôn trọng âm thanh gốc, chữ gọn góc sạch đẹp (iCiel Panton + Oswald)",
        "builtin": True,
        "enabled": True,
        "target_modes": ["food_silent", "vlog"],
        "mood_tags": ["food", "culinary", "asmr", "warm", "delicious", "streetfood", "cozy"],
        "topic_keywords": [
            "ẩm thực", "món ăn", "phở", "bún", "cơm", "bánh", "nướng", "lẩu", "quán ăn",
            "ngon", "giòn", "nóng hổi", "nước dùng", "đầu bếp", "nấu ăn", "asmr", "topping",
        ],
        "preview_palette": {"bg": "#1A120B", "primary": "#FFFBEB", "accent": "#F97316", "secondary": "#FACC15"},
        "copywriting_vibe": (
            "Ẩm thực & ASMR: giữ trọn âm thanh gốc nấu nướng/xèo xèo/ăn giòn, không lạm dụng SFX ồn ào. "
            "Chữ sạch không đóng khung che món ăn: iCiel Panton Black cho tên món/cảm nhận và Oswald-Bold cho giá tiền/địa chỉ. "
            "Dùng hiệu ứng tinh tế (Showing Up, Mini Zoom + pop nhẹ, Fade In), SFX tiết chế (culin, pop, ui_tips, swish nhẹ)."
        ),
        "transitions": {
            "chapter": ["mix", "film_blur", "black_fade"],
            "broll": ["mix"],
            "preferred_vfx": [],
        },
        "sound_profile": {
            "style": "culinary_asmr",
            "sfx_cooldown_ms": 2200,
            "max_volume": 0.28,
            "transition_sfx": "swish",
        },
        "text_roles": {
            "hook_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFBEB",
                "accent_color": "#F97316",
                "font_size": 15.0,
                "letter_spacing": 0.03,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.050,
                "bg_pill": False,
                "y_land": 0.14,
                "y_port": 0.58,
                "anim_in": "mini_zoom",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.26,
                "min_dur_ms": 1800,
            },
            "chapter_title": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FDBA74",
                "accent_color": "#FFFBEB",
                "font_size": 13.5,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.74,
                "y_port": 0.64,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "cutlin",
                "sfx_vol": 0.24,
                "min_dur_ms": 1600,
            },
            "popup_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFBEB",
                "accent_color": "#F97316",
                "font_size": 13.0,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.048,
                "bg_pill": False,
                "y_land": -0.58,
                "y_port": 0.48,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.26,
                "min_dur_ms": 1400,
            },
            "spec_callout": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FEF3C7",
                "accent_color": "#F97316",
                "font_size": 12.5,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.66,
                "y_port": -0.56,
                "anim_in": "slide_up",
                "anim_out": "fade_out",
                "sfx_type": "ui_tips",
                "sfx_vol": 0.24,
                "min_dur_ms": 1500,
            },
            "con_warning": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black Italic",
                "text_color": "#FDA4AF",
                "accent_color": "#FFFBEB",
                "font_size": 12.5,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.60,
                "y_port": 0.44,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "wrong_soft",
                "sfx_vol": 0.24,
                "min_dur_ms": 1400,
            },
            "price_highlight": {
                "render_mode": "native_style",
                "font_name": "Oswald-Bold",
                "text_color": "#FACC15",
                "accent_color": "#FFFFFF",
                "font_size": 15.0,
                "letter_spacing": 0.05,
                "uppercase": True,
                "has_shadow": True,
                "stroke_width": 0.052,
                "bg_pill": False,
                "y_land": 0.52,
                "y_port": 0.56,
                "anim_in": "mini_zoom",
                "anim_out": "fade_out",
                "sfx_type": "ding",
                "sfx_vol": 0.26,
                "min_dur_ms": 1600,
            },
            "lower_third": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Light",
                "text_color": "#FEF3C7",
                "accent_color": "#F97316",
                "font_size": 10.5,
                "letter_spacing": 0.04,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.032,
                "bg_pill": False,
                "y_land": -0.80,
                "y_port": -0.68,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "none",
                "sfx_vol": 0.0,
                "min_dur_ms": 1600,
            },
            "emphasis_caption": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FFFBEB",
                "accent_color": "#F97316",
                "font_size": 12.8,
                "letter_spacing": 0.02,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.048,
                "bg_pill": False,
                "y_land": -0.62,
                "y_port": -0.52,
                "anim_in": "fade_smooth",
                "anim_out": "fade_out",
                "sfx_type": "none",
                "sfx_vol": 0.0,
                "min_dur_ms": 1400,
            },
            "cta_badge": {
                "render_mode": "native_style",
                "font_name": "iCiel Panton Black",
                "text_color": "#FDBA74",
                "accent_color": "#FFFBEB",
                "font_size": 12.5,
                "letter_spacing": 0.03,
                "uppercase": False,
                "has_shadow": True,
                "stroke_width": 0.045,
                "bg_pill": False,
                "y_land": -0.70,
                "y_port": -0.60,
                "anim_in": "bounce_in",
                "anim_out": "fade_out",
                "sfx_type": "pop",
                "sfx_vol": 0.26,
                "min_dur_ms": 1600,
            },
        },
    },
]


def ensure_starter_packs(packs_dir: Optional[Path] = None) -> Path:
    """Seed built-in starter packs (upgrades untouched built-ins when schema version advances; never overwrites custom packs)."""
    d = packs_dir or get_theme_packs_dir()
    d.mkdir(parents=True, exist_ok=True)
    # Prune retired legacy built-in packs so only the 4 unified packs (Review, Vlog, Recap, Ẩm thực) remain
    for old_id in LEGACY_BUILTIN_PACK_IDS:
        old_fp = d / f"{old_id}.json"
        if old_fp.is_file():
            try:
                old_obj = json.loads(old_fp.read_text(encoding="utf-8"))
                if old_obj.get("builtin"):
                    old_fp.unlink(missing_ok=True)
            except Exception:
                pass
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
