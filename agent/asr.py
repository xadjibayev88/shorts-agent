"""Nutqni matnga aylantirish (ASR): so'zlar va ularning vaqti.

Asosiy dvigatel GigaAM-Multilingual (o'zbek tilini Whisper'dan ancha aniq eshitadi, bepul, CPU'da ishlaydi).
GigaAM o'rnatilmagan bo'lsa faster-whisper ishlatiladi. Model bir marta yuklanadi va qayta ishlatiladi.
"""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

GIGAAM_MODEL = os.environ.get("GIGAAM_MODEL", "multilingual_v2_rnnt")
_model = None


def _wav16k(audio: Path) -> Path:
    """GigaAM 16 kHz mono WAV kutadi: ffmpeg bilan o'giramiz (mp3, m4a, video — hammasi bo'ladi)."""
    out = Path(tempfile.mkstemp(suffix=".wav")[1])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(audio), "-ac", "1", "-ar", "16000", str(out)],
                   check=True, capture_output=True)
    return out


def _gigaam():
    global _model
    if _model is None:
        import gigaam  # ixtiyoriy kutubxona: yo'q bo'lsa ImportError

        _model = gigaam.load_model(GIGAAM_MODEL, device="cpu", fp16_encoder=False, language="uz")
    return _model


def gigaam_words(audio: Path) -> list[tuple[str, float, float]]:
    """GigaAM: [(so'z, boshlanish, tugash)], soniyalarda. Uzun yozuvlar VAD bilan bo'laklanadi."""
    wav = _wav16k(audio)
    try:
        r = _gigaam().transcribe_longform(str(wav), word_timestamps=True)
    finally:
        wav.unlink(missing_ok=True)
    res = r["raw"] if isinstance(r, dict) else r  # "raw" — har bir so'z vaqti bilan, hech narsa tushib qolmaydi
    return [(w.text, float(w.start), float(w.end)) for s in res.segments for w in (s.words or [])]


def whisper_words(audio: Path, prompt: str = "", lang: str = "uz") -> list[tuple[str, float, float]]:
    from faster_whisper import WhisperModel
    import numpy as np

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    pcm = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    model = WhisperModel(os.environ.get("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    segs, _ = model.transcribe(pcm, language=lang, word_timestamps=True, initial_prompt=prompt[:400] or None, vad_filter=False)
    return [(w.word.strip(), w.start, w.end) for s in segs for w in (s.words or []) if w.word.strip()]


def words(audio: Path, prompt: str = "") -> list[tuple[str, float, float]]:
    """Avval GigaAM, bo'lmasa Whisper. Ikkalasi ham bo'lmasa xato ko'taradi."""
    try:
        out = gigaam_words(Path(audio))
        log.info("ASR: GigaAM %d so'z eshitdi", len(out))
        return out
    except ImportError:
        log.info("ASR: GigaAM o'rnatilmagan — Whisper ishlatiladi")
    except Exception as e:  # noqa: BLE001
        log.warning("ASR: GigaAM ishlamadi (%s) — Whisper ishlatiladi", e)
    return whisper_words(Path(audio), prompt)
