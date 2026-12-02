"""A locked round's pass lines never change, and its frozen code stays put until its results land.

A round closes when ``round-NN.results.json`` is committed next to it. After that its code may
move on (the next round freezes the new code); its pass lines still may not."""

import json
from pathlib import Path

import pytest

from tools.ruler_audit import text_sha

ROOT = Path(__file__).resolve().parent.parent
ROUNDS = sorted(p for p in (ROOT / "projects/hks/gates/prereg").glob("round-*.json")
                if not p.name.endswith(".results.json"))


@pytest.mark.parametrize("prereg", ROUNDS, ids=[p.stem for p in ROUNDS])
def test_locked_round_is_unchanged(prereg):
    lock = prereg.with_suffix(".lock")
    assert lock.exists(), f"{prereg.name} is not locked: run tools/ruler_audit.py lock"
    assert text_sha(prereg) == lock.read_text(encoding="utf-8").strip(), "pass lines changed after the lock"
    if prereg.with_name(f"{prereg.stem}.results.json").exists():
        return
    for path, sha in json.loads(prereg.read_text(encoding="utf-8"))["frozen_code"].items():
        assert text_sha(ROOT / path) == sha, f"{path} changed after the round was locked; write the next round"
