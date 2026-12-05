"""Resident idle-evicting GPU worker for CutDeck `rough_cut` and `transcribe` jobs.

Keeps ``torch``, ``faster_whisper``, and ``silero`` imported once across back-to-back jobs,
forwards ``PROGRESS:<pct>:<stage>`` lines in real time over a dedicated stdout fd, and
evicts CUDA cache (``torch.cuda.empty_cache()``) after an idle timeout so Premiere gets
all 8 GB VRAM back.
"""
from __future__ import annotations

import argparse
import asyncio
import gc
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable


def parse_progress(line: str) -> dict | None:
    """Read a ``PROGRESS:<pct>:<stage>`` line written by rough_cut, else None."""
    if not line.startswith("PROGRESS:"):
        return None
    _, _, rest = line.partition(":")
    pct_text, _, stage = rest.partition(":")
    try:
        pct = max(0, min(100, int(pct_text.strip())))
    except ValueError:
        return None
    stage = stage.strip()
    return {"pct": pct, "stage": stage} if stage else None


def evict_vram() -> bool:
    """Release Python garbage and any cached CUDA allocations if torch was loaded."""
    gc.collect()
    torch_mod = sys.modules.get("torch")
    if torch_mod is not None:
        try:
            if torch_mod.cuda.is_available():
                torch_mod.cuda.empty_cache()
                if hasattr(torch_mod.cuda, "ipc_collect"):
                    torch_mod.cuda.ipc_collect()
                return True
        except Exception:
            pass
    return False


class _JobLogStream:
    """Line-buffered stream writing job stdout/stderr to a log file and forwarding progress."""

    def __init__(self, log_fp, emit: Callable[[dict], None]):
        self._fp = log_fp
        self._emit = emit
        self._buf = ""
        self._lock = threading.Lock()
        self.encoding = "utf-8"

    def write(self, data: str) -> int:
        if not data:
            return 0
        raw = data.encode("utf-8", errors="replace")
        with self._lock:
            self._fp.write(raw)
            self._fp.flush()
            self._buf += data
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                progress = parse_progress(line.rstrip("\r"))
                if progress is not None:
                    self._emit({"event": "progress", **progress})
        return len(data)

    def flush(self) -> None:
        with self._lock:
            if self._buf:
                progress = parse_progress(self._buf.rstrip("\r"))
                if progress is not None:
                    self._emit({"event": "progress", **progress})
                self._buf = ""
            self._fp.flush()

    def isatty(self) -> bool:
        return False


def _run_job_in_process(req: dict, emit: Callable[[dict], None]) -> tuple[int, str | None]:
    op = req.get("op")
    log_path = Path(req["log_path"])
    log_path.parent.mkdir(parents=True, exist_ok=True)

    old_out, old_err = sys.stdout, sys.stderr
    with open(log_path, "wb") as log_fp:
        stream = _JobLogStream(log_fp, emit)
        sys.stdout = stream
        sys.stderr = stream
        try:
            if op == "rough_cut":
                from cutdeck import rough_cut
                rc = rough_cut.main(list(req["argv"]))
                return (int(rc) if isinstance(rc, int) else 0), None
            if op == "transcribe":
                from cutdeck import ai_worker
                ai_worker.run(Path(req["folder"]))
                return 0, None
            return 2, f"unknown gpu_worker op {op!r}"
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
            return code, (f"exited with code {code}" if code else None)
        except Exception as exc:
            import traceback
            traceback.print_exc(file=stream)
            return 1, str(exc)
        finally:
            stream.flush()
            sys.stdout = old_out
            sys.stderr = old_err


def worker_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Resident idle-evicting CutDeck GPU worker")
    parser.add_argument("--idle-sec", type=float,
                        default=float(os.environ.get("CUTDECK_GPU_IDLE_SEC", "60")))
    args = parser.parse_args(argv)

    # Isolate the JSON protocol stream on a duplicated stdout fd so third-party C/CUDA
    # stdout/stderr never corrupt protocol lines.
    proto_fd = os.dup(1)
    proto_out = os.fdopen(proto_fd, "w", encoding="utf-8", buffering=1)
    devnull_fd = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull_fd, 1)
        os.dup2(devnull_fd, 2)
    finally:
        os.close(devnull_fd)

    proto_lock = threading.Lock()
    state_lock = threading.Lock()
    evictions = 0
    idle_timer: threading.Timer | None = None

    def emit(payload: dict) -> None:
        line = json.dumps(payload, ensure_ascii=False)
        with proto_lock:
            proto_out.write(line + "\n")
            proto_out.flush()

    def cancel_timer() -> None:
        nonlocal idle_timer
        with state_lock:
            if idle_timer is not None:
                idle_timer.cancel()
                idle_timer = None

    def schedule_eviction() -> None:
        nonlocal idle_timer
        if args.idle_sec <= 0:
            return
        with state_lock:
            if idle_timer is not None:
                idle_timer.cancel()
            idle_timer = threading.Timer(args.idle_sec, do_evict)
            idle_timer.daemon = True
            idle_timer.start()

    def do_evict() -> bool:
        nonlocal evictions
        with state_lock:
            evictions += 1
        return evict_vram()

    try:
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                emit({"event": "done", "ok": False, "returncode": 2, "error": f"bad json: {exc}"})
                continue
            op = req.get("op")
            if op == "ping":
                with state_lock:
                    ev_count = evictions
                emit({"event": "done", "ok": True, "pid": os.getpid(), "evictions": ev_count})
            elif op == "evict":
                cuda_evicted = do_evict()
                with state_lock:
                    ev_count = evictions
                emit({"event": "done", "ok": True, "evicted": True, "cuda_evicted": cuda_evicted, "evictions": ev_count})
            elif op == "shutdown":
                cancel_timer()
                do_evict()
                emit({"event": "done", "ok": True, "shutdown": True})
                break
            elif op in ("rough_cut", "transcribe"):
                cancel_timer()
                rc, err = _run_job_in_process(req, emit)
                emit({"event": "done", "ok": rc == 0, "returncode": rc, "error": err})
                schedule_eviction()
            else:
                emit({"event": "done", "ok": False, "returncode": 2, "error": f"unknown op {op!r}"})
    finally:
        cancel_timer()
        proto_out.close()
    return 0


class ResidentGpuWorker:
    """Async client managing one long-lived ``cutdeck.gpu_worker`` subprocess."""

    def __init__(self, root: Path, *, idle_sec: float | None = None):
        self.root = root
        self.idle_sec = idle_sec
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

    async def _ensure_started(self) -> asyncio.subprocess.Process:
        if self._proc is not None and self._proc.returncode is None:
            return self._proc
        args = [sys.executable, "-u", "-m", "cutdeck.gpu_worker"]
        if self.idle_sec is not None:
            args += ["--idle-sec", str(self.idle_sec)]
        env = {
            **os.environ,
            "PYTHONIOENCODING": "utf-8",
            "OPENBLAS_NUM_THREADS": os.environ.get("CUTDECK_WORKER_BLAS_THREADS", "4"),
        }
        self._proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=self.root,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=1 << 20,
            **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}),
        )
        return self._proc

    async def run_job(self, req: dict, on_progress: Callable[[dict], None] | None = None) -> dict:
        async with self._lock:
            proc = await self._ensure_started()
            assert proc.stdin is not None and proc.stdout is not None
            try:
                proc.stdin.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
                await proc.stdin.drain()
                while True:
                    raw = await proc.stdout.readline()
                    if not raw:
                        raise RuntimeError("Resident GPU worker exited unexpectedly")
                    msg = json.loads(raw.decode("utf-8", errors="replace"))
                    ev = msg.get("event")
                    if ev == "progress":
                        if on_progress is not None:
                            on_progress({"pct": msg["pct"], "stage": msg["stage"]})
                    elif ev == "done":
                        return msg
            except Exception:
                await self.kill()
                raise

    async def kill(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()

    async def stop(self) -> None:
        proc = self._proc
        if proc is None or proc.returncode is not None:
            self._proc = None
            return
        try:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(b'{"op":"shutdown"}\n')
            await proc.stdin.drain()
            await asyncio.wait_for(proc.wait(), timeout=5.0)
        except Exception:
            await self.kill()
        finally:
            self._proc = None


if __name__ == "__main__":
    raise SystemExit(worker_main())
