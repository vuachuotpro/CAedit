#!/usr/bin/env python3
"""
capcut_transition_puller.py - Cross-Platform (macOS + Windows) On-Demand CapCut Transition Puller.

When AI Cloud requests a transition name that is not yet cached locally (e.g. `blur_switch`,
`film_flash`, `white_flash`, `whip_pan`, `zoom_switch`, `spin_clockwise`, `light_leak`, etc.):
  1. Indexes CapCut Desktop's local `ressdk_db/**/*.db` (`effect_type == 19`, ~800+ transitions)
     picking the freshest signed CDN URL (`x-expires`) per `effect_id` and accurately detecting
     Free vs Pro/VIP (`business_info.json_str`).
  2. Resolves the requested transition via 4-tier matching:
       Tier 1: Exact `effect_id` (if known from catalog/projects)
       Tier 2: Exact normalized title match
       Tier 3: Curated AI-alias -> CapCut English/Vietnamese title candidates
       Tier 4: Token overlap + SequenceMatcher fuzzy score
     Preferring already-cached and Free transitions when scores are close (while still supporting
     exact Pro/VIP transitions when requested or when no Free equivalent exists).
  3. Downloads the ZIP package from CapCut CDN (`item_urls`), validates against Zip-Slip, extracts
     atomically into `Cache/effect/<effect_id>/<md5>/` matching CapCut Desktop's exact layout,
     reads `extra.json` (`isOverlap`, `defaultDura`), builds a valid CapCut v193 `transition`
     material, and persists it into `capcut_catalog.json` so future exports reuse it instantly.
"""

from __future__ import annotations

from difflib import SequenceMatcher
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
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.request
import uuid
import zipfile

from platform_compat import get_capcut_cache_effect_dir, get_capcut_cache_root


# Common AI Cloud transition aliases -> prioritized real CapCut PRO & cinematic transition titles in ressdk_db
# Includes BOTH classic CapCut category titles AND CapCut 9.x Trending tab titles so fresh installs always match!
AI_TRANSITION_SYNONYMS: Dict[str, List[str]] = {
    "mix": ["Mix", "Glide Fade", "Central Fade", "Dissolve & Zoom", "Flashback Wave", "Rising Sheen", "Central Flare", "Paper Align"],
    "dissolve": ["Dissolve & Zoom", "Mix", "Glide Fade", "Flashback Wave", "Rising Sheen"],
    "smooth": ["Glide Fade", "Film Blur", "Mix", "Blurred Highlight", "Flashback Wave", "Rising Sheen", "Paper Align"],
    "glide_fade": ["Glide Fade", "Black Fade", "Central Fade", "Flashback Wave", "Dark Flash", "Rising Sheen"],
    "black_fade": ["Black Fade", "Glide Fade", "Central Fade", "Dark Flash", "Flashback Wave"],
    "fade": ["Glide Fade", "Black Fade", "Central Fade", "Mix", "Dark Flash", "Flashback Wave"],
    "white_flash": ["Lumin Flash", "White Flash", "Heat Flash", "Central Flare", "RGB Scan Flash", "Rising Sheen"],
    "lumin_flash": ["Lumin Flash", "Heat Flash", "Film Flare", "White Flash", "Central Flare", "RGB Scan Flash"],
    "flash": ["Lumin Flash", "Film Flare", "Heat Flash", "White Flash", "Central Flare", "Dark Flash", "RGB Scan Flash"],
    "film_flash": ["Film Flare", "Lumin Flash", "Heat Flash", "Flash Zoom", "Central Flare", "Dark Flash"],
    "film_flare": ["Film Flare", "Blissful Flare", "Lumin Flash", "Central Flare", "Wax Glow Spread"],
    "flare": ["Film Flare", "Blissful Flare", "Firework Light", "Passing Light", "Central Flare", "Wax Glow Spread"],
    "light_leak": ["Film Flare", "Blissful Flare", "Firework Light", "Passing Light", "Central Flare", "Rising Sheen"],
    "film_blur": ["Film Blur", "Glitch Blur", "Blurred Highlight", "Blur", "Flashback Wave", "Wave Distortion", "Liquid Distort", "Central Flare"],
    "blur_switch": ["Film Blur", "Glitch Blur", "Blurred Highlight", "Blur", "Flashback Wave", "Wave Distortion", "RGB Scan Flash"],
    "slow_blur": ["Film Blur", "Blurred Highlight", "Blur", "Flashback Wave", "Liquid Distort"],
    "blur": ["Film Blur", "Blurred Highlight", "Blur", "Bubble Blur", "Flashback Wave", "Wave Distortion"],
    "pull_in": ["Pull in", "Clap & Pull", "Pull & Reveal", "Zoom Transition", "Block Zoom", "3D Spin Zoom"],
    "pull_out": ["Pull Away", "Pull Out", "Delay Zoom", "Pull & Reveal", "Block Zoom"],
    "zoom_in": ["Zoom Transition", "Zoom Switch", "Pull in", "Shock Zoom", "Block Zoom", "3D Spin Zoom", "Pull & Reveal"],
    "zoom_out": ["Pull Away", "Pull Out", "Delay Zoom", "Block Zoom", "Pull & Reveal"],
    "zoom": ["Zoom Switch", "Zoom Transition", "Dissolve & Zoom", "Pull in", "Block Zoom", "3D Spin Zoom"],
    "zoom_switch": ["Zoom Switch", "Zoom Transition", "Dissolve & Zoom", "Delay Zoom", "Block Zoom", "3D Spin Zoom", "Pull & Reveal"],
    "flash_zoom": ["Flash Zoom", "Zoom Switch", "Shock Zoom", "Pull in", "Block Zoom", "3D Spin Zoom"],
    "tremble_zoom": ["Tremble Zoom", "Subtle Shake", "Shock Zoom", "Block Zoom", "Striped Impact"],
    "whip_pan": ["Fast Swipe", "Swipe Left", "Warped Swipe", "Framed Swipe", "Right Swipe", "Tilted Slide"],
    "fast_swipe": ["Fast Swipe", "Swipe Left", "Warped Swipe", "Framed Swipe", "Right Swipe", "Tilted Slide", "Diagonal Slice"],
    "swipe": ["Fast Swipe", "Swipe Left", "Warped Swipe", "Framed Swipe", "Right Swipe", "Tilted Slide"],
    "diagonal_wipes": ["Diagonal Wipes", "Centerfold Wipe", "Color Wipe", "Flap Wipe", "Diagonal Slice", "Lines Wipe", "Color Band Wipe"],
    "wipe": ["Diagonal Wipes", "Cluster Wipe", "Centerfold Wipe", "Color Wipe", "Circle Wipe", "Lines Wipe", "Color Band Wipe", "Envelope Wipe"],
    "fade_wipe": ["Fade Wipe", "Diagonal Wipes", "Flap Wipe", "Lines Wipe", "Circle Wipe"],
    "cluster_wipe": ["Cluster Wipe", "Diagonal Wipes", "Flap Wipe", "Color Band Wipe", "Lines Wipe"],
    "slide": ["Swipe Left", "Fast Swipe", "Framed Swipe", "Right Swipe", "Tilted Slide", "Paper Align"],
    "zoom_slide": ["Zoom Switch", "Fast Swipe", "Framed Swipe", "Right Swipe", "Tilted Slide", "Block Zoom"],
    "spin": ["Spin Shift", "Tilt & Spin", "Light-ray Spin", "Spin Clockwise", "3D Spin Zoom", "Cube Spin", "Anti Clockwise"],
    "spin_clockwise": ["Spin Shift", "Spin Clockwise", "Tilt & Spin", "3D Spin Zoom", "Cube Spin"],
    "shake": ["Subtle Shake", "Shake II", "Shake 3", "Shake", "Striped Impact", "Wave Distortion"],
    "glitch": ["Glitch Blur", "Glitch Flash II", "Glitch Shift", "Glitch Sliding", "Retro Glitch", "RGB Scan Flash", "Electro Signal"],
    "glitch_blur": ["Glitch Blur", "Glitch Shift", "Glitch Flash II", "Retro Glitch", "RGB Scan Flash"],
    "glitch_flash": ["Glitch Flash II", "Glitch Blur", "Lumin Flash", "RGB Scan Flash", "Retro Glitch"],
    "film_erase": ["Film Erase", "Film Browse", "Film Invert", "Film Blur", "Exposed Peel", "Paper Align"],
    "echo_shift": ["Echo Shift", "Spin Shift", "Glitch Shift", "Dazed Twist", "Flashback Wave"],
    "color_shift": ["Color Wipe", "Light-ray Spin", "Passing Light", "Color Band Wipe", "RGB Scan Flash"],
    "frame_pop": ["Pull & Reveal", "Clap & Pull", "Pull in", "Panel Flip", "Tile Flip"],
    "expand_view": ["Pull Away", "Spotlight Release", "Glide Fade", "Pull & Reveal", "Circle Wipe"],
}

_SEASONAL_NOVELTY_TOKENS = {
    "xmas", "christmas", "snow", "snowball", "snowflake", "snowstorm", "heart", "hearts",
    "love", "candy", "duck", "party", "birthday", "valentine", "halloween", "santa",
}


def _norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _norm_tokens(text: str) -> List[str]:
    return [tok for tok in _norm_key(text).split() if tok]


def _extract_x_expires(url: str) -> int:
    m = re.search(r"x-expires=(\d+)", str(url or ""))
    return int(m.group(1)) if m else 0


def _detect_is_vip(node: Dict[str, Any]) -> bool:
    """Accurately parse CapCut ressdk_db business_info / extra to tell Free vs Pro/VIP."""
    bi = node.get("business_info")
    bi_dict: Optional[Dict[str, Any]] = None
    if isinstance(bi, dict):
        js = bi.get("json_str")
        if isinstance(js, str) and js.strip():
            try:
                parsed = json.loads(js)
                if isinstance(parsed, dict):
                    bi_dict = parsed
            except Exception:
                pass
        elif "is_vip" in bi or "paid_type" in bi:
            bi_dict = bi
    elif isinstance(bi, str) and bi.strip():
        try:
            parsed = json.loads(bi)
            if isinstance(parsed, dict):
                bi_dict = parsed
        except Exception:
            pass

    if isinstance(bi_dict, dict):
        if bi_dict.get("is_vip") is True:
            return True
        paid_type = str(bi_dict.get("paid_type") or "").lower().strip()
        if paid_type and paid_type != "free":
            return True
        if bi_dict.get("is_vip") is False and paid_type == "free":
            return False

    extra = node.get("extra")
    if isinstance(extra, str) and extra.strip():
        try:
            ex_dict = json.loads(extra)
            if isinstance(ex_dict, dict) and "is_vip" in ex_dict:
                return bool(ex_dict.get("is_vip"))
        except Exception:
            pass

    ci = node.get("commercial_info")
    if isinstance(ci, dict) and ci.get("is_vip"):
        return True
    return False


def _find_cached_effect_dir(effect_id: str, md5: str = "") -> Optional[Path]:
    """Check if Cache/effect/<effect_id>/<md5> (or any valid subfolder with config.json) already exists."""
    effect_root = get_capcut_cache_effect_dir()
    base = effect_root / str(effect_id)
    if not base.is_dir():
        return None
    if md5:
        exact = base / md5
        if exact.is_dir() and (exact / "config.json").is_file():
            return exact
    for child in sorted(base.iterdir()):
        if child.is_dir() and (child / "config.json").is_file():
            return child
    return None


def heal_local_effect_path(raw_path: str, effect_id: str = "") -> Optional[str]:
    """
    Resolve a potentially cross-machine (e.g. macOS `/Users/.../Cache/effect/<eid>/<hash>`) effect path
    to the real local CapCut `Cache/effect/<eid>/...` directory on this machine, or None if missing.
    """
    rp = str(raw_path or "").strip()
    if rp and os.path.isdir(rp):
        return rp
    eid = str(effect_id or "").strip()
    if not eid and rp:
        m = re.search(r"[/\\]Cache[/\\]effect[/\\](\d+)", rp, flags=re.IGNORECASE)
        if m:
            eid = m.group(1)
    if not eid:
        return None
    found = _find_cached_effect_dir(eid)
    if found is not None:
        return str(found)
    base = get_capcut_cache_effect_dir() / eid
    if base.is_dir():
        for child in sorted(base.iterdir()):
            if child.is_dir() and not child.name.endswith("_tmp"):
                return str(child)
    return None


class CapCutTransitionPuller:
    """
    Lazy-indexed, cross-platform CapCut transition resolver & downloader.
    Instantiate once per build run so `ressdk_db` is scanned at most once.
    """

    def __init__(
        self,
        catalog_path: Optional[Path] = None,
        log_fn: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.catalog_path = catalog_path
        self._log_fn = log_fn
        self._index: Optional[Dict[str, Dict[str, Any]]] = None
        self._by_norm_title: Dict[str, List[Dict[str, Any]]] = {}
        self._failed_ids: set[str] = set()
        self._warned_empty_db: bool = False

    def _log(self, tag: str, msg: str) -> None:
        if self._log_fn is not None:
            try:
                self._log_fn(tag, msg)
                return
            except Exception:
                pass
        print(f"[{tag}] {msg}")

    def _ensure_index(self) -> Dict[str, Dict[str, Any]]:
        if self._index is not None:
            return self._index

        items: Dict[str, Dict[str, Any]] = {}
        db_glob = str(get_capcut_cache_root() / "ressdk_db" / "**" / "*.db")
        for db_path in glob.glob(db_glob, recursive=True):
            try:
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                cur = conn.cursor()
                cols = [c[1] for c in cur.execute("PRAGMA table_info(http_cache)").fetchall()]
                if not cols:
                    conn.close()
                    continue
                body_col = "response_body" if "response_body" in cols else cols[-1]
                rows = cur.execute(
                    f"SELECT {body_col} FROM http_cache WHERE {body_col} LIKE '%\"effect_type\":19%'"
                ).fetchall()
                conn.close()
            except Exception:
                continue

            for (raw,) in rows:
                if isinstance(raw, (bytes, bytearray)):
                    raw_str = raw.decode("utf-8", errors="ignore")
                elif isinstance(raw, str):
                    raw_str = raw
                else:
                    continue
                try:
                    data = json.loads(raw_str)
                except Exception:
                    continue

                stack: List[Any] = [data]
                while stack:
                    node = stack.pop()
                    if isinstance(node, dict):
                        if node.get("effect_type") == 19 and node.get("effect_id"):
                            eid = str(node["effect_id"]).strip()
                            urls = [u for u in (node.get("item_urls") or []) if isinstance(u, str) and u.startswith("http")]
                            md5 = str(node.get("md5") or "").strip()
                            title = str(node.get("title") or node.get("name") or "").strip()
                            if not eid or not title:
                                continue
                            exp = max((_extract_x_expires(u) for u in urls), default=0)
                            prev = items.get(eid)
                            if prev is None or exp > prev["exp"] or (not prev["item_urls"] and urls):
                                cat_ids = node.get("category_ids") or []
                                cat_id = str(node.get("category_id") or (cat_ids[0] if cat_ids else "25835"))
                                cat_name = str(node.get("category_name") or "Trending")
                                items[eid] = {
                                    "effect_id": eid,
                                    "resource_id": str(node.get("resource_id") or eid),
                                    "third_resource_id": str(node.get("third_resource_id_str") or node.get("third_resource_id") or eid),
                                    "title": title,
                                    "norm_title": _norm_key(title),
                                    "tokens": set(_norm_tokens(title)),
                                    "md5": md5,
                                    "item_urls": urls,
                                    "exp": exp,
                                    "is_vip": _detect_is_vip(node),
                                    "category_id": cat_id,
                                    "category_name": cat_name,
                                }
                        else:
                            for v in node.values():
                                if isinstance(v, (dict, list)):
                                    stack.append(v)
                    elif isinstance(node, list):
                        for v in node:
                            if isinstance(v, (dict, list)):
                                stack.append(v)

        self._index = items
        by_title: Dict[str, List[Dict[str, Any]]] = {}
        for item in items.values():
            by_title.setdefault(item["norm_title"], []).append(item)
        self._by_norm_title = by_title
        return items

    def _score_candidate(
        self,
        req_norm: str,
        req_tokens: set[str],
        cand: Dict[str, Any],
        prefer_free: bool = False,
    ) -> float:
        cand_norm = cand["norm_title"]
        cand_tokens = cand["tokens"]
        if not cand_norm:
            return 0.0

        if req_norm == cand_norm:
            score = 1.00
        elif req_norm in cand_norm or cand_norm in req_norm:
            ratio = min(len(req_norm), len(cand_norm)) / max(1, max(len(req_norm), len(cand_norm)))
            score = 0.78 + 0.17 * ratio
        else:
            inter = len(req_tokens & cand_tokens)
            union = len(req_tokens | cand_tokens)
            jacc = (inter / union) if union > 0 else 0.0
            cov = (inter / len(req_tokens)) if req_tokens else 0.0
            seq = SequenceMatcher(None, req_norm, cand_norm).ratio()
            score = max(jacc * 0.85, cov * 0.78, seq * 0.72)

        # Prefer already cached on disk (instant, zero download!)
        if _find_cached_effect_dir(cand["effect_id"], cand["md5"]) is not None:
            score += 0.04
        # CapCut Pro mode (default): prefer Pro/VIP transitions when scores are close for higher visual quality!
        if prefer_free:
            if not cand["is_vip"]:
                score += 0.06
        else:
            if cand["is_vip"]:
                score += 0.05
        # Penalize entries without downloadable URLs (unless already cached)
        if not cand["item_urls"] and _find_cached_effect_dir(cand["effect_id"], cand["md5"]) is None:
            score -= 0.50
        return score

    def _pick_best_candidate(
        self,
        req_name: str,
        known_effect_id: str = "",
        prefer_free: bool = False,
    ) -> Optional[Dict[str, Any]]:
        index = self._ensure_index()
        if not index:
            if not self._warned_empty_db:
                self._warned_empty_db = True
                self._log(
                    "TransitionPull",
                    "CapCut ressdk_db chưa có cache Transitions (effect_type=19). "
                    "Hãy mở tab Transitions trong CapCut Desktop 1 lần rồi đóng CapCut để CAedit tự kéo hiệu ứng!",
                )
            return None

        # Tier 1: Exact effect_id from catalog/history
        if known_effect_id and known_effect_id in index and known_effect_id not in self._failed_ids:
            cand = index[known_effect_id]
            if cand["item_urls"] or _find_cached_effect_dir(cand["effect_id"], cand["md5"]):
                return cand

        req_slug = re.sub(r"[^a-z0-9]+", "_", str(req_name or "").lower()).strip("_")
        req_norm = _norm_key(req_name)
        req_tokens = set(_norm_tokens(req_name))
        if not req_norm:
            return None

        # Tier 2: Exact title match in ressdk_db
        exact_list = [
            c for c in self._by_norm_title.get(req_norm, [])
            if c["effect_id"] not in self._failed_ids
            and (c["item_urls"] or _find_cached_effect_dir(c["effect_id"], c["md5"]))
        ]
        if exact_list:
            exact_list.sort(
                key=lambda c: (
                    _find_cached_effect_dir(c["effect_id"], c["md5"]) is not None,
                    (not c["is_vip"]) if prefer_free else bool(c["is_vip"]),
                    c["exp"],
                ),
                reverse=True,
            )
            return exact_list[0]

        # Tier 3: Curated AI alias -> prioritized CapCut Pro/cinematic titles
        syn_targets = AI_TRANSITION_SYNONYMS.get(req_slug) or AI_TRANSITION_SYNONYMS.get(req_norm.replace(" ", "_"))
        if syn_targets:
            if prefer_free:
                for target_title in syn_targets:
                    hits = [
                        c for c in self._by_norm_title.get(_norm_key(target_title), [])
                        if c["effect_id"] not in self._failed_ids
                        and (not c["is_vip"] or _find_cached_effect_dir(c["effect_id"], c["md5"]) is not None)
                        and (c["item_urls"] or _find_cached_effect_dir(c["effect_id"], c["md5"]))
                    ]
                    if hits:
                        hits.sort(key=lambda c: (_find_cached_effect_dir(c["effect_id"], c["md5"]) is not None, c["exp"]), reverse=True)
                        return hits[0]
            # Pro-unlocked priority: follow syn_targets order directly (Pro shaders ranked #1!)
            for target_title in syn_targets:
                hits = [
                    c for c in self._by_norm_title.get(_norm_key(target_title), [])
                    if c["effect_id"] not in self._failed_ids
                    and (c["item_urls"] or _find_cached_effect_dir(c["effect_id"], c["md5"]))
                ]
                if hits:
                    hits.sort(key=lambda c: (bool(c["is_vip"]) if not prefer_free else (not c["is_vip"]), c["exp"]), reverse=True)
                    return hits[0]

        # Tier 4: Fuzzy token + sequence similarity across all 888 ressdk_db transitions
        best_cand: Optional[Dict[str, Any]] = None
        best_score = 0.0
        for cand in index.values():
            if cand["effect_id"] in self._failed_ids:
                continue
            sc = self._score_candidate(req_norm, req_tokens, cand, prefer_free=prefer_free)
            if sc > best_score:
                best_score = sc
                best_cand = cand

        # Require a meaningful match so random unrelated transitions aren't pulled
        if best_cand is not None and best_score >= 0.58:
            return best_cand

        # Tier 5: Graceful fallback when ressdk_db only cached a single tab (e.g. Trending on fresh CapCut)
        # Pick the best clean editorial (non-seasonal/non-novelty) downloadable transition rather than returning None!
        editorial_cands = [
            c for c in index.values()
            if c["effect_id"] not in self._failed_ids
            and (c["item_urls"] or _find_cached_effect_dir(c["effect_id"], c["md5"]))
            and not (c["tokens"] & _SEASONAL_NOVELTY_TOKENS)
        ]
        if editorial_cands:
            editorial_cands.sort(
                key=lambda c: (
                    _find_cached_effect_dir(c["effect_id"], c["md5"]) is not None,
                    self._score_candidate(req_norm, req_tokens, c, prefer_free=prefer_free),
                    c["exp"],
                ),
                reverse=True,
            )
            return editorial_cands[0]
        return None

    def _download_and_extract(self, cand: Dict[str, Any]) -> Optional[Path]:
        """Download transition ZIP from CapCut CDN and extract into Cache/effect/<effect_id>/<md5>/."""
        eid = cand["effect_id"]
        md5 = cand["md5"]
        existing = _find_cached_effect_dir(eid, md5)
        if existing is not None:
            return existing

        urls = list(cand.get("item_urls") or [])
        if not urls:
            self._failed_ids.add(eid)
            return None

        ctx = ssl._create_unverified_context()
        blob: Optional[bytes] = None
        for url in urls:
            try:
                req = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": "CapCut/5.0",
                        "Accept": "*/*",
                    },
                )
                with urllib.request.urlopen(req, context=ctx, timeout=18) as resp:
                    data = resp.read()
                if data and zipfile.is_zipfile(io.BytesIO(data)):
                    blob = data
                    break
            except Exception as exc:
                self._log("TransitionPull", f"CDN retry failed for '{cand['title']}' ({eid}): {exc}")

        if blob is None:
            self._failed_ids.add(eid)
            return None

        if not md5:
            md5 = hashlib.md5(blob).hexdigest()
            cand["md5"] = md5

        effect_parent = get_capcut_cache_effect_dir() / eid
        target_dir = effect_parent / md5
        try:
            effect_parent.mkdir(parents=True, exist_ok=True)
            tmp_dir = Path(tempfile.mkdtemp(prefix=f".pull_{md5[:8]}_", dir=str(effect_parent)))
            try:
                with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                    tmp_resolved = tmp_dir.resolve()
                    for member in zf.infolist():
                        # Guard against Zip-Slip path traversal
                        dest = (tmp_dir / member.filename).resolve()
                        if not str(dest).startswith(str(tmp_resolved)):
                            continue
                        zf.extract(member, tmp_dir)

                # Some archives wrap files in a single top-level folder; unwrap if config.json is 1 level deep
                if not (tmp_dir / "config.json").is_file():
                    sub_configs = list(tmp_dir.glob("*/config.json"))
                    if sub_configs:
                        inner_root = sub_configs[0].parent
                        for item in list(inner_root.iterdir()):
                            shutil.move(str(item), str(tmp_dir / item.name))
                        shutil.rmtree(inner_root, ignore_errors=True)

                if not (tmp_dir / "config.json").is_file():
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                    self._failed_ids.add(eid)
                    return None

                if target_dir.exists():
                    shutil.rmtree(target_dir, ignore_errors=True)
                os.replace(str(tmp_dir), str(target_dir))
                return target_dir
            except Exception:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                raise
        except Exception as exc:
            self._log("TransitionPull", f"Extract failed for '{cand['title']}' ({eid}): {exc}")
            self._failed_ids.add(eid)
            return None

    def _build_transition_entry(self, cand: Dict[str, Any], extracted_dir: Path, req_alias: str) -> Dict[str, Any]:
        """Build a CapCut v193 transition material + catalog entry reading extra.json metadata."""
        is_overlap = True
        duration_us = 500_000
        extra_fp = extracted_dir / "extra.json"
        if extra_fp.is_file():
            try:
                ex = json.loads(extra_fp.read_text(encoding="utf-8", errors="ignore"))
                tr_meta = ex.get("transition") if isinstance(ex, dict) else None
                if isinstance(tr_meta, dict):
                    if "isOverlap" in tr_meta:
                        is_overlap = bool(tr_meta["isOverlap"])
                    def_dura = tr_meta.get("defaultDura")
                    if isinstance(def_dura, (int, float)) and def_dura > 0:
                        # Clamp snappy editorial duration (450ms..650ms) so fast B-Roll cuts stay crisp
                        raw_us = int(round(float(def_dura) * 1_000_000))
                        duration_us = max(450_000, min(650_000, raw_us))
            except Exception:
                pass

        eid = cand["effect_id"]
        title = cand["title"]
        cat_id = cand.get("category_id") or "25835"
        cat_name = cand.get("category_name") or "Trending"
        req_id = time.strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:18].upper()

        # CapCut Desktop on BOTH Windows & macOS uses forward slashes in `materials.transitions[].path`
        norm_extracted_path = str(extracted_dir).replace("\\", "/")

        material: Dict[str, Any] = {
            "id": str(uuid.uuid4()).upper(),
            "type": "transition",
            "name": title,
            "effect_id": eid,
            "resource_id": cand.get("resource_id") or eid,
            "third_resource_id": cand.get("third_resource_id") or "0",
            "source_platform": 1,
            "platform": "all",
            "path": norm_extracted_path,
            "duration": duration_us,
            "is_overlap": is_overlap,
            "sub_type": 0,
            "category_id": str(cat_id),
            "category_name": str(cat_name),
            "request_id": req_id,
            "is_ai_transition": False,
            "video_path": "",
            "task_id": "",
            "adjust_params": [],
        }
        return {
            "name": title,
            "alias": re.sub(r"[^a-z0-9]+", "_", req_alias.lower()).strip("_") or re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_"),
            "effect_id": eid,
            "duration_ms": duration_us // 1000,
            "is_vip": bool(cand.get("is_vip")),
            "path": norm_extracted_path,
            "path_exists": True,
            "pulled_from_capcut": True,
            "material": material,
        }

    def _persist_to_catalog(self, entry: Dict[str, Any]) -> None:
        if self.catalog_path is None:
            return
        try:
            if self.catalog_path.is_file():
                cat_data = json.loads(self.catalog_path.read_text(encoding="utf-8"))
            else:
                cat_data = {"transitions": {}, "sfx": {}, "text_animations": []}
            cat_data.setdefault("transitions", {})[entry["name"]] = entry
            self.catalog_path.parent.mkdir(parents=True, exist_ok=True)
            self.catalog_path.write_text(
                json.dumps(cat_data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def resolve_or_pull(
        self,
        req_name: str,
        known_effect_id: str = "",
        prefer_free: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Resolve a requested transition name from CapCut's ressdk_db, download & extract it into
        CapCut's Cache/effect directory if needed, persist it to capcut_catalog.json, and return
        an entry ready for `capcut_engine.py` (`{"name", "duration_ms", "material": {...}}`).
        """
        # Retry up to 3 candidates automatically if a candidate's signed CDN URL expired (HTTP 403/404)
        for _attempt in range(3):
            cand = self._pick_best_candidate(
                req_name=req_name,
                known_effect_id=known_effect_id if _attempt == 0 else "",
                prefer_free=prefer_free,
            )
            if cand is None:
                return None

            was_cached = _find_cached_effect_dir(cand["effect_id"], cand["md5"]) is not None
            extracted_dir = self._download_and_extract(cand)
            if extracted_dir is None:
                continue

            entry = self._build_transition_entry(cand, extracted_dir, req_alias=req_name)
            tier_label = "Pro/VIP" if cand.get("is_vip") else "Free"
            if was_cached:
                self._log(
                    "TransitionPull",
                    f"Matched cached CapCut transition '{cand['title']}' ({tier_label}, id={cand['effect_id']}) for '{req_name}'",
                )
            else:
                self._log(
                    "TransitionPull",
                    f"Pulled NEW transition '{cand['title']}' ({tier_label}, id={cand['effect_id']}) from CapCut CDN -> {extracted_dir}",
                )
            self._persist_to_catalog(entry)
            return entry
        return None


# Semantic AI `anim_in` / `anim_out` aliases -> real CapCut Desktop text animation titles in ressdk_db (effect_type 35 / 37)
AI_TEXT_ANIM_SYNONYMS: Dict[str, List[str]] = {
    "zoom_pop": ["Zoom In", "Enlarge In", "Mini Zoom", "Grow", "Pop Up", "Bounce In"],
    "mini_zoom": ["Mini Zoom", "Grow", "Zoom In", "Enlarge In"],
    "popup": ["Bounce In", "Pop Up", "Mini Zoom", "Enlarge In"],
    "bounce_in": ["Bounce In", "Bounce Left", "Pop Up", "Spring"],
    "slam_in": ["Shrink In", "Fold", "Throw Out", "Zoom Out", "Slide Down"],
    "typewriter": ["Typewriter", "Type I", "Type 1", "Type II", "Type 2", "Slide Right"],
    "wave_in": ["Wave In", "Block Wave-In", "Bounce In", "Slide Up"],
    "slide_up": ["Slide Up", "Showing Up", "Rise Up", "Float Up"],
    "slide_drop": ["Slide Down", "Showing Down", "Drop In", "Fall Down"],
    "wipe_lr": ["Wipe In LR", "Slide Right", "Showing Right", "Unfold"],
    "showing_right": ["Showing Right", "Slide Right", "Wipe In LR"],
    "star_pop": ["Star Launcher", "Bounce In", "Zoom In"],
    "fade_smooth": ["Fade In", "Dissolve", "Soft Fade", "Blur"],
    "fade_out": ["Fade Out", "Dissolve Out", "Flash Out", "Shrink Out", "Slide Down"],
}


class CapCutTextAnimationPuller:
    """
    Cross-Platform (Windows + macOS) On-Demand CapCut Text Animation Puller (`effect_type == 35` IN, `37` OUT).
    Indexes local `ressdk_db/**/*.db` once per export, downloads & extracts matched text animation ZIPs
    atomically into `Cache/effect/<effect_id>/<md5>/` so Windows CapCut drafts get REAL local animation paths
    instead of broken macOS `/Users/...` paths.
    """

    def __init__(self, log_fn: Optional[Callable[[str, str], None]] = None) -> None:
        self._log_fn = log_fn
        self._index_by_type: Optional[Dict[str, Dict[str, Dict[str, Any]]]] = None
        self._resolved_cache: Dict[Tuple[str, str], Optional[Dict[str, Any]]] = {}
        self._failed_ids: set[str] = set()

    def _log(self, tag: str, msg: str) -> None:
        if self._log_fn is not None:
            try:
                self._log_fn(tag, msg)
                return
            except Exception:
                pass
        print(f"[{tag}] {msg}")

    def _ensure_index(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
        if self._index_by_type is not None:
            return self._index_by_type

        buckets: Dict[str, Dict[str, Dict[str, Any]]] = {"in": {}, "out": {}}
        db_glob = str(get_capcut_cache_root() / "ressdk_db" / "**" / "*.db")
        for db_path in glob.glob(db_glob, recursive=True):
            try:
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                cur = conn.cursor()
                cols = [c[1] for c in cur.execute("PRAGMA table_info(http_cache)").fetchall()]
                if not cols:
                    conn.close()
                    continue
                body_col = "response_body" if "response_body" in cols else cols[-1]
                rows = cur.execute(
                    f"SELECT {body_col} FROM http_cache "
                    f"WHERE {body_col} LIKE '%\"effect_type\":35%' OR {body_col} LIKE '%\"effect_type\":37%'"
                ).fetchall()
                conn.close()
            except Exception:
                continue

            for (raw,) in rows:
                if isinstance(raw, (bytes, bytearray)):
                    raw_str = raw.decode("utf-8", errors="ignore")
                elif isinstance(raw, str):
                    raw_str = raw
                else:
                    continue
                try:
                    data = json.loads(raw_str)
                except Exception:
                    continue

                stack: List[Any] = [data]
                while stack:
                    node = stack.pop()
                    if isinstance(node, dict):
                        et = node.get("effect_type")
                        if et in (35, 37) and node.get("effect_id"):
                            atype = "in" if et == 35 else "out"
                            eid = str(node["effect_id"]).strip()
                            urls = [u for u in (node.get("item_urls") or []) if isinstance(u, str) and u.startswith("http")]
                            md5 = str(node.get("md5") or "").strip()
                            title = str(node.get("title") or node.get("name") or "").strip()
                            if not eid or not title:
                                continue
                            exp = max((_extract_x_expires(u) for u in urls), default=0)
                            prev = buckets[atype].get(eid)
                            if prev is None or exp > prev["exp"] or (not prev["item_urls"] and urls):
                                buckets[atype][eid] = {
                                    "effect_id": eid,
                                    "resource_id": str(node.get("resource_id") or eid),
                                    "title": title,
                                    "norm_title": _norm_key(title),
                                    "tokens": set(_norm_tokens(title)),
                                    "md5": md5,
                                    "item_urls": urls,
                                    "exp": exp,
                                    "is_vip": _detect_is_vip(node),
                                    "type": atype,
                                }
                        else:
                            for v in node.values():
                                if isinstance(v, (dict, list)):
                                    stack.append(v)
                    elif isinstance(node, list):
                        for v in node:
                            if isinstance(v, (dict, list)):
                                stack.append(v)

        self._index_by_type = buckets
        return buckets

    def _download_and_extract(self, cand: Dict[str, Any]) -> Optional[Path]:
        eid = cand["effect_id"]
        md5 = cand.get("md5") or ""
        cached = _find_cached_effect_dir(eid, md5)
        if cached is not None:
            return cached
        urls = cand.get("item_urls") or []
        if not urls:
            self._failed_ids.add(eid)
            return None

        ctx = ssl._create_unverified_context()
        blob: Optional[bytes] = None
        for url in urls:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "CapCut/5.0"})
                with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
                    data = resp.read()
                if data and zipfile.is_zipfile(io.BytesIO(data)):
                    blob = data
                    break
            except Exception:
                continue
        if blob is None:
            self._failed_ids.add(eid)
            return None

        if not md5:
            md5 = hashlib.md5(blob).hexdigest()
        effect_parent = get_capcut_cache_effect_dir() / eid
        target_dir = effect_parent / md5
        try:
            effect_parent.mkdir(parents=True, exist_ok=True)
            tmp_dir = Path(tempfile.mkdtemp(prefix=".anim_", dir=str(effect_parent)))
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
            return target_dir
        except Exception:
            self._failed_ids.add(eid)
            return None

    def resolve_or_pull(self, req_name: str, anim_type: str = "in") -> Optional[Dict[str, Any]]:
        atype = "out" if str(anim_type).lower() == "out" else "in"
        key = (atype, str(req_name or "").lower().strip())
        if key in self._resolved_cache:
            return self._resolved_cache[key]

        buckets = self._ensure_index()
        pool = buckets.get(atype) or {}
        if not pool:
            self._resolved_cache[key] = None
            return None

        req_slug = re.sub(r"[^a-z0-9]+", "_", key[1]).strip("_")
        syn_titles = AI_TEXT_ANIM_SYNONYMS.get(req_slug, [])
        search_terms = [t for t in syn_titles] + ([req_name] if req_name else [])

        # Rank candidates by synonym match, preferring cached & free animations
        ranked: List[Tuple[float, Dict[str, Any]]] = []
        for cand in pool.values():
            if cand["effect_id"] in self._failed_ids:
                continue
            if not cand["item_urls"] and _find_cached_effect_dir(cand["effect_id"], cand["md5"]) is None:
                continue
            ct = cand["norm_title"]
            best_s = 0.0
            for idx_t, term in enumerate(search_terms):
                tn = _norm_key(term)
                if not tn:
                    continue
                if ct == tn:
                    s = 1.0 - idx_t * 0.03
                elif tn in ct or ct in tn:
                    s = 0.84 - idx_t * 0.03
                else:
                    s = SequenceMatcher(None, tn, ct).ratio() * 0.70
                if s > best_s:
                    best_s = s
            if _find_cached_effect_dir(cand["effect_id"], cand["md5"]) is not None:
                best_s += 0.05
            if not cand.get("is_vip"):
                best_s += 0.04
            ranked.append((best_s, cand))

        ranked.sort(key=lambda x: x[0], reverse=True)
        for score, cand in ranked[:4]:
            if score < 0.35 and search_terms:
                # Fall back to top-scoring clean animation in bucket if exact synonym wasn't cached in rp.db
                pass
            was_cached = _find_cached_effect_dir(cand["effect_id"], cand["md5"]) is not None
            extracted = self._download_and_extract(cand)
            if extracted is not None:
                res = {
                    "name": cand["title"],
                    "resource_id": cand["resource_id"],
                    "path": str(extracted),
                    "type": atype,
                }
                if not was_cached:
                    self._log(
                        "TextAnimPull",
                        f"Pulled CapCut '{atype.upper()}' text animation '{cand['title']}' (id={cand['effect_id']}) -> {extracted.name}",
                    )
                self._resolved_cache[key] = res
                return res

        self._resolved_cache[key] = None
        return None


# Common AI Cloud SFX aliases -> prioritized real CapCut Sound Effects titles in ressdk_db
# Includes BOTH classic CapCut SFX titles AND Trending SFX titles cached on fresh CapCut installs!
AI_SFX_SYNONYMS: Dict[str, List[str]] = {
    "pop": ["[System sound set 01-popup](17675)", "Poyoi (jump, speech bubble, telop)", "UI Prompt", "Mouse click 1", "el_interface_button_15_hpx"],
    "popup": ["[System sound set 01-popup](17675)", "Poyoi (jump, speech bubble, telop)", "UI Prompt", "Mouse click 1"],
    "switch_pop": ["Picone! Switch sound 5(945796)", "Poyoi (jump, speech bubble, telop)", "Mouse click 1", "UI Prompt"],
    "ding": ["Ding", 'Bell ring "ding!"', "Correct Answer Electronic Prompt", "success06", "coin! Get shop item 6"],
    "bell": ['Bell ring "ding!"', "Ding", "Correct Answer Electronic Prompt", "coin! Get shop item 6"],
    "cutlin": ["Culin. It looks like a light bulb mark is on the head.", "Kiratsu ☆ (light / beautiful / star)", "Magic reveal", "Ding"],
    "culin": ["Culin. It looks like a light bulb mark is on the head.", "Kiratsu ☆ (light / beautiful / star)", "Magic reveal", "Ding"],
    "lightbulb": ["Culin. It looks like a light bulb mark is on the head.", "Kiratsu ☆ (light / beautiful / star)", "Magic reveal", "Ding"],
    "magic_reveal": ["Magic reveal", "Kiratsu ☆ (light / beautiful / star)", "special effects55", "Ding"],
    "glitter": ["Glitter glitter / Glocken beautiful rising sound", "Kiratsu ☆ (light / beautiful / star)", "Magic reveal"],
    "ui_hint": ["UI Hint", "UI Prompt", "UI Tips", "el_interface_button_15_hpx", "Mouse click 1"],
    "ui_prompt": ["UI Prompt", "UI Hint", "UI Tips", "el_interface_button_15_hpx"],
    "ui_tips": ["UI Tips", "UI Prompt", "UI Hint", "Correct Answer Electronic Prompt"],
    "alert": ["UI Prompt", "UI Hint", "Correct Answer Electronic Prompt", "Ding"],
    "alert_soft": ["UI Hint", "UI Prompt", "el_interface_button_15_hpx"],
    "warning": ["UI Prompt", "Pyrroline(1240318)", "Explosion"],
    "snap": ["UI Hint", "Mouse click 1", "el_interface_button_15_hpx", "UI Prompt"],
    "finger_snap": ["Snap Finger 2", "Mouse click 1", "el_interface_button_15_hpx", "UI Prompt"],
    "camera_shutter": ["click (camera shutter sound single shot)(1111055)", "Mouse click 1", "el_interface_button_15_hpx", "UI Prompt"],
    "mouse_click": ["Mouse click 1", "el_interface_button_15_hpx", "UI Prompt"],
    "swish": ["Swish", "Transition E8", "Wave", "special effects55", "Pyrroline(1240318)", "Magic reveal"],
    "whoosh": ["Swish", "Transition E8", "Wave", "special effects55", "Pyrroline(1240318)", "Magic reveal"],
    "swoosh": ["Swish", "Transition E8", "Wave", "special effects55", "Magic reveal"],
    "transition_sfx": ["Transition E8", "Swish", "special effects55", "Magic reveal"],
    "wave": ["Wave", "Swish", "special effects55", "Magic reveal"],
    "wrong_soft": ["Boooo (wrong answer, wrong)(1040571)", "Wrong Answer", "Pyrroline(1240318)", "UI Prompt", "Mouse click 1"],
    "wrong": ["Wrong Answer", "Boooo (wrong answer, wrong)(1040571)", "Pyrroline(1240318)", "UI Prompt"],
    "quiz_wrong": ["Wrong Answer", "Boooo (wrong answer, wrong)(1040571)", "UI Prompt"],
    "boo": ["Boooo (wrong answer, wrong)(1040571)", "Wrong Answer", "Pyrroline(1240318)"],
    "correct": ["Correct Answer Electronic Prompt", "success06", "Quiz correct answer (Ping Pong)", "UI Tips", "Ding"],
    "quiz_correct": ["Quiz correct answer (Ping Pong)", "Correct Answer Electronic Prompt", "success06", "Ding"],
    "coin": ["coin! Get shop item 6", "Get items, get coins, notification sounds, etc.(1682865)", "Ding"],
    "cash_register": ["Money, coin, cash register, shop, accounting 1", "coin! Get shop item 6", "Get items, get coins, notification sounds, etc.(1682865)"],
    "typing": ["Realistic sound effects for typing on keyboards", "Mouse click 1", "UI Prompt"],
    "keyboard_typing": ["Realistic sound effects for typing on keyboards", "Mouse click 1"],
    "explosion": ["Explosion", "special effects55"],
    "punch": ["Damage hitting punch", "Explosion", "special effects55"],
    "brass_ending": ["A happy brass ending(1366692)", "success06", "Magic reveal"],
}

_EXCLUDED_SFX_FALLBACK_TOKENS = {"fart", "scream", "burp", "vomit", "snore"}


def _probe_audio_duration_us(audio_path: Path, fallback_sec: float = 1.5) -> int:
    """Measure exact audio duration in microseconds via ffprobe when available, else fallback."""
    try:
        import subprocess
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            cand = Path(__file__).resolve().parent.parent / "bin" / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
            if cand.is_file():
                ffprobe = str(cand)
        if ffprobe:
            creationflags = 0x08000000 if os.name == "nt" else 0
            res = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
                capture_output=True, text=True, timeout=5, creationflags=creationflags,
            )
            if res.returncode == 0 and res.stdout.strip():
                sec = float(res.stdout.strip())
                if 0.08 <= sec <= 30.0:
                    return int(round(sec * 1_000_000))
    except Exception:
        pass
    return max(300_000, int(round(max(0.3, float(fallback_sec or 1.5)) * 1_000_000)))


class CapCutSfxPuller:
    """
    Cross-Platform (Windows + macOS) On-Demand CapCut Sound Effects Puller.
    Indexes `ressdk_db/**/*.db` `http_cache` rows (`/lv/v1/get_collection_songs_*` with Sound Effects)
    and downloads the exact CapCut CDN `preview_url` (M4A/MP3) into `CapCut/User Data/Cache/music/<md5>.mp3`
    matching CapCut Desktop's native `sound` material schema.
    """

    def __init__(
        self,
        catalog_path: Optional[Path] = None,
        log_fn: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.catalog_path = catalog_path
        self._log_fn = log_fn
        self._index: Optional[Dict[str, Dict[str, Any]]] = None
        self._by_norm_title: Dict[str, List[Dict[str, Any]]] = {}
        self._failed_ids: set[str] = set()
        self._resolved_cache: Dict[str, Optional[Dict[str, Any]]] = {}
        self._warned_empty_db = False

    def _log(self, tag: str, msg: str) -> None:
        if self._log_fn is not None:
            try:
                self._log_fn(tag, msg)
                return
            except Exception:
                pass
        print(f"[{tag}] {msg}")

    def _ensure_index(self) -> Dict[str, Dict[str, Any]]:
        if self._index is not None:
            return self._index

        index: Dict[str, Dict[str, Any]] = {}
        db_glob = str(get_capcut_cache_root() / "ressdk_db" / "**" / "*.db")
        for db_path in glob.glob(db_glob, recursive=True):
            try:
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
                cur = conn.cursor()
                rows = cur.execute(
                    "SELECT url, response_body FROM http_cache "
                    "WHERE url LIKE '%get_collection_songs%' OR response_body LIKE '%\"Sound effect\"%'"
                ).fetchall()
                conn.close()
            except Exception:
                continue

            for url, body in rows:
                if not body:
                    continue
                if isinstance(body, bytes):
                    body = body.decode("utf-8", errors="ignore")
                try:
                    outer = json.loads(body)
                except Exception:
                    continue
                if not isinstance(outer, dict):
                    continue
                inner_raw = outer.get("response")
                if isinstance(inner_raw, str) and inner_raw.strip():
                    try:
                        inner = json.loads(inner_raw)
                    except Exception:
                        continue
                elif isinstance(outer.get("data"), dict):
                    inner = outer["data"]
                else:
                    inner = outer

                if not isinstance(inner, dict):
                    continue
                songs = inner.get("songs") or []
                if not isinstance(songs, list):
                    continue

                for s in songs:
                    if not isinstance(s, dict):
                        continue
                    sid = str(s.get("id") or s.get("web_id") or "").strip()
                    title = str(s.get("title") or "").strip()
                    preview_url = str(s.get("preview_url") or "").strip()
                    if not sid or not title or not preview_url:
                        continue
                    tag = str(s.get("tag") or "").strip().lower()
                    dur_sec = float(s.get("duration") or 0)
                    # Keep only sound effects (explicit Sound effect tag or short <= 15s clip, never full BGM songs)
                    if tag != "sound effect" and (dur_sec <= 0 or dur_sec > 15):
                        continue
                    paid_type = str(s.get("paid_type") or "free").lower().strip()
                    is_vip = paid_type not in ("", "free")
                    url_md5 = hashlib.md5(preview_url.encode("utf-8")).hexdigest()
                    cand = {
                        "effect_id": sid,
                        "title": title,
                        "norm_title": _norm_key(title),
                        "tokens": set(_norm_tokens(title)),
                        "duration_sec": max(0.3, dur_sec or 1.5),
                        "preview_url": preview_url,
                        "url_md5": url_md5,
                        "is_vip": is_vip,
                        "category_id": str(s.get("category_id") or "7313824503480503042"),
                    }
                    prev = index.get(sid)
                    if prev is None or (prev.get("is_vip") and not is_vip):
                        index[sid] = cand

        by_norm: Dict[str, List[Dict[str, Any]]] = {}
        for cand in index.values():
            nt = cand["norm_title"]
            if nt:
                by_norm.setdefault(nt, []).append(cand)

        self._index = index
        self._by_norm_title = by_norm
        return index

    def _music_cache_path(self, cand: Dict[str, Any]) -> Path:
        return get_capcut_cache_root() / "music" / f"caedit_sfx_{cand['effect_id']}_{cand['url_md5'][:12]}.mp3"

    def _find_cached_audio(self, cand: Dict[str, Any]) -> Optional[Path]:
        music_dir = get_capcut_cache_root() / "music"
        target = self._music_cache_path(cand)
        if target.is_file() and target.stat().st_size > 512:
            return target
        # Also check if CapCut or an earlier run already cached this md5/id
        alt = music_dir / f"{cand['url_md5']}.mp3"
        if alt.is_file() and alt.stat().st_size > 512:
            return alt
        return None

    def _download_sfx(self, cand: Dict[str, Any]) -> Optional[Path]:
        existing = self._find_cached_audio(cand)
        if existing is not None:
            return existing

        url = cand.get("preview_url") or ""
        if not url:
            self._failed_ids.add(cand["effect_id"])
            return None

        target = self._music_cache_path(cand)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            ctx = ssl._create_unverified_context()
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "CapCut/5.0", "Accept": "*/*"},
            )
            with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
                data = resp.read()
            if not data or len(data) < 512:
                self._failed_ids.add(cand["effect_id"])
                return None

            tmp_fp = target.with_suffix(".tmp")
            tmp_fp.write_bytes(data)
            os.replace(str(tmp_fp), str(target))
            return target
        except Exception as exc:
            self._log("SfxPull", f"CDN download failed for '{cand['title']}' ({cand['effect_id']}): {exc}")
            self._failed_ids.add(cand["effect_id"])
            return None

    def _pick_best_candidate(self, req_name: str, known_effect_id: str = "") -> Optional[Dict[str, Any]]:
        index = self._ensure_index()
        if not index:
            if not self._warned_empty_db:
                self._warned_empty_db = True
                self._log(
                    "SfxPull",
                    "CapCut ressdk_db chưa có cache Sound Effects. "
                    "Hãy mở mục Audio -> Sound Effects trong CapCut Desktop 1 lần rồi đóng CapCut để CAedit tự kéo SFX!",
                )
            return None

        if known_effect_id and known_effect_id in index and known_effect_id not in self._failed_ids:
            return index[known_effect_id]

        req_slug = re.sub(r"[^a-z0-9]+", "_", str(req_name or "").lower()).strip("_")
        req_norm = _norm_key(req_name)
        req_tokens = set(_norm_tokens(req_name))

        # Tier 2: Exact title match
        if req_norm and req_norm in self._by_norm_title:
            hits = [c for c in self._by_norm_title[req_norm] if c["effect_id"] not in self._failed_ids]
            if hits:
                hits.sort(key=lambda c: (self._find_cached_audio(c) is not None, not c["is_vip"]), reverse=True)
                return hits[0]

        # Tier 3: Curated AI_SFX_SYNONYMS
        syn_targets = AI_SFX_SYNONYMS.get(req_slug) or AI_SFX_SYNONYMS.get(req_norm.replace(" ", "_")) or []
        for target_title in syn_targets:
            tn = _norm_key(target_title)
            hits = [c for c in self._by_norm_title.get(tn, []) if c["effect_id"] not in self._failed_ids]
            if not hits and tn:
                # Substring match against title (handles CapCut suffixes like '(1240318)' or quotes)
                hits = [
                    c for c in index.values()
                    if c["effect_id"] not in self._failed_ids
                    and (tn in c["norm_title"] or c["norm_title"] in tn)
                ]
            if hits:
                hits.sort(key=lambda c: (self._find_cached_audio(c) is not None, not c["is_vip"]), reverse=True)
                return hits[0]

        # Tier 4: Fuzzy token + sequence similarity
        best_cand: Optional[Dict[str, Any]] = None
        best_score = 0.0
        for cand in index.values():
            if cand["effect_id"] in self._failed_ids:
                continue
            if cand["tokens"] & _EXCLUDED_SFX_FALLBACK_TOKENS:
                continue
            cn = cand["norm_title"]
            if not cn:
                continue
            inter = len(req_tokens & cand["tokens"])
            cov = (inter / len(req_tokens)) if req_tokens else 0.0
            seq = SequenceMatcher(None, req_norm, cn).ratio() if req_norm else 0.0
            sc = max(cov * 0.80, seq * 0.72)
            if self._find_cached_audio(cand) is not None:
                sc += 0.04
            if not cand["is_vip"]:
                sc += 0.03
            if sc > best_score:
                best_score = sc
                best_cand = cand
        if best_cand is not None and best_score >= 0.45:
            return best_cand

        # Tier 5: Clean UI/accent fallback so SFX never drop to 0 when ressdk_db has Sound Effects
        clean_cands = [
            c for c in index.values()
            if c["effect_id"] not in self._failed_ids
            and not (c["tokens"] & _EXCLUDED_SFX_FALLBACK_TOKENS)
            and c["duration_sec"] <= 3.5
        ]
        if clean_cands:
            clean_cands.sort(
                key=lambda c: (
                    self._find_cached_audio(c) is not None,
                    not c["is_vip"],
                    "ui" in c["tokens"] or "ding" in c["tokens"] or "click" in c["tokens"] or "prompt" in c["tokens"],
                ),
                reverse=True,
            )
            return clean_cands[0]
        return None

    def _build_sfx_entry(self, cand: Dict[str, Any], audio_path: Path, req_alias: str) -> Dict[str, Any]:
        dur_us = _probe_audio_duration_us(audio_path, fallback_sec=cand["duration_sec"])
        req_id = time.strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:18].upper()
        material: Dict[str, Any] = {
            "id": str(uuid.uuid4()).upper(),
            "unique_id": "",
            "type": "sound",
            "name": cand["title"],
            "duration": dur_us,
            "path": str(audio_path),
            "category_name": "",
            "wave_points": [],
            "music_id": "",
            "app_id": 1775,
            "text_id": "",
            "tone_type": "",
            "source_platform": 0,
            "video_id": "",
            "effect_id": cand["effect_id"],
            "resource_id": "",
            "third_resource_id": "",
            "category_id": cand.get("category_id") or "7313824503480503042",
            "intensifies_path": "",
            "formula_id": "",
            "check_flag": 1,
            "team_id": "",
            "local_material_id": "",
            "request_id": req_id,
            "query": "",
            "search_id": "",
            "sound_separate_type": "",
            "is_text_edit_overdub": False,
            "is_ugc": False,
            "is_ai_clone_tone": False,
            "is_ai_clone_tone_post": False,
            "source_from": "",
            "copyright_limit_type": "none",
        }
        return {
            "name": cand["title"],
            "alias": re.sub(r"[^a-z0-9]+", "_", str(req_alias or "").lower()).strip("_"),
            "effect_id": cand["effect_id"],
            "duration_ms": dur_us // 1000,
            "default_volume": 0.45,
            "path": str(audio_path),
            "path_exists": True,
            "pulled_from_capcut": True,
            "material": material,
        }

    def resolve_or_pull(
        self,
        req_name: str,
        known_effect_id: str = "",
    ) -> Optional[Dict[str, Any]]:
        cache_key = f"{str(req_name or '').lower().strip()}|{known_effect_id}"
        if cache_key in self._resolved_cache:
            return self._resolved_cache[cache_key]

        for attempt in range(3):
            cand = self._pick_best_candidate(
                req_name=req_name,
                known_effect_id=known_effect_id if attempt == 0 else "",
            )
            if cand is None:
                self._resolved_cache[cache_key] = None
                return None

            was_cached = self._find_cached_audio(cand) is not None
            audio_path = self._download_sfx(cand)
            if audio_path is None:
                continue

            entry = self._build_sfx_entry(cand, audio_path, req_alias=req_name)
            if not was_cached:
                self._log(
                    "SfxPull",
                    f"Pulled CapCut SFX '{cand['title']}' (id={cand['effect_id']}, {entry['duration_ms']}ms) -> {audio_path.name}",
                )
            else:
                self._log(
                    "SfxPull",
                    f"Matched cached CapCut SFX '{cand['title']}' (id={cand['effect_id']}) for '{req_name}'",
                )
            self._resolved_cache[cache_key] = entry
            return entry

        self._resolved_cache[cache_key] = None
        return None


if __name__ == "__main__":
    import sys
    reqs = sys.argv[1:] or ["blur_switch", "film_flash", "white_flash"]
    puller = CapCutTransitionPuller()
    for r in reqs:
        res = puller.resolve_or_pull(r)
        if res:
            print(f"OK '{r}' -> {res['name']} (vip={res['is_vip']}, dur={res['duration_ms']}ms, path={res['path']})")
        else:
            print(f"MISS '{r}'")
