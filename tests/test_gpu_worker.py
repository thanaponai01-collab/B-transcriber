"""Tests for ResidentGpuWorker and cutdeck.gpu_worker."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from cutdeck import gpu_worker, helper
from cutdeck.gpu_worker import ResidentGpuWorker, _run_job_in_process, parse_progress


ROOT = Path(__file__).resolve().parent.parent


def test_parse_progress():
    assert parse_progress("PROGRESS:42:Detecting speech") == {"pct": 42, "stage": "Detecting speech"}
    assert parse_progress("PROGRESS:120:Done") == {"pct": 100, "stage": "Done"}
    assert parse_progress("plain output") is None


def test_run_job_in_process_forwards_progress_and_writes_log(tmp_path, monkeypatch):
    from cutdeck import rough_cut

    seen = []

    def fake_main(argv):
        print("PROGRESS:50:Transcribing speech", flush=True)
        print("plain log line", flush=True)
        return 0

    monkeypatch.setattr(rough_cut, "main", fake_main)
    log_path = tmp_path / "job.log"
    rc, err = _run_job_in_process(
        {"op": "rough_cut", "argv": ["seq.json", "--cuts-json", "cuts.json"], "log_path": str(log_path)},
        seen.append,
    )
    assert rc == 0 and err is None
    assert seen == [{"event": "progress", "pct": 50, "stage": "Transcribing speech"}]
    text = log_path.read_text(encoding="utf-8")
    assert "PROGRESS:50:Transcribing speech" in text
    assert "plain log line" in text


def test_resident_gpu_worker_lifecycle_idle_evict_and_respawn(tmp_path):
    log_path = tmp_path / "job.log"

    async def _drive():
        worker = ResidentGpuWorker(ROOT, idle_sec=0.15)
        try:
            r1 = await worker.run_job({"op": "ping"})
            assert r1["ok"] is True
            pid1 = r1["pid"]

            # Trigger a job inside the resident process (missing file returns code != 0,
            # writes traceback to log_path, and schedules the idle VRAM eviction timer).
            res = await worker.run_job(
                {
                    "op": "rough_cut",
                    "argv": [str(tmp_path / "missing.json"), "--dry-run"],
                    "log_path": str(log_path),
                }
            )
            assert res["ok"] is False and res["returncode"] != 0
            assert log_path.exists() and log_path.stat().st_size > 0

            # Same worker PID stays alive across jobs.
            r2 = await worker.run_job({"op": "ping"})
            assert r2["pid"] == pid1

            # Wait past idle_sec (0.15 s) and confirm idle eviction fired.
            await asyncio.sleep(0.35)
            r3 = await worker.run_job({"op": "ping"})
            assert r3["pid"] == pid1
            assert r3["evictions"] >= 1

            # Explicit evict works.
            r4 = await worker.run_job({"op": "evict"})
            assert r4["ok"] is True and r4["evicted"] is True

            # Respawn cleanly if worker dies.
            await worker.kill()
            r5 = await worker.run_job({"op": "ping"})
            assert r5["ok"] is True
            assert r5["pid"] != pid1
        finally:
            await worker.stop()

    asyncio.run(_drive())


def test_helper_respects_no_resident_gpu_env(monkeypatch):
    monkeypatch.delenv("CUTDECK_NO_RESIDENT_GPU", raising=False)
    assert helper._use_resident_gpu() is True
    monkeypatch.setenv("CUTDECK_NO_RESIDENT_GPU", "1")
    assert helper._use_resident_gpu() is False
