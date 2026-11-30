"""tools/harvest.py: snapshots are content-addressed and a rerun adds nothing; outcome rows are unique;
caption gold is cut once per final and replaced when the final changes."""

import json
import os
import shutil
import time
from pathlib import Path

import pytest
import soundfile as sf

from tests.test_caption_gold import DAY, TEXT, project_xml, write_day
from tools.harvest import AUTO, PROJECTS, day_folders, main, project_of, snapshot
from transcribe.db import store


def day(root, name="20261201 - โหนกระแส"):
    base = root / name / PROJECTS
    (base / AUTO).mkdir(parents=True)
    (base / f"{name}.prproj").write_bytes(b"final")
    (base / AUTO / "auto-1.prproj").write_bytes(b"build")
    return base


def test_snapshot_copies_each_save_once_and_keeps_every_version(tmp_path):
    base = day(tmp_path / "works")
    cfd = tmp_path / "works" / "20261201 - CFD 100" / PROJECTS
    cfd.mkdir(parents=True)
    (cfd / "cfd.prproj").write_bytes(b"cfd final")  # every day folder is kept, not only HKS
    (tmp_path / "works" / "notes").mkdir()  # not a day folder: never read
    folders = day_folders([tmp_path / "works"])
    out = tmp_path / "store"
    saves, new = snapshot(folders, out)
    assert (len(saves), new) == (3, 3)
    assert len(list((out / "20261201 - CFD 100").glob("*.prproj"))) == 1
    assert snapshot(folders, out)[1] == 0
    (base / "20261201 - โหนกระแส.prproj").write_bytes(b"final, edited")
    saves, new = snapshot(folders, out)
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


def test_project_registry_names_each_day_folder():
    assert [project_of(Path(p)) for p in (r"G:/Me/Works/20261201 - โหนกระแส", r"G:/Me/Works/20261127 - CFD99",
                                          r"G:/Me/Works/20261130 - MGI", r"G:/Me/Works/20261130 - พุธทอล์คพุธโทร 241",
                                          r"E:/Me/2.Tasks/20260313 - D1", r"G:/Me/Works/20261019 - gillette")] == [
        "hks", "cfd", "mgi", "puttalk", "1raceclub", "other"]


def harvest(tmp_path, capsys, *roots):
    args = [a for r in roots for a in ("--root", str(r))]
    assert main([*args, "--store", str(tmp_path / "store"), "--db", str(tmp_path / "t.db")]) == 0
    return capsys.readouterr().out


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg cuts the gold audio")
def test_gold_is_cut_once_per_final_and_replaced_when_the_final_changes(tmp_path, capsys):
    works = tmp_path / "works"
    write_day(works)
    out = harvest(tmp_path, capsys, works)
    assert f"{DAY}: 2 clips, 3 cues (1 dropped: straddles_cut 1)" in out
    (first,) = (tmp_path / "store" / "gold" / DAY).iterdir()
    assert sorted(p.name for p in first.iterdir()) == ["0.json", "0.wav", "1.json", "1.wav", "manifest.json"]
    clip = json.loads((first / "0.json").read_text(encoding="utf-8"))
    assert clip["tokens"] == [{"text": TEXT["h1"], "start_ms": 0, "end_ms": 1440, "script": "thai"},
                              {"text": TEXT["h2"], "start_ms": 1440, "end_ms": 3280, "script": "thai"}]
    assert {k: clip["meta"][k] for k in ("project", "sequence", "source_in", "source_out", "cues_in_agent_srt")} == {
        "project": "cfd", "sequence": "Shorts", "source_in": 10.0, "source_out": 13.28, "cues_in_agent_srt": [True, False]}
    wav = sf.info(first / "0.wav")
    assert (wav.samplerate, wav.channels) == (16000, 1)
    assert abs(wav.frames / wav.samplerate - 3.28) < 0.002

    stamp = {p.name: p.stat().st_mtime_ns for p in first.iterdir()}
    out = harvest(tmp_path, capsys, works)
    assert "snapshot: 1 saves, 0 new" in out and "gold: 0 folders written, 1 already done" in out
    assert {p.name: p.stat().st_mtime_ns for p in first.iterdir()} == stamp

    write_day(works, project_xml(last_cue=(5.5, 6.5)))
    out = harvest(tmp_path, capsys, works)
    assert "gold: 1 folders written" in out
    (second,) = (tmp_path / "store" / "gold" / DAY).iterdir()
    assert second.name != first.name
    assert json.loads((second / "1.json").read_text(encoding="utf-8"))["meta"]["source_in"] == 31.5


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg cuts the gold audio")
def test_two_roots_with_a_folder_of_the_same_name_keep_both_golds(tmp_path, capsys):
    write_day(tmp_path / "works")
    write_day(tmp_path / "tasks", project_xml(last_cue=(5.5, 6.5)))
    assert "gold: 2 folders written" in harvest(tmp_path, capsys, tmp_path / "works", tmp_path / "tasks")
    assert "gold: 0 folders written, 2 already done" in harvest(tmp_path, capsys, tmp_path / "works", tmp_path / "tasks")
    assert len(list((tmp_path / "store" / "gold" / DAY).iterdir())) == 2


def test_a_missing_root_is_skipped_and_a_final_saved_today_waits(tmp_path, capsys):
    works = tmp_path / "works"
    _, final = write_day(works)
    os.utime(final, (time.time(), time.time()))
    out = harvest(tmp_path, capsys, tmp_path / "unmounted", works)
    assert f"{tmp_path / 'unmounted'}: not found, skipped" in out
    assert "snapshot: 1 saves, 1 new" in out
    assert "saved today, still being edited" in out
    assert not (tmp_path / "store" / "gold").exists()
