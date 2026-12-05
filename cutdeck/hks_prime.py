"""hks_prime.py — fill the three video analysis caches of HKS footage from ONE decode.

``camera_cuts.scan`` (every frame at 320x180), ``hks_layout.measures`` (1 fps at 320x180) and
``hks_audit.clock_track`` (1 fps clock crop) each decode the whole file on a cache miss: ~95 s
apiece for a 2 h 720p episode, the same H.264 decode three times. Here one ffmpeg decodes the
file once and writes one output per missing cache, each with that detector's own output options
(``SCAN_ARGS``, ``LAYOUT_ARGS``, ``CLOCK_ARGS``), so the caches are byte for byte the ones the
detectors write on their own. The scan streams to stdout (its ~33 GB of raw frames never touch
disk); the 1 fps outputs go to a temp folder (~1.6 GB for 2 h), read once ffmpeg has exited
cleanly, then deleted. Nothing is cached from a decode that failed.

Measured 2026-11-30 against the three run on their own, caches byte-identical: 20261126 (2 h 08 m,
720p25) 131 s vs ~320 s; 20261112 (5) (9.5 min, 1080i field-coded) 12 s vs 32 s; 20261112 (3)
(21 min, 1080p) 27 s vs 61 s. GPU decode (h264_cuvid, d3d11va) was no faster than the CPU here.

Audio caches (break features, levels, silences, speaker turns) are not shared: each is a ~7 s
decode of its own, and their cache keys need the DB hash or the GPU model.

    python -m cutdeck.hks_prime <day folder | footage file> ...
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from cutdeck import camera_cuts, hks_audit, hks_episode, hks_layout
from transcribe.console import safe_print


def prime(path: str | Path, root: Path = Path(tempfile.gettempdir())) -> list[str]:
    """Fill the scan, layout and clock caches of ``path`` that are missing, from one decode, in
    the cache folders under ``root`` (by default the ones the HKS steps read). Returns the names
    filled."""
    path = str(path)
    sc, lc, cc = (root / c.name for c in (camera_cuts.CACHE, hks_layout.CACHE, hks_episode.CACHE))
    need = [name for name, cached in (("scan", camera_cuts.scan_cached(path, sc)),
                                      ("layout", hks_layout.measures_cached(path, lc)),
                                      ("clock", hks_audit.clock_cached(path, cc))) if not cached]
    if len(need) < 2:  # nothing to share: each runs its own decode
        if need == ["scan"]:
            camera_cuts.scan(path, sc)
        elif need == ["layout"]:
            hks_layout.measures(path, lc)
        elif need == ["clock"]:
            hks_audit.clock_track(path, cc)
        return need
    with tempfile.TemporaryDirectory(prefix="hks_prime_") as tmp:
        files = {"layout": Path(tmp) / "layout.raw", "clock": Path(tmp) / "clock.raw"}
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", path]
        if "scan" in need:
            cmd += [*camera_cuts.SCAN_ARGS, "-"]
        if "layout" in need:
            cmd += [*hks_layout.LAYOUT_ARGS, str(files["layout"])]
        if "clock" in need:
            cmd += [*hks_audit.CLOCK_ARGS, str(files["clock"])]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE if "scan" in need else subprocess.DEVNULL, bufsize=0)
        try:
            if "scan" in need:  # read live while ffmpeg also writes the 1 fps files
                camera_cuts.scan(path, sc, source=(proc.stdout, proc.wait))
            if proc.wait() != 0:
                raise RuntimeError(f"ffmpeg failed reading {path}")
            done = lambda: 0  # noqa: E731 - the decode has already exited cleanly
            if "layout" in need:
                hks_layout.measures(path, lc, source=(open(files["layout"], "rb"), done))
            if "clock" in need:
                hks_audit.clock_track(path, cc, source=(open(files["clock"], "rb"), done))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    return need


def prime_audio(
    path: str | Path,
    *,
    breaks_cache: Path | None = None,
    levels_path: Path | None = None,
    turns_cache: Path | None = None,
) -> list[str]:
    """Fill missing HKS audio caches (`breaks`, `levels`, `turns`) from ONE 16 kHz mono decode."""
    from cutdeck import hks_breaks, hks_turns, timeline_transcript
    from cutdeck.sync import extract_mono_audio

    src = Path(path)
    src_str = str(src)
    b_cache = hks_breaks.CACHE if breaks_cache is None else breaks_cache
    need: list[str] = []
    if not (b_cache / f"{hks_breaks._key(src_str)}.{hks_breaks.FEATURES}.npz").exists():
        need.append("breaks")
    if levels_path is not None and not Path(levels_path).is_file():
        need.append("levels")
    if turns_cache is not None:
        t_file = Path(turns_cache) / f"{src.parent.parent.name[:8]} {src.stem} {src.stat().st_size} h{hks_turns.HOP_S}.npz"
        if not t_file.exists():
            need.append("turns")
    if not need:
        return []

    audio = extract_mono_audio(src, sample_rate=16000)
    if "breaks" in need:
        hks_breaks.audio_features(src_str, cache=b_cache, audio=audio)
    if "levels" in need:
        timeline_transcript.source_levels(src_str, Path(levels_path), sample_rate=16000, audio=audio)
    if "turns" in need:
        hks_turns.windows(src, cache=Path(turns_cache), audio=audio)
    return need


def footage(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    return sorted(p for p in (target / "1. FOOTAGE").glob("*") if p.suffix.lower() == ".mp4")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("targets", nargs="+", type=Path, help="HKS day folders or footage files")
    args = p.parse_args(argv)
    for target in args.targets:
        files = footage(target)
        if not files:
            sys.exit(f"no .mp4 in {target / '1. FOOTAGE'}")
        for f in files:
            t = time.perf_counter()
            filled = prime(f)
            safe_print(f"{f.name}: {', '.join(filled) or 'all cached'} ({time.perf_counter() - t:.0f} s)")


if __name__ == "__main__":
    main()
