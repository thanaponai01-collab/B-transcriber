"""Range geometry and job lifecycle for the Premiere XML wrapper."""
import asyncio
import json
from pathlib import Path
from urllib.parse import quote

import pytest

from cutdeck.contracts import CUT, KEEP, CutPlan, CutSpan, Timebase
from tests.sequence_fixture import from_fcp7_xml
from cutdeck.rough_cut import scoped_cuts
from cutdeck.sequence_timing import frame_to_ticks
from cutdeck.helper import Jobs, range_from_ticks, reference_audio_track


@pytest.fixture(autouse=True)
def _media_check_stub(monkeypatch):
    """These tests drive the job with the rough_cut child stubbed; the source-media check
    it runs first is covered in test_cutdeck_audio_extract.py."""
    from cutdeck import helper
    monkeypatch.setattr(helper, "check_reference_audio",
                        lambda *_: {"track": 0, "clip_count": 1, "files": ["clip.wav"]})


def source(ntsc=False):
    tracks = "".join(f'<track><clipitem id="v{i}"><name>angle</name><start>0</start>'
                     '<end>300</end><in>0</in><out>300</out><pproTicksIn>0</pproTicksIn>'
                     '<pproTicksOut>2540160000000</pproTicksOut></clipitem>'
                     '<locked>TRUE</locked></track>' for i in range(3))
    return ('<xmeml><sequence id="original"><uuid>old</uuid><name>Original</name><duration>300</duration>'
            f'<rate><timebase>30</timebase><ntsc>{str(ntsc).upper()}</ntsc></rate>'
            f'<media><video>{tracks}</video></media></sequence></xmeml>')


def context(ntsc=False):
    tb = Timebase(30000, 1001) if ntsc else Timebase(30, 1)
    return dict(project_id="project", sequence_id="sequence", sequence_name="Original",
                in_ticks=str(frame_to_ticks(60, tb)), out_ticks=str(frame_to_ticks(120, tb)),
                end_ticks=str(frame_to_ticks(300, tb)), ticks_per_frame=str(frame_to_ticks(1, tb)),
                audio_track=None, asr=True, sequence={
                    "ticks_per_frame": str(frame_to_ticks(1, tb)), "end_ticks": str(frame_to_ticks(300, tb)),
                    "audio_tracks": [{"enabled": True, "clips": [{
                        "path": "C:/media/clip.wav", "enabled": True, "start_ticks": "0",
                        "in_ticks": "0", "out_ticks": str(frame_to_ticks(300, tb))}]}]})


def plan():
    return CutPlan(job_id=1, media_sha256="x" * 64, timebase=Timebase(30, 1), spans=[
        CutSpan(idx=0, src_in_ms=0, src_out_ms=1000, action=KEEP),
        CutSpan(idx=1, src_in_ms=1000, src_out_ms=5000, action=CUT),
        CutSpan(idx=2, src_in_ms=5000, src_out_ms=10000, action=KEEP)])


@pytest.mark.parametrize("bounds", [(-1, 50), (40, 40), (50, 40), (0, 301)])
def test_invalid_range_refused(bounds):
    with pytest.raises(ValueError):
        scoped_cuts(plan(), Timebase(30, 1), 300, bounds)


@pytest.mark.parametrize("ntsc", [False, True])
def test_ticks_use_exact_xml_frame_rate(ntsc):
    assert range_from_ticks(from_fcp7_xml(source(ntsc)), context(ntsc)) == (60, 120)


@pytest.mark.parametrize("key,value", [("in_ticks", "1"), ("out_ticks", "0"),
                                      ("end_ticks", "0"), ("ticks_per_frame", "1")])
def test_mismatched_live_geometry_refused(key, value):
    with pytest.raises(ValueError):
        range_from_ticks(from_fcp7_xml(source()), {**context(), key: value})


def test_sequence_end_between_frames_is_accepted():
    """Issue #98: audio can run past the last whole frame, so Premiere's sequence end is off the grid."""
    tb = Timebase(30000, 1001)
    off_grid_end = str(frame_to_ticks(300, tb) + frame_to_ticks(1, tb) * 37 // 100)
    assert range_from_ticks(from_fcp7_xml(source(True)), {**context(True), "end_ticks": off_grid_end}) == (60, 120)


def test_selected_stereo_track_maps_to_first_channel_of_correct_group():
    tracks = ''.join(f'<track currentExplodedTrackIndex="{channel}" totalExplodedTrackCount="2"/>'
                     for _ in range(3) for channel in range(2))
    xml = (f'<xmeml><sequence><duration>300</duration><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
           f'<media><audio>{tracks}</audio></media></sequence></xmeml>')
    sequence = from_fcp7_xml(xml)
    assert [track.index for track in sequence.tracks] == [0, 1, 2]  # six channel tracks, three Premiere tracks
    assert reference_audio_track(sequence, {"audio_track": 1, "audio_track_count": 3}) == 1
    with pytest.raises(ValueError, match="differ"):
        reference_audio_track(sequence, {"audio_track": 1, "audio_track_count": 4})


class EmptyStdout:
    """Stands in for a child process that printed nothing."""

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


def test_job_runs_existing_cli_once_and_returns_the_cut_list(tmp_path, monkeypatch):
    calls = []

    async def subprocess_stub(*args, **kwargs):
        calls.append(args)
        Path(args[args.index("--cuts-json") + 1]).write_text(json.dumps(
            {"cuts_frames": [[70, 80]], "ticks_per_frame": "1", "sequence_duration_frames": 300,
             "report": {"cuts_applied": 1, "removed_frames": 10, "reasons": []}}), encoding="utf-8")

        class Process:
            stdout = EmptyStdout()

            async def wait(self):
                return 0
        return Process()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", subprocess_stub)

    async def scenario():
        jobs = Jobs(tmp_path)
        job = await jobs.dispatch({"type": "prepare", **context()})
        request = {"type": "start", "job_id": job["job_id"]}
        assert (await jobs.dispatch(request))["state"] == "running"
        assert (await jobs.dispatch(request))["state"] == "running"
        with pytest.raises(ValueError, match="already"):
            await jobs.dispatch({"type": "prepare", **context()})
        await asyncio.gather(*jobs.tasks)
        result = await jobs.dispatch({"type": "status", "job_id": job["job_id"]})
        assert result["state"] == "ready"
        assert result["cuts"]["cuts_frames"] == [[70, 80]]
        assert "--out" not in calls[0]
        assert len(calls) == 1
        assert "--asr" in calls[0] and "cutdeck.rough_cut" in calls[0]
        assert result["cuts"]["source_sequence"] == context()["sequence"]
        assert calls[0][calls[0].index("--range-start-frame") + 1] == "60"
        assert calls[0][calls[0].index("--range-end-frame") + 1] == "120"
    asyncio.run(scenario())


def test_worker_failure_releases_single_job_slot(tmp_path, monkeypatch):
    async def fail(*args, **kwargs):
        raise OSError("worker unavailable")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fail)

    async def scenario():
        jobs = Jobs(tmp_path)
        job = await jobs.dispatch({"type": "prepare", **context()})
        await jobs.dispatch({"type": "start", "job_id": job["job_id"]})
        await asyncio.gather(*jobs.tasks)
        result = await jobs.dispatch({"type": "status", "job_id": job["job_id"]})
        assert result["state"] == "failed"
        assert "worker unavailable" in result["message"]
        assert jobs.active is None
    asyncio.run(scenario())


# --- sources with real media paths ----------------------------------------------

def _pathurl(abs_path) -> str:
    """The ``file://localhost/`` URL Premiere writes: drive colon percent-encoded, slashes kept."""
    return "file://localhost/" + quote(str(abs_path).replace("\\", "/").lstrip("/"), safe="/")


def source_with_audio(media_path, name="Original"):
    """Same shape as source(), plus one audio clip naming a real media file."""
    return ('<xmeml><sequence id="original"><uuid>old</uuid>'
            f'<name>{name}</name><duration>300</duration>'
            '<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
            '<media><video><track><clipitem id="v0"><name>angle</name><start>0</start>'
            '<end>300</end><in>0</in><out>300</out></clipitem><locked>TRUE</locked></track>'
            '</video><audio><track><clipitem id="a0"><name>dialogue</name>'
            '<start>0</start><end>300</end><in>0</in><out>300</out>'
            f'<file id="f0"><pathurl>{_pathurl(media_path)}</pathurl></file>'
            '</clipitem></track></audio></media></sequence></xmeml>')


# --- refusals before the expensive part (issue #28) ------------------------------

def test_start_refusal_fails_the_job_instead_of_leaving_it_prepared(tmp_path):
    async def scenario():
        jobs = Jobs(tmp_path)
        job = await jobs.dispatch({"type": "prepare", **{**context(), "in_ticks": "1"}})
        request = {"type": "start", "job_id": job["job_id"]}
        started = await jobs.dispatch(request)
        assert started["state"] == "failed"
        assert started["message"].startswith("Cannot start: in_ticks is not aligned")
        assert (await jobs.dispatch(request))["state"] == "failed"  # never retried
        assert jobs.active is None and not jobs.tasks
    asyncio.run(scenario())


def test_reference_label_uses_premiere_track_numbers():
    from cutdeck.helper import reference_label
    checked = {"track": 1, "files": [r"D:\shoot\lav.wav", r"D:\shoot\lav2.wav"]}
    assert reference_label(checked) == "A2 (lav.wav +1 more)"
    assert reference_label({**checked, "files": [r"D:\shoot\lav.wav"]}) == "A2 (lav.wav)"


def test_failure_detail_is_the_exception_line_not_the_stack(tmp_path):
    from cutdeck.helper import failure_detail
    log = tmp_path / "process.log"
    log.write_text("PROGRESS:5:Extracting audio\nTraceback (most recent call last):\n"
                   '  File "x.py", line 1, in <module>\n    boom()\n'
                   "RuntimeError: ffmpeg failed extracting D:\a.mov\n\n", encoding="utf-8")
    assert failure_detail(str(log)) == "RuntimeError: ffmpeg failed extracting D:\a.mov"
    assert failure_detail(str(tmp_path / "absent.log")) is None
