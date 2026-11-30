"""set_transition_setting run on the helper-side Effect Controls fake (tests/fakes/premiere_effect_controls.py):
each recorded golden comes back, and input that cannot land changes nothing."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fakes"))
import premiere_effect_controls as fake  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CASES = [c for c in json.loads((REPO / "docs/research/premiere-replay-set.json").read_text(encoding="utf-8"))
         if fake.replayable(c)]
SEQ, AT = "fixture simple", "1397088000000"


def test_every_effect_controls_case_runs_on_the_fake():
    assert len(CASES) == 9


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_an_effect_controls_case_gives_its_golden_effect_and_undo_restores(case):
    golden = json.loads((REPO / "docs/research/premiere-goldens" / f"{case['id']}.json").read_text(encoding="utf-8"))
    got, undo = asyncio.run(fake.replay(case))
    assert got == fake.golden_effect(golden)
    assert undo == set()


@pytest.fixture
def dissolve():
    """The fake with a 1 s Cross Dissolve on V1's end (5-6 s), installed for the test."""
    p = fake.FakeEffectControlsPremiere()
    with p.installed():
        asyncio.run(p.premiere("add_transition", {"sequence": SEQ, "clips": ["V1@0"], "transition": "AE.AE_Impact_Dissolve"}))
        yield p


def test_an_option_the_list_does_not_have_presses_escape_and_changes_nothing(dissolve):
    p = dissolve
    before = p.snapshot()
    with pytest.raises(RuntimeError, match="lists"):
        asyncio.run(p.premiere("set_transition_setting", {"sequence": SEQ, "track": "V1", "at_ticks": AT, "setting": "Type", "value": "Wipe"}))
    assert p.snapshot() == before and p.popup is None


def test_a_click_where_no_transition_is_selects_nothing_and_types_nothing(dissolve):
    p = dissolve
    before = p.snapshot()
    with pytest.raises(RuntimeError, match="did not select a transition"):
        asyncio.run(p.premiere("set_transition_setting", {"sequence": SEQ, "track": "V1", "at_ticks": "254016000000", "setting": "Ease In", "value": 50}))
    assert p.snapshot() == before


def test_opening_a_closed_group_is_view_state_only(dissolve):
    p = dissolve
    asyncio.run(p.premiere("set_transition_setting", {"sequence": SEQ, "track": "V1", "at_ticks": AT, "setting": "Start", "value": 0}))
    assert "Transition Timing" in p.open_groups and len(p.history) == 1  # only the add_transition
