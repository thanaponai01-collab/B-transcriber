"""cutdeck/camera_cuts.py — hard camera cuts in any footage file, for every project.

Synthetic clips made by ffmpeg with cuts at known frames: hard cuts are found to the frame,
dissolves and fades through black near their middle; a punch-in, an overlay, a pan and a lighting
change are not cuts. HKS-only rules (news-clip layout, insets, stills) stay in
cutdeck/hks_cutpoints.py and its tests.

Run: python -m pytest tests/test_camera_cuts.py -v
"""
import json
import shutil
import subprocess

import pytest

from cutdeck import camera_cuts

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                reason="ffmpeg not on PATH")

SIZE, RATE = "320x180", 25
SOURCES = [f"testsrc2=size={SIZE}:rate={RATE}", f"mandelbrot=size={SIZE}:rate={RATE}",
           f"smptehdbars=size={SIZE}:rate={RATE}"]


def _make(path, filter_complex: str, sources=SOURCES, seconds: float = 2.0):
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for s in sources:
        cmd += ["-f", "lavfi", "-t", str(seconds), "-i", s]
    subprocess.run(cmd + ["-filter_complex", filter_complex, "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_hard_cuts_are_found_on_their_first_frame(tmp_path):
    video = _make(tmp_path / "cuts.mp4", "[0][1][2]concat=n=3:v=1:a=0")
    cuts = camera_cuts.detect_file(video, tmp_path / "cache")
    assert cuts.fps == pytest.approx(RATE, abs=0.1)
    assert cuts.frames == [2 * RATE, 4 * RATE]
    assert cuts.seconds == [2.0, 4.0]
    assert [c.kind for c in cuts.cuts] == ["cut", "cut"]
    assert all(c.start == c.end == c.frame for c in cuts.cuts)


@pytest.mark.parametrize("transition, kind", [("fade", "dissolve"), ("fadeblack", "fade"), ("fadewhite", "flash")])
def test_a_dissolve_or_fade_is_found_inside_the_transition(tmp_path, transition, kind):
    # A one-second xfade at 0.5 s. Measured on the decoded clip, the picture changes over frames
    # 13 to 40 (ffmpeg's fadeblack and fadewhite are lopsided: black or white on frames 17 to 22).
    video = _make(tmp_path / f"{transition}.mp4",
                  f"[0][1]xfade=transition={transition}:duration=1:offset=0.5", SOURCES[:2])
    (cut,) = camera_cuts.detect_file(video, tmp_path / "cache").cuts
    assert cut.kind == kind
    # The span is the window the change was judged on, so it may overreach by up to 0.3 s.
    assert 13 <= cut.frame <= 40 and 13 - 8 <= cut.start <= cut.frame <= cut.end <= 40 + 8


def test_a_hard_cut_to_black_is_one_change_not_also_a_fade(tmp_path):
    # Hard cut into 0.4 s of black at frame 50, hard cut out of it at frame 60.
    video = _make(tmp_path / "black.mp4", "[1]trim=end_frame=10[k];[0][k][2]concat=n=3:v=1:a=0",
                  [SOURCES[1], f"color=black:size={SIZE}:rate={RATE}", SOURCES[0]])
    cuts = camera_cuts.detect_file(video, tmp_path / "cache").cuts
    assert [(c.kind, c.frame) for c in cuts] == [("cut", 50), ("cut", 60)]


def test_a_blink_to_black_on_one_shot_is_not_a_change(tmp_path):
    # A logo card blinks to black for 0.2 s and comes back: the same picture either side.
    video = _make(tmp_path / "blink.mp4", "[0]trim=end_frame=1,loop=loop=49:size=1,"
                  "drawbox=color=black:t=fill:enable='between(n,24,28)'", SOURCES[1:2])
    assert camera_cuts.detect_file(video, tmp_path / "cache").cuts == []


def test_a_strobe_on_one_shot_is_not_a_cut(tmp_path):
    # Photographers' flashes: three frames go near white, the shot is the same either side.
    video = _make(tmp_path / "strobe.mp4",
                  "[0]eq=brightness='if(between(n,24,26),0.8,0)':eval=frame", SOURCES[1:2])
    assert camera_cuts.detect_file(video, tmp_path / "cache").cuts == []


def test_a_pan_and_a_lighting_change_are_not_cuts(tmp_path):
    pan = _make(tmp_path / "pan.mp4", "[0]crop=320:180:x='n*6':y=0", [f"mandelbrot=size=640x180:rate={RATE}"])
    assert camera_cuts.detect_file(pan, tmp_path / "cache").cuts == []
    # One frozen frame while the light comes up strongly (the same shot, lit brighter).
    light = _make(tmp_path / "light.mp4", "[0]trim=end_frame=1,loop=loop=49:size=1,"
                  "eq=brightness='-0.3+0.3*t':eval=frame", SOURCES[1:2])
    assert camera_cuts.detect_file(light, tmp_path / "cache").cuts == []


def _per_frame_scan(video):
    """The scan loop before batching (one frame at a time), as the reference for the cache bytes."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-an", "-fps_mode", "passthrough",
                          "-vf", "scale=320:180:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    blocks = camera_cuts._blocks
    diffs, pair_at, thumbs, pairs = [], [], b"", b""
    prev = prev_g = None
    prev_frac = 1.0
    for frame in np.frombuffer(raw, np.uint8).reshape(-1, 180, 320, 3):
        g = blocks(frame.mean(axis=2), camera_cuts.THUMB)
        thumbs += np.round(g).astype(np.uint8).tobytes()
        if prev is None:
            diffs.append(0.0)
        else:
            diffs.append(float(np.abs(frame.astype(np.int16) - prev).mean()))
            frac = float((np.abs(g - prev_g) > camera_cuts.LOOSE_DELTA).mean())
            if frac >= camera_cuts.LOOSE_FRAC and frac >= camera_cuts.LOOSE_RATIO * prev_frac:
                pair_at.append(len(diffs) - 1)
                pairs += np.round(blocks(prev, camera_cuts.PAIR)).astype(np.uint8).tobytes()
                pairs += np.round(blocks(frame, camera_cuts.PAIR)).astype(np.uint8).tobytes()
            prev_frac = frac
        prev, prev_g = frame.astype(np.int16), g
    return np.array(diffs, np.float32), np.array(pair_at, np.int64), thumbs, pairs


@pytest.mark.parametrize("batch", [1, 7, camera_cuts.SCAN_BATCH])
def test_the_batched_scan_writes_the_per_frame_scans_bytes(tmp_path, monkeypatch, batch):
    # Hard cuts, a dissolve and a fade, so pairs are kept; 7 does not divide the 150 frames, so a
    # batch boundary falls inside a transition and the last batch is short.
    import numpy as np
    video = _make(tmp_path / "mix.mp4", "[0][1]xfade=transition=fade:duration=1:offset=1.5[x];"
                                        "[x][2]xfade=transition=fadeblack:duration=1:offset=2.5[y];"
                                        "[y][3]concat=n=2:v=1:a=0", SOURCES + SOURCES[:1])
    monkeypatch.setattr(camera_cuts, "SCAN_BATCH", batch)
    sc = camera_cuts.scan(video, tmp_path / "cache")
    diff, pair_at, thumbs, pairs = _per_frame_scan(video)
    assert len(pair_at) > 0
    assert sc.diff.tobytes() == diff.tobytes()
    assert sc.pair_at.tolist() == pair_at.tolist()
    assert sc.thumbs.tobytes() == thumbs
    assert sc.pairs.tobytes() == pairs


def test_a_punch_in_is_not_a_cut(tmp_path):
    # A punch-in at frame 25: the whole frame changes at once, so only same_shot rules it out.
    punch = _make(tmp_path / "punch.mp4",
                  "[0]setsar=1,split[a][b];[b]crop=iw/1.6:ih/1.6,scale=320:180,setsar=1[z];"
                  "[a]trim=end_frame=25[a1];[z]trim=start_frame=25,setpts=PTS-STARTPTS[z1];"
                  "[a1][z1]concat=n=2:v=1:a=0", SOURCES[1:2])
    sc = camera_cuts.scan(punch, tmp_path / "cache")
    assert [i for i, m in camera_cuts.candidates(sc.thumbs) if m.mean() >= camera_cuts.FULL_FRAME] == [25]
    assert camera_cuts.detect_file(punch, tmp_path / "cache").cuts == []


def test_an_overlay_over_part_of_the_frame_is_not_a_cut(tmp_path):
    # A box (a name strap, a sponsor bug) pops on at frame 25 over a quarter of the frame.
    video = _make(tmp_path / "overlay.mp4",
                  "[0]drawbox=x=0:y=90:w=320:h=45:color=white:t=fill:enable='gte(n,25)'", SOURCES[1:2])
    sc = camera_cuts.scan(video, tmp_path / "cache")
    assert [i for i, _ in camera_cuts.candidates(sc.thumbs)] == [25]
    assert camera_cuts.detect_file(video, tmp_path / "cache").cuts == []


def test_cli_prints_json(tmp_path, capsys):
    video = _make(tmp_path / "cuts.mp4", "[0][1][2]concat=n=3:v=1:a=0")
    camera_cuts.main([str(video), "--cache", str(tmp_path / "cache")])
    out = json.loads(capsys.readouterr().out)
    assert out["fps"] == pytest.approx(RATE, abs=0.1)
    assert out["cuts"] == [{"frame": 50, "seconds": 2.0, "kind": "cut", "start_frame": 50, "end_frame": 50},
                           {"frame": 100, "seconds": 4.0, "kind": "cut", "start_frame": 100, "end_frame": 100}]
