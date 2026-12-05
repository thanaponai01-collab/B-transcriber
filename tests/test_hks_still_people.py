"""hks_still_people: shots, face tracks, window kinds, runs; and the day_setup gate's static-person check."""
from cutdeck import hks_gates, hks_still_people as sp


def face(cx, gap=0.02, jaw=0.01):
    return {"cx": cx, "cy": 0.4, "gap": gap, "jaw": jaw}


def test_studio_shots_split_at_camera_cuts_and_keep_only_studio():
    entry = {"duration": 30.0, "cut_points": [[10.0, "camera"], [12.0, "inset"], [20.0, "camera"], [5.0, 6.0, "still"]],
             "layout": [[0, 15, "studio"], [15, 30, "clip"]]}
    # 0-10 and 10-15 (studio part of 10-20); 20-30 is a clip; trimmed by EDGE_S
    assert sp.studio_shots(entry) == [(0.2, 9.8), (10.2, 14.8)]


def test_a_still_face_listens_and_a_moving_mouth_talks():
    still = [[face(0.3, gap=0.020)], [face(0.3, gap=0.021)], [face(0.31, gap=0.020)], [face(0.3, gap=0.021)]]
    talk = [[face(0.3, gap=g)] for g in (0.0, 0.05, 0.01, 0.06)]
    never = lambda: 0
    assert sp.window_kind(still, never) == "listening"
    assert sp.window_kind(talk, never) == "talking"


def test_one_talking_face_beside_a_listener_makes_the_window_talking():
    rows = [[face(0.2, gap=0.02), face(0.7, gap=g)] for g in (0.0, 0.05, 0.01, 0.06)]
    assert sp.window_kind(rows, lambda: 0) == "talking"


def test_no_face_is_wide_when_the_quarters_hold_small_faces():
    assert sp.window_kind([[], [], []], lambda: 3) == "wide"
    assert sp.window_kind([[], [], []], lambda: 0) == "no_face"


def test_a_face_seen_in_too_few_frames_does_not_count():
    rows = [[face(0.3)], [], [], []]
    assert sp.tracks(rows) == []


def test_runs_merge_one_kind_and_drop_talking_and_short_runs():
    w = [(0, 2, "listening"), (2, 4, "listening"), (4, 6, "talking"), (6, 7, "wide"), (7, 9, "no_face")]
    assert sp.runs(w) == [[0, 4, "listening"], [7, 9, "no_face"]]


def _project(backup_clips):
    return {"sequences": [{"name": "Backup", "video_tracks": [{"clips": backup_clips}], "audio_tracks": []}]}


def _clip(src_in, src_out, media="G:/d/1. FOOTAGE/HKS x Full.mp4"):
    return {"source_in": src_in, "source_out": src_out, "media_path": media, "disabled": False}


def test_day_setup_wants_a_backup_clip_inside_a_still_person_run():
    clips = [_clip(100 + i, 101 + i) for i in range(5)]
    runs = {"hks x full.mp4": [[500.0, 504.0, "listening"]]}
    got = hks_gates.day_setup(_project(clips), runs)["items"]
    assert "no static person in Backup" in got
    got = hks_gates.day_setup(_project(clips + [_clip(501, 503)]), runs)["items"]
    assert "no static person in Backup" not in got


def test_a_no_face_run_is_not_proof_of_a_person():
    clips = [_clip(100 + i, 101 + i) for i in range(5)] + [_clip(501, 503)]
    runs = {"hks x full.mp4": [[500.0, 504.0, "no_face"]]}
    assert "no static person in Backup" in hks_gates.day_setup(_project(clips), runs)["items"]


def test_day_setup_says_when_the_finder_has_not_run():
    clips = [_clip(100 + i, 101 + i) for i in range(5)]
    assert "static-person finder not run (hks_still_people)" in hks_gates.day_setup(_project(clips), {})["items"]
    assert not any("static" in m for m in hks_gates.day_setup(_project(clips))["items"])  # no store given


def _at(clip, start):
    return {**clip, "start": start}


def test_day_setup_wants_the_static_people_first_and_enough_of_them():
    runs = {"hks x full.mp4": [[500.0, 600.0, "listening"]]}
    people = [_at(_clip(500 + i, 501 + i), i) for i in range(20)]
    inserts = [_at(_clip(100 + i, 101 + i), 20 + i) for i in range(5)]
    got = hks_gates.day_setup(_project(people + inserts), runs)["items"]
    assert not any("static" in m for m in got)
    late = [_at(c, c["start"] + 5) for c in people[10:]]
    got = hks_gates.day_setup(_project(people[:10] + [_at(c, 10 + j) for j, c in enumerate(inserts)] + late), runs)["items"]
    assert "static people not first in Backup (HKS-X117: people, then inserts)" in got
    got = hks_gates.day_setup(_project(people[:3] + inserts), runs)["items"]
    assert any(m.startswith("only 3 static people") for m in got)


def test_video_dims_caches_ffprobe_per_path(monkeypatch):
    calls = {"n": 0}

    class _Res:
        stdout = "1920,1080\n"

    def fake_run(*a, **k):
        calls["n"] += 1
        return _Res()

    sp._dims_cache.clear()
    monkeypatch.setattr(sp.subprocess, "run", fake_run)
    assert sp._video_dims("fake_clip.mp4") == (1920, 1080)
    assert sp._video_dims("fake_clip.mp4") == (1920, 1080)
    assert calls["n"] == 1
