"""Ovoz agentlari: o'zbekcha tiniq ovoz.

1. ovoz-tanlovchi  — `engine: best`: bir nechta ovoz (ElevenLabs, Edge Sardor, OmniVoice) yoziladi,
                     har biri Whisper bilan qayta eshitiladi va matnga eng aniq mos kelgani olinadi.
2. ovoz-nazoratchi — `score()`: Whisper eshitgan so'zlarni ssenariy bilan solishtiradi (0..1).
3. ovoz-muhandisi  — `polish()`: tayyor ovozni tiniqlashtiradi (g'uvillash, "s" shivirlashi, balandlik).
                     Jimlik kesilmaydi, shuning uchun so'z vaqtlari (subtitr) o'zgarmaydi.
"""
import difflib
import shutil
from pathlib import Path

from .utils import ffprobe_duration, log, run

GOOD_ENOUGH = 0.8  # Whisper-small o'zbekchani ~85% dan yuqori eshitmaydi; shundan yuqori bo'lsa qolganlari yozilmaydi (limit tejaladi)

POLISH = ",".join([
    "highpass=f=70",
    "lowpass=f=14000",
    "equalizer=f=200:t=q:w=1:g=-2",     # "loyqa" past o'rta tovushni ozgina kamaytirish
    "equalizer=f=3500:t=q:w=1.2:g=3",   # nutq aniqligi (undoshlar)
    "deesser=i=0.4",                    # "s/sh" shivirlashini yumshatish
    "acompressor=threshold=-18dB:ratio=2.5:attack=5:release=80:makeup=1.5",
    "loudnorm=I=-14:TP=-1.5:LRA=7",     # Shorts/Reels balandligi
])


def polish(mp3: str) -> None:
    """Ovozni joyida tiniqlashtiradi. Xato bo'lsa asl ovoz qoladi."""
    src = Path(mp3)
    tmp = src.with_suffix(".polish.mp3")
    before = ffprobe_duration(mp3)
    try:
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1",
             "-af", POLISH, "-ar", "44100", "-b:a", "192k", str(tmp)])
        after = ffprobe_duration(str(tmp))
        if abs(after - before) > 0.3:  # vaqt o'zgarsa subtitr siljiydi — tegmaymiz
            raise RuntimeError(f"uzunlik o'zgardi {before:.2f} -> {after:.2f}")
        shutil.move(str(tmp), str(src))
        log.info("Ovoz tiniqlashtirildi (ovoz-muhandisi)")
    except Exception as e:  # noqa: BLE001
        tmp.unlink(missing_ok=True)
        log.warning("Ovozni tiniqlashtirib bo'lmadi, asl ovoz qoldi: %s", e)


def score(mp3: str, spoken: str) -> float | None:
    """ASR (GigaAM, zaxira — Whisper) eshitgan matn ssenariyga qanchalik mos (0..1). ASR bo'lmasa None."""
    from .numbers_uz import spoken_numbers
    from .recorded import _norm, _whisper_words

    try:
        heard = [h[0] for h in _whisper_words(Path(mp3), spoken)]
    except Exception as e:  # noqa: BLE001
        log.warning("Ovoz-nazoratchi: ASR ishlamadi (%s)", e)
        return None
    # Whisper raqamni raqam bilan yozishi mumkin — ikkala tomonni so'zga aylantiramiz
    want = [_norm(w) for w in spoken_numbers(spoken).split() if _norm(w)]
    got = [_norm(w) for w in spoken_numbers(" ".join(heard)).split() if _norm(w)]
    if not want:
        return None
    return difflib.SequenceMatcher(None, want, got, autojunk=False).ratio()


def best(text: str, spoken: str, candidates: list, out_mp3: str) -> tuple[list[dict], float, str]:
    """candidates: [(nom, fn(out_mp3) -> (words, dur))]. Eng aniq eshitilganini out_mp3 ga qo'yadi."""
    results = []
    for name, fn in candidates:
        path = str(Path(out_mp3).with_suffix(f".{name}.mp3"))
        try:
            words, dur = fn(path)
        except Exception as e:  # noqa: BLE001
            log.warning("Ovoz-tanlovchi: %s ishlamadi: %s", name, e)
            continue
        s = score(path, spoken)
        log.info("Ovoz-nazoratchi: %s aniqligi %s", name, "?" if s is None else f"{s:.0%}")
        results.append((s if s is not None else -1.0, name, path, words, dur))
        if s is None or s >= GOOD_ENOUGH:  # baholab bo'lmasa navbatdagi birinchi ishlaganini olamiz
            break
    if not results:
        raise RuntimeError("Birorta ham ovoz yozilmadi")
    s, name, path, words, dur = max(results, key=lambda r: r[0])
    shutil.move(path, out_mp3)
    for r in results:
        Path(r[2]).unlink(missing_ok=True)
    log.info("Ovoz-tanlovchi: %s tanlandi (%s)", name, "baholanmadi" if s < 0 else f"{s:.0%}")
    if 0 <= s < 0.6:
        log.warning("Ovoz aniqligi past (%.0f%%) — ssenariyda talaffuzi qiyin so'zlar bor", s * 100)
    return words, dur, name
