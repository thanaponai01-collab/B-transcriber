"""edit_distance.py: the primary outcome. How many edits the user made to an agent build, per minute.

The number is the post-edit distance between an agent build and the user's final save of the same
output, divided by the final's body minutes. Every gate is a surrogate for it
(docs/MEASUREMENT.md).

A side is the body of one sequence, from ``body_from`` to ``show_end`` (the same range the gates
take): the footage audio pieces (keeps) and the footage pictures on V2 and up that play out of
sync with every keep (covers). Everything is matched in SOURCE time, per media file: a ripple
shifts every later timeline time, but it moves no source edge. One edit is one of these:

- a dialogue edge (a keep's source in or out) on one side with no edge of the same media within
  one frame on the other. A trim moves one edge, so it costs 2 (old edge gone, new edge set);
  a dropped piece costs its 2 edges, an added piece its 2;
- a cover edge, counted the same way;
- a move: a piece the final keeps whole, at another place in the order (pieces matched on both
  edges, minus the longest run already in the build's order).

Neighbouring pieces that continue the same source at the same sync are merged first, so a razor
cut that changes nothing costs nothing.

    python -m cutdeck.edit_distance BUILD.prproj "1 YOUTUBE agent v1" FINAL.prproj "1 YOUTUBE D1" \
        --build-from 0 --final-from 26.76 --final-to 1203.5
"""

from __future__ import annotations

import argparse
import json
import ntpath
import sys
from dataclasses import asdict, dataclass

FRAME = 0.04  # one frame at 25 fps: the match tolerance
HALF = FRAME / 2
VIDEO_EXT = (".mp4", ".mov", ".mxf")


@dataclass(frozen=True)
class Piece:
    media: str
    source_in: float
    source_out: float
    tl_start: float
    tl_end: float


@dataclass(frozen=True)
class Body:
    keeps: list[Piece]
    covers: list[Piece]
    minutes: float


@dataclass(frozen=True)
class Distance:
    per_min: float  # the primary outcome: edits / final body minute
    edits: int
    body_min: float
    dialogue_edges: int
    cover_edges: int
    moves: int
    build_pieces: int
    final_pieces: int


def _merge(keeps: list[Piece]) -> list[Piece]:
    """Join timeline neighbours that continue the same source at the same sync (a razor cut)."""
    out: list[Piece] = []
    for k in sorted(keeps, key=lambda r: r.tl_start):
        p = out[-1] if out else None
        if (p and p.media == k.media and abs(k.source_in - p.source_out) <= HALF
                and abs(k.tl_start - p.tl_end) <= HALF):
            out[-1] = Piece(p.media, p.source_in, k.source_out, p.tl_start, k.tl_end)
        else:
            out.append(k)
    return out


def _edges(ranges: list[Piece]) -> dict[str, list[int]]:
    """Source edges in frames, per media; an edge two pieces share (A1 and A2 copies) counts once."""
    by: dict[str, set[int]] = {}
    for r in ranges:
        by.setdefault(r.media, set()).update((round(r.source_in / FRAME), round(r.source_out / FRAME)))
    return {m: sorted(v) for m, v in by.items()}


def _matched(xs: list[int], ys: list[int]) -> int:
    """Pairs within one frame, each edge used once (greedy on sorted points is optimal in 1-D)."""
    hits = i = j = 0
    while i < len(xs) and j < len(ys):
        if abs(xs[i] - ys[j]) <= 1:
            hits, i, j = hits + 1, i + 1, j + 1
        elif xs[i] < ys[j]:
            i += 1
        else:
            j += 1
    return hits


def _edge_edits(a: list[Piece], b: list[Piece]) -> int:
    ea, eb = _edges(a), _edges(b)
    return sum(len(ea.get(m, [])) + len(eb.get(m, [])) - 2 * _matched(ea.get(m, []), eb.get(m, []))
               for m in ea.keys() | eb.keys())


def _same(a: Piece, b: Piece) -> bool:
    return (a.media == b.media and abs(a.source_in - b.source_in) <= FRAME + HALF
            and abs(a.source_out - b.source_out) <= FRAME + HALF)


def _moves(build: list[Piece], final: list[Piece]) -> int:
    """Final pieces kept whole from the build, minus the longest run already in the build's order."""
    used: set[int] = set()
    order = []
    for f in final:
        i = next((i for i, b in enumerate(build) if i not in used and _same(b, f)), None)
        if i is not None:
            used.add(i)
            order.append(i)
    tails: list[int] = []  # patience sort: length of the longest increasing run
    for x in order:
        lo, hi = 0, len(tails)
        while lo < hi:
            mid = (lo + hi) // 2
            lo, hi = (mid + 1, hi) if tails[mid] < x else (lo, mid)
        tails[lo:lo + 1] = [x]
    return len(order) - len(tails)


def distance(build: Body, final: Body) -> Distance:
    if final.minutes <= 0:
        raise ValueError("the final has no body minutes to divide by")
    bk, fk = _merge(build.keeps), _merge(final.keeps)
    dialogue = _edge_edits(bk, fk)
    covers = _edge_edits(build.covers, final.covers)
    moves = _moves(bk, fk)
    edits = dialogue + covers + moves
    return Distance(round(edits / final.minutes, 3), edits, round(final.minutes, 3), dialogue, covers,
                    moves, len(bk), len(fk))


# --- reading a saved sequence ------------------------------------------------------------------

def _range(c: dict) -> Piece:
    held = c.get("frame_hold")
    a, b = (c["source_in"], c["source_out"]) if held is None else (held, held)
    return Piece(ntpath.basename(c.get("media_path") or ""), a, b, c["start"], c["end"])


def body_of(seq: dict, body_from: float, show_end: float | None = None) -> Body:
    """The body of one parsed sequence. ``show_end`` None = the last footage audio end."""
    def footage(c: dict) -> bool:
        return (c.get("media_path") or "").lower().endswith(VIDEO_EXT) and not c.get("disabled")
    audio = [c for t in seq["audio_tracks"] for c in t["clips"] if footage(c)]
    end = show_end if show_end is not None else max((c["end"] for c in audio), default=body_from)
    keeps = [_range(c) for c in audio if c["start"] >= body_from - HALF and c["start"] < end]
    offsets = {(k.media, round((k.tl_start - k.source_in) / FRAME)) for k in keeps}
    covers = [r for t in seq["video_tracks"][1:] if not t.get("muted")
              for c in t["clips"] if footage(c)
              for r in [_range(c)] if body_from - HALF <= r.tl_start < end
              and (r.media, round((r.tl_start - r.source_in) / FRAME)) not in offsets]
    return Body(keeps, covers, (end - body_from) / 60)


def read_body(prproj: str, sequence: str, body_from: float, show_end: float | None) -> Body:
    from cutdeck.prproj_reader import read_project
    seqs = [s for s in read_project(prproj)["sequences"] if s["name"] == sequence
            and any(t["clips"] for t in s["audio_tracks"])]
    if len(seqs) != 1:
        raise SystemExit(f"{prproj}: {len(seqs)} sequences named {sequence!r} with audio clips")
    return body_of(seqs[0], body_from, show_end)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("build_prproj")
    ap.add_argument("build_sequence")
    ap.add_argument("final_prproj")
    ap.add_argument("final_sequence")
    ap.add_argument("--build-from", type=float, default=0.0)
    ap.add_argument("--build-to", type=float, default=None)
    ap.add_argument("--final-from", type=float, default=0.0)
    ap.add_argument("--final-to", type=float, default=None)
    a = ap.parse_args(argv)
    d = distance(read_body(a.build_prproj, a.build_sequence, a.build_from, a.build_to),
                 read_body(a.final_prproj, a.final_sequence, a.final_from, a.final_to))
    print(json.dumps(asdict(d), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
