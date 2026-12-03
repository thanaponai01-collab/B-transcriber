"""The helper-side fake (tests/fakes/premiere_input.py): every recorded menu-route golden comes back out
of the real menu_command code run on the fake, and a missing precondition does nothing, as live."""
import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fakes"))
import premiere_input as fake  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CASES = [c for c in json.loads((REPO / "docs/research/premiere-replay-set.json").read_text(encoding="utf-8"))
         if fake.replayable(c) and (REPO / "docs/research/premiere-goldens" / f"{c['id']}.json").exists()]


def test_no_helper_side_fake_opens_the_real_bridge_pipe(monkeypatch):
    """cdv.py replay's offline tier sets no CUTDECK_NATIVE_PIPE: each fake itself must keep the Bridge out,
    for its drive and its Undo (both go through menu_command, which tries the Bridge first)."""
    import premiere_dialogs
    import premiere_effect_controls
    from cutdeck import native_bridge
    opened = []
    monkeypatch.setattr(native_bridge, "_open", lambda *a: opened.append(a) or pytest.fail("a fake opened the Bridge pipe"))
    cases = json.loads((REPO / "docs/research/premiere-replay-set.json").read_text(encoding="utf-8"))
    ran = 0
    for c in cases:
        for m in (fake, premiere_dialogs, premiere_effect_controls):
            if m.replayable(c) and (REPO / "docs/research/premiere-goldens" / f"{c['id']}.json").exists():
                try:
                    asyncio.run(m.replay(c))
                except NotImplementedError:
                    pass
                ran += 1
    assert ran > 50 and opened == []


def test_the_fake_covers_the_menu_route_cases():
    assert {c["id"] for c in CASES} >= {"sequence-add-edit", "edit-label-green", "transitions-apply-audio-at-edit",
                                         "transitions-apply-video-at-edit", "transitions-apply-default-to-selection"}


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_a_menu_route_case_gives_its_golden_effect_and_undo_restores(case):
    golden = json.loads((REPO / "docs/research/premiere-goldens" / f"{case['id']}.json").read_text(encoding="utf-8"))
    got, undo = asyncio.run(fake.replay(case))
    assert got == fake.golden_effect(golden)
    assert undo == set()


def _without(case_id, step_filter):
    case = copy.deepcopy(next(c for c in CASES if c["id"] == case_id))
    case["setup"] = [s for s in case["setup"] if step_filter(s)]
    return case


def test_without_a_selection_default_to_selection_does_nothing():
    case = _without("transitions-apply-default-to-selection",
                    lambda s: not (s["command"] == "select_clips" and s["args"]["clips"]))
    assert asyncio.run(fake.replay(case))[0] == set()  # DID-NOTHING (its Undo then undoes the setup's Add Edit, as live)


def test_without_a_selection_a_label_does_nothing():
    case = _without("edit-label-green", lambda s: s["command"] != "select_clips")
    assert asyncio.run(fake.replay(case))[0] == set()


def test_add_edit_with_one_clip_selected_cuts_only_that_clip():
    case = copy.deepcopy(next(c for c in CASES if c["id"] == "sequence-add-edit"))
    for s in case["setup"]:
        if s["command"] == "select_clips":
            s["args"]["clips"] = ["V1@0"]
    got, _ = asyncio.run(fake.replay(case))
    assert {e[1] for e in got} == {"V1"}


def test_a_menu_item_with_no_measured_rule_is_refused_not_guessed():
    p = fake.FakePremiere()
    with p.installed(), pytest.raises(NotImplementedError, match="no measured rule"):
        asyncio.run(p.premiere("menu_command", {"path": "Sequence > Snap in Timeline", "focus": None}))


def test_blocked_and_dialog_items_are_still_refused_by_the_real_menu_code():
    p = fake.FakePremiere()
    with p.installed():
        with pytest.raises(ValueError, match="opens a dialog"):
            asyncio.run(p.premiere("menu_command", {"path": "Sequence > Add Tracks...", "focus": None}))


def test_a_key_command_runs_through_the_real_key_route_and_needs_its_selection():
    """cmd.sequence.increaseclipvolume (]) acts on the selected audio clip only (round 23 golden)."""
    case = copy.deepcopy(next(c for c in CASES if c["id"] == "keys-increase-clip-volume"))
    assert asyncio.run(fake.replay(case))[0] == {("changed", "A1", 0.0, 6.0, ("effects",))}
    case["setup"] = [s for s in case["setup"] if s["command"] != "select_clips"]
    assert asyncio.run(fake.replay(case))[0] == set()


def test_align_to_selection_needs_every_layer_selected():
    """After New Layer only the new layer is selected, so Align to Selection does nothing until Edit > Select All
    with the Program Monitor focused selects every layer (round 25: DID-NOTHING without it, PASS with it)."""
    case = copy.deepcopy(next(c for c in CASES if c["id"] == "graphics-align-selection-left"))
    assert asyncio.run(fake.replay(case))[0] == {("changed", "V2", 1.0, 6.0, ("effects",))}
    case["setup"] = [s for s in case["setup"] if s["args"].get("path") != "Edit > Select All"]
    assert asyncio.run(fake.replay(case))[0] == set()
