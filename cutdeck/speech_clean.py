"""Clean speech: find fillers, repeated words and restarts on a timeline transcript.

Works on the timeline transcript's lines (`timeline_transcript.lines`: one engine cue as the timeline
plays it). A cue ends where the speaker paused, so a whole cue can be cut in its pauses. Each
finding is either cut or marked for the editor. Nothing is ever rewritten: a cut only removes words
that were said (the reconciler's select-only rule).

Kinds:
  * ``filler``: a whole line of hesitation sound (เอ่อ, อืม, อ่า, ฮึ...), or one at the start of a line.
  * ``repeat``: the same line said twice in a row. A short single word said twice is marked, not cut
    (เพิ่บ เพิ่บ, ย่ำแย่ ย่ำแย่ can be on purpose). Three times or more is emphasis and left alone.
  * ``restart``: a short line, then a line that starts with the same words and carries on
    ("จังหวะ / จังหวะพิษ"). The first one is marked, or cut with ``cut_restarts``. Doubling (สีไฟ / สีไฟสีไฟ, ช้า / ช้าช้า) is Thai
    reduplication, not a restart, and is left alone.
  * ``near_restart``: the next line starts almost the same way but not exactly. Marked: which take
    makes the whole sentence is a judgment call for the editor (or the agent, from the context).
  * ``retake``: a retake phrase from ``cut.retake_markers`` (เดี๋ยวเอาใหม่...). Marked.

`plan` then checks every cut against the audio (`word_cut.plan`): a cut that has no quiet frame to
land on becomes a marker (repeats, restarts) or is skipped (fillers), so no cut lands in sound.
"""
from __future__ import annotations

import os
import re

from cutdeck import word_cut
from cutdeck.timeline_transcript import TimelineWord, _norm, join_words, seconds

FILLER = re.compile(r"^(?:เอ่อ|เอิ่ม|อ่า+|อืม+|ฮึ+|หืม|ฮึ่ม|ฮึบ|อ้า+|um+|uh+)+$")
LAUGH = re.compile(r"^(?:ฮ่า|ๆ|5)+$")
MAX_GAP_S = 1.5        # lines further apart than this are not one restart
RESTART_MAX_S = 2.5    # a restart's first take is short (takes.py false_start_max_ms)
SHORT_REPEAT = 8       # a one-word repeated line shorter than this (letters) may be on purpose: mark it
NEAR_SHARE = 0.6       # a near restart shares at least this much of the first line's start
KINDS = ("filler", "repeat", "restart", "near_restart", "retake")


def segments(words: list[TimelineWord]) -> list[tuple[int, int]]:
    """(first, last) word index of each line, grouped as `timeline_transcript.lines` groups them."""
    out: list[list[int]] = []
    for i, w in enumerate(words):
        if out and words[out[-1][1]].clip == w.clip and words[out[-1][1]].cue == w.cue:
            out[-1][1] = i
        else:
            out.append([i, i])
    return [(a, b) for a, b in out]


def _text(words, a, b) -> str:
    return _norm("".join(w.text for w in words[a:b + 1]))


def _one_letter_run(t: str) -> bool:
    return len(set(t)) == 1


def _starts_with_words(words, seg, t: str) -> bool:
    """The line ``seg`` starts with ``t`` and ``t`` ends on one of its word boundaries (มา is not the
    start of มาก)."""
    a, b = seg
    said = ""
    for k in range(a, b):  # never the whole line: something must follow
        said += _norm(words[k].text)
        if said == t:
            return True
        if len(said) >= len(t):
            return False
    return False


def find(words: list[TimelineWord], retake_markers: tuple[str, ...] = (), kinds=KINDS,
         cut_restarts: bool = False, source_gaps: bool = False) -> list[dict]:
    """Every finding, in timeline order: ``{kind, action ("cut"|"mark"), word_range, text, why}``.
    Restarts are marked unless ``cut_restarts``: on the owner's own finished edit (LV GP 2026, yt)
    they kept 11 of 13 of them, so cutting them is not yet the safe default. With ``source_gaps``
    (off by default), the gap between two lines is measured in the source, so a pause the rough cut
    removed does not bring two far-apart lines together (WORD_RULER.md round 21)."""
    _gap = _source_gap if source_gaps else _timeline_gap
    segs = segments(words)
    texts = [_text(words, a, b) for a, b in segs]
    markers = [m for m in (_norm(x) for x in retake_markers) if m]
    found: list[dict] = []

    def add(kind, action, a, b, why):
        if kind in kinds:
            found.append({"kind": kind, "action": action, "word_range": [a, b],
                          "text": join_words(w.text for w in words[a:b + 1]), "why": why})

    k = 0
    while k < len(segs):
        (a, b), t = segs[k], texts[k]
        if not t:
            k += 1
            continue
        if FILLER.match(t):
            add("filler", "cut", a, b, "hesitation sound")
            k += 1
            continue
        for j in range(a, b):  # a filler at the start of the line, its own word(s)
            if FILLER.match(_text(words, a, j)) and not FILLER.match(_text(words, j + 1, b)):
                add("filler", "cut", a, j, "hesitation sound at the start of a line")
                break
        if any(m in t for m in markers):
            add("retake", "mark", a, b, "retake phrase: the take before it may need to go")
        # Runs of the same line: twice is a stutter, three or more is emphasis.
        run = k
        while run + 1 < len(segs) and texts[run + 1] == t and _gap(words, segs[run], segs[run + 1]) < MAX_GAP_S:
            run += 1
        if run > k:
            if run - k == 1 and not _one_letter_run(t) and not LAUGH.match(t):
                if b > a or len(t) >= SHORT_REPEAT:  # two words or more, or one long word
                    add("repeat", "cut", a, b, "said twice in a row")
                else:
                    add("repeat", "mark", a, b, "short word said twice: stutter or on purpose?")
            k = run + 1
            continue
        if k + 1 < len(segs) and _gap(words, segs[k], segs[k + 1]) < MAX_GAP_S \
                and not _one_letter_run(t) and not LAUGH.match(t):
            nxt = texts[k + 1]
            short = seconds(words[b].end - words[a].start) <= RESTART_MAX_S
            if nxt.startswith(t + t):
                pass  # doubling (สีไฟ / สีไฟสีไฟ): Thai reduplication, said on purpose
            elif short and _starts_with_words(words, segs[k + 1], t):
                add("restart", "cut" if cut_restarts else "mark", a, b, "started, then said again in full")
            else:
                shared = len(os.path.commonprefix([t, nxt]))
                if shared >= 3 and shared >= NEAR_SHARE * len(t) and nxt != t:
                    add("near_restart", "mark", a, b,
                        "the next line starts almost the same: which take makes the whole sentence?")
        k += 1
    return found


def find_words(words: list[TimelineWord], kinds=("filler", "repeat", "restart")) -> list[dict]:
    """Findings over words, inside and across lines (WORD_RULER.md round 7; not wired into
    `clean_speech`): a hesitation word anywhere, an n-gram of 1-4 words said exactly twice back to
    back, a 1-3 word take the next words' text starts with and carries on past. Every one a cut of
    the first copy, in `find`'s shape."""
    t = [_norm(w.text) for w in words]
    n_w, found, taken = len(words), [], set()

    def gap(i, j):  # seconds between word i's end and word j's start
        return seconds(words[j].start - words[i].end)

    def add(kind, a, b, why):
        if kind in kinds and not taken & set(range(a, b + 1)):
            taken.update(range(a, b + 1))
            found.append({"kind": kind, "action": "cut", "word_range": [a, b],
                          "text": join_words(w.text for w in words[a:b + 1]), "why": why})

    for i in range(n_w):
        if t[i] and FILLER.match(t[i]):
            add("filler", i, i, "hesitation sound")
    for n in (4, 3, 2, 1):
        for i in range(n_w - 2 * n + 1):
            one, two = t[i:i + n], t[i + n:i + 2 * n]
            said = "".join(one)
            if not said or one != two or gap(i + n - 1, i + n) >= MAX_GAP_S:
                continue
            if _one_letter_run(said) or LAUGH.match(said) or FILLER.match(said):
                continue
            if t[i + 2 * n:i + 3 * n] == one or (i >= n and t[i - n:i] == one):
                continue  # three times or more: emphasis
            add("repeat", i, i + n - 1, "said twice in a row")
    for n in (3, 2, 1):
        for i in range(n_w - n):
            said = "".join(t[i:i + n])
            if len(said) < 2 or _one_letter_run(said) or LAUGH.match(said) or FILLER.match(said):
                continue
            if gap(i + n - 1, i + n) >= MAX_GAP_S:
                continue
            nxt, k = "", i + n
            while k < n_w and len(nxt) <= len(said) and (k == i + n or gap(k - 1, k) < MAX_GAP_S):
                nxt += t[k]
                k += 1
            if len(nxt) > len(said) and nxt.startswith(said) and not nxt.startswith(said + said):
                add("restart", i, i + n - 1, "started, then said again and carried on")
    return sorted(found, key=lambda f: f["word_range"][0])


def _timeline_gap(words, s1, s2) -> float:
    return seconds(words[s2[0]].start - words[s1[1]].end)


def _source_gap(words, s1, s2) -> float:
    """Seconds between two lines in their source; lines from different media, or out of source
    order, are never next to each other."""
    a, b = words[s1[1]], words[s2[0]]
    if a.media != b.media or a.src_start_ms is None or b.src_start_ms is None or b.src_start_ms < a.src_end_ms - 50:
        return float("inf")
    return max(b.src_start_ms - a.src_end_ms, 0) / 1000


def plan(words: list[TimelineWord], findings: list[dict], tpf: int, end_ticks: int,
         keep_ms: int = word_cut.KEEP_MS, level_at=None, dip_ms: int = 0, wordless_ms: int = 0,
         filler_edges: bool = False) -> dict:
    """Frame cuts for `cut_copy` from the findings to cut, each checked on its own first: one with
    no quiet frame at an edge is marked instead (or, a filler, skipped). Returns ``cuts_frames``,
    ``cut`` / ``marked`` / ``skipped`` (findings, each with ``removed_s`` or ``at_s``). With ``dip_ms``
    (off by default), an edge with no quiet frame is cut on the lowest level within that distance. With
    ``filler_edges`` (off by default), a filler with no quiet frame is cut on its word boundary, not
    skipped (WORD_RULER.md round 27)."""
    cut, marked, skipped = [], [], []
    for f in findings:
        i, j = f["word_range"]
        if f["action"] != "cut":
            marked.append({**f, "at_s": [seconds(words[i].start), seconds(words[j].end)]})
            continue
        one = word_cut.plan(words, [{"word_range": [i, j], "text": f["text"]}], tpf, end_ticks, keep_ms, level_at, dip_ms,
                            wordless_ms)
        removal = one["removals"][0]
        if removal.get("no_quiet") and not dip_ms and not (filler_edges and f["kind"] == "filler"):
            entry = {**f, "at_s": [seconds(words[i].start), seconds(words[j].end)],
                     "no_quiet": removal["no_quiet"]}
            if f["kind"] == "filler":
                skipped.append(entry)
            else:
                marked.append({**entry, "action": "mark", "why": f["why"] + " (no pause to cut in)"})
            continue
        cut.append({**f, "removed_s": removal["removed_s"]})
    # Findings with no word between them are one removal: planned apart, each would keep part of the
    # pause it shares with the other, leaving a frame or two of nothing between two cuts.
    ranges: list[list[int]] = []
    for i, j in sorted(f["word_range"] for f in cut):
        if ranges and i <= ranges[-1][1] + 1:
            ranges[-1][1] = max(ranges[-1][1], j)
        else:
            ranges.append([i, j])
    together = word_cut.plan(words, [{"word_range": r, "text": "-"} for r in ranges],
                             tpf, end_ticks, keep_ms, level_at, dip_ms, wordless_ms) if cut else {"cuts_frames": []}
    return {"cuts_frames": together["cuts_frames"], "cut": cut, "marked": marked, "skipped": skipped}


def after_cuts(at_s: float, cuts_frames: list[list[int]], tpf: int) -> float:
    """Where a time on the source sequence lands on the cut copy (a time inside a cut: the join)."""
    frame, removed = at_s * 254016000000 / tpf, 0
    for a, b in cuts_frames:
        if b <= frame:
            removed += b - a
        elif a <= frame:
            return round((a - removed) * tpf / 254016000000, 3)
    return round((frame - removed) * tpf / 254016000000, 3)


def markers(marked: list[dict], cuts_frames: list[list[int]], tpf: int) -> list[dict]:
    """`add_markers` entries for the marked findings, placed on the cut copy."""
    out = []
    for f in marked:
        a, b = (after_cuts(s, cuts_frames, tpf) for s in f["at_s"])
        out.append({"start_s": a, "duration_s": max(round(b - a, 3), 0), "name": f"CHECK {f['kind']}: {f['text']}"[:200],
                    "comment": f["why"]})
    return out
