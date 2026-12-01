"""The cut-in-sound line under test (prereg cut-in-sound-01.json): how far over the file's noise
floor the loudest 10 ms window near a cut is. Windows i-2..i+1 with i = edge_ms // 10, the ones
`cutdeck.timeline_transcript._audible_at` reads; floor = `transcribe.audio.levels.floor`. F1 today
is over_floor >= 6 (levels.QUIET); the candidate is over_floor >= 24."""
from __future__ import annotations

from transcribe.audio import levels as lv

CURRENT_DB, CANDIDATE_DB = 6.0, 24.0


def over_floor(levels, edge_ms: float) -> float:
    i = int(edge_ms // 10)
    return float(levels[max(i - 2, 0):i + 2].max()) - lv.floor(levels)
