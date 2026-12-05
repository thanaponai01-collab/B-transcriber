"""camera_cuts.py — changes of shot in any footage file, for every project.

Four kinds:

- ``cut``: the first frame where the whole picture changes at once to another shot: at least
  ``FULL_FRAME`` of the frame changes abruptly (much more than in the frames either side), and
  neither frame matches a scaled crop of the other (``same_shot``: a punch-in is not a cut).
- ``dissolve``: a window of 0.4 to 2 s whose middle and quarter frames are the matching mix of
  its two end frames, which are different, textured shots (``dissolves``). Reported at the middle.
- ``fade``: a run of black frames with a different shot on each side (``fade_runs``), unless a
  hard cut touches it (a cut to black is that cut). Reported at the middle of the black.
- ``flash``: a brightness peak (a flash or fade through white) with a different shot either side
  (``flashes``). Reported at the peak.

Not changes of shot: a pan, a lighting change on one shot (its ends correlate), an overlay over
part of the frame, a strobe or photographer's flash on one shot (two hard cuts under
``FLASH_MAX_S`` apart with one shot either side are dropped). Not found: wipes and animated
graphic stings, and a hard cut inside a picture-in-frame layout when the window is under half the
frame.

The decode, candidates and same-shot test were built and tuned for HKS (``hks_cutpoints``, which
adds that show's layout rules on top: insets, stills). The thresholds are HKS's, set on its eight
tuning episodes. The dissolve and fade thresholds were set on synthetic clips only
(``tests/test_camera_cuts.py``) and eyeballed on one 40-minute variety show (2026-11-30).

Each file is decoded once at 320x180 at its full frame rate and cached under
``%TEMP%/hks_cutpoints`` (shared with HKS, trimmed by ``analysis_cache``).

    python -m cutdeck.camera_cuts <video> [--cache DIR]

prints ``{"file", "fps", "cuts": [{"frame", "seconds", "kind", "start_frame", "end_frame"}, ...]}``;
frame ``i`` shows at ``i / fps``. Agents reach it as the helper job ``camera_cuts`` (``Backend().camera_cuts``).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PIL import Image

from cutdeck import analysis_cache
from cutdeck._native_core import get_core

CACHE = Path(tempfile.gettempdir()) / "hks_cutpoints"

SCAN_W, SCAN_H = 320, 180   # every frame is decoded at this size, once
THUMB = 5                   # grey thumbnail = 5x5 block means of the scan frame: 64x36
PAIR = 2                    # spike pairs are kept at 2x2 block means: 160x90 RGB
LOOSE_DELTA = 12            # scan: a thumbnail pixel that moved this much changed ...
LOOSE_FRAC = 0.02           # ... and a pair is kept when this share of pixels changed ...
LOOSE_RATIO = 2.0           # ... and at least this many times the share one frame earlier
ABRUPT_DELTA = 10           # grey levels, 64x36
CANDIDATE = 0.03            # abrupt share of the frame that makes a candidate
FULL_FRAME = 0.5            # abrupt share of a whole-frame change
SAME_SHOT = 0.29            # scaled-crop match prominence at or above which two frames are one shot
SCALES = (1.0, 1.15, 1.33, 1.6, 2.0, 2.5, 3.2, 4.0)
MATCH_TOL = 8               # grey levels for two pixels to match in the scaled-crop test


def _key(path: str | Path) -> str:
    p = Path(path).resolve()
    stat = p.stat()
    identity = f"{os.path.normcase(str(p))}\0{stat.st_size}\0{stat.st_mtime_ns}"
    digest = hashlib.sha256(os.fsencode(identity)).hexdigest()
    stem = re.sub(r"[^A-Za-z0-9]+", "_", p.stem)[:40]
    return f"{stem}_{digest}"


def _duration(path: str | Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                 "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout)


def _blocks(frame: np.ndarray, k: int) -> np.ndarray:
    h, w = frame.shape[:2]
    return frame.reshape(h // k, k, w // k, k, *frame.shape[2:]).mean(axis=(1, 3))


@dataclass
class Scan:
    """Per-frame features of one footage file. Frame ``i`` shows at ``i / fps`` s."""
    fps: float
    diff: np.ndarray     # (n,) mean |RGB| difference to the previous frame at 320x180 (0 for frame 0)
    thumbs: np.ndarray   # (n, 36, 64) uint8 grey, memory-mapped
    pair_at: np.ndarray  # (m,) frame index i of each kept spike pair (frames i-1 and i)
    pairs: np.ndarray    # (m, 2, 90, 160, 3) uint8, memory-mapped

    @property
    def n(self) -> int:
        return len(self.diff)


SCAN_BATCH = 256  # frames worked on at once
SCAN_WORKERS = 4  # numpy threads per batch (numpy drops the GIL in this arithmetic)
SCAN_BUFFERS = 3  # batches in flight: the reader fills one while another is worked on


def _batch_features(buf: np.ndarray, gbuf: np.ndarray, dbuf: np.ndarray, a: int, b: int, first: int) -> None:
    """Thumbnails of frames a..b-1 of ``buf`` into ``gbuf``, and each frame's diff to the frame
    before it into ``dbuf`` (from ``first`` on). The per-frame loop's values exactly: the channel
    mean is the integer channel sum over 3 (what ``mean`` computes, ~5x faster), and |x - y| of
    uint8 is max - min, summed as integers."""
    s = buf[a:b, ..., 0].astype(np.uint16)
    s += buf[a:b, ..., 1]
    s += buf[a:b, ..., 2]
    n, h, w = s.shape
    gbuf[a:b] = (s / 3).reshape(n, h // THUMB, THUMB, w // THUMB, THUMB).mean(axis=(2, 4))
    a = max(a, first)
    if a < b:
        cur, old = buf[a:b], buf[a - 1:b - 1]
        dbuf[a:b] = (np.maximum(cur, old) - np.minimum(cur, old)).sum(axis=(1, 2, 3), dtype=np.int64) / cur[0].size


def _scan_stream(src, thumbs_f: Path, pairs_f: Path) -> tuple[list[float], list[int]]:
    """Read 320x180 RGB frames from ``src`` until it ends, writing ``thumbs_f`` and ``pairs_f``;
    returns (diff per frame, frame index of each kept pair). Works ``SCAN_BATCH`` frames at a time
    while a reader thread fills the next batch: ffmpeg stalls on a full pipe, so a loop that reads
    and computes in turn costs decode plus compute (282 s on a 2 h episode, 126 s this way)."""
    size = SCAN_W * SCAN_H * 3
    bufs = [np.empty((SCAN_BATCH + 1, SCAN_H, SCAN_W, 3), np.uint8) for _ in range(SCAN_BUFFERS)]
    free, full = queue.Queue(), queue.Queue()
    for i in range(SCAN_BUFFERS):
        free.put(i)

    def reader() -> None:
        try:
            while True:
                i = free.get()
                view, got = memoryview(bufs[i].reshape(-1))[size:], 0  # slot 0: the previous frame
                while got < len(view) and (k := src.readinto(view[got:])):
                    got += k
                full.put((i, got))
                if got < len(view):
                    return
        except Exception as e:  # noqa: BLE001 - handed to the main thread, raised there
            full.put((None, e))

    threading.Thread(target=reader, daemon=True).start()
    gbuf = np.empty((SCAN_BATCH + 1, SCAN_H // THUMB, SCAN_W // THUMB))
    dbuf = np.zeros(SCAN_BATCH + 1)
    diffs: list[float] = []
    pair_at: list[int] = []
    buf, prev_frac, n_done = None, 1.0, 0
    core = get_core()
    with ThreadPoolExecutor(SCAN_WORKERS) as pool, open(thumbs_f, "wb") as tf, open(pairs_f, "wb") as pf:
        while True:
            i, got = full.get()
            if i is None:
                raise got
            if buf is not None:
                bufs[i][0] = buf[m]  # the previous batch's last frame
                free.put(prev_i)
            buf, prev_i, m = bufs[i], i, got // size
            if m == 0:
                break
            if core is not None:
                thumbs_b, batch_diffs, hit_offsets, pairs_b, prev_frac = core.scan_rgb_batch(
                    buf[:m + 1], m, n_done > 0, prev_frac,
                    SCAN_W, SCAN_H, THUMB, PAIR,
                    float(LOOSE_DELTA), float(LOOSE_FRAC), float(LOOSE_RATIO),
                )
                tf.write(thumbs_b)
                diffs.extend(batch_diffs)
                pair_at.extend(n_done + h for h in hit_offsets)
                if pairs_b:
                    pf.write(pairs_b)
                n_done += m
                if got < SCAN_BATCH * size:
                    break
                continue
            lo = 2 if n_done == 0 else 1  # buf index of the first frame with one before it
            step = -(-m // SCAN_WORKERS)
            list(pool.map(lambda a: _batch_features(buf, gbuf, dbuf, a, min(a + step, m + 1), lo),
                          range(1, m + 1, step)))
            tf.write(np.round(gbuf[1:m + 1]).astype(np.uint8).tobytes())
            if n_done == 0:
                diffs.append(0.0)  # the file's first frame
            g = gbuf[lo - 1:m + 1]
            frac = (np.abs(g[1:] - g[:-1]) > LOOSE_DELTA).sum(axis=(1, 2)) / g[0].size
            before = np.concatenate([[prev_frac], frac[:-1]])
            hit = lo + np.flatnonzero((frac >= LOOSE_FRAC) & (frac >= LOOSE_RATIO * before))
            diffs.extend(dbuf[lo:m + 1].tolist())
            pair_at.extend((n_done + hit - 1).tolist())
            if len(hit):
                pairs = np.stack([_blocks_n(buf[hit - 1], PAIR), _blocks_n(buf[hit], PAIR)], 1)
                pf.write(np.round(pairs).astype(np.uint8).tobytes())
            if len(frac):
                prev_frac = float(frac[-1])
            gbuf[0] = gbuf[m]
            n_done += m
            if got < SCAN_BATCH * size:
                break
    return diffs, pair_at


def _blocks_n(frames: np.ndarray, k: int) -> np.ndarray:
    n, h, w = frames.shape[:3]
    return frames.reshape(n, h // k, k, w // k, k, *frames.shape[3:]).mean(axis=(2, 4))


# ffmpeg output options of the scan decode (also used by hks_prime's one shared decode)
SCAN_ARGS = ["-an", "-fps_mode", "passthrough", "-vf", f"scale={SCAN_W}:{SCAN_H}:flags=area",
             "-f", "rawvideo", "-pix_fmt", "rgb24"]


def _scan_files(path: str | Path, cache: Path) -> tuple[Path, Path, Path]:
    base = cache / _key(path)
    return base.with_suffix(".npz"), base.with_suffix(".thumbs"), base.with_suffix(".pairs")


def scan_cached(path: str | Path, cache: Path = CACHE) -> bool:
    return all(f.exists() for f in _scan_files(path, cache))  # a half-trimmed entry is rebuilt


def scan(path: str | Path, cache: Path = CACHE, source=None) -> Scan:
    """Decode ``path`` once at 320x180 and cache its per-frame features (streamed, never whole).
    ``source`` is ``(stream, wait)``: frames in ``SCAN_ARGS`` form from a decode already running
    (``hks_prime``) and the call that returns its exit code. By default ffmpeg is run here."""
    cache.mkdir(parents=True, exist_ok=True)
    meta, thumbs_f, pairs_f = _scan_files(path, cache)
    if scan_cached(path, cache):
        analysis_cache.touch(meta)
    else:
        if source is None:
            proc = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), *SCAN_ARGS, "-"],
                                    stdout=subprocess.PIPE, bufsize=0)
            source = proc.stdout, proc.wait
        stream, wait = source
        try:
            diffs, pair_at = _scan_stream(stream, thumbs_f, pairs_f)
        finally:
            stream.close()
        if wait() != 0:  # the .npz is written last: without it the entry is rebuilt
            raise RuntimeError(f"ffmpeg failed reading {path}")
        # The rate is the decoded count over the duration, not the stream's r_frame_rate: the
        # field-coded 20261112 files say 50 fps and decode 25 frames a second.
        np.savez(meta, fps=len(diffs) / _duration(path), diff=np.array(diffs, np.float32),
                 pair_at=np.array(pair_at, np.int64))
        analysis_cache.trim(cache.parent)
    m = np.load(meta)
    n, k = len(m["diff"]), len(m["pair_at"])
    th, tw = SCAN_H // THUMB, SCAN_W // THUMB
    ph, pw = SCAN_H // PAIR, SCAN_W // PAIR
    return Scan(float(m["fps"]), m["diff"], np.memmap(thumbs_f, np.uint8, "r", shape=(n, th, tw)),
                m["pair_at"], np.memmap(pairs_f, np.uint8, "r", shape=(k, 2, ph, pw, 3)) if k else
                np.zeros((0, 2, ph, pw, 3), np.uint8))


def abrupt(thumbs: np.ndarray) -> np.ndarray:
    """Abrupt-change masks for frames 2..len-2 of a run of thumbnails: (len-3, h, w) bool, row k
    is frame k+2. A pixel changes abruptly at i when |g_i - g_i-1| > ABRUPT_DELTA and more than
    twice (plus 2) the change of the frame pairs either side."""
    a = np.abs(np.diff(thumbs.astype(np.int16), axis=0))  # a[j] = change into frame j+1
    now, around = a[1:-1], np.maximum(a[:-2], a[2:])
    return (now > ABRUPT_DELTA) & (now > 2 * around + 2)


def candidates(thumbs: np.ndarray, chunk: int = 4000) -> list[tuple[int, np.ndarray]]:
    """(frame index, abrupt mask) of every frame whose abrupt share is at least CANDIDATE and the
    largest within two frames either side."""
    n = len(thumbs)
    share = np.zeros(n)
    masks: dict[int, np.ndarray] = {}
    for a in range(0, n - 3, chunk):
        b = min(n, a + chunk + 3)
        m = abrupt(thumbs[a:b])
        s = m.mean(axis=(1, 2))
        share[a + 2:a + 2 + len(s)] = s
        for k in np.nonzero(s >= CANDIDATE)[0]:
            masks[a + 2 + int(k)] = m[k]
    out = []
    for i in sorted(masks):
        if share[i] >= share[max(0, i - 2):i + 3].max():
            out.append((i, masks[i]))
    return out


def same_shot(a: np.ndarray, b: np.ndarray) -> float:
    """How well one frame matches a scaled crop of the other (a punch-in, or the same shot
    moved), as the prominence of the best match: the share of matching pixels at the best place
    minus the median share over all places tried. Grey 160x90, centre of the frame only, so the
    overlays (clock, logos, caption bar) are left out of the template."""
    a, b = a.mean(axis=2).astype(np.float32), b.mean(axis=2).astype(np.float32)
    H, W = a.shape
    best = 0.0
    for big, small in ((a, b), (b, a)):
        for sc in SCALES:
            w, h = round(W / sc), round(H / sc)
            sm = np.asarray(Image.fromarray(small).resize((w, h), Image.BILINEAR))
            y0, y1, x0, x1 = int(.12 * h), int(.74 * h), int(.16 * w), int(.84 * w)
            tpl = sm[y0:y1, x0:x1]
            region = (big[y0:H - (h - y1), x0:W - (w - x1)] if sc > 1 else
                      big[max(0, y0 - 8):y1 + 8, max(0, x0 - 10):x1 + 10])
            share = (np.abs(sliding_window_view(region, tpl.shape) - tpl) < MATCH_TOL).mean(axis=(2, 3))
            best = max(best, float(share.max() - np.median(share)))
    return best


def _grab_pair(path: str | Path, i: int, sc: Scan) -> tuple[np.ndarray, np.ndarray]:
    """Frames i-1 and i at 160x90. An input seek can land a frame off (B-frames), so a short
    run around them is decoded and the pair is the one whose thumbnails match the scan's."""
    lo = max(0, i - 8)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{lo / sc.fps:.4f}", "-i", str(path), "-an",
                          "-frames:v", "17", "-vf", f"scale={SCAN_W}:{SCAN_H}:flags=area", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, SCAN_H, SCAN_W, 3)
    g = np.stack([_blocks(x.mean(axis=2), THUMB) for x in f])
    want = sc.thumbs[[i - 1, i]].astype(np.float32)
    k = min(range(len(f) - 1), key=lambda k: float(np.abs(g[k:k + 2] - want).mean()))
    a, b = (np.round(_blocks(x.astype(np.float32), PAIR)).astype(np.uint8) for x in f[k:k + 2])
    return a, b


def pairs_for(path: str | Path, sc: Scan, cache: Path = CACHE):
    """``pair_of`` for ``detect``: the scan's kept pairs, else two frames grabbed and cached."""
    index = {int(i): k for k, i in enumerate(sc.pair_at)}
    extra_f = cache / f"{_key(path)}.extra.npz"
    extra = dict(np.load(extra_f)) if extra_f.exists() else {}
    grabbed = []

    def pair_of(i: int):
        if i in index:
            return sc.pairs[index[i], 0], sc.pairs[index[i], 1]
        if str(i) not in extra:
            extra[str(i)] = np.stack(_grab_pair(path, i, sc))
            grabbed.append(i)
        return extra[str(i)][0], extra[str(i)][1]

    def save():
        if grabbed:
            np.savez(extra_f, **extra)
    return pair_of, save


# --- camera cuts in any footage ------------------------------------------------------------------

# Gradual transitions, judged on the cached thumbnails at half size (32x18 grey).
DISSOLVE_HALF_S = (0.2, 0.33, 0.5, 0.75, 1.0)  # half-lengths tried: dissolves of 0.4 s to 2 s
DISSOLVE_MIN_DIFF = 15.0   # grey levels: the shots either side must differ this much (mean |A-B|)
DISSOLVE_MAX_CORR = 0.6    # ... and not be one picture in other light (Pearson r of A and B)
DISSOLVE_FIT = 0.2         # blend residual over |A-B| at which the middle frames are a mix of A and B
FLAT_STD = 4.0             # a frame this even (grey std) is a flat card or black, not a shot
BLACK_MEAN = 20.0          # a fade passes through frames this dark (grey mean) ...
BLACK_STD = 6.0            # ... and this even
FLASH_HALF_S = 0.3         # a flash (fade through white) is judged on the frames this far either side
FLASH_PEAK = 170.0         # grey mean a flash reaches ...
FLASH_RISE = 50.0          # ... and how far above the darker of the frames either side (a flash
                           # can come back slowly)
FLASH_MAX_S = 0.5          # two hard cuts this close with one shot either side are a flash, not cuts


@dataclass(frozen=True)
class Cut:
    """One change of shot. ``frame`` is the first frame of the new shot (a hard cut) or the middle
    of a gradual one; ``start`` and ``end`` bound the transition (for a dissolve or flash, the window
    it was judged on, which can overreach the transition by a few frames)."""
    frame: int
    kind: str   # "cut", "dissolve", "fade" (through black) or "flash" (through white)
    start: int
    end: int


@dataclass(frozen=True)
class Cuts:
    """The changes of shot of one file, in frame order."""
    fps: float
    cuts: list[Cut]

    @property
    def frames(self) -> list[int]:
        return [c.frame for c in self.cuts]

    @property
    def seconds(self) -> list[float]:
        return [round(i / self.fps, 3) for i in self.frames]


def camera_frames(sc: Scan, pair_of) -> list[int]:
    """First frames of the hard cuts of one scanned file. ``pair_of(i)`` -> RGB frames i-1, i."""
    out = []
    for i, mask in candidates(sc.thumbs):
        if mask.mean() >= FULL_FRAME and same_shot(*pair_of(i)) < SAME_SHOT:
            out.append(i)
    return out


def _small(thumbs: np.ndarray) -> np.ndarray:
    n, h, w = thumbs.shape
    return thumbs.reshape(n, h // 2, 2, w // 2, 2).mean(axis=(2, 4), dtype=np.float32).reshape(n, -1)


def fade_runs(thumbs: np.ndarray, chunk: int = 20000) -> list[tuple[int, int]]:
    """Inclusive runs ``(a, b)`` of black frames with picture on both sides (a fade through black;
    black at the very start or end of the file is not a change of shot)."""
    n = len(thumbs)
    black = np.zeros(n, bool)
    for a in range(0, n, chunk):
        g = _small(thumbs[a:a + chunk])
        black[a:a + len(g)] = (g.mean(1) < BLACK_MEAN) & (g.std(1) < BLACK_STD)
    out, start = [], None
    for j, b in enumerate([*black, False]):
        if b and start is None:
            start = j
        elif not b and start is not None:
            if start > 0 and j < n:
                out.append((start, j - 1))
            start = None
    return out


def dissolves(thumbs: np.ndarray, fps: float, chunk: int = 20000) -> list[tuple[int, int, int]]:
    """``(start, middle, end)`` of each dissolve: a frame window whose middle and quarter frames are
    the matching mix of its two end frames, and whose ends are two different, textured shots."""
    n = len(thumbs)
    found: list[tuple[float, int, int]] = []  # (fit, middle, half)
    for half in sorted({max(2, round(s * fps)) for s in DISSOLVE_HALF_S}):
        q = half // 2
        for a in range(0, max(0, n - 2 * half), chunk):
            b = min(n, a + chunk + 2 * half)
            g = _small(thumbs[a:b])
            A, B, M = g[:-2 * half], g[2 * half:], g[half:len(g) - half]
            Q1, Q3 = g[half - q:len(g) - half - q], g[half + q:len(g) - half + q]
            diff = np.abs(A - B).mean(1)
            sa, sb = A.std(1), B.std(1)
            corr = ((A - A.mean(1, keepdims=True)) * (B - B.mean(1, keepdims=True))).mean(1) / np.maximum(
                sa * sb, 1e-6)
            fit = np.maximum.reduce([np.abs(M - (A + B) / 2).mean(1),
                                     np.abs(Q1 - (A * (half + q) + B * (half - q)) / (2 * half)).mean(1),
                                     np.abs(Q3 - (A * (half - q) + B * (half + q)) / (2 * half)).mean(1)])
            fit = fit / np.maximum(diff, 1e-6)
            ok = ((diff >= DISSOLVE_MIN_DIFF) & (corr < DISSOLVE_MAX_CORR) & (sa >= FLAT_STD)
                  & (sb >= FLAT_STD) & (fit <= DISSOLVE_FIT))
            found += [(float(fit[k]), a + half + int(k), half) for k in np.nonzero(ok)[0]]
    out: list[tuple[int, int, int]] = []
    for fit, mid, half in sorted(found):  # best fit first; a window overlapping a kept one is the same dissolve
        if all(mid + half < s or mid - half > e for s, _, e in out):
            out.append((mid - half, mid, mid + half))
    return sorted(out, key=lambda t: t[1])


def _two_shots(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two half-size grey frames are different, textured shots (the dissolve test)."""
    sa, sb = a.std(), b.std()
    corr = float(((a - a.mean()) * (b - b.mean())).mean() / max(sa * sb, 1e-6))
    return (float(np.abs(a - b).mean()) >= DISSOLVE_MIN_DIFF and corr < DISSOLVE_MAX_CORR
            and sa >= FLAT_STD and sb >= FLAT_STD)


def flashes(thumbs: np.ndarray, fps: float, chunk: int = 20000) -> list[tuple[int, int, int]]:
    """``(start, peak, end)`` of each flash: a brightness peak well above the darker of the frames
    ``FLASH_HALF_S`` either side, with a different shot on each side (a strobe or a light coming up
    on one shot is not a change)."""
    n, w = len(thumbs), max(2, round(FLASH_HALF_S * fps))
    mean = np.concatenate([_small(thumbs[a:a + chunk]).mean(1) for a in range(0, n, chunk)]) if n else np.zeros(0)
    out: list[tuple[int, int, int]] = []
    for i in range(w, n - w):
        if (mean[i] >= FLASH_PEAK and mean[i] - min(mean[i - w], mean[i + w]) >= FLASH_RISE
                and mean[i] >= mean[i - w:i + w + 1].max() and not (out and i - out[-1][1] <= w)):
            ends = _small(thumbs[[i - w, i + w]])
            if _two_shots(ends[0], ends[1]):
                out.append((i - w, i, i + w))
    return out


def _flash_pairs(hard: list[int], pair_of, fps: float) -> set[int]:
    """Hard cuts that are the two sides of a flash on one shot: cut in, cut out within
    ``FLASH_MAX_S``, and the frame before the first is the same shot as the frame after the last."""
    drop: set[int] = set()
    for i, j in zip(hard, hard[1:]):
        if j - i <= FLASH_MAX_S * fps and same_shot(pair_of(i)[0], pair_of(j)[1]) >= SAME_SHOT:
            drop |= {i, j}
    return drop


def find_cuts(sc: Scan, pair_of) -> list[Cut]:
    hard = camera_frames(sc, pair_of)
    hard = [i for i in hard if i not in _flash_pairs(hard, pair_of, sc.fps)]
    cuts = [Cut(i, "cut", i, i) for i in hard]
    w = max(2, round(FLASH_HALF_S * sc.fps))
    for a, b in fade_runs(sc.thumbs):
        if any(a - 1 <= i <= b + 1 for i in hard):  # a hard cut to or from black is that change
            continue
        ends = _small(sc.thumbs[[max(0, a - w), min(sc.n - 1, b + w)]])
        if _two_shots(ends[0], ends[1]):  # a blink to black on one shot (a logo, a light) is not
            cuts.append(Cut((a + b) // 2, "fade", a, b))
    for s, m, e in flashes(sc.thumbs, sc.fps):
        if not any(c.start <= e and s <= c.end for c in cuts):  # a cut into the white is that change
            cuts.append(Cut(m, "flash", s, e))
    for s, m, e in dissolves(sc.thumbs, sc.fps):
        # a hard cut or a fade inside the window is that change, not a dissolve
        if not any(s <= c.frame <= e or (c.start <= e and s <= c.end) for c in cuts):
            cuts.append(Cut(m, "dissolve", s, e))
    return sorted(cuts, key=lambda c: c.frame)


def detect_file(path: str | Path, cache: Path = CACHE) -> Cuts:
    sc = scan(path, cache)
    out = cache / f"{_key(path)}.cuts4.json"
    if out.exists():
        d = json.loads(out.read_text())
        return Cuts(d["fps"], [Cut(*c) for c in d["cuts"]])
    pair_of, save = pairs_for(path, sc, cache)
    cuts = Cuts(sc.fps, find_cuts(sc, pair_of))
    save()
    out.write_text(json.dumps({"fps": cuts.fps, "cuts": [[c.frame, c.kind, c.start, c.end] for c in cuts.cuts]}))
    return cuts


def as_json(cuts: Cuts) -> list[dict]:
    return [{"frame": c.frame, "seconds": s, "kind": c.kind, "start_frame": c.start, "end_frame": c.end}
            for c, s in zip(cuts.cuts, cuts.seconds)]


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("video", help="footage file")
    p.add_argument("--cache", default=None, help=f"cache folder (default {CACHE})")
    args = p.parse_args(argv)
    cuts = detect_file(args.video, Path(args.cache) if args.cache else CACHE)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"file": str(Path(args.video).resolve()), "fps": cuts.fps, "cuts": as_json(cuts)},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
