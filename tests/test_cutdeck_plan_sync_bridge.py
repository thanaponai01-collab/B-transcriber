"""cutdeck.helper `plan_sync`: native Sync's matching job (docs/archive/HANDOFF_CUTDECK_NATIVE_SYNC.md
step 2A). The helper matches clips by audio; the panel places them. Audio is served by the
synthetic Shoot of test_cutdeck_sync_plan.py, so no ffmpeg or real media is needed."""

import asyncio
from pathlib import Path
import threading

import pytest

from cutdeck import helper
from cutdeck.helper import VERSION, Jobs
from tests.test_cutdeck_sync_plan import Shoot


def _media(folder, *names):
    paths = []
    for name in names:
        path = folder / name
        path.write_bytes(b"")
        paths.append(str(path))
    return paths


def _one_clip(path):
    return {"type": "plan_sync", "clips": [{"id": "a", "path": path, "duration_s": 5}]}


@pytest.mark.parametrize("clips, message", [
    (None, "non-empty list"),
    ([], "non-empty list"),
    ([{"id": "a", "path": "relative.mp4", "duration_s": 5}], "absolute path"),
    ([{"id": "a", "path": "MISSING", "duration_s": 5}], "absolute path"),
    ([{"id": "", "path": "A", "duration_s": 5}], "unique"),
    ([{"id": "a", "path": "A", "duration_s": 5}, {"id": "a", "path": "A", "duration_s": 5}], "unique"),
    ([{"id": "a", "path": "A", "duration_s": 0}], "positive"),
    ([{"id": "a", "path": "A", "duration_s": "5"}], "positive"),
    ([{"id": "a", "path": "A", "duration_s": True}], "positive"),
])
def test_bad_request_is_refused_without_claiming_the_slot(tmp_path, clips, message):
    (a,) = _media(tmp_path, "A.mp4")
    for clip in clips or []:
        clip["path"] = {"A": a, "MISSING": str(tmp_path / "gone.mp4")}.get(clip["path"], clip["path"])

    async def _test():
        jobs = Jobs(tmp_path / "jobs")
        with pytest.raises(ValueError, match=message):
            await jobs.dispatch({"type": "plan_sync", "clips": clips})
        assert jobs.active is None and not jobs.jobs

    asyncio.run(_test())


def test_sync_holds_the_cpu_lane_not_the_gpu_lane(tmp_path, monkeypatch):
    """Matching is CPU work: a second sync waits, a rough cut does not (arch-design-helper-v2 move 2)."""
    (a,) = _media(tmp_path, "A.mp4")
    release = threading.Event()

    def blocked_loader(*_):
        release.wait(5)
        raise RuntimeError("no audio stream")

    monkeypatch.setattr(helper, "_load_audio", blocked_loader)

    async def _test():
        jobs = Jobs(tmp_path / "jobs")
        first = await jobs.dispatch(_one_clip(a))
        with pytest.raises(ValueError, match="already matching a sync"):
            await jobs.dispatch(_one_clip(a))
        with pytest.raises(ValueError, match="processing a job"):
            await jobs.dispatch({"type": "restart"})
        assert jobs.active is None and jobs.cpu_active == first["job_id"]
        # The GPU lane is free: a rough cut job can be prepared beside the running sync.
        with pytest.raises(ValueError, match="identity"):
            await jobs.dispatch({"type": "prepare"})  # refused for its own reasons, not the lane
        release.set()
        await asyncio.gather(*jobs.tasks)
        # An unreadable clip is a finding in the plan, not a failed job.
        assert jobs.jobs[first["job_id"]]["state"] == "ready"
        assert jobs.jobs[first["job_id"]]["plan"]["placements"][0]["status"] == "no_audio"
        second = await jobs.dispatch(_one_clip(a))
        await asyncio.gather(*jobs.tasks)
        assert jobs.jobs[second["job_id"]]["state"] == "ready"

    asyncio.run(_test())


def test_version_bump_is_shared_with_the_panel(tmp_path):
    """A panel that sends plan_sync to an old helper must be refused at hello, not mid-job."""
    workflow = (Path(__file__).parent.parent / "uxp" / "cutdeck" / "workflow.js").read_text(encoding="utf-8")
    assert int(VERSION.rsplit("-", 1)[1]) >= 2  # plan_sync arrived in -2
    assert f'const VERSION = "{VERSION}";' in workflow

    async def _test():
        with pytest.raises(ValueError, match="version mismatch"):
            await Jobs(tmp_path).dispatch({"type": "hello", "version": "cutdeck-xml-1"})

    asyncio.run(_test())
