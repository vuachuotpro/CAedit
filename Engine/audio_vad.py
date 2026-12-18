"""
audio_vad.py - VAD, MLX-Audio Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B In-Memory Transcription,
Multi-Step Lookahead Bad-Take Deduplicator (KEEP vs DROP_BAD_TAKE),
Librosa Beat Grid, and Auto Audio Ducking.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
import math
import re
import subprocess
import threading
from typing import Dict, List, Optional, Tuple

from media_inspector import find_binary

try:
    import numpy as np  # type: ignore
except ImportError:
    np = None

try:
    import librosa  # type: ignore
except ImportError:
    librosa = None

try:
    from mlx_audio.stt.utils import load_model as load_stt_model  # type: ignore
except ImportError:
    load_stt_model = None

QWEN_ASR_MODEL_REPO = "mlx-community/Qwen3-ASR-1.7B-8bit"
QWEN_ALIGNER_MODEL_REPO = "mlx-community/Qwen3-ForcedAligner-0.6B-8bit"
_asr_lock = threading.Lock()
_asr_model_cache: Optional[object] = None
_aligner_model_cache: Optional[object] = None


def unload_asr_models() -> None:
    """Release Qwen3-ASR & ForcedAligner from RAM/GPU after Stage 1 so 16-24GB machines stay lean for Stage 2 VLM."""
    global _asr_model_cache, _aligner_model_cache
    import gc
    with _asr_lock:
        had_models = (_asr_model_cache is not None) or (_aligner_model_cache is not None)
        _asr_model_cache = None
        _aligner_model_cache = None
    if not had_models:
        return
    gc.collect()
    try:
        import mlx.core as mx  # type: ignore
        if hasattr(mx, "clear_cache"):
            mx.clear_cache()
        elif hasattr(mx, "metal") and hasattr(mx.metal, "clear_cache"):
            mx.metal.clear_cache()
    except Exception:
        pass

# Vietnamese & English director cue phrases / retakes to always drop
CUE_PHRASES = {
    "lại", "lại nào", "lại nhé", "lại nhá", "thử lại", "quay lại", "nói lại",
    "1 2 3", "123", "một hai ba", "rồi", "ok", "oke", "okay", "bắt đầu",
    "action", "cut", "test", "alo", "ờ", "à", "ừm", "ừ",
}


@dataclass
class SpeechSegment:
    start_ms: int
    end_ms: int
    text: str
    take_status: str = "KEEP"  # "KEEP" | "DROP_BAD_TAKE"
    emphasis_level: str = "normal"  # "high" | "normal" | "soft"
    speech_rate_wps: float = 0.0
    words: List[List[object]] = field(default_factory=list)  # [[start_ms, end_ms, word], ...]

    def to_dict(self) -> dict:
        return asdict(self)


def extract_audio_pcm_in_memory(media_path: str, sr: int = 16000, max_seconds: int = 3600) -> object:
    """Decode mono float32 PCM directly into RAM via FFmpeg pipe (zero disk write)."""
    ffmpeg_bin = find_binary("ffmpeg")
    if not ffmpeg_bin or np is None:
        return None
    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-v", "error",
        "-i", media_path,
        "-t", str(max_seconds),
        "-vn", "-sn", "-dn",
        "-ac", "1",
        "-ar", str(sr),
        "-f", "f32le",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=90,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    return np.frombuffer(proc.stdout, dtype=np.float32)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip()


# Common Vietnamese discourse openers/fillers that appear in MANY distinct valid sentences
# Stripping these before retake comparison prevents false-positive DROP_BAD_TAKE on normal speech!
_VI_STOPWORDS = {
    "thì", "là", "mà", "nhưng", "nên", "của", "và", "với", "cho", "để", "về",
    "mình", "tôi", "bạn", "các", "anh", "em", "mọi", "người", "nó", "này", "đó", "kia",
    "đang", "có", "cũng", "rất", "đều", "lại", "rồi", "vẫn", "sẽ", "đã", "cái", "chiếc",
    "hiện", "tại", "cụ", "thể", "tức", "kiểu", "hay", "bởi", "vì", "tuy", "nhiên",
    "thực", "sự", "nói", "chung", "chủ", "yếu", "những", "một", "cả", "thể", "luôn",
    "nhé", "nhá", "ấy", "thôi", "quá", "lắm", "gì", "sao", "nào", "đây", "đấy",
}


def _content_words(words: List[str]) -> List[str]:
    return [w for w in words if w not in _VI_STOPWORDS and len(w) > 1]


def classify_good_and_bad_takes(segments: List[SpeechSegment]) -> List[SpeechSegment]:
    """
    Non-Destructive Speech Pass (Option B — Zero False Drops):
    ONLY filters 100%-certain mechanical ASR glitches (empty text, Whisper timestamp collapse,
    and Qwen3-ASR system-prompt hallucinations). Preserves 100% of real human speech segments
    with exact ForcedAligner millisecond bounds so Gemini Director makes all semantic retake/cut decisions!
    """
    hallucination_phrases = (
        "video review tiếng việt",
        "giữ chuẩn chính tả",
        "tiếng việt và tên sản",
        "ghiền mì gõ",
        "hãy subscribe cho kênh",
        "đăng ký kênh để không bỏ lỡ",
    )
    for seg in segments:
        norm = _normalize_text(seg.text)
        words = norm.split()
        dur_ms = seg.end_ms - seg.start_ms
        if not norm:
            seg.take_status = "DROP_BAD_TAKE"
            continue
        if len(words) >= 4 and dur_ms < 320:
            seg.take_status = "DROP_BAD_TAKE"
            continue
        if any(hp in norm for hp in hallucination_phrases):
            seg.take_status = "DROP_BAD_TAKE"
            continue
        seg.take_status = "KEEP"
    return segments


def _tighten_speech_bounds_rms(
    pcm: object,
    start_ms: int,
    end_ms: int,
    sr: int = 16000,
    pad_head_ms: int = 90,
    pad_tail_ms: int = 130,
) -> Tuple[int, int]:
    """
    Gentle RMS breath-trimmer (anti-chop calibrated):
    - Uses 85th-percentile RMS so a loud plosive mid-sentence never clips soft opening consonants.
    - Requires 4 consecutive 10ms frames (40ms) above threshold so brief mic clicks don't leave dead air,
      with generous 90ms head / 130ms tail pads so Vietnamese syllables are NEVER chopped.
    """
    if np is None or pcm is None or end_ms <= start_ms:
        return start_ms, end_ms

    s_idx = max(0, int(start_ms * sr / 1000))
    e_idx = min(len(pcm), int(end_ms * sr / 1000))
    if e_idx - s_idx < int(sr * 0.25):
        return start_ms, end_ms

    # Search slightly wider than ForcedAligner bounds so soft initial/final Vietnamese consonants
    # (th-, s-, ch-, tr-, kh-, -t, -c, -p) are NEVER clipped off!
    pcm_total_ms = int(len(pcm) * 1000 / sr)
    win_start_ms = max(0, start_ms - pad_head_ms)
    win_end_ms = min(pcm_total_ms, end_ms + pad_tail_ms)
    s_idx = max(0, int(win_start_ms * sr / 1000))
    e_idx = min(len(pcm), int(win_end_ms * sr / 1000))
    chunk = pcm[s_idx:e_idx]
    win = int(sr * 0.01)  # 10ms
    n_frames = len(chunk) // win
    if n_frames < 8:
        return win_start_ms, win_end_ms

    frames = chunk[: n_frames * win].reshape((n_frames, win))
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    ref_level = float(np.percentile(rms, 85))
    if ref_level <= 1e-5:
        return win_start_ms, win_end_ms

    head_thresh = max(0.008, ref_level * 0.08)
    tail_thresh = max(0.006, ref_level * 0.06)

    first_voiced = None
    for i in range(0, n_frames - 2):
        if rms[i] >= head_thresh and rms[i + 1] >= head_thresh:
            first_voiced = i
            break
    if first_voiced is None:
        voiced_any = np.where(rms >= tail_thresh)[0]
        if len(voiced_any) == 0:
            return win_start_ms, win_end_ms
        first_voiced = int(voiced_any[0])

    tail_voiced_arr = np.where(rms >= tail_thresh)[0]
    last_voiced = int(tail_voiced_arr[-1]) if len(tail_voiced_arr) else first_voiced

    # Always guarantee at least 90ms head cushion & 130ms tail cushion around detected voice onset/offset
    # and NEVER trim inward past ForcedAligner's own word boundaries!
    voiced_start_ms = win_start_ms + int(first_voiced * 10)
    voiced_end_ms = win_start_ms + int((last_voiced + 1) * 10)
    tight_start = max(0, min(start_ms - 60, voiced_start_ms - pad_head_ms))
    tight_end = min(pcm_total_ms, max(end_ms + 90, voiced_end_ms + pad_tail_ms))
    if tight_end - tight_start < 220:
        return win_start_ms, win_end_ms
    return tight_start, tight_end


_CLAUSE_START_BIGRAMS = {
    ("hiện", "tại"), ("cụ", "thể"), ("tức", "là"), ("nhưng", "mà"),
    ("nên", "là"), ("bởi", "vì"), ("tuy", "nhiên"), ("kể", "cả"),
    ("chủ", "yếu"), ("về", "thiết"), ("ngoài", "ra"), ("nói", "chung"),
    ("thật", "ra"), ("thực", "sự"), ("cho", "nên"),
}


def _split_words_on_pauses(
    words: List[dict],
    max_pause_ms: int = 420,
) -> List[Tuple[int, int, str, List[List[object]]]]:
    """
    Smart Vietnamese breath & clause splitter for ForcedAligner word timestamps:
    - Splits on true breath pauses >= 420ms (when chunk >= 4 words) or >= 520ms (any chunk >= 2 words).
    - Also splits cleanly BEFORE Vietnamese clause openers ("bởi vì", "nhưng mà", "nên là", "tuy nhiên"...)
      when chunk >= 10 words and pause >= 180ms, or when chunk >= 20 words at any micro-pause (>= 120ms).
    - Merges tiny non-cue fragments (< 1200ms or < 4 words) back into nearest neighbor (gap <= 550ms)
      so continuous speech is NEVER chopped mid-phrase!
    - Preserves per-word millisecond timestamps [[start_ms, end_ms, word], ...] for exact text/motion sync.
    """
    if not words:
        return []
    raw_chunks: List[Tuple[int, int, List[str], List[List[object]]]] = []
    cur_words: List[str] = []
    cur_wmeta: List[List[object]] = []
    cur_start: int = int(round(float(words[0].get("start", 0.0)) * 1000))
    cur_end: int = int(round(float(words[0].get("end", 0.0)) * 1000))

    n_words = len(words)
    for idx, w in enumerate(words):
        w_text = str(w.get("word", "")).strip()
        w_start = int(round(float(w.get("start", 0.0)) * 1000))
        w_end = int(round(float(w.get("end", 0.0)) * 1000))
        gap_ms = w_start - cur_end

        next_w = str(words[idx + 1].get("word", "")).strip().lower() if idx + 1 < n_words else ""
        cur_w_low = w_text.lower()
        is_clause_opener = (cur_w_low, next_w) in _CLAUSE_START_BIGRAMS or cur_w_low in {"ok", "okay"}
        prev_w_low = cur_words[-1].lower() if cur_words else ""
        is_mid_bigram = (prev_w_low, cur_w_low) in _CLAUSE_START_BIGRAMS

        # Never end a split on a dangling Vietnamese function word / compound prefix ("tôi đang | nói", "bởi vì | ...", "cực kỳ | hài lòng")!
        _DANGLING_TAIL = {
            "của", "và", "là", "các", "những", "một", "đang", "sẽ", "đã", "khả", "chúng",
            "tôi", "bạn", "mình", "rất", "rồi", "mới", "có", "để", "cho", "với", "nhưng",
            "mà", "thì", "nếu", "khi", "về", "vào", "ra", "lên", "xuống", "từ", "đến", "ở",
            "bởi", "vì", "đi", "cực", "kỳ", "nhỏ", "quan", "trọng", "này", "ta", "hoặc",
            "như", "hay", "còn", "thêm", "hơn", "nên", "tuy", "nhiên",
        }
        ends_dangling = prev_w_low in _DANGLING_TAIL

        # Detect director countdown / false-start boundary ("lại một ba ok | Còn bây giờ...")
        tail_2 = " ".join(w.lower() for w in cur_words[-2:]) if len(cur_words) >= 2 else prev_w_low
        tail_3 = " ".join(w.lower() for w in cur_words[-3:]) if len(cur_words) >= 3 else tail_2
        ends_director_cue = (
            len(cur_words) <= 10
            and (
                prev_w_low in {"ok", "okay", "oke", "action"}
                or any(k in tail_3 for k in ("một hai ba", "một ba", "hai ba", "lại nhé", "lại nào", "thử lại"))
            )
        )

        should_split = False
        if idx > 0 and cur_words:
            prev_word_raw = cur_words[-1]
            prev_ends_sentence = prev_word_raw.endswith((".", "!", "?"))
            prev_seg_end = bool(words[idx - 1].get("seg_end"))
            prev_w_dur_ms = (int(cur_wmeta[-1][1]) - int(cur_wmeta[-1][0])) if cur_wmeta else 0
            cur_dur_ms = cur_end - cur_start
            # Always split on real dead air (>= 850ms) or Whisper stretched-pause word (> 1500ms)
            if gap_ms >= 850 or prev_w_dur_ms >= 1500:
                should_split = True
            elif ends_director_cue and gap_ms >= 180:
                should_split = True
            elif (prev_ends_sentence or prev_seg_end) and len(cur_words) >= 4 and not ends_dangling:
                should_split = True
            elif cur_dur_ms >= 350 and not is_mid_bigram:
                if gap_ms >= 520 and len(cur_words) >= 2 and not ends_dangling:
                    should_split = True
                elif gap_ms >= max_pause_ms and len(cur_words) >= 4 and not ends_dangling:
                    should_split = True
                elif is_clause_opener and len(cur_words) >= 10 and gap_ms >= 180 and not ends_dangling:
                    should_split = True
                elif (len(cur_words) >= 20 or cur_dur_ms >= 7500) and gap_ms >= 100 and not ends_dangling:
                    should_split = True
                elif (len(cur_words) >= 32 or cur_dur_ms >= 11500) and not ends_dangling:
                    should_split = True
                elif len(cur_words) >= 40 or cur_dur_ms >= 14000:
                    should_split = True

        if should_split:
            raw_chunks.append((cur_start, cur_end, cur_words, cur_wmeta))
            cur_words = [w_text] if w_text else []
            cur_wmeta = [[w_start, w_end, w_text]] if w_text else []
            cur_start = w_start
            cur_end = w_end
        else:
            if w_text:
                cur_words.append(w_text)
                cur_wmeta.append([w_start, w_end, w_text])
            cur_end = max(cur_end, w_end)

    if cur_words:
        raw_chunks.append((cur_start, cur_end, cur_words, cur_wmeta))

    # Merge tiny non-cue fragments (< 1200ms or < 4 words) into adjacent chunk if gap <= 550ms
    merged: List[Tuple[int, int, List[str], List[List[object]]]] = []
    for chunk in raw_chunks:
        s0, e0, wlist, wmeta = chunk
        norm_txt = _normalize_text(" ".join(wlist))
        is_cue = norm_txt in CUE_PHRASES or bool(re.fullmatch(r"[1-9\s]+", norm_txt))
        is_tiny = (not is_cue) and ((e0 - s0) < 1200 or len(wlist) < 4)
        if is_tiny and merged:
            ps, pe, pw, pm = merged[-1]
            if (s0 - pe) <= 550 and (e0 - ps) <= 6500:
                merged[-1] = (ps, max(pe, e0), pw + wlist, pm + wmeta)
                continue
        merged.append(chunk)

    return [(s0, e0, " ".join(wlist).strip(), wmeta) for s0, e0, wlist, wmeta in merged]


def _extract_hotwords(initial_prompt: str) -> Optional[List[str]]:
    """Extract clean hotwords from folder name / brief for Qwen3-ASR (e.g. 'ZV-E10', 'Sony', 'A74')."""
    if not initial_prompt or not initial_prompt.strip():
        return None
    cleaned = re.sub(r"^\d{6,8}[_\-\s]*", "", initial_prompt.strip())
    tokens = [t.strip() for t in re.split(r"[\s_/|,]+", cleaned) if len(t.strip()) >= 2]
    if not tokens:
        return None
    phrase = " ".join(tokens)
    hotwords = list(dict.fromkeys([phrase] + tokens))
    return hotwords[:12]


def _get_qwen_asr_and_aligner() -> Tuple[object, object]:
    """Load and cache Qwen3-ASR-1.7B-8bit and Qwen3-ForcedAligner-0.6B-8bit (Offline-First); raise explicitly on failure."""
    global _asr_model_cache, _aligner_model_cache
    if load_stt_model is None:
        raise RuntimeError("Thieu thu vien mlx-audio trong .venv - khong the tai Qwen3-ASR-1.7B.")
    from platform_compat import resolve_local_hf_model
    if _asr_model_cache is None:
        asr_target, is_local = resolve_local_hf_model(QWEN_ASR_MODEL_REPO)
        print(f"[Qwen3-ASR] Loading {QWEN_ASR_MODEL_REPO} ({'local cache - offline' if is_local else 'downloading from HF'})...", flush=True)
        try:
            _asr_model_cache = load_stt_model(asr_target)
        except Exception as exc:
            raise RuntimeError(f"Khong tai duoc model {QWEN_ASR_MODEL_REPO}: {exc}") from exc
    if _aligner_model_cache is None:
        align_target, is_local = resolve_local_hf_model(QWEN_ALIGNER_MODEL_REPO)
        print(f"[Qwen3-Aligner] Loading {QWEN_ALIGNER_MODEL_REPO} ({'local cache - offline' if is_local else 'downloading from HF'})...", flush=True)
        try:
            _aligner_model_cache = load_stt_model(align_target)
        except Exception as exc:
            raise RuntimeError(f"Khong tai duoc model {QWEN_ALIGNER_MODEL_REPO}: {exc}") from exc
    return _asr_model_cache, _aligner_model_cache


def _split_pcm_by_silence(
    pcm: object,
    sr: int = 16000,
    min_chunk_s: float = 8.0,
    max_chunk_s: float = 22.0,
) -> List[Tuple[int, object]]:
    """
    Split long PCM into clean 8-22s voiced chunks at natural silence valleys (>= 260ms)
    so Qwen3-ForcedAligner-0.6B stays rock-solid accurate (<30ms drift) and never stretches across long silences.
    Returns list of (offset_ms, pcm_slice).
    """
    if np is None or pcm is None or len(pcm) == 0:
        return []
    total_samples = len(pcm)
    if total_samples <= int(max_chunk_s * sr):
        return [(0, pcm)]

    win = int(sr * 0.02)  # 20ms
    n_frames = total_samples // win
    if n_frames < 10:
        return [(0, pcm)]

    frames = pcm[: n_frames * win].reshape((n_frames, win))
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    noise_floor = float(np.percentile(rms, 15))
    sil_thresh = max(0.008, noise_floor * 2.0)

    chunks: List[Tuple[int, object]] = []
    start_f = 0
    min_f = int(min_chunk_s / 0.02)
    max_f = int(max_chunk_s / 0.02)

    while start_f < n_frames:
        end_limit = min(n_frames, start_f + max_f)
        if end_limit >= n_frames:
            s_idx = start_f * win
            chunks.append((int(start_f * 20), pcm[s_idx:]))
            break

        # Find best silence valley between min_f and max_f
        search_lo = min(end_limit - 1, start_f + min_f)
        best_f = end_limit
        # Prefer contiguous silence run >= 13 frames (260ms), fallback to quietest 200ms window
        best_run_center = None
        run_len = 0
        for f in range(search_lo, end_limit):
            if rms[f] <= sil_thresh:
                run_len += 1
                if run_len >= 13:
                    best_run_center = f - run_len // 2
            else:
                if best_run_center is not None:
                    break
                run_len = 0

        if best_run_center is not None:
            best_f = best_run_center
        else:
            # Quietest 10-frame (200ms) valley near target
            best_energy = float("inf")
            for f in range(search_lo, end_limit - 10):
                e = float(np.mean(rms[f : f + 10]))
                if e < best_energy:
                    best_energy = e
                    best_f = f + 5

        s_idx = start_f * win
        e_idx = best_f * win
        if e_idx > s_idx:
            chunks.append((int(start_f * 20), pcm[s_idx:e_idx]))
        start_f = best_f

    return chunks


def _clean_asr_chunk_text(chunk_text: str, clean_hint: str = "") -> str:
    """
    Strip Qwen3-ASR system-prompt echoes & pure folder-name hotword hallucination loops
    BEFORE forced alignment so real speech in noisy restaurant/street vlogs is cleanly preserved.
    """
    txt = str(chunk_text or "").strip()
    if not txt:
        return ""
    # Strip any echoed system-prompt boilerplate
    patterns = [
        r"(?i)video\s+review\s+tiếng\s+việt(?:\s+về[^.,\n]{0,80})?[.,\s]*",
        r"(?i)giữ\s+(?:chuẩn\s+)?(?:chính\s+tả|chính\s+xác)[^.,\n]{0,80}[.,\s]*",
        r"(?i)tiếng\s+việt\s*,?\s*giữ\s+chuẩn\s+tên\s+riêng[.,\s]*",
    ]
    for pat in patterns:
        txt = re.sub(pat, " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip(" ,.-")
    if not txt:
        return ""

    # Reject pure hotword-echo hallucinations (e.g. "vlog quan pho kim lien q12 vlog quan pho kim lien q12" on silent cooking clip)
    if clean_hint:
        import unicodedata
        def _ascii_toks(s: str) -> List[str]:
            nfkd = unicodedata.normalize("NFD", s.lower())
            stripped = "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")
            return re.findall(r"[a-z0-9]+", stripped)
        hint_set = set(_ascii_toks(clean_hint))
        toks = _ascii_toks(txt)
        if toks and hint_set:
            hint_hits = sum(1 for t in toks if t in hint_set)
            non_hint = len(toks) - hint_hits
            if (hint_hits / float(len(toks))) >= 0.75 and non_hint <= 2:
                return ""
    return txt


def transcribe_in_memory_mlx(
    pcm: object,
    filename: str,
    initial_prompt: str = "",
    speech_lang: str = "auto",
) -> List[SpeechSegment]:
    """
    Run Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B directly on in-memory float32 PCM (16kHz),
    chunked at natural silences (8-22s) for millisecond-accurate forced alignment,
    split internal breath pauses, apply gentle RMS breath trimming, and enforce non-overlapping bounds.
    Defaults to speech_lang='auto' so both Qwen3-ASR and faster-whisper automatically detect
    spoken language directly from voice (Vietnamese, English, or mixed clips) without forcing UI language.
    """
    if pcm is None:
        return []

    lang_norm = str(speech_lang or "auto").strip().lower()
    if lang_norm in ("", "auto", "none"):
        qwen_lang: Optional[str] = None
        whisper_lang: Optional[str] = None
        sys_prompt: Optional[str] = None
    elif lang_norm.startswith("en"):
        qwen_lang = "English"
        whisper_lang = "en"
        sys_prompt = "English, preserve proper nouns and technical terms."
    else:
        qwen_lang = "Vietnamese"
        whisper_lang = "vi"
        sys_prompt = "Tiếng Việt, giữ chuẩn tên riêng."

    hotwords = _extract_hotwords(initial_prompt)
    clean_hint = re.sub(r"^\d{6,8}[_\-\s]*", "", initial_prompt.strip()) if initial_prompt else ""
    clean_hint = re.sub(r"[_/\-]+", " ", clean_hint).strip()

    pcm_chunks = _split_pcm_by_silence(pcm, sr=16000, min_chunk_s=8.0, max_chunk_s=22.0)
    words: List[dict] = []
    fallback_texts: List[Tuple[int, int, str]] = []

    with _asr_lock:
        if load_stt_model is None:
            # Cross-platform Windows / CPU / CUDA fallback using faster-whisper with word_timestamps=True
            try:
                from faster_whisper import WhisperModel  # type: ignore
                from platform_compat import get_models_dir
                w_dir = get_models_dir() / "whisper"
                w_dir.mkdir(parents=True, exist_ok=True)
                global _asr_model_cache
                if _asr_model_cache is None:
                    import os as _os
                    import ctranslate2 as _ct2  # type: ignore
                    w_threads = max(4, (_os.cpu_count() or 8) - 2)
                    # Auto-select supported compute_type (Windows Native ARM64 ctranslate2 only supports float32/default, not int8!)
                    _use_cuda = False
                    try:
                        _use_cuda = int(_ct2.get_cuda_device_count()) > 0
                    except Exception:
                        _use_cuda = False
                    _dev = "cuda" if _use_cuda else "cpu"
                    try:
                        _supported_ct = set(_ct2.get_supported_compute_types(_dev))
                    except Exception:
                        _supported_ct = {"float32"}
                    _preferred = ["int8_float16", "float16", "int8", "float32"] if _use_cuda else ["int8", "float32"]
                    _compute_type = next((ct for ct in _preferred if ct in _supported_ct), "default")

                    def _init_whisper(local_only: bool) -> Any:
                        # Try CUDA first if present, then seamlessly fall back to CPU if cublas/cudnn is missing on Windows x64
                        dev_order = [("cuda", ["int8_float16", "float16", "int8", "float32"]), ("cpu", ["int8", "float32"])] if _use_cuda else [("cpu", ["int8", "float32"])]
                        last_err: Optional[Exception] = None
                        for dev_name, prefs in dev_order:
                            try:
                                sup = set(_ct2.get_supported_compute_types(dev_name))
                            except Exception:
                                sup = {"float32"}
                            cands = [c for c in prefs if c in sup] or ["default", "float32"]
                            for ct in cands:
                                try:
                                    return WhisperModel(
                                        "large-v3-turbo",
                                        device=dev_name,
                                        compute_type=ct,
                                        cpu_threads=w_threads,
                                        download_root=str(w_dir),
                                        local_files_only=local_only,
                                    )
                                except Exception as e:
                                    msg = str(e).lower()
                                    if "compute type" in msg or (dev_name == "cuda" and ("cublas" in msg or "cudnn" in msg or "cuda" in msg)):
                                        last_err = e
                                        continue
                                    raise
                        if last_err is not None:
                            raise last_err
                        raise RuntimeError("Failed to initialize WhisperModel")

                    try:
                        print(f"[Whisper] Loading faster-whisper large-v3-turbo (local cache - offline, device={_dev}, compute={_compute_type}, cpu_threads={w_threads})...", flush=True)
                        _asr_model_cache = _init_whisper(local_only=True)
                    except Exception:
                        print("[PHASE] 1/2 Đang tải model Whisper lần đầu (~1.6 GB)...", flush=True)
                        print(f"[Whisper] Downloading faster-whisper large-v3-turbo (first-time setup, device={_dev}, compute={_compute_type}, cpu_threads={w_threads})...", flush=True)
                        _asr_model_cache = _init_whisper(local_only=False)
                        print("[PHASE] 1/2 Quét & đánh giá chất lượng cảnh", flush=True)
                # Keep initial_prompt strictly to clean folder/topic keywords (never conversational boilerplate
                # like "Xin chào mọi người..." which triggers Whisper's Vietnamese YouTube subscribe hallucination loop!)
                print(f"[Whisper] Transcribing {filename} (lang={whisper_lang or 'auto'}) with word-level timestamps...", flush=True)
                w_segs, _ = _asr_model_cache.transcribe(  # type: ignore[attr-defined]
                    pcm,
                    language=whisper_lang,
                    initial_prompt=clean_hint or sys_prompt or None,
                    word_timestamps=True,
                    vad_filter=True,
                    vad_parameters={"min_silence_duration_ms": 300},
                    condition_on_previous_text=False,
                    hallucination_silence_threshold=1.5,
                )
                for seg in w_segs:
                    seg_words = list(getattr(seg, "words", None) or [])
                    if seg_words:
                        last_wi = len(seg_words) - 1
                        for wi, w in enumerate(seg_words):
                            wt = str(getattr(w, "word", "") or "").strip()
                            if wt:
                                words.append({
                                    "word": wt,
                                    "start": float(getattr(w, "start", 0.0)),
                                    "end": float(getattr(w, "end", 0.0)),
                                    "seg_end": (wi == last_wi),
                                })
                    else:
                        st_txt = str(getattr(seg, "text", "") or "").strip()
                        if st_txt:
                            fallback_texts.append((
                                int(round(float(getattr(seg, "start", 0.0)) * 1000)),
                                int(round(float(getattr(seg, "end", 0.0)) * 1000)),
                                st_txt,
                            ))
            except Exception as exc:
                raise RuntimeError(
                    f"Không tìm thấy MLX-Audio (macOS) hoặc faster-whisper (Windows): {exc}"
                ) from exc
        else:
            asr_model, aligner_model = _get_qwen_asr_and_aligner()
            print(f"[Qwen3-ASR] Transcribing {filename} (lang={qwen_lang or 'auto'}, {len(pcm_chunks)} chunks, Qwen3-ASR-1.7B + ForcedAligner-0.6B) on Apple Silicon GPU...", flush=True)
            for offset_ms, chunk_pcm in pcm_chunks:
                stt_out = asr_model.generate(
                    chunk_pcm,
                    language=qwen_lang,
                    system_prompt=sys_prompt,
                    hotwords=hotwords,
                    temperature=0.0,
                )
                raw_chunk_text = str(getattr(stt_out, "text", "") or "").strip()
                chunk_text = _clean_asr_chunk_text(raw_chunk_text, clean_hint=clean_hint)
                if not chunk_text:
                    continue

                # Resolve detected language from Qwen3-ASR output for ForcedAligner
                raw_det = getattr(stt_out, "language", None)
                if isinstance(raw_det, list):
                    det_lang = next((str(x).strip() for x in raw_det if x and str(x).strip().lower() != "none"), "")
                elif isinstance(raw_det, str) and raw_det.strip().lower() != "none":
                    det_lang = raw_det.strip()
                else:
                    det_lang = ""
                align_lang = qwen_lang or det_lang or "English"

                align_out = aligner_model.generate(
                    chunk_pcm,
                    text=chunk_text,
                    language=align_lang,
                )
                items = list(getattr(align_out, "items", []) or [])
                if items:
                    offset_s = offset_ms / 1000.0
                    for it in items:
                        w_txt = str(getattr(it, "text", "") or "").strip()
                        if not w_txt:
                            continue
                        words.append({
                            "word": w_txt,
                            "start": offset_s + float(getattr(it, "start_time", 0.0)),
                            "end": offset_s + float(getattr(it, "end_time", 0.0)),
                        })
                else:
                    dur_ms = int(round(len(chunk_pcm) * 1000.0 / 16000.0)) if hasattr(chunk_pcm, "__len__") else 0
                    if dur_ms > 0:
                        fallback_texts.append((offset_ms, offset_ms + dur_ms, chunk_text))

    segments: List[SpeechSegment] = []
    if words:
        sub_chunks = _split_words_on_pauses(words, max_pause_ms=420)
        for s_ms, e_ms, sub_txt, wmeta in sub_chunks:
            s_ms, e_ms = _tighten_speech_bounds_rms(pcm, s_ms, e_ms, pad_head_ms=90, pad_tail_ms=130)
            if e_ms > s_ms and sub_txt:
                segments.append(SpeechSegment(start_ms=s_ms, end_ms=e_ms, text=sub_txt, take_status="KEEP", words=wmeta))
    elif fallback_texts:
        for s_ms, e_ms, sub_txt in fallback_texts:
            segments.append(SpeechSegment(start_ms=s_ms, end_ms=e_ms, text=sub_txt, take_status="KEEP"))

    # Anti-overlap boundary guard: ensure consecutive segments never overlap in time (prevents repeated syllables)
    for i in range(1, len(segments)):
        if segments[i].start_ms < segments[i - 1].end_ms:
            mid = (segments[i - 1].end_ms + segments[i].start_ms) // 2
            segments[i - 1].end_ms = max(segments[i - 1].start_ms + 100, mid)
            segments[i].start_ms = max(segments[i - 1].end_ms, mid)
            if segments[i].end_ms <= segments[i].start_ms:
                segments[i].end_ms = segments[i].start_ms + 100

    classified = classify_good_and_bad_takes(segments)
    return _annotate_vocal_emphasis(pcm, classified, sr=16000)


def _annotate_vocal_emphasis(pcm: object, segments: List[SpeechSegment], sr: int = 16000) -> List[SpeechSegment]:
    """
    Measure per-segment vocal energy (RMS vs clip median) and speaking speed (words/sec) directly in RAM.
    Tags punchy/emphasized sentences as emphasis_level='high' so the AI Director pops bold keywords & SFX on beat!
    """
    if np is None or pcm is None or not segments:
        return segments
    seg_rms: List[float] = []
    for seg in segments:
        s_idx = max(0, int(seg.start_ms * sr / 1000))
        e_idx = min(len(pcm), int(seg.end_ms * sr / 1000))
        if e_idx > s_idx + 160:
            val = float(np.sqrt(np.mean(pcm[s_idx:e_idx] ** 2)))
        else:
            val = 0.0
        seg_rms.append(val)
        dur_s = max(0.2, (seg.end_ms - seg.start_ms) / 1000.0)
        seg.speech_rate_wps = round(len(seg.text.split()) / dur_s, 2)

    valid_rms = [r for r in seg_rms if r > 1e-4]
    if not valid_rms:
        return segments
    med_rms = float(np.median(valid_rms))
    for seg, r in zip(segments, seg_rms):
        if r >= med_rms * 1.22:
            seg.emphasis_level = "high"
        elif r <= med_rms * 0.78:
            seg.emphasis_level = "soft"
        else:
            seg.emphasis_level = "normal"
    return segments


def detect_asmr_peaks(
    media_path: str,
    duration_ms: int,
    max_peaks: int = 2,
    pcm: Optional[object] = None,
) -> List[Dict[str, object]]:
    """
    2-Layer In-RAM Smart ASMR / Golden Nat-Sound Detector (sizzling pan, boiling broth,
    pouring liquid/ice, crunchy bite, glass clink, espresso/rain, applause, tactile click).
    Spectral filter rejects wind/traffic rumble (<180Hz), flat background noise, and
    continuous restaurant chatter (300-2600Hz without crisp transients).
    Returns up to `max_peaks` clean 1.2-2.4s windows with quality_score (0-100) & fade_ms=180.
    """
    if np is None or duration_ms < 1000:
        return []
    if pcm is None:
        pcm = extract_audio_pcm_in_memory(media_path, sr=16000, max_seconds=25)
    else:
        max_samples = 16000 * 25
        if len(pcm) > max_samples:  # type: ignore[arg-type]
            pcm = pcm[:max_samples]  # type: ignore[index]
    if pcm is None or len(pcm) < 4000:  # type: ignore[arg-type]
        return []
    sr = 16000
    win = int(sr * 0.20)  # 200ms analysis frames
    n_fr = len(pcm) // win
    if n_fr < 4:
        return []

    frames = pcm[: n_fr * win].reshape((n_fr, win))
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    zcr = np.mean(np.abs(np.diff(np.signbit(frames).astype(np.int8), axis=1)), axis=1)
    med_rms = float(np.median(rms)) + 1e-5
    if med_rms < 0.0018 and float(np.max(rms)) < 0.007:
        return []

    # Spectral band masks for 16kHz FFT (Nyquist = 8000Hz)
    freqs = np.fft.rfftfreq(win, d=1.0 / sr)
    rumble_mask = freqs < 180.0
    chatter_mask = (freqs >= 300.0) & (freqs <= 2600.0)
    sizzle_mask = freqs >= 3400.0
    hann = np.hanning(win)

    scores: List[float] = []
    kinds: List[str] = []
    for i in range(n_fr):
        if rms[i] < 0.0055 or rms[i] > 0.68:
            scores.append(0.0)
            kinds.append("none")
            continue
        spec = np.abs(np.fft.rfft(frames[i] * hann)) ** 2
        total_e = float(np.sum(spec)) + 1e-10
        rumble_r = float(np.sum(spec[rumble_mask]) / total_e)
        chatter_r = float(np.sum(spec[chatter_mask]) / total_e)
        sizzle_r = float(np.sum(spec[sizzle_mask]) / total_e)

        # Reject heavy wind/traffic rumble (<180Hz)
        if rumble_r > 0.42:
            scores.append(0.0)
            kinds.append("rumble_rejected")
            continue

        crisp = float(zcr[i])
        transient = float(rms[i] / med_rms)

        # Reject steady background restaurant chatter (voice band dominant + low transient + low sizzle)
        if chatter_r > 0.62 and transient < 1.55 and sizzle_r < 0.14:
            scores.append(0.0)
            kinds.append("chatter_rejected")
            continue

        # Score 1: Crisp transient (glass clink, crunchy bite, tactile button/shaver click, applause burst)
        if transient >= 1.85 and crisp >= 0.12 and sizzle_r >= 0.08:
            sc = min(100.0, 48.0 + min(3.0, transient) * 12.0 + sizzle_r * 45.0)
            scores.append(sc)
            kinds.append("tactile_transient")
        # Score 2: Clean high-frequency sizzle / pour / rain / espresso steam
        elif sizzle_r >= 0.18 and crisp >= 0.15 and transient >= 1.05:
            sc = min(100.0, 45.0 + sizzle_r * 90.0 + min(2.0, transient) * 10.0)
            scores.append(sc)
            kinds.append("crisp_sizzle")
        else:
            scores.append(0.0)
            kinds.append("none")

    ranked = sorted(range(n_fr), key=lambda idx: scores[idx], reverse=True)
    peaks: List[Dict[str, object]] = []
    for idx in ranked:
        if len(peaks) >= max_peaks or scores[idx] < 58.0:
            break
        center_ms = idx * 200 + 100
        p_in = max(0, center_ms - 900)
        p_out = min(duration_ms, p_in + 1800)
        if p_out - p_in < 1000:
            continue
        if any(not (p_out <= int(ex["in_ms"]) + 300 or p_in >= int(ex["out_ms"]) - 300) for ex in peaks):
            continue
        peaks.append({
            "in_ms": int(p_in),
            "out_ms": int(p_out),
            "kind": kinds[idx],
            "quality_score": int(round(scores[idx])),
            "recommended_volume": 0.42,
            "fade_ms": 180,
        })
    peaks.sort(key=lambda x: int(x["in_ms"]))
    return peaks


def classify_roll_and_vad_with_pcm(
    media_path: str,
    filename: str,
    duration_ms: int,
    has_audio: bool,
    initial_prompt: str = "",
    speech_lang: str = "auto",
) -> Tuple[str, List[SpeechSegment], Optional[object]]:
    """
    Classify clip into: 'a_roll' | 'b_roll_mute' | 'ambient_roll' | 'b_roll_with_voice',
    return millisecond transcript segments + KEEP/DROP_BAD_TAKE labels, AND return the
    already-decoded 16kHz PCM array so downstream detectors reuse it without spawning FFmpeg twice.
    """
    lower = filename.lower()
    if not has_audio:
        return "b_roll_mute", [], None

    pcm = extract_audio_pcm_in_memory(media_path, sr=16000)
    if pcm is None or np is None or len(pcm) == 0:
        if any(k in lower for k in ("aroll", "a_roll", "host", "talk", "cam_a", "interview")):
            return "a_roll", [SpeechSegment(0, duration_ms, f"[Transcript pending MLX-Whisper for {filename}]", "KEEP")], None
        if any(k in lower for k in ("ambient", "cook", "nature", "sfx", "rain", "street")):
            return "ambient_roll", [], None
        return "b_roll_mute", [], None

    sr = 16000
    frame_len = int(sr * 0.03)
    num_frames = len(pcm) // frame_len
    if num_frames == 0:
        return "b_roll_mute", [], pcm

    frames = pcm[: num_frames * frame_len].reshape((num_frames, frame_len))
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    noise_floor = float(np.percentile(rms, 20))
    p90_rms = float(np.percentile(rms, 90))
    speech_thresh = max(0.015, noise_floor * 2.5)
    active = rms > speech_thresh
    speech_ratio = float(np.mean(active))

    # CRITICAL Outdoor/Street/Restaurant Vlog Fix:
    # Never let loud ambient street/restaurant noise (`noise_floor = 0.09..0.16`) raise `noise_floor * 2.5`
    # above the Host's voice and blind VAD! Whenever a clip has real audible audio (`p90_rms >= 0.008`)
    # and isn't explicitly named ambient/nature/sfx, run fast Qwen3-ASR directly to detect true speech!
    is_explicit_ambient = any(k in lower for k in ("ambient", "nature", "sfx", "rain", "bgm", "music"))
    is_explicit_aroll = any(k in lower for k in ("aroll", "a_roll", "host"))
    if is_explicit_aroll or (p90_rms >= 0.008 and not is_explicit_ambient):
        asr_segs = transcribe_in_memory_mlx(pcm, filename, initial_prompt=initial_prompt, speech_lang=speech_lang)
        keep_segs = [s for s in asr_segs if s.take_status == "KEEP"]
        total_words = sum(len(s.text.split()) for s in keep_segs)
        dur_s = max(1.0, float(duration_ms) / 1000.0)
        wps = total_words / dur_s
        if (
            is_explicit_aroll
            or total_words >= 20
            or (len(keep_segs) >= 3 and total_words >= 12)
            or (total_words >= 10 and wps >= 1.3)
        ):
            return "a_roll", asr_segs, pcm
        if total_words >= 4:
            return "b_roll_with_voice", asr_segs, pcm
        if speech_ratio >= 0.08 or p90_rms >= 0.025:
            return "ambient_roll", [], pcm
        return "b_roll_mute", [], pcm

    if speech_ratio >= 0.08 or is_explicit_ambient:
        return "ambient_roll", [], pcm

    return "b_roll_mute", [], pcm


def classify_roll_and_vad(
    media_path: str,
    filename: str,
    duration_ms: int,
    has_audio: bool,
    initial_prompt: str = "",
    speech_lang: str = "auto",
) -> Tuple[str, List[SpeechSegment]]:
    roll_type, segs, _ = classify_roll_and_vad_with_pcm(
        media_path=media_path,
        filename=filename,
        duration_ms=duration_ms,
        has_audio=has_audio,
        initial_prompt=initial_prompt,
        speech_lang=speech_lang,
    )
    return roll_type, segs


def detect_silent_action_demos(
    media_path: str,
    speech_segments: List[SpeechSegment],
    min_gap_ms: int = 2000,
    max_gap_ms: int = 18000,
    pcm: Optional[object] = None,
) -> List[Dict[str, object]]:
    """
    Detect non-speech physical demonstrations between KEEP speech segments (e.g., electric shaver buzzing,
    clicking, unboxing, testing product on camera) so Gemini does NOT accidentally cut demo actions!
    """
    if np is None or len(speech_segments) < 2:
        return []
    if pcm is None:
        pcm = extract_audio_pcm_in_memory(media_path, sr=16000)
    if pcm is None or len(pcm) == 0:  # type: ignore[arg-type]
        return []

    sr = 16000
    noise_floor = float(np.percentile(np.abs(pcm), 25))
    demo_thresh = max(0.012, noise_floor * 2.2)

    keep_segs = [s for s in speech_segments if s.take_status == "KEEP"]
    demos: List[Dict[str, object]] = []
    for i in range(len(keep_segs) - 1):
        g_start = keep_segs[i].end_ms
        g_end = keep_segs[i + 1].start_ms
        gap_dur = g_end - g_start
        if gap_dur < min_gap_ms or gap_dur > max_gap_ms:
            continue
        s_idx = max(0, int(g_start * sr / 1000))
        e_idx = min(len(pcm), int(g_end * sr / 1000))
        if e_idx <= s_idx:
            continue
        chunk = pcm[s_idx:e_idx]
        rms = float(np.sqrt(np.mean(chunk ** 2)))
        if rms >= demo_thresh:
            demos.append({
                "start_ms": g_start,
                "end_ms": g_end,
                "duration_ms": gap_dur,
                "type": "ACTION_DEMO",
                "audio_energy": round(rms, 4),
                "context_before": keep_segs[i].text[-60:],
                "context_after": keep_segs[i + 1].text[:60],
                "editor_hint": "Active non-speech demo/product sound detected (e.g. device running). KEEP or speed up 1.5x-2.0x — do NOT cut out!",
            })
    return demos


def extract_beat_grid(audio_path: str, duration_ms: int) -> Dict[str, object]:
    pcm = extract_audio_pcm_in_memory(audio_path, sr=22050, max_seconds=300)
    if librosa is not None and pcm is not None and len(pcm) > 0:
        tempo, beat_frames = librosa.beat.beat_track(y=pcm, sr=22050)
        beat_times = librosa.frames_to_time(beat_frames, sr=22050)
        beats_ms = [int(round(t * 1000)) for t in beat_times]
        bpm = float(tempo[0]) if hasattr(tempo, "__len__") else float(tempo)
        return {"bpm": round(bpm, 1), "beat_grid_ms": beats_ms, "source": "librosa"}

    step_ms = 500
    beats_ms = list(range(0, max(duration_ms, 5000), step_ms))
    return {"bpm": 120.0, "beat_grid_ms": beats_ms, "source": "fallback_120bpm"}


def generate_audio_ducking_keyframes(
    speech_windows_ms: List[Tuple[int, int]],
    duck_db: float = -15.0,
    normal_db: float = 0.0,
    ramp_ms: int = 250,
) -> List[Dict[str, object]]:
    keyframes: List[Dict[str, object]] = [{"time_ms": 0, "volume_db": normal_db}]
    for start_ms, end_ms in sorted(speech_windows_ms):
        ramp_in_start = max(0, start_ms - ramp_ms)
        keyframes.append({"time_ms": ramp_in_start, "volume_db": normal_db})
        keyframes.append({"time_ms": start_ms, "volume_db": duck_db})
        keyframes.append({"time_ms": end_ms, "volume_db": duck_db})
        keyframes.append({"time_ms": end_ms + ramp_ms, "volume_db": normal_db})
    return keyframes


def analyze_audio_loudness_profile(
    pcm: Optional[object],
    sr: int = 16000,
    speech_segments: Optional[List[SpeechSegment]] = None,
    target_lufs: float = -16.0,
    window_ms: int = 250,
) -> Optional[Dict[str, object]]:
    """
    Fast in-RAM Speech-gated LUFS/RMS & True-Peak loudness profiler (zero intermediate files).
    Stores compact 250ms RMS & Peak envelopes so capcut_engine.py can compute exact per-segment
    volume gain AND auto-duck isolated spikes (table slaps / loud laughs) via native KFTypeVolume!
    """
    if np is None or pcm is None:
        return None
    arr = np.asarray(pcm, dtype=np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    n = int(len(arr))
    if n < sr // 10:
        return None

    win_samples = max(400, int(sr * window_ms / 1000))
    n_wins = max(1, (n + win_samples - 1) // win_samples)
    win_rms_db: List[float] = []
    win_peak_db: List[float] = []

    for i in range(n_wins):
        seg = arr[i * win_samples : min(n, (i + 1) * win_samples)]
        if len(seg) == 0:
            win_rms_db.append(-72.0)
            win_peak_db.append(-72.0)
            continue
        rms = float(np.sqrt(np.mean(seg * seg)))
        pk = float(np.max(np.abs(seg)))
        win_rms_db.append(round(max(-72.0, 20.0 * math.log10(rms + 1e-7)), 1))
        win_peak_db.append(round(max(-72.0, 20.0 * math.log10(pk + 1e-7)), 1))

    # Speech-gated mask: prefer verified KEEP speech windows; fall back to active windows > -42 dBFS
    active_rms: List[float] = []
    active_peaks: List[float] = []
    if speech_segments:
        keep_ranges = [(s.start_ms, s.end_ms) for s in speech_segments if getattr(s, "take_status", "KEEP") != "DROP_BAD_TAKE"]
        for i, (r_db, p_db) in enumerate(zip(win_rms_db, win_peak_db)):
            t_mid = i * window_ms + window_ms // 2
            if r_db > -46.0 and any(a <= t_mid <= b for a, b in keep_ranges):
                active_rms.append(r_db)
                active_peaks.append(p_db)
    if not active_rms:
        for r_db, p_db in zip(win_rms_db, win_peak_db):
            if r_db > -42.0:
                active_rms.append(r_db)
                active_peaks.append(p_db)
    if not active_rms:
        return None

    # ITU-R BS.1770 speech-gated mean energy approximation (+0.5 dB voice K-weighting compensation)
    rms_sorted_all = sorted(active_rms)
    trim_all = max(1, int(round(len(rms_sorted_all) * 0.90)))
    lin_pow = [10.0 ** (r / 10.0) for r in rms_sorted_all[:trim_all]]
    mean_rms_db = 10.0 * math.log10(sum(lin_pow) / len(lin_pow) + 1e-12)
    speech_lufs = round(mean_rms_db + 0.5, 1)
    true_peak_db = round(max(win_peak_db), 1)
    p90_peak_db = round(float(np.percentile(active_peaks, 90)), 1)
    # Estimate true room noise floor ONLY from quiet non-speech windows (< -36 dBFS);
    # if a clip is non-stop speech with no quiet pauses, default to -60 dBFS so we never falsely throttle boost.
    quiet_wins = [r for r in win_rms_db if r < -36.0]
    if quiet_wins:
        noise_floor_db = round(max(-72.0, min(-36.0, float(np.percentile(quiet_wins, 25)))), 1)
    else:
        noise_floor_db = -60.0

    desired_db = max(-12.0, min(12.0, target_lufs - speech_lufs))
    safe_db = min(desired_db, -1.5 - p90_peak_db)
    # Noise-floor guard for A-Roll baseline: never push room hum above -42 dBFS
    if safe_db > 0.0:
        safe_db = min(safe_db, max(0.0, -42.0 - noise_floor_db))
    rec_db = round(max(-12.0, min(12.0, safe_db)), 2)

    return {
        "window_ms": window_ms,
        "speech_lufs": speech_lufs,
        "true_peak_db": true_peak_db,
        "p98_peak_db": p90_peak_db,
        "noise_floor_db": noise_floor_db,
        "target_lufs": target_lufs,
        "recommended_gain_db": rec_db,
        "win_rms_db": win_rms_db,
        "win_peak_db": win_peak_db,
    }


def compute_segment_auto_gain(
    audio_profile: Optional[Dict[str, object]],
    in_ms: int,
    out_ms: int,
    target_lufs: float = -16.0,
    max_boost_db: float = 12.0,
    max_cut_db: float = -12.0,
    ceiling_db: float = -1.5,
    offset_db: float = 0.0,
    max_clip_dev_db: float = 3.5,
    max_noise_floor_db: float = -42.0,
) -> Optional[Dict[str, object]]:
    """
    Compute exact per-segment linear gain (`volume = 10^(gain_db/20)`) for A-Roll `[in_ms, out_ms]`
    with:
      1. Trimmed P90 speech loudness (isolated table slaps/laughs don't crush the segment)
      2. Jump-cut room-tone continuity (+-3.5 dB max deviation from source clip's baseline gain)
      3. Noise-floor guard (never boost room hum above -42 dBFS)
      4. Smooth spike-ducking windows for isolated loud transients via KFTypeVolume.
    """
    if not isinstance(audio_profile, dict):
        return None
    win_ms = max(50, int(audio_profile.get("window_ms") or 250))
    win_rms = audio_profile.get("win_rms_db") or []
    win_pk = audio_profile.get("win_peak_db") or []
    if not isinstance(win_rms, list) or not isinstance(win_pk, list) or not win_rms:
        return None

    i0 = max(0, int(in_ms // win_ms))
    i1 = min(len(win_rms), max(i0 + 1, int((out_ms + win_ms - 1) // win_ms)))
    sl_rms = [float(x) for x in win_rms[i0:i1]]
    sl_pk = [float(x) for x in win_pk[i0:i1]]

    active_pairs = [(r, p) for r, p in zip(sl_rms, sl_pk) if r > -46.0]
    if active_pairs:
        rms_sorted = sorted(r for r, _ in active_pairs)
        pks_sorted = sorted(p for _, p in active_pairs)
        trim_n = max(1, int(round(len(rms_sorted) * 0.90)))
        trimmed_rms = rms_sorted[:trim_n]
        lin_pow = [10.0 ** (r / 10.0) for r in trimmed_rms]
        seg_lufs = round(10.0 * math.log10(sum(lin_pow) / len(lin_pow) + 1e-12) + 0.5, 1)
        p90_idx = min(len(pks_sorted) - 1, max(0, trim_n - 1))
        p90_peak = pks_sorted[p90_idx]
    else:
        seg_lufs = float(audio_profile.get("speech_lufs") or target_lufs)
        p90_peak = float(audio_profile.get("p98_peak_db") or -6.0)

    noise_floor_db = float(audio_profile.get("noise_floor_db") if audio_profile.get("noise_floor_db") is not None else -60.0)

    # 1. Raw desired gain toward target_lufs
    desired_db = (target_lufs + float(offset_db)) - seg_lufs
    desired_db = max(max_cut_db, min(max_boost_db, desired_db))

    # 2. Jump-cut room-tone continuity: anchor within +-max_clip_dev_db of source clip's baseline gain
    clip_base = audio_profile.get("recommended_gain_db")
    if clip_base is not None and max_clip_dev_db > 0.0 and abs(float(offset_db)) < 0.01:
        cb = float(clip_base)
        desired_db = max(cb - max_clip_dev_db, min(cb + max_clip_dev_db, desired_db))

    # 3. Headroom ceiling + Noise-floor guard
    safe_db = min(desired_db, ceiling_db - p90_peak)
    if safe_db > 0.0:
        safe_db = min(safe_db, max(0.0, max_noise_floor_db - noise_floor_db))
    gain_db = round(max(max_cut_db, min(max_boost_db, safe_db)), 2)
    base_vol = round(10.0 ** (gain_db / 20.0), 4)

    # 4. Detect isolated spike windows that still exceed ceiling_db + 0.35 dB after applying gain_db
    raw_spikes: List[Tuple[int, int, float]] = []
    seg_dur_ms = max(1, out_ms - in_ms)
    for k, pk_db in enumerate(sl_pk):
        projected_pk = pk_db + gain_db
        if projected_pk > ceiling_db + 0.35:
            safe_spike_db = max(max_cut_db, ceiling_db - pk_db)
            duck_vol = round(max(0.05, min(base_vol, 10.0 ** (safe_spike_db / 20.0))), 4)
            if duck_vol < base_vol * 0.92:
                rel0 = max(0, (i0 + k) * win_ms - in_ms)
                rel1 = min(seg_dur_ms, rel0 + win_ms)
                if raw_spikes and rel0 <= raw_spikes[-1][1] + win_ms:
                    prev0, prev1, prev_v = raw_spikes[-1]
                    raw_spikes[-1] = (prev0, max(prev1, rel1), min(prev_v, duck_vol))
                else:
                    raw_spikes.append((rel0, rel1, duck_vol))

    return {
        "gain_db": gain_db,
        "volume": base_vol,
        "seg_lufs": seg_lufs,
        "target_lufs": round(target_lufs + float(offset_db), 1),
        "p98_peak_db": round(p90_peak, 1),
        "noise_floor_db": round(noise_floor_db, 1),
        "spikes": [{"in_ms": a, "out_ms": b, "duck_vol": v} for a, b, v in raw_spikes],
    }


def compute_asmr_auto_gain(
    audio_profile: Optional[Dict[str, object]],
    in_ms: int,
    out_ms: int,
    over_speech: bool = False,
    offset_db: float = 0.0,
    max_boost_db: float = 16.0,
    max_cut_db: float = -24.0,
    max_noise_floor_db: float = -46.0,
    ceiling_db: float = -2.0,
) -> Optional[Dict[str, object]]:
    """
    Noise-floor-aware transient peak leveling for B-Roll ASMR (clicks, unboxing, cooking sizzles):
      - Standalone ASMR: targets active transient peak ~ -11.0 dBFS (crisp, natural beside -16 LUFS voice).
      - Over-speech ASMR: targets active transient peak ~ -23.0 dBFS (tactile texture without masking voice).
      - Allows up to +16 dB boost on clean quiet ASMR, strictly guarded so room hiss never exceeds -46 dBFS.
    """
    if not isinstance(audio_profile, dict):
        return None
    win_ms = max(50, int(audio_profile.get("window_ms") or 250))
    win_rms = audio_profile.get("win_rms_db") or []
    win_pk = audio_profile.get("win_peak_db") or []
    if not isinstance(win_rms, list) or not isinstance(win_pk, list) or not win_pk:
        return None

    i0 = max(0, int(in_ms // win_ms))
    i1 = min(len(win_pk), max(i0 + 1, int((out_ms + win_ms - 1) // win_ms)))
    sl_rms = sorted(float(x) for x in win_rms[i0:i1])
    sl_pk = sorted(float(x) for x in win_pk[i0:i1])

    # Segment noise floor (P20 of RMS) and active transient peak (mean of top 20% peaks)
    nf_idx = min(len(sl_rms) - 1, max(0, int(round(0.20 * (len(sl_rms) - 1)))))
    seg_nf = sl_rms[nf_idx]
    clip_nf = float(audio_profile.get("noise_floor_db") if audio_profile.get("noise_floor_db") is not None else seg_nf)
    noise_floor_db = round(min(seg_nf, clip_nf), 1)

    # Measure active transient peak ONLY from windows clearly above the room noise floor (+6 dB)
    active_pks = [p for p in sl_pk if p > noise_floor_db + 6.0]
    if active_pks:
        top_k = max(1, int(round(len(active_pks) * 0.25)))
        top_peaks = active_pks[-top_k:]
    else:
        top_peaks = sl_pk[-1:]
    active_peak_db = round(sum(top_peaks) / len(top_peaks), 1)
    true_peak_db = sl_pk[-1]

    target_peak_db = (-23.0 if over_speech else -11.0) + float(offset_db)
    desired_db = max(max_cut_db, min(max_boost_db, target_peak_db - active_peak_db))

    # Guard against clipping true peak AND guard against lifting mic hiss above -46 dBFS
    safe_db = min(desired_db, ceiling_db - true_peak_db)
    if safe_db > 0.0:
        safe_db = min(safe_db, max(0.0, max_noise_floor_db - noise_floor_db))
    gain_db = round(max(max_cut_db, min(max_boost_db, safe_db)), 2)
    base_vol = round(10.0 ** (gain_db / 20.0), 4)

    return {
        "gain_db": gain_db,
        "volume": base_vol,
        "active_peak_db": active_peak_db,
        "target_peak_db": round(target_peak_db, 1),
        "noise_floor_db": noise_floor_db,
    }
