"""find_camera_cuts: cutdeck/camera_cuts.py as a helper job on the CPU lane, reached over MCP
(start, poll get_job, page get_result). A real helper socket and a real 6 s ffmpeg clip."""
import asyncio
import functools
import shutil
import subprocess
import threading

import pytest

from cutdeck import camera_cuts, helper
from cutdeck.ai_backend import Backend
from cutdeck.helper import Jobs, serve
from cutdeck.mcp_server import create_server

ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                            reason="ffmpeg not on PATH")


async def _with_helper(jobs, body):
    server = await serve(jobs, 0)
    try:
        return await body(Backend(server.sockets[0].getsockname()[1]))
    finally:
        server.close()
        await server.wait_closed()


@ffmpeg
def test_mcp_job_finds_the_cuts_and_pages_them(tmp_path, monkeypatch):
    video = tmp_path / "three shots.mp4"
    cmd = ["ffmpeg", "-v", "error"]
    for src in ("testsrc2", "mandelbrot", "smptehdbars"):
        cmd += ["-f", "lavfi", "-t", "2", "-i", f"{src}=size=320x180:rate=25"]
    subprocess.run(cmd + ["-filter_complex", "[0][1][2]concat=n=3:v=1:a=0", "-pix_fmt", "yuv420p", str(video)],
                   check=True)
    monkeypatch.setattr(camera_cuts, "detect_file",
                        functools.partial(camera_cuts.detect_file, cache=tmp_path / "cache"))
    jobs = Jobs(tmp_path / "jobs")

    async def body(backend):
        started = await backend.camera_cuts(str(video))
        assert started["kind"] == "camera_cuts" and started["state"] in {"running", "succeeded"}
        await asyncio.gather(*jobs.tasks)
        assert (await backend.status(started["job_id"]))["state"] == "succeeded"
        first = await backend.result(started["job_id"], limit=1)
        assert first["kind"] == "camera_cuts" and first["media_path"] == str(video)
        assert first["total_cuts"] == 2 and first["counts"] == {"cut": 2, "dissolve": 0, "fade": 0, "flash": 0}
        assert first["fps"] == pytest.approx(25, abs=0.1)
        assert first["cuts"] == [{"frame": 50, "seconds": 2.0, "kind": "cut", "start_frame": 50, "end_frame": 50}]
        assert first["next_offset"] == 1
        rest = await backend.result(started["job_id"], offset=1)
        assert [c["frame"] for c in rest["cuts"]] == [100] and rest["next_offset"] is None
        assert jobs.cpu_active is None

    asyncio.run(_with_helper(jobs, body))


@pytest.mark.parametrize("path", [None, "relative.mp4", "MISSING"])
def test_bad_path_is_refused_without_claiming_the_lane(tmp_path, path):
    path = str(tmp_path / "gone.mp4") if path == "MISSING" else path

    async def _test():
        jobs = Jobs(tmp_path / "jobs")
        with pytest.raises(ValueError, match="absolute path"):
            await jobs.dispatch({"type": "camera_cuts", "media_path": path})
        assert jobs.cpu_active is None and not jobs.jobs

    asyncio.run(_test())


def test_a_scan_holds_the_cpu_lane_and_a_failure_is_reported(tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"")
    release = threading.Event()

    def blocked(path):
        release.wait(5)
        raise RuntimeError("ffmpeg failed reading it")

    monkeypatch.setattr(camera_cuts, "detect_file", blocked)

    async def _test():
        jobs = Jobs(tmp_path / "jobs")
        first = await jobs.dispatch({"type": "camera_cuts", "media_path": str(video)})
        with pytest.raises(ValueError, match="already finding camera cuts"):
            await jobs.dispatch({"type": "camera_cuts", "media_path": str(video)})
        with pytest.raises(ValueError, match="already finding camera cuts"):
            await jobs.dispatch({"type": "plan_sync", "clips": [{"id": "a", "path": str(video), "duration_s": 5}]})
        release.set()
        await asyncio.gather(*jobs.tasks)
        job = jobs.jobs[first["job_id"]]
        assert job["state"] == "failed" and "ffmpeg failed reading it" in job["message"]
        assert jobs.cpu_active is None

    asyncio.run(_test())
    assert helper  # the module under test


def test_the_tool_is_listed():
    assert "find_camera_cuts" in Backend(1).capabilities()["tools"]
    tools = {t.name for t in asyncio.run(create_server(Backend(1)).list_tools())}
    assert "find_camera_cuts" in tools
