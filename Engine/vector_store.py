#!/usr/bin/env python3
"""
vector_store.py - Lightweight Local Multilingual Vector Engine for CAedit v2.2 Large Archive.

Zero external database dependencies (pure NumPy float32 .npz + compact JSON metadata):
  - 5,000 clips x 384 dims = ~7.6 MB on disk, < 2 ms cosine similarity search on CPU!
  - Two-level semantic index:
      1. Folder-level vectors (event folder name + inferred date + OCR + representative scenes)
      2. Clip-level vectors (event folder + VLM visual description + OCR + tags)
  - Multilingual Vietnamese <-> English embedding backends (offline-first, CPU-only & 16GB RAM safe):
      1. `intfloat/multilingual-e5-small` via `transformers` + `torch` (CPU, ~240 MB RAM, 384-dim)
      2. Zero-dependency Bilingual Concept + Char/Word N-gram Hash TF-IDF fallback (512-dim)
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

DEFAULT_EMBED_MODEL = os.environ.get("CAEDIT_EMBED_MODEL", "intfloat/multilingual-e5-small").strip()
FALLBACK_DIM = 512

# Compact bilingual Vietnamese <-> English visual concept bridge for offline fallback & lexical boost
_BILINGUAL_CONCEPTS: List[Tuple[str, ...]] = [
    ("bien", "bai bien", "dai duong", "song", "beach", "ocean", "sea", "coast", "wave", "shore"),
    ("nui", "doi", "deo", "rung", "thong", "dalat", "da lat", "mountain", "hill", "forest", "pine", "woods", "nature"),
    ("cam trai", "leu", "lua trai", "camp", "camping", "tent", "campfire", "bonfire", "outdoor"),
    ("tiec", "sinh nhat", "ky niem", "party", "celebration", "banquet", "toast", "cheer", "cake", "birthday"),
    ("cuoi", "dam cuoi", "co dau", "chu re", "wedding", "bride", "groom", "ceremony"),
    ("tet", "phao hoa", "hoa dao", "hoa mai", "xuan", "lunar", "fireworks", "new year", "festival", "lantern"),
    ("an uong", "do an", "mon an", "bua an", "nha hang", "quan an", "food", "dish", "meal", "dinner", "restaurant", "cooking", "chef", "eat"),
    ("ca phe", "quan ca phe", "tra", "coffee", "cafe", "latte", "drink", "bar"),
    ("san khau", "bieu dien", "ca nhac", "hoi nghi", "su kien", "stage", "concert", "event", "conference", "crowd", "audience", "speech", "mic"),
    ("du lich", "san bay", "may bay", "khach san", "hanh trinh", "travel", "airport", "airplane", "flight", "hotel", "trip", "luggage"),
    ("gia dinh", "tre em", "con", "bo me", "family", "kids", "child", "baby", "parents", "home"),
    ("ban be", "nhom", "dong nghiep", "team", "friends", "group", "teambuilding", "coworker", "office"),
    ("xe", "lai xe", "duong pho", "thanh pho", "car", "driving", "road", "street", "city", "traffic", "motorbike"),
    ("dem", "buoi toi", "hoang hon", "binh minh", "night", "evening", "sunset", "sunrise", "lights", "neon"),
    ("the thao", "chay bo", "bong da", "boi", "sport", "running", "football", "soccer", "swimming", "gym", "workout"),
    ("san pham", "mo hop", "review", "cong nghe", "dien thoai", "laptop", "may anh", "product", "unboxing", "tech", "phone", "camera", "desk"),
]

_CONCEPT_LOOKUP: Dict[str, List[str]] = {}
for _group in _BILINGUAL_CONCEPTS:
    for _term in _group:
        _CONCEPT_LOOKUP[_term] = list(_group)


def _ascii_norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFD", str(text or "").lower())
    stripped = "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", stripped).strip()


def _tokenize(text: str) -> List[str]:
    return [t for t in _ascii_norm(text).split() if len(t) >= 2]


def _expand_bilingual(text: str) -> str:
    norm = _ascii_norm(text)
    if not norm:
        return ""
    extra: List[str] = []
    for term, group in _CONCEPT_LOOKUP.items():
        if term in norm:
            extra.extend(group[:6])
    if not extra:
        return norm
    return norm + " " + " ".join(extra)


def _hash_embed_texts(texts: List[str], dim: int = FALLBACK_DIM) -> np.ndarray:
    """Zero-dependency bilingual concept + word/char n-gram signed-hash embeddings (L2-normalized float32)."""
    mat = np.zeros((len(texts), dim), dtype=np.float32)
    for row_idx, raw in enumerate(texts):
        expanded = _expand_bilingual(raw)
        if not expanded:
            continue
        toks = [t for t in expanded.split() if len(t) >= 2]
        vec = mat[row_idx]
        # Word unigrams (higher weight) + bigrams + character 4-grams
        for tok in toks:
            h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest(), "little")
            vec[h % dim] += 2.0 if ((h >> 32) & 1) else -2.0
            if len(tok) >= 4:
                for i in range(len(tok) - 3):
                    cg = tok[i : i + 4]
                    hc = int.from_bytes(hashlib.blake2b(cg.encode("utf-8"), digest_size=8).digest(), "little")
                    vec[hc % dim] += 0.6 if ((hc >> 32) & 1) else -0.6
        for i in range(len(toks) - 1):
            bg = toks[i] + "_" + toks[i + 1]
            hb = int.from_bytes(hashlib.blake2b(bg.encode("utf-8"), digest_size=8).digest(), "little")
            vec[hb % dim] += 1.2 if ((hb >> 32) & 1) else -1.2
        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vec /= norm
    return mat


class _LocalEmbedder:
    """Lazy-loaded CPU-safe multilingual embedder (`intfloat/multilingual-e5-small` with offline fallback)."""

    def __init__(self, prefer_neural: bool = True, log_fn: Optional[Callable[[str, str], None]] = None) -> None:
        self.prefer_neural = prefer_neural and (os.environ.get("CAEDIT_DISABLE_NEURAL_EMBED", "0") != "1")
        self.log_fn = log_fn
        self.backend_name = "hybrid_bilingual_hash"
        self.dim = FALLBACK_DIM
        self._tokenizer = None
        self._model = None
        self._torch = None
        self._loaded = False

    def _log(self, msg: str) -> None:
        if self.log_fn:
            self.log_fn("VECTOR", msg)

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self.prefer_neural:
            return
        try:
            import torch  # type: ignore
            from transformers import AutoModel, AutoTokenizer  # type: ignore
            from platform_compat import configure_model_cache_env

            configure_model_cache_env()
            model_id = DEFAULT_EMBED_MODEL
            # Try offline cache first, then download once (~118M params)
            try:
                tok = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
                mdl = AutoModel.from_pretrained(model_id, local_files_only=True)
            except Exception:
                self._log(f"Downloading multilingual embedding model ({model_id}) once...")
                tok = AutoTokenizer.from_pretrained(model_id)
                mdl = AutoModel.from_pretrained(model_id)
            mdl.eval()
            self._tokenizer = tok
            self._model = mdl
            self._torch = torch
            self.backend_name = f"transformers:{model_id}"
            self.dim = int(getattr(mdl.config, "hidden_size", 384))
            self._log(f"Loaded neural embedder: {model_id} (dim={self.dim}, CPU-safe)")
        except Exception as exc:
            self._log(f"Neural embedder unavailable ({exc}); using offline bilingual vector fallback")
            self._tokenizer = None
            self._model = None
            self._torch = None
            self.backend_name = "hybrid_bilingual_hash"
            self.dim = FALLBACK_DIM

    def encode(self, texts: List[str], is_query: bool = False, batch_size: int = 32) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        self._ensure_loaded()
        if self._model is None or self._tokenizer is None or self._torch is None:
            return _hash_embed_texts(texts, dim=FALLBACK_DIM)

        torch = self._torch
        prefix = "query: " if is_query else "passage: "
        prefixed = [prefix + str(t or "").strip()[:512] for t in texts]
        out_chunks: List[np.ndarray] = []
        with torch.no_grad():
            for i in range(0, len(prefixed), batch_size):
                batch = prefixed[i : i + batch_size]
                enc = self._tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=256,
                    return_tensors="pt",
                )
                model_out = self._model(**enc)
                token_embs = model_out.last_hidden_state
                mask = enc["attention_mask"].unsqueeze(-1).expand(token_embs.size()).float()
                summed = torch.sum(token_embs * mask, dim=1)
                counts = torch.clamp(mask.sum(dim=1), min=1e-9)
                pooled = summed / counts
                pooled = torch.nn.functional.normalize(pooled, p=2, dim=1)
                out_chunks.append(pooled.cpu().numpy().astype(np.float32))
        return np.vstack(out_chunks) if out_chunks else np.zeros((0, self.dim), dtype=np.float32)

    def unload(self) -> None:
        self._model = None
        self._tokenizer = None
        self._torch = None
        gc.collect()


def _folder_text_for_embedding(fs: Dict[str, Any]) -> str:
    parts = [
        f"Event folder: {fs.get('folder_name') or ''}",
        f"Date: {fs.get('folder_date') or fs.get('date_range') or ''}",
    ]
    if fs.get("ocr_texts"):
        parts.append("On-screen text: " + ", ".join(str(x) for x in fs["ocr_texts"][:10]))
    if fs.get("tags"):
        parts.append("Tags: " + ", ".join(str(x) for x in fs["tags"][:10]))
    if fs.get("sample_descriptions"):
        parts.append("Scenes: " + " ; ".join(str(x) for x in fs["sample_descriptions"][:6]))
    return " | ".join(p for p in parts if p.strip())


def _clip_text_for_embedding(folder_name: str, folder_date: str, clip: Dict[str, Any]) -> str:
    meta = clip.get("metadata") or {}
    usable = clip.get("usable_segment") or {}
    parts = [
        f"Folder: {folder_name}",
        f"Date: {folder_date or str(meta.get('creation_time') or '')[:10]}",
        f"File: {meta.get('filename') or ''}",
        f"Scene: {usable.get('visual_description') or ''}",
    ]
    if usable.get("detected_text"):
        parts.append("OCR: " + ", ".join(str(x) for x in usable["detected_text"][:8]))
    if usable.get("tags"):
        parts.append("Tags: " + ", ".join(str(x) for x in usable["tags"][:8]))
    return " | ".join(p for p in parts if p.strip())


def build_archive_vector_index(
    analysis_path: Path,
    prefer_neural: bool = True,
    log_fn: Optional[Callable[[str, str], None]] = None,
) -> Dict[str, Any]:
    """
    Build a compact two-level vector index (`vector_index.npz` + `vector_meta.json`)
    for an Archive analysis JSON (streaming one folder_index.json at a time for constant RAM).
    """
    if not analysis_path.is_file():
        return {"ok": False, "error": f"Analysis file not found: {analysis_path}"}

    data = json.loads(analysis_path.read_text(encoding="utf-8"))
    folder_summaries: List[Dict[str, Any]] = data.get("folder_summaries") or []
    cache_dir = analysis_path.parent
    npz_path = cache_dir / "vector_index.npz"
    meta_path = cache_dir / "vector_meta.json"

    embedder = _LocalEmbedder(prefer_neural=prefer_neural, log_fn=log_fn)
    folder_texts: List[str] = []
    folder_meta: List[Dict[str, Any]] = []
    for fs in folder_summaries:
        folder_texts.append(_folder_text_for_embedding(fs))
        folder_meta.append({
            "folder_id": str(fs.get("folder_id") or ""),
            "folder_name": str(fs.get("folder_name") or ""),
            "folder_date": str(fs.get("folder_date") or fs.get("date_range") or ""),
            "clip_count": int(fs.get("clip_count") or 0),
            "log_profiles": list(fs.get("log_profiles") or []),
            "contact_sheets": list(fs.get("contact_sheets") or []),
            "index_path": str(fs.get("index_path") or ""),
            "sample_descriptions": list(fs.get("sample_descriptions") or [])[:4],
        })

    folder_vecs = embedder.encode(folder_texts, is_query=False, batch_size=32)

    # Stream clips folder-by-folder so RAM stays tiny even for 5,000+ clips
    clip_vec_chunks: List[np.ndarray] = []
    clip_meta: List[Dict[str, Any]] = []

    for fs in folder_summaries:
        fid = str(fs.get("folder_id") or "")
        fname = str(fs.get("folder_name") or "")
        fdate = str(fs.get("folder_date") or fs.get("date_range") or "")
        idx_path = Path(str(fs.get("index_path") or ""))
        if not idx_path.is_file():
            continue
        try:
            f_obj = json.loads(idx_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        f_clips = f_obj.get("clips") or []
        if not f_clips:
            continue
        texts_batch: List[str] = []
        for cl in f_clips:
            meta = cl.get("metadata") or {}
            usable = cl.get("usable_segment") or {}
            texts_batch.append(_clip_text_for_embedding(fname, fdate, cl))
            clip_meta.append({
                "folder_id": fid,
                "folder_name": fname,
                "folder_date": fdate,
                "filename": str(meta.get("filename") or ""),
                "path": str(meta.get("path") or ""),
                "duration_ms": int(meta.get("duration_ms") or 0),
                "orientation": str(meta.get("orientation") or ""),
                "color_space": str(meta.get("color_space") or "Rec.709"),
                "log_profile": meta.get("log_profile"),
                "roll_type": str(cl.get("roll_type") or "b_roll_mute"),
                "visual_quality_score": float(usable.get("visual_quality_score") or 70.0),
                "recommended_use": str(usable.get("recommended_use") or "USABLE"),
                "best_window_ms": usable.get("best_window_ms"),
                "usable_in_ms": usable.get("in_ms"),
                "usable_out_ms": usable.get("out_ms"),
                "visual_description": str(usable.get("visual_description") or "")[:200],
                "detected_text": list(usable.get("detected_text") or [])[:6],
                "asmr_peaks_count": len(cl.get("asmr_peaks_ms") or []),
                "contact_sheets": list(fs.get("contact_sheets") or [])[:2],
            })
        clip_vec_chunks.append(embedder.encode(texts_batch, is_query=False, batch_size=32))
        f_obj.clear()

    clip_vecs = np.vstack(clip_vec_chunks) if clip_vec_chunks else np.zeros((0, embedder.dim), dtype=np.float32)
    backend_used = embedder.backend_name
    dim_used = int(embedder.dim)
    embedder.unload()

    np.savez_compressed(str(npz_path), folder_vecs=folder_vecs, clip_vecs=clip_vecs)
    meta_payload = {
        "schema_version": 1,
        "backend": backend_used,
        "dim": dim_used,
        "folder_count": len(folder_meta),
        "clip_count": len(clip_meta),
        "folders": folder_meta,
        "clips": clip_meta,
    }
    meta_path.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if log_fn:
        log_fn("VECTOR", f"Vector index built ({backend_used}, dim={dim_used}): {len(folder_meta)} folders, {len(clip_meta)} clips -> {npz_path.name}")
    return {
        "ok": True,
        "backend": backend_used,
        "dim": dim_used,
        "folder_count": len(folder_meta),
        "clip_count": len(clip_meta),
        "npz_path": str(npz_path),
        "meta_path": str(meta_path),
    }


def vector_search_archive(
    analysis_path: Path,
    query: str,
    level: str = "both",
    folder_filter: Optional[List[str]] = None,
    top_k: int = 25,
    min_duration_ms: int = 800,
) -> Dict[str, Any]:
    """
    Hybrid Semantic Vector + Lexical/Date search across the 950GB archive.
    Auto-builds `vector_index.npz` on first query if missing.
    """
    if not analysis_path.is_file():
        return {"ok": False, "error": f"Analysis file not found: {analysis_path}"}

    cache_dir = analysis_path.parent
    npz_path = cache_dir / "vector_index.npz"
    meta_path = cache_dir / "vector_meta.json"
    if not npz_path.is_file() or not meta_path.is_file():
        build_res = build_archive_vector_index(analysis_path)
        if not build_res.get("ok"):
            return build_res

    vmeta = json.loads(meta_path.read_text(encoding="utf-8"))
    backend = str(vmeta.get("backend") or "hybrid_bilingual_hash")
    prefer_neural = backend.startswith("transformers:")
    embedder = _LocalEmbedder(prefer_neural=prefer_neural)
    q_vec = embedder.encode([query], is_query=True, batch_size=1)[0]
    embedder.unload()

    npz = np.load(str(npz_path))
    folder_vecs = npz["folder_vecs"]
    clip_vecs = npz["clip_vecs"]

    # Guard against dimension mismatch if user switched offline/online mode
    if folder_vecs.shape[0] > 0 and folder_vecs.shape[1] != q_vec.shape[0]:
        q_vec = _hash_embed_texts([query], dim=folder_vecs.shape[1])[0]

    q_toks = set(_tokenize(_expand_bilingual(query)))
    filter_norm = {_ascii_norm(f) for f in (folder_filter or []) if f.strip()}

    out: Dict[str, Any] = {
        "ok": True,
        "backend": backend,
        "query": query,
        "level": level,
    }

    if level in ("folders", "both"):
        folders_list = vmeta.get("folders") or []
        f_scores = folder_vecs @ q_vec if folder_vecs.shape[0] > 0 else np.zeros((0,), dtype=np.float32)
        ranked_folders: List[Tuple[float, Dict[str, Any]]] = []
        for idx, fm in enumerate(folders_list):
            fname = str(fm.get("folder_name") or "")
            fid = str(fm.get("folder_id") or "")
            if filter_norm and not any(flt in _ascii_norm(fname) or flt == _ascii_norm(fid) for flt in filter_norm):
                continue
            sim = float(f_scores[idx]) if idx < len(f_scores) else 0.0
            ftoks = set(_tokenize(f"{fname} {fm.get('folder_date') or ''} {' '.join(fm.get('sample_descriptions') or [])}"))
            lex = len(q_toks & ftoks) * 0.25
            total = sim * 6.0 + lex
            ranked_folders.append((total, {
                "score": round(total, 3),
                "vector_sim": round(sim, 3),
                "folder_id": fid,
                "folder_name": fname,
                "folder_date": fm.get("folder_date") or "",
                "clip_count": fm.get("clip_count") or 0,
                "log_profiles": fm.get("log_profiles") or [],
                "contact_sheets": (fm.get("contact_sheets") or [])[:2],
                "sample_descriptions": (fm.get("sample_descriptions") or [])[:3],
            }))
        ranked_folders.sort(key=lambda x: -x[0])
        out["matched_folders"] = [item for _, item in ranked_folders[: min(10, top_k)]]

    if level in ("clips", "both"):
        clips_list = vmeta.get("clips") or []
        c_scores = clip_vecs @ q_vec if clip_vecs.shape[0] > 0 else np.zeros((0,), dtype=np.float32)
        ranked_clips: List[Tuple[float, Dict[str, Any]]] = []
        for idx, cm in enumerate(clips_list):
            if int(cm.get("duration_ms") or 0) < min_duration_ms:
                continue
            fname = str(cm.get("folder_name") or "")
            fid = str(cm.get("folder_id") or "")
            if filter_norm and not any(flt in _ascii_norm(fname) or flt == _ascii_norm(fid) for flt in filter_norm):
                continue
            sim = float(c_scores[idx]) if idx < len(c_scores) else 0.0
            ctoks = set(_tokenize(f"{fname} {cm.get('filename') or ''} {cm.get('visual_description') or ''} {' '.join(cm.get('detected_text') or [])}"))
            lex = len(q_toks & ctoks) * 0.22
            qual = float(cm.get("visual_quality_score") or 70.0) / 100.0
            rec = str(cm.get("recommended_use") or "USABLE")
            rec_bonus = 0.5 if rec == "TOP_PICK" else (0.15 if rec == "USABLE" else -0.6)
            total = sim * 6.0 + lex + qual * 0.5 + rec_bonus
            ranked_clips.append((total, {
                "score": round(total, 3),
                "vector_sim": round(sim, 3),
                **cm,
            }))
        ranked_clips.sort(key=lambda x: -x[0])

        # Enforce folder diversity unless explicitly filtered to specific folders
        per_folder_cap = top_k if filter_norm else max(6, math.ceil(top_k / 3))
        used_per_folder: Dict[str, int] = {}
        selected_clips: List[Dict[str, Any]] = []
        sheets_out: List[str] = []
        for _, item in ranked_clips:
            if len(selected_clips) >= top_k:
                break
            fn = str(item.get("folder_name") or "")
            if used_per_folder.get(fn, 0) >= per_folder_cap:
                continue
            used_per_folder[fn] = used_per_folder.get(fn, 0) + 1
            for sp in item.get("contact_sheets") or []:
                if sp not in sheets_out:
                    sheets_out.append(sp)
            # Strip duplicate contact_sheets array from each clip row to save AI Agent tokens
            slim = {k: v for k, v in item.items() if k != "contact_sheets"}
            selected_clips.append(slim)

        out["matched_clip_count"] = len(selected_clips)
        out["total_scanned_clips"] = len(ranked_clips)
        out["contact_sheets"] = sheets_out[:6]
        out["clips"] = selected_clips

    return out
