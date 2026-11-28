import shutil
import subprocess

import pytest

from agent import voice

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg yo'q")


def _tone(path, secs=2.0):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f=220:d={secs}",
                    "-b:a", "128k", str(path)], check=True)


def test_polish_keeps_length(tmp_path):
    p = tmp_path / "v.mp3"
    _tone(p)
    before = voice.ffprobe_duration(str(p))
    voice.polish(str(p))
    assert abs(voice.ffprobe_duration(str(p)) - before) < 0.3


def test_best_picks_highest_score(tmp_path, monkeypatch):
    scores = {"a": 0.5, "b": 0.8}
    monkeypatch.setattr(voice, "score", lambda mp3, spoken: scores[mp3.rsplit(".", 2)[-2]])

    def make(name):
        def fn(out):
            _tone(out, 1.0)
            return [{"start": 0, "end": 1, "word": name}], 1.0
        return fn

    def broken(out):
        raise RuntimeError("limit")

    out = tmp_path / "voice.mp3"
    words, dur, name = voice.best("x", "x", [("z", broken), ("a", make("a")), ("b", make("b"))], str(out))
    assert name == "b" and words[0]["word"] == "b" and out.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["voice.mp3"]


def test_best_stops_when_good_enough(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "score", lambda mp3, spoken: 0.95)
    called = []

    def make(name):
        def fn(out):
            called.append(name)
            _tone(out, 1.0)
            return [], 1.0
        return fn

    voice.best("x", "x", [("a", make("a")), ("b", make("b"))], str(tmp_path / "v.mp3"))
    assert called == ["a"]


def test_best_all_fail(tmp_path):
    with pytest.raises(RuntimeError):
        voice.best("x", "x", [], str(tmp_path / "v.mp3"))
