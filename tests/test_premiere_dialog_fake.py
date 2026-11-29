"""premiere_dialog run unchanged on the helper-side dialog fake (tests/fakes/premiere_dialogs.py): each
recorded dialog golden comes back, and a field that cannot be set leaves the sequence untouched."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fakes"))
import premiere_dialogs as fake  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CASES = [c for c in json.loads((REPO / "docs/research/premiere-replay-set.json").read_text(encoding="utf-8"))
         if fake.replayable(c)]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_a_dialog_case_gives_its_golden_effect_and_undo_restores(case):
    golden = json.loads((REPO / "docs/research/premiere-goldens" / f"{case['id']}.json").read_text(encoding="utf-8"))
    got, undo = asyncio.run(fake.replay(case))
    assert got == fake.premiere_input.golden_effect(golden)
    assert undo == set()


def _run(fields, setup=()):
    p = fake.FakeDialogPremiere()
    with p.installed():
        for command, args in setup:
            asyncio.run(p.premiere(command, args))
        before = fake.premiere_input.copy.deepcopy(p.state())
        with pytest.raises(Exception) as err:
            asyncio.run(p.premiere("dialog", {"path": "Sequence > Add Tracks...", "fields": fields}))
        return p, before, err.value


def test_a_popup_item_the_list_does_not_show_presses_escape_and_changes_nothing():
    p, before, err = _run({"Add video tracks > Placement": "After Video 9"})
    assert "0 items" in str(err) and p.dialog is None and p.state() == before


def test_a_field_the_template_does_not_have_is_refused_before_the_dialog_opens():
    p, before, err = _run({"Add titles > Amount": 1})
    assert isinstance(err, ValueError) and p.state() == before


def test_the_ripple_box_premiere_remembers_is_set_both_ways():
    p = fake.FakeDialogPremiere()
    with p.installed():
        asyncio.run(p.premiere("select_clips", {"clips": ["V1@0"]}))
        p.remembered["Ripple edit (shift trailing clips)"] = True
        asyncio.run(p.premiere("dialog", {"path": "Clip > Speed/Duration...", "fields": {"Speed": 100, "Ripple edit (shift trailing clips)": False}}))
    assert p.remembered["Ripple edit (shift trailing clips)"] is False
