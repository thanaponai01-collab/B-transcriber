"""cutdeck/hks_prime.py — one decode fills the scan, layout and clock caches.

The primed caches must be the bytes each detector writes on its own decode, and a decode that
fails must leave no cache behind.

Run: python -m pytest tests/test_hks_prime.py -v
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from cutdeck import camera_cuts, hks_audit, hks_layout, hks_prime

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                reason="ffmpeg not on PATH")


def _clip(path):
    # 3 s at 1280x720 25 fps with a hard cut at 1.5 s and a tone, so every output has frames and
    # the audio stream is there to be ignored.
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-t", "1.5", "-i", "testsrc2=size=1280x720:rate=25",
                    "-f", "lavfi", "-t", "1.5", "-i", "mandelbrot=size=1280x720:rate=25",
                    "-f", "lavfi", "-t", "3", "-i", "sine=frequency=440",
                    "-filter_complex", "[0][1]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a",
                    "-pix_fmt", "yuv420p", "-shortest", str(path)], check=True)
    return path


def _tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_primed_caches_are_the_detectors_own_bytes(tmp_path):
    video = _clip(tmp_path / "clip.mp4")
    alone = tmp_path / "alone"
    camera_cuts.scan(video, alone / camera_cuts.CACHE.name)
    hks_layout.measures(str(video), alone / hks_layout.CACHE.name)
    hks_audit.clock_track(str(video), alone / "hks_audit")
    primed = tmp_path / "primed"
    assert hks_prime.prime(video, primed) == ["scan", "layout", "clock"]
    want, got = _tree(alone), _tree(primed)
    assert len(want) == 5  # scan .npz/.thumbs/.pairs, layout .npy, clock .npy
    assert got.keys() == want.keys()
    assert all(got[k] == want[k] for k in want)
    assert hks_prime.prime(video, primed) == []  # all cached: no decode


def test_one_missing_cache_runs_alone(tmp_path):
    video = _clip(tmp_path / "clip.mp4")
    hks_prime.prime(video, tmp_path)
    (layout,) = (tmp_path / hks_layout.CACHE.name).glob("*.layout.npy")
    before = layout.read_bytes()
    layout.unlink()
    assert hks_prime.prime(video, tmp_path) == ["layout"]
    assert layout.read_bytes() == before


def test_a_failed_decode_caches_nothing(tmp_path):
    good = _clip(tmp_path / "clip.mp4")
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(good.read_bytes()[: good.stat().st_size // 3])  # cut off: ffmpeg cannot read it
    with pytest.raises(RuntimeError, match="ffmpeg failed"):
        hks_prime.prime(broken, tmp_path / "cache")
    assert not camera_cuts.scan_cached(broken, tmp_path / "cache" / camera_cuts.CACHE.name)
    assert not list((tmp_path / "cache").rglob("*.npy"))


def test_the_cli_prints_a_thai_file_name(tmp_path):
    # Every real footage name is Thai; on a cp1252 console a plain print() of it crashed the run.
    video = _clip(tmp_path / "โหนกระแส 121169.mp4")
    out = subprocess.run([sys.executable, "-m", "cutdeck.hks_prime", str(video)], capture_output=True,
                         env={**os.environ, "PYTHONIOENCODING": "cp1252", "TEMP": str(tmp_path), "TMP": str(tmp_path)},
                         cwd=ROOT)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    assert b"scan, layout, clock" in out.stdout


def test_prime_audio_fills_breaks_and_levels_from_one_decode(tmp_path):
    from cutdeck import hks_breaks, timeline_transcript
    video = _clip(tmp_path / "clip.mp4")
    b_cache = tmp_path / "breaks"
    levels_file = tmp_path / "levels.npy"
    assert hks_prime.prime_audio(video, breaks_cache=b_cache, levels_path=levels_file) == ["breaks", "levels"]
    assert levels_file.is_file()
    mel, db = hks_breaks.audio_features(str(video), cache=b_cache)
    assert len(mel) > 0 and len(db) == len(mel)
    lv = timeline_transcript.source_levels(str(video), levels_file)
    assert len(lv) > 0
    assert hks_prime.prime_audio(video, breaks_cache=b_cache, levels_path=levels_file) == []
