import dataclasses
import json

import pytest

from cutdeck import native_registry as reg
from cutdeck.commands.core import command_entries
from cutdeck.driver_commands import COMMANDS


# Specs added before their live proof (issue 324 B8): each stays off the Bridge until `cdv.py prove-native`
# writes a proof that routes. Take an id out of here when its proof lands; one that fails stays.
AWAITING_PROOF = ["cmd.multicam.choosenocut.camera1", "cmd.multicam.choosenocut.camera2", "cmd.multicam.choose.camera.2",
                  "cmd.multicam.next.camera", "cmd.multicam.previous.camera", "cmd.clip.multicam.toggle"]


def unproven(proofs) -> list[str]:
    routed = reg.routed(proofs)
    return [s.id for s in reg.SPECS if s.id not in routed and s.id not in AWAITING_PROOF]


def test_every_routed_id_has_a_proof_that_routes():
    missing = unproven(reg.load_proofs())
    assert missing == [], f"{len(missing)} of {len(reg.SPECS)} routed ids have no proof that routes: {missing}"
    assert [i for i in AWAITING_PROOF if i in reg.ROUTED] == [], "a proof landed: take its id out of AWAITING_PROOF"
    assert len(reg.ROUTED) == len(reg.SPECS) - len(AWAITING_PROOF) == 63


def test_every_proof_names_its_run_date_build_and_panel():
    for p in reg.load_proofs().values():
        assert p.run and p.evidence and p.premiere and p.panel, p
        assert p.table_hash is None
        assert p.foreground == "kept" and p.wall_s is not None, p


def test_deleting_one_proof_sends_its_id_back_to_the_menu():
    proofs = reg.load_proofs()
    del proofs[("global", "cmd.sequence.lift")]
    assert unproven(proofs) == ["cmd.sequence.lift"]
    assert "cmd.sequence.lift" not in reg.routed(proofs)


@pytest.mark.parametrize("change", [
    {"effect": "DID_NOTHING"}, {"effect": "DIFFERS"}, {"effect": "INCONCLUSIVE"},
    {"panel": "program"},
    {"foreground": "moved"},
    {"table_hash": "ab12"},
])
def test_a_proof_that_does_not_route_leaves_its_id_unrouted(change):
    proofs = reg.load_proofs()
    key = ("global", "cmd.sequence.lift")
    proofs[key] = dataclasses.replace(proofs[key], **change)
    assert unproven(proofs) == ["cmd.sequence.lift"]
    with pytest.raises(ValueError, match="does not route"):
        reg.Route(reg.ROUTED["cmd.sequence.lift"].spec, proofs[key])


def test_a_proof_for_another_context_does_not_route_the_spec():
    proofs = reg.load_proofs()
    proofs[("timeline", "cmd.sequence.lift")] = dataclasses.replace(proofs.pop(("global", "cmd.sequence.lift")), context="timeline")
    assert unproven(proofs) == ["cmd.sequence.lift"]


@pytest.mark.parametrize("path", ["Edit > Undo", "Edit > Redo", "Edit > Ripple Delete", "Sequence > Make Subsequence"])
def test_ids_kept_off_the_bridge_have_no_route(path):
    assert reg.command_for(menu_path=path, focus=None) is None
    assert reg.command_for(menu_path=path, focus="timeline") is None


def test_command_for_routes_only_with_the_proof_panel_or_no_focus():
    assert reg.command_for(menu_path="Sequence > Lift", focus="timeline").spec.id == "cmd.sequence.lift"
    assert reg.command_for(menu_path="Sequence > Lift", focus=None).proof.panel == "timeline"
    assert reg.command_for(menu_path="Sequence > Lift", focus="program") is None
    assert reg.command_for(key_command="cmd.timeline.slide.right.one", focus=None).spec.context == "timeline"


@pytest.mark.parametrize("row, message", [
    ({"effect": "SAME-AS-MENU"}, "effect 'SAME-AS-MENU' is not one of"),
    ({"foreground": "yes"}, "foreground 'yes' is not one of"),
    ({"foreground": "unasserted"}, "foreground 'unasserted' is not one of"),
    ({"at": "2026-13-03"}, "month"),
])
def test_a_bad_proof_row_is_refused_on_load(tmp_path, row, message):
    rows = json.loads(reg.PROOFS.read_text(encoding="utf-8"))["proofs"]
    rows[0] = {**rows[0], **row}
    (tmp_path / "p.json").write_text(json.dumps({"proofs": rows}), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        reg.load_proofs(tmp_path / "p.json")


def test_two_proofs_for_one_id_are_refused(tmp_path):
    rows = json.loads(reg.PROOFS.read_text(encoding="utf-8"))["proofs"]
    (tmp_path / "p.json").write_text(json.dumps({"proofs": rows + rows[:1]}), encoding="utf-8")
    with pytest.raises(ValueError, match="two proofs"):
        reg.load_proofs(tmp_path / "p.json")


def test_help_lists_each_routed_id_with_its_proof_run_date_and_panel():
    doc = command_entries(COMMANDS, ["native_command"])["native_command"]["doc"]
    for id, r in reg.ROUTED.items():
        line = next((l for l in doc.splitlines() if l.startswith(f"- {id} (")), None)
        assert line and f"run {r.proof.run}, {r.proof.at}" in line and f"panel {r.proof.panel}" in line, id
