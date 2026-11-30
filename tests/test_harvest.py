"""tools/harvest.py: snapshots are content-addressed and a rerun adds nothing; outcome rows are unique."""

from tools.harvest import AUTO, PROJECTS, snapshot
from transcribe.db import store


def day(root, name="20261201 - โหนกระแส"):
    base = root / name / PROJECTS
    (base / AUTO).mkdir(parents=True)
    (base / f"{name}.prproj").write_bytes(b"final")
    (base / AUTO / "auto-1.prproj").write_bytes(b"build")
    return base


def test_snapshot_copies_each_save_once_and_keeps_every_version(tmp_path):
    base = day(tmp_path / "works")
    (tmp_path / "works" / "20261201 - CFD 100").mkdir()  # not an HKS day: never read
    out = tmp_path / "store"
    saves, new = snapshot(tmp_path / "works", out)
    assert (len(saves), new) == (2, 2)
    assert snapshot(tmp_path / "works", out)[1] == 0
    (base / "20261201 - โหนกระแส.prproj").write_bytes(b"final, edited")
    saves, new = snapshot(tmp_path / "works", out)
    assert new == 1
    assert len(list((out / "20261201 - โหนกระแส").glob("*.prproj"))) == 2  # both versions of the final
    assert all(copy.read_bytes() == src.read_bytes() for src, (_, copy) in saves.items())


def test_outcome_rows_are_unique_per_pair_and_scorer(tmp_path):
    db = tmp_path / "t.db"
    store.init_db(db)
    conn = store.connect(db)
    key = {"build_sha256": "b", "build_sequence": "1 YOUTUBE agent v1", "final_sha256": "f",
           "final_sequence": "1 YOUTUBE D1", "scorer_sha256": "s"}
    row = {"project": "hks", "day": "20261201", **key, "per_min": 12.5, "edits": 250, "body_min": 20.0,
           "dialogue_edges": 200, "cover_edges": 50, "moves": 0, "build_pieces": 40, "final_pieces": 90}
    assert not store.has_outcome(conn, **key)
    assert store.add_outcome(conn, **row)
    assert store.has_outcome(conn, **key)
    assert not store.add_outcome(conn, **row)
    assert store.add_outcome(conn, **{**row, "scorer_sha256": "s2"})  # new scoring code: a new row
    assert [r["scorer_sha256"] for r in store.list_outcomes(conn, "hks")] == ["s", "s2"]
    assert store.list_outcomes(conn, "cfd") == []
