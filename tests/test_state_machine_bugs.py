"""State-machine bugs found in docs/state-machines.md, fixed 2026-11-09. Each test failed on
the code before its fix for the reason in its docstring."""

import asyncio

import pytest

from cutdeck.helper import Jobs


def test_helper_refuses_new_job_once_it_agreed_to_restart(tmp_path, monkeypatch):
    """`restart` is refused while a job runs, so restarting and an active job must never coexist.
    But nothing re-checks `restarting` when a job is created: a submit that lands after the restart
    reply is launched, then cancelled when the helper exits ("Helper stopped during processing")."""
    media = tmp_path / "a.wav"
    media.write_bytes(b"RIFF")

    async def idle(self, job):
        await asyncio.sleep(10)
    monkeypatch.setattr(Jobs, "_run_transcribe", idle)

    async def body():
        jobs = Jobs(tmp_path / "jobs")
        assert (await jobs.dispatch({"type": "restart"})) == {"restarting": True}
        try:
            with pytest.raises(ValueError, match="restarting"):
                await jobs.dispatch({"type": "submit_transcribe", "media_path": str(media)})
        finally:
            for task in jobs.tasks:
                task.cancel()
        assert not (jobs.restarting and jobs.active), "restarting with a job running"

    asyncio.run(body())

