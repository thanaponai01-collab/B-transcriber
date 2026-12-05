"""Local job service for CutDeck's processing tools: the one job owner, and the hub between
its clients and Premiere (docs/archive/arch-design-helper-v2.md).

The UXP panel and scripts (`pp.py`, `cutdeck.ai_backend`) are all clients of this
socket, so there is one job_id space. GPU jobs (rough cut, transcribe) run one at a time;
Sync matching runs in its own CPU lane beside them.
Jobs survive panel disconnection and a helper restart (each job's job.json in output/premiere).
The client cannot choose commands. Panel jobs receive a unique job folder; the
The `submit_*` verbs take local input files but only ever write inside the job folder.

Protocol: a request may carry an `id`, echoed on its reply; requests on one connection are
answered as they finish, not in order. `watch` pushes {"event": "job"} updates for one job.
The panel registers as the Premiere driver; `premiere` requests from any client are forwarded
to it as {"call": ...} messages from a fixed command list, and its `driver_reply` answers them.
"""
from __future__ import annotations

import asyncio
import contextvars
from datetime import datetime
import json
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

from cutdeck.commands.core import command_entries, unknown_command
from cutdeck.commands.rough_cut import DEFAULT_PRESET, check_preset, presets
from cutdeck.driver_commands import COMMANDS, MAX_MARKERS, PANEL_COMMANDS, prune_frames  # noqa: F401 (MAX_MARKERS: tests)
from cutdeck import actions, compiled_routes, crash_capture, frame_bounds, native_bridge, program_frame, prproj_slice, sequence_model, text_box
from cutdeck.gpu_worker import ResidentGpuWorker, parse_progress
from cutdeck.helper_protocol import PORT, VERSION
from cutdeck.sequence_model import Sequence, check_reference_audio
from cutdeck.sequence_timing import PPRO_TICKS_PER_SECOND, SequenceRefusal

# One JSON line per event in the jobs folder: a "start" before a Premiere command runs, an "end"
# (ok, result or error) after. A start with no end is a command that never finished.
COMMAND_LOG = "premiere_commands.jsonl"
# Longest wait in line for the panel: ~2x the longest panel call logged 2026-11-25..12-01 (cut_copy
# 32.6 s of 9,944; p99 3 s), so a call stuck in the panel fails the callers behind it within a minute.
LINE_WAIT_S = 60
COMMAND_LOG_MAX = 10 * 2**20  # past this, the log moves to premiere_commands.jsonl.1 and starts again
JOB_MAX_AGE_S = 30 * 24 * 3600  # job folders untouched this long are deleted when a helper starts
# The `caller` a `premiere` request named (helper_protocol.caller). A context variable, so the panel
# commands a helper command runs on the way are logged under the same caller.
CALLER = contextvars.ContextVar("caller", default=None)
# The call id of the helper command running, so each call it makes is logged with its `parent`
# (tools/helper_log.py splits a composite's time into its children by this).
PARENT = contextvars.ContextVar("parent", default=None)
# The panel polls hks_status every 30 s (no caller, args {}): 40% of the log's calls, nearly all
# answering the same. A poll's lines (its panel calls too) are held here and written only when its
# answer differs from the last poll's, or it failed (user's choice, 2026-11-29).
POLL_LINES = contextvars.ContextVar("poll_lines", default=None)

ROOT = Path(__file__).resolve().parent.parent
MAX_MESSAGE = 1 << 24  # 16 MiB: Backend's limit too; a JSON sequence read can pass 64 KB
TERMINAL_STATES = frozenset({"ready", "no_cuts", "failed", "interrupted"})
RESTARTING = "CutDeck helper is restarting; try again in a moment"
# Helper commands that never reach the panel, named in the no-panel refusal so an agent knows what it
# can still do (save, look) while the panel is gone. tests/test_cutdeck_helper_v2.py runs each with none.
PANEL_FREE = (
    "menu_command with focus null",
    "list_menu",
    "list_key_commands",
    "screenshot",
    "native_list_commands",
    "native_command with focus null",
    "native_mixer",
    "native_lumetri",
    "native_transport",
)
_FOCUS_INVALIDATING_COMMANDS = frozenset({
    "create_sequence",
    "duplicate_sequence",
    "remove_sequences",
    "remove_rough_cuts",
    "dialog",
    "set_speed",
    "paste_attributes",
    "edit_text",
    "srt_subtitles",
    "set_transition_setting",
})


_REAL_SUBPROC_EXEC = asyncio.create_subprocess_exec


def _use_resident_gpu() -> bool:
    return (
        os.environ.get("CUTDECK_NO_RESIDENT_GPU") != "1"
        and asyncio.create_subprocess_exec is _REAL_SUBPROC_EXEC
    )


_PROGRESS_LINE = re.compile(r"PROGRESS:(\d{1,3}):(.+)")


def parse_progress(line: str) -> dict | None:
    """Read a `PROGRESS:<pct>:<stage>` line written by rough_cut, else None."""
    match = _PROGRESS_LINE.fullmatch(line.strip())
    if match is None:
        return None
    return {"pct": min(int(match.group(1)), 100), "stage": match.group(2).strip()}


def reference_audio_track(sequence: Sequence, request: dict) -> int | None:
    """The Premiere audio track the panel chose, checked against the sequence that will be analysed."""
    selected = request.get("audio_track")
    if selected is None:
        return None  # Preserve the working command's default exactly.
    if len(sequence.tracks) != request.get("audio_track_count") or not 0 <= selected < len(sequence.tracks):
        raise ValueError("Export audio tracks differ from the timeline; refresh and try again")
    return selected


def reference_label(checked: dict) -> str:
    """What the status line says is being analyzed, in Premiere's own track names."""
    files = checked["files"]
    more = f" +{len(files) - 1} more" if len(files) > 1 else ""
    return f"A{checked['track'] + 1} ({Path(files[0]).name}{more})"


_LOG_NOISE = re.compile(r"PROGRESS:|Traceback \(most recent call last\)|\s")


def failure_detail(log_path: str) -> str | None:
    """The last meaningful line of a child's log: the exception or refusal, not a stack frame."""
    try:
        lines = Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines[-200:]):
        if line.strip() and not _LOG_NOISE.match(line):
            return line.strip()[:300]
    return None


def range_from_ticks(sequence: Sequence, request: dict) -> tuple[int, int]:
    """Validate live sequence geometry against the analysed sequence using exact integers."""
    tick_num = sequence.ticks_per_frame

    def frame(key, on_grid=True):
        value = request.get(key)
        if not isinstance(value, str) or not value.isdigit() or len(value) > 24:
            raise ValueError(f"Missing or invalid {key}; refresh the timeline range")
        result, remainder = divmod(int(value), tick_num)
        if remainder and on_grid:
            raise ValueError(f"{key} is not aligned to the sequence frame grid")
        return result

    duration = sequence.duration_frames
    start, end = frame("in_ticks"), frame("out_ticks")
    req_end = frame("end_ticks", on_grid=False)
    tb = sequence.timebase
    max_pad_frames = max(30, int(tb.fps_num / tb.fps_den * 5))
    if abs(req_end - duration) > max_pad_frames:
        raise ValueError("Export duration differs from the captured full sequence; refusing to cut")
    if int(request.get("ticks_per_frame", "0")) != sequence.ticks_per_frame:
        raise ValueError("Export frame rate differs from the captured sequence")
    start = max(0, start)
    end = min(duration, end)
    if not 0 <= start < end <= duration:
        raise ValueError("Set valid timeline In/Out marks inside the sequence")
    return start, end


def _input_file(value, suffix: str | None = None) -> str:
    path = Path(value) if isinstance(value, str) else None
    if path is None or not path.is_absolute() or not path.is_file():
        raise ValueError("Input must be an absolute path to an existing local file")
    if suffix and path.suffix.lower() != suffix:
        raise ValueError(f"Expected a {suffix} file")
    return str(path.resolve())


def _plan_sync_clips(req: dict) -> list:
    """Validate a `plan_sync` request's clips; nothing runs on a bad one."""
    from cutdeck.sync_plan import ClipInput
    clips = req.get("clips")
    if not isinstance(clips, list) or not clips:
        raise ValueError("plan_sync needs a non-empty list of clips")
    result, seen = [], set()
    for clip in clips:
        if not isinstance(clip, dict):
            raise ValueError("Each clip must be an object")
        clip_id, duration = clip.get("id"), clip.get("duration_s")
        if not isinstance(clip_id, str) or not clip_id or clip_id in seen:
            raise ValueError("Each clip needs a unique, non-empty string id")
        if type(duration) not in (int, float) or not 0 < duration < 1e6:
            raise ValueError(f"Clip {clip_id}: duration_s must be a positive number of seconds")
        seen.add(clip_id)
        result.append(ClipInput(clip_id, Path(_input_file(clip.get("path"))), float(duration)))
    return result


def _load_audio(path, sample_rate, start_s, duration_s):
    """sync_plan's Loader argument order, over cutdeck.sync's keyword-only extractor."""
    from cutdeck.sync import extract_mono_audio
    return extract_mono_audio(path, start_s=start_s, duration_s=duration_s, sample_rate=sample_rate)


def plan_to_json(plan) -> dict:
    return {"placements": [{"id": p.clip_id, "status": p.status, "start_s": p.start_s,
                            "session": p.session, "matched_to": p.matched_to,
                            "confidence": p.confidence, "drift_ms": p.drift_ms, "reason": p.reason,
                            "media_duration_s": plan.media_duration_s.get(p.clip_id)}
                           for p in plan.placements],
            "sessions": plan.sessions, "duration_s": plan.duration_s}


class Client:
    """One socket connection. Pushes (job events, driver calls) are sent from their own tasks,
    so a slow client never holds up the job that produced them."""

    def __init__(self, socket):
        self.socket = socket
        self._sends: set[asyncio.Task] = set()

    def push(self, message: dict):
        task = asyncio.ensure_future(self._send(message))
        self._sends.add(task)
        task.add_done_callback(self._sends.discard)

    async def _send(self, message: dict):
        try:
            await self.socket.send(json.dumps(message, ensure_ascii=False))
        except Exception:
            pass  # a closed connection: its watchers and calls are dropped on disconnect


class VersionMismatch(ValueError):
    """`hello` from a panel of another version. The reply still says what this helper is, so the
    panel can tell "outdated helper running" (restart it) from "no helper" (launch one)."""

    def __init__(self):
        super().__init__("Panel/helper version mismatch")
        self.details = {"code": "version_mismatch", "version": VERSION, "pid": os.getpid()}


class Jobs:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self._drop_old_jobs()
        self.jobs: dict[str, dict] = {}
        self.tasks: set[asyncio.Task] = set()
        self.active: str | None = None  # the GPU lane: rough cut, transcribe
        self.cpu_active: str | None = None  # the CPU lane: Sync matching, camera cut scans
        self.restarting = False
        self.stop = asyncio.Event()  # set once a `restart` reply has been sent
        self.watchers: dict[str, set[Client]] = {}
        self.clients: set[Client] = set()
        self.driver: Client | None = None
        # The panel runs one call at a time and refuses a second as "busy": calls wait their turn here,
        # so a refusal means the user's own panel action, not another caller (or the panel's poll).
        self.panel_turn = asyncio.Lock()
        self.lanes = actions.ExecutionLanes(panel_lock=self.panel_turn)
        self.focus = actions.FocusManager()
        self.gpu_worker = ResidentGpuWorker(ROOT)
        self.panel_holder: str | None = None
        self._last_poll: str | None = None  # the last logged hks_status poll answer, as JSON
        self.driver_commands: list[str] = []
        self.driver_lost_at: str | None = None  # local time the last panel disconnected
        self.calls: dict[str, tuple[Client, asyncio.Future, str]] = {}
        # Called with (folder, commands in flight) when the panel vanishes mid-command; set in main().
        self.on_loss = None

    # Request type -> the method that answers it. Requests not listed here address an existing job
    # (`status`, `start`) and are answered at the end of `dispatch` once the job is found.
    _HANDLERS = {
        "hello": "_on_hello",
        "restart": "_on_restart",
        "register_driver": "_on_register_driver",
        "premiere_status": "_on_premiere_status",
        "commands": "_on_commands",
        "premiere": "_on_premiere",
        "watch": "_on_watch",
        "prepare": "_on_prepare",
        "submit_transcribe": "_on_submit_transcribe",
        "premiere_transcript": "_on_premiere_transcript",
        "plan_sync": "_on_plan_sync",
        "camera_cuts": "_on_camera_cuts",
        "frame_bounds": "_on_frame_bounds",
        "text_box": "_on_text_box",
        "slice_cuts": "_on_slice_cuts",
        "commit_prproj": "_on_commit_prproj",
    }

    async def dispatch(self, req: dict, client: Client | None = None) -> dict:
        if not isinstance(req, dict):
            raise ValueError("Expected an object")
        kind = req.get("type")
        if kind == "submit_rough_cut":
            raise ValueError("XML Rough Cut is retired; use premiere_rough_cut on the live sequence.")
        handler = self._HANDLERS.get(kind)
        if handler is not None:
            return await getattr(self, handler)(req, client)
        job = self._job(req.get("job_id"))
        if kind == "status":
            return self._hydrate_cuts(job)
        if kind == "start":
            if job["state"] != "prepared":
                return dict(job)  # duplicate request must never run a second time
            if self.active:
                raise ValueError("CutDeck is already processing a sequence")
            if self.restarting:
                raise ValueError(RESTARTING)
            try:
                return self._start(job, sequence_model.load(job["source_path"]))
            except ValueError as exc:
                # A refusal is final for this export: fail the job so the panel shows
                # why and clears it, instead of offering to resume a start that can't run.
                job["state"] = "failed"
                job["message"] = f"Cannot start: {exc}"
                self._save(job)
                return dict(job)
        raise ValueError("Unknown request type")

    async def _on_hello(self, req: dict, client: Client | None) -> dict:
        if req.get("version") != VERSION:
            raise VersionMismatch()
        return {"version": VERSION, "pid": os.getpid()}

    async def _on_restart(self, req: dict, client: Client | None) -> dict:
        # The panel asks on every start so edited helper code is picked up. A running job's
        # child would be orphaned, so never while one runs.
        if self.active or self.cpu_active:
            raise ValueError("CutDeck is processing a job; it restarts once that finishes")
        self.restarting = True
        return {"restarting": True}

    async def _on_register_driver(self, req: dict, client: Client | None) -> dict:
        if client is None:
            raise ValueError("Only a connected panel can be the Premiere driver")
        commands = req.get("commands")
        if not isinstance(commands, list) or not set(commands) <= set(PANEL_COMMANDS):
            raise ValueError("Unknown driver commands")
        self.driver, self.driver_commands, self.driver_lost_at = client, list(commands), None
        print(f"driver registered: {', '.join(commands)}", flush=True)
        return {"registered": True}

    async def _on_premiere_status(self, req: dict, client: Client | None) -> dict:
        return {"connected": self.driver is not None, "commands": list(self.driver_commands)}

    async def _on_commands(self, req: dict, client: Client | None) -> dict:
        return {"commands": command_entries(COMMANDS, req.get("names") or [])}

    async def _on_premiere(self, req: dict, client: Client | None) -> dict:
        caller = req.get("caller")
        CALLER.set(caller[:200] if isinstance(caller, str) else None)  # this request's own task
        return {"result": await self.premiere(req.get("command"), req.get("args") or {})}

    async def _on_watch(self, req: dict, client: Client | None) -> dict:
        job = self._job(req.get("job_id"))
        if client is not None and job["state"] not in TERMINAL_STATES:
            self.watchers.setdefault(job["job_id"], set()).add(client)
        return self._hydrate_cuts(job)

    async def _on_prepare(self, req: dict, client: Client | None) -> dict:
        # Everything is checked before a job folder is claimed: a refused prepare leaves nothing.
        context_keys = ("project_id", "sequence_id", "sequence_name", "audio_track", "audio_track_count",
                        "in_ticks", "out_ticks", "end_ticks", "ticks_per_frame", "asr")
        context = {key: req.get(key) for key in context_keys}
        if not all(isinstance(context[k], str) and context[k] for k in
                   ("project_id", "sequence_id", "sequence_name")):
            raise ValueError("Missing source project or sequence identity")
        track = context["audio_track"]
        if track is not None and (type(track) is not int or track < 0):
            raise ValueError("Audio track must be a non-negative index")
        if type(context["asr"]) is not bool:
            raise ValueError("Speech protection must be true or false")
        preset = check_preset(req.get("preset", DEFAULT_PRESET))
        # The panel's native read of the audio tracks, instead of an XML export (move 6).
        sequence_model.from_panel_json(req.get("sequence"))
        job_id, folder = self._allocate()
        (folder / "sequence.json").write_text(json.dumps(req["sequence"]), encoding="utf-8")
        job = {"job_id": job_id, "job_type": "cut", "state": "prepared", "context": context,
               "preset": preset,
               "source_path": str(folder / "sequence.json"),
               "result_name": f"{context['sequence_name']} — CutDeck {job_id[:8]}",
               "log_path": str(folder / "process.log"),
               # The panel cuts natively from this list; the XML output route is retired
               # for the panel (HANDOFF_CUTDECK_NATIVE_ROUGH_CUT Phase 6).
               "output": "native"}
        self.jobs[job_id] = job
        self._save(job)
        return dict(job)

    async def _on_submit_transcribe(self, req: dict, client: Client | None) -> dict:
        media = _input_file(req.get("media_path"))
        language = req.get("language")
        if language is not None and language not in ("th", "en", "auto"):
            raise ValueError('language must be "th", "en" or "auto"')
        job_id, folder = self._allocate()
        job = {"job_id": job_id, "job_type": "transcribe", "kind": "transcribe",
               "state": "running", "arguments": {"media_path": media, **({"language": language} if language else {})},
               "result_path": str(folder / "result.json"),
               "log_path": str(folder / "process.log")}
        return self._launch(job, self._run_transcribe(job))

    async def _on_premiere_transcript(self, req: dict, client: Client | None) -> dict:
        # A finished transcribe job as Premiere clip-transcript JSON (cutdeck/premiere_transcript.py),
        # for the panel's Transcript.importFromJSON. On a worker thread: it reads the store.
        job = self._job(req.get("job_id"))
        if job.get("job_type") != "transcribe" or job["state"] != "ready":
            raise ValueError("Transcribe the clip first; that job has no finished transcript")
        result = json.loads(Path(job["result_path"]).read_text(encoding="utf-8"))

        def export():
            import yaml
            from cutdeck import premiere_transcript
            config = yaml.safe_load((ROOT / "transcribe/config.yaml").read_text(encoding="utf-8"))
            return premiere_transcript.export(result["transcript_job_id"], config,
                                              self.directory / job["job_id"] / "premiere_transcript.json")
        return await asyncio.to_thread(export)

    async def _on_plan_sync(self, req: dict, client: Client | None) -> dict:
        clips = _plan_sync_clips(req)
        job_id, folder = self._allocate("cpu")
        job = {"job_id": job_id, "job_type": "plan_sync", "state": "running",
               "clips": [{"id": c.id, "path": str(c.path), "duration_s": c.duration_s} for c in clips],
               "progress": {"pct": 0, "stage": "Reading audio"}}
        return self._launch(job, self._run_plan_sync(job, clips), "cpu")

    async def _on_camera_cuts(self, req: dict, client: Client | None) -> dict:
        path = req.get("media_path")
        if not isinstance(path, str) or not Path(path).is_absolute() or not Path(path).is_file():
            raise ValueError("media_path must be an absolute path to an existing file")
        job_id, _ = self._allocate("cpu")
        job = {"job_id": job_id, "job_type": "camera_cuts", "state": "running", "media_path": path,
               "progress": {"pct": 0, "stage": "Scanning frames"}}
        return self._launch(job, self._run_camera_cuts(job), "cpu")

    async def _on_frame_bounds(self, req: dict, client: Client | None) -> dict:
        # Transform panel: where a Graphic's text is drawn, from two saved frames. On a worker
        # thread, so other clients are answered while the PNGs are compared.
        return await asyncio.to_thread(frame_bounds.measure_request, req, _input_file)

    async def _on_text_box(self, req: dict, client: Client | None) -> dict:
        # Transform panel: Premiere's blue box for each text layer of a Graphic, from the newest
        # save and the font (text_box.py). On a worker thread: it reads and shapes.
        return await asyncio.to_thread(text_box.request, req)

    async def _on_slice_cuts(self, req: dict, client: Client | None) -> dict:
        """Offline .prproj cut slicer for the UXP panel's Rough Cut button (never calls back into the panel)."""
        src_raw = req.get("project_path")
        if not isinstance(src_raw, str) or not src_raw.strip():
            raise ValueError("project_path must be the saved .prproj path")
        src_path = Path(src_raw.removeprefix("\\\\?\\"))
        if not src_path.is_file():
            raise ValueError(f"Saved project not found on disk: {src_path}")
        cuts = req.get("cuts")
        if not isinstance(cuts, dict) or not cuts.get("ticks_per_frame"):
            raise ValueError("cuts must include ticks_per_frame and cuts_frames")
        in_place = bool(req.get("in_place"))
        if in_place:
            staged_path = src_path.with_name(f".{src_path.name}.{uuid.uuid4().hex}.tmp")
            try:
                sliced = await asyncio.to_thread(
                    prproj_slice.slice_cuts,
                    src_path,
                    staged_path,
                    sequence_name=req.get("sequence_name"),
                    sequence_id=req.get("sequence_id"),
                    result_name=req.get("result_name"),
                    cuts_frames=cuts.get("cuts_frames") or [],
                    ticks_per_frame=cuts["ticks_per_frame"],
                    verify=True,
                    in_place=True,
                )
            except Exception:
                staged_path.unlink(missing_ok=True)
                raise
            if req.get("stage_only"):
                return {"staged_path": str(staged_path), **sliced}
            backup = await asyncio.to_thread(
                prproj_slice.backup_and_replace_prproj,
                src_path,
                staged_path,
                backup_dir=self.directory / "_backups",
            )
            return {"backup_path": str(backup) if backup else None, **sliced}
        donors_dir = self.directory / "_donors"
        donors_dir.mkdir(parents=True, exist_ok=True)
        cutoff = time.time() - 3600
        for old in donors_dir.glob("*.prproj"):
            try:
                if old.stat().st_mtime < cutoff:
                    old.unlink()
            except OSError:
                pass
        dst_path = donors_dir / f"{uuid.uuid4().hex}.prproj"
        sliced = await asyncio.to_thread(
            prproj_slice.slice_cuts,
            src_path,
            dst_path,
            sequence_name=req.get("sequence_name"),
            sequence_id=req.get("sequence_id"),
            result_name=req.get("result_name"),
            cuts_frames=cuts.get("cuts_frames") or [],
            ticks_per_frame=cuts["ticks_per_frame"],
            verify=True,
        )
        return {"donor_path": str(dst_path), **sliced}

    async def _on_commit_prproj(self, req: dict, client: Client | None) -> dict:
        """Atomically replace a closed project's .prproj with a verified staged file (backing up the original)."""
        src_raw = req.get("project_path")
        staged_raw = req.get("staged_path")
        if not isinstance(src_raw, str) or not src_raw.strip():
            raise ValueError("project_path is required")
        if not isinstance(staged_raw, str) or not staged_raw.strip():
            raise ValueError("staged_path is required")
        src_path = Path(src_raw.removeprefix("\\\\?\\"))
        staged_path = Path(staged_raw.removeprefix("\\\\?\\"))
        if not staged_path.is_file():
            raise ValueError(f"Staged project not found on disk: {staged_path}")
        backup = await asyncio.to_thread(
            prproj_slice.backup_and_replace_prproj,
            src_path,
            staged_path,
            backup_dir=self.directory / "_backups",
        )
        return {"committed": True, "path": str(src_path), "backup_path": str(backup) if backup else None}

    def _start(self, job: dict, sequence: Sequence) -> dict:
        start, end = range_from_ticks(sequence, job["context"])
        job["reference_track"] = reference_audio_track(sequence, job["context"])
        job["range_frames"] = [start, end]
        job["state"] = "running"
        return self._launch(job, self._run(job))

    def _drop_old_jobs(self) -> None:
        """Job folders (32 hex characters, holding a job.json) whose job.json is older than
        JOB_MAX_AGE_S: no helper is running them, and nobody resumes a month-old job."""
        cutoff = time.time() - JOB_MAX_AGE_S
        for d in self.directory.iterdir():
            job = d / "job.json"
            try:
                if re.fullmatch(r"[0-9a-f]{32}", d.name) and job.stat().st_mtime < cutoff:
                    shutil.rmtree(d, ignore_errors=True)
            except OSError:
                continue

    def _job(self, job_id) -> dict:
        """A job from memory, or from its job.json when an earlier helper made it. A job that
        earlier helper was running died with it: it reads as `interrupted`, never as running."""
        job = self.jobs.get(job_id)
        if job is not None:
            return job
        path = (self.directory / job_id / "job.json"
                if isinstance(job_id, str) and re.fullmatch(r"[0-9a-f]{32}", job_id) else None)
        try:
            job = json.loads(path.read_text(encoding="utf-8")) if path else None
        except (OSError, ValueError):
            job = None
        if not isinstance(job, dict) or job.get("job_id") != job_id:
            raise ValueError("Unknown job; start a new operation")
        if job.get("job_type") == "cut" and Path(job.get("source_path", "")).suffix.lower() == ".xml":
            job["state"] = "failed"
            job["message"] = "XML Rough Cut is retired. Start a new Rough Cut or use premiere_rough_cut."
            self._save(job)
        if job.get("state") == "running":
            job["state"] = "interrupted"
            job["message"] = "The CutDeck helper restarted while this job ran; start it again"
            self._save(job)
        self.jobs[job_id] = job
        return job

    def _allocate(self, lane: str = "gpu") -> tuple[str, Path]:
        """Claim a lane's next job folder, or refuse if that lane is busy or the helper is
        about to exit for a restart (the exit would cancel the job)."""
        if self.restarting:
            raise ValueError(RESTARTING)
        if lane == "gpu" and self.active:
            raise ValueError("CutDeck is already processing a sequence")
        if lane == "cpu" and self.cpu_active:
            busy = self.jobs.get(self.cpu_active, {}).get("job_type")
            raise ValueError("CutDeck is already finding camera cuts" if busy == "camera_cuts"
                             else "CutDeck is already matching a sync")
        if len(self.jobs) >= 1000:
            raise ValueError("Restart the helper before creating more jobs")
        job_id = uuid.uuid4().hex
        folder = self.directory / job_id
        folder.mkdir()
        return job_id, folder

    def _launch(self, job: dict, coroutine, lane: str = "gpu") -> dict:
        self.jobs[job["job_id"]] = job
        if lane == "gpu":
            self.active = job["job_id"]
        else:
            self.cpu_active = job["job_id"]
        self._save(job)
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return dict(job)

    def _hydrate_cuts(self, job: dict) -> dict:
        """Load finished `cuts` from disk on demand so `self.jobs` never retains multi-MB blobs."""
        if "cuts" not in job and job.get("cuts_path"):
            try:
                return {**job, "cuts": json.loads(Path(job["cuts_path"]).read_text(encoding="utf-8"))}
            except (OSError, ValueError):
                pass
        return dict(job)

    def _hydrated_job(self, job_id) -> dict:
        return self._hydrate_cuts(self._job(job_id))

    def _save(self, job):
        (self.directory / job["job_id"] / "job.json").write_text(
            json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")

    def broadcast(self, message: dict) -> None:
        """Push a message to all connected WebSocket clients (e.g. Bridge events)."""
        for client in list(self.clients):
            client.push(message)

    def _notify(self, job, extra: dict | None = None):
        """Push the job's current state to every connection watching it."""
        done = job["state"] in TERMINAL_STATES
        watchers = self.watchers.pop(job["job_id"], set()) if done else self.watchers.get(job["job_id"], set())
        if not watchers:
            return
        payload = {**job, **(extra or {})}
        for client in watchers:
            client.push({"event": "job", "job": payload})

    async def premiere(self, command, args=None) -> object:
        """Run one fixed Premiere command: the helper's own (menu, keys, window pixels) here,
        any other through the panel. The one way in for every client, so every
        command is logged here (COMMAND_LOG): a save diff minus the log is the user's own edit."""
        args = {} if args is None else args
        spec = COMMANDS.get(command)
        call = uuid.uuid4().hex
        poll = (command == "hks_status" and CALLER.get() is None and PARENT.get() is None
                and isinstance(args, dict) and not args.get("mark_baseline"))
        held = POLL_LINES.set([]) if poll else None
        self._log_command({"call": call, "event": "start", "command": command, "caller": CALLER.get(),
                           "parent": PARENT.get(), "hint": spec.hint if spec else None, "args": args})
        lanes_token = actions.CURRENT_LANES.set(self.lanes)
        focus_token = actions.CURRENT_FOCUS.set(self.focus)
        try:
            if spec is None or not isinstance(args, dict):
                raise ValueError(unknown_command(COMMANDS, command))
            known = {p[0] for p in spec.params}
            if "options" not in known and (extra := sorted(set(args) - known)):  # options: its keys ride on top
                raise ValueError(f"{command} takes no {', '.join(extra)}; it takes: {', '.join(known) or 'nothing'}")
            if spec.hint != "read" and command not in ("native_undo", "hks_status"):  # hks_status writes only the helper's records
                native_bridge.receipts.note_write()
            if spec.run is None:
                result = None
                if command == "export_frame":
                    prepared_args = spec.prepare(args, self._hydrated_job)
                    result = await program_frame.try_export_frame_via_transmit(
                        self._call_driver, prepared_args, self.directory / "frames"
                    )
                elif command in ("apply_cuts", "cut_copy", "build_sequence"):
                    prepared_args = spec.prepare(args, self._hydrated_job)
                    token = PARENT.set(call)
                    try:
                        result = await asyncio.wait_for(
                            compiled_routes.try_compiled_route(command, prepared_args, self.premiere),
                            spec.timeout_s,
                        )
                    except asyncio.TimeoutError:
                        raise ValueError(f"{command} did not finish in time") from None
                    finally:
                        PARENT.reset(token)
                if result is None:
                    result = await self._call_driver(command, args)
                if command == "export_frame" and isinstance(result, dict) and isinstance(result.get("path"), str):
                    try:
                        prune_frames(Path(result["path"]))
                    except OSError:
                        pass
            else:
                token = PARENT.set(call)
                try:
                    extra = (self.dispatch,) if spec.jobs else ()
                    result = await asyncio.wait_for(spec.run(spec.prepare(args, self._hydrated_job), self.premiere, *extra),
                                                    spec.timeout_s)
                except asyncio.TimeoutError:
                    raise ValueError(f"{command} did not finish in time") from None
                finally:
                    PARENT.reset(token)
            if command == "open_sequence":
                seq_name = result.get("name") if isinstance(result, dict) else None
                self.focus.record("timeline", seq_name or args.get("sequence"))
            elif command in _FOCUS_INVALIDATING_COMMANDS:
                self.focus.invalidate()
        except BaseException as e:
            if command in _FOCUS_INVALIDATING_COMMANDS:
                self.focus.invalidate()
            self._log_command_end({"call": call, "event": "end", "ok": False, "error": f"{type(e).__name__}: {e}"})
            if held is not None:
                self._last_poll = None
                self._write_held(held)
            raise
        finally:
            actions.CURRENT_FOCUS.reset(focus_token)
            actions.CURRENT_LANES.reset(lanes_token)
        # A read changes nothing, so its result can't explain a diff; only its size is kept.
        outcome = ({"result_bytes": len(json.dumps(result, default=str))} if spec.hint == "read"
                   else {"result": result})
        self._log_command_end({"call": call, "event": "end", "ok": True, **outcome})
        if held is not None:
            answer = json.dumps(result, sort_keys=True, default=str)
            changed, self._last_poll = answer != self._last_poll, answer
            self._write_held(held, changed)
        return result

    def _write_held(self, held: contextvars.Token, write: bool = True) -> None:
        lines = POLL_LINES.get()
        POLL_LINES.reset(held)
        for line, start in lines if write else ():
            try:
                self._write_line(line, start)
            except OSError as e:
                print(f"command log: {e}", flush=True)

    def _log_command(self, record: dict) -> None:
        line = json.dumps({"time": datetime.now().astimezone().isoformat(timespec="milliseconds"), **record},
                          ensure_ascii=False, default=str)
        start = record.get("event") == "start"
        if (held := POLL_LINES.get()) is not None:
            held.append((line, start))
        else:
            self._write_line(line, start)

    def _write_line(self, line: str, start: bool) -> None:
        log = self.directory / COMMAND_LOG
        try:  # rotate before a start, never between a call's start and end
            if start and log.stat().st_size > COMMAND_LOG_MAX:  # save_diff may read .1
                os.replace(log, log.with_name(log.name + ".1"))
        except OSError:
            pass  # no log yet, or a reader holds it: rotate on a later line
        with open(log, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def _log_command_end(self, record: dict) -> None:
        # The command has already run: a log failure must not report an applied edit as failed,
        # which would invite a retry that applies it twice.
        try:
            self._log_command(record)
        except OSError as e:
            print(f"command log: {e}", flush=True)

    async def _call_driver(self, command: str, args: dict):
        """Forward one panel command to the panel, after any call already there, and wait for its
        answer. The wait in line is capped (LINE_WAIT_S, or the command's timeout if shorter); a call
        that gets its turn gets its whole timeout, so it is never sent with too little time left, or a
        write could be applied and still reported as failed."""
        self._check_driver(command)
        args = COMMANDS[command].prepare(args, self._hydrated_job)
        timeout = COMMANDS[command].timeout_s
        wait = min(timeout, LINE_WAIT_S)
        try:
            await asyncio.wait_for(self.panel_turn.acquire(), wait)
        except asyncio.TimeoutError:
            raise ValueError(f"The CutDeck panel was busy with {self.panel_holder} for {wait} s; {command} was "
                             f"not sent") from None
        self.panel_holder = command
        try:
            driver = self._check_driver(command)  # it may have gone while this call waited
            call_id = uuid.uuid4().hex
            future = asyncio.get_running_loop().create_future()
            self.calls[call_id] = (driver, future, command)
            driver.push({"call": call_id, "command": command, "args": args})
            try:
                return await asyncio.wait_for(future, timeout)
            except asyncio.TimeoutError:
                raise ValueError(f"The CutDeck panel did not finish {command} in time") from None
            finally:
                self.calls.pop(call_id, None)
        finally:
            self.panel_holder = None
            self.panel_turn.release()

    def _check_driver(self, command: str) -> Client:
        driver = self.driver
        if driver is None:
            since = f" since {self.driver_lost_at}" if self.driver_lost_at else ""
            raise ValueError(f"No CutDeck panel is connected{since}: open the CutDeck panel in Premiere "
                             f"(Window > UXP Plugins > CutDeck). These run without it: {', '.join(PANEL_FREE)}. "
                             f"menu_command with focus null works without the panel only for items not routed "
                             f"through the Bridge (e.g. Edit > Undo, File > Save); routed ones open the sequence "
                             f"first, which needs the panel")
        if command not in self.driver_commands:
            raise ValueError(f"The connected panel does not offer {command}; update the panel")
        return driver

    def driver_reply(self, req: dict):
        entry = self.calls.get(req.get("call"))
        if entry is None or entry[1].done():
            return  # timed out, or not a call we made
        if req.get("ok"):
            entry[1].set_result(req.get("result"))
        else:
            entry[1].set_exception(ValueError(str(req.get("message") or "The CutDeck panel refused")))

    def disconnect(self, client: Client):
        self.clients.discard(client)
        for watchers in self.watchers.values():
            watchers.discard(client)
        if self.driver is client:
            self.driver, self.driver_commands = None, []
            self.focus.invalidate()
            self.driver_lost_at = datetime.now().strftime("%H:%M:%S")
            print(f"driver disconnected {self.driver_lost_at}", flush=True)
        lost = []
        for driver, future, command in list(self.calls.values()):
            if driver is client and not future.done():
                future.set_exception(ValueError("The CutDeck panel disconnected before it answered"))
                lost.append(command)
        if lost and self.on_loss:
            try:  # evidence only: the callers above already have their answer
                self.on_loss(self.directory / "crashes", lost)
            except Exception as e:  # noqa: BLE001
                print(f"crash capture: {e}", flush=True)

    async def _run(self, job):
        process = None
        cuts = None
        try:
            folder = self.directory / job["job_id"]
            job["progress"] = {"pct": 2, "stage": "Checking source media"}
            try:
                source_snapshot = json.loads(Path(job["source_path"]).read_text(encoding="utf-8-sig"))
                sequence = sequence_model.from_panel_json(source_snapshot)
                checked = await asyncio.to_thread(
                    check_reference_audio, sequence, job["reference_track"])
            except SequenceRefusal as exc:
                raise RuntimeError(f"Cannot analyze this sequence: {exc}") from None
            job["reference"] = reference_label(checked)
            # Every job returns the native cut list; nothing writes XML any more
            # (HANDOFF_CUTDECK_NATIVE_ROUGH_CUT Phase 6).
            cuts_path = folder / "cuts.json"
            args = [sys.executable, "-u", "-m", "cutdeck.rough_cut", job["source_path"],
                    "--cuts-json", str(cuts_path),
                    "--config", str(ROOT / "transcribe/config.yaml")]
            overlay = presets()[job.get("preset", DEFAULT_PRESET)]["overlay"]
            if overlay:
                args += ["--overlay", str(ROOT / overlay)]
            if "range_frames" in job:
                start, end = job["range_frames"]
                args += ["--range-start-frame", str(start), "--range-end-frame", str(end)]
            if job["context"]["asr"]:
                args.append("--asr")
            if job["reference_track"] is not None:
                args += ["--audio-track", str(job["reference_track"])]
            if _use_resident_gpu():
                def _on_progress(progress: dict) -> None:
                    job["progress"] = progress
                    self._notify(job)

                reply = await self.gpu_worker.run_job(
                    {
                        "op": "rough_cut",
                        "argv": args[4:],
                        "log_path": str(job["log_path"]),
                    },
                    on_progress=_on_progress,
                )
                code = int(reply.get("returncode", 0 if reply.get("ok") else 1))
            else:
                env = {**os.environ, "PYTHONIOENCODING": "utf-8",
                       "OPENBLAS_NUM_THREADS": os.environ.get("CUTDECK_WORKER_BLAS_THREADS", "4")}
                with open(job["log_path"], "wb") as log:
                    process = await asyncio.create_subprocess_exec(
                        *args, cwd=ROOT, env=env, stdout=asyncio.subprocess.PIPE,
                        stderr=subprocess.STDOUT, limit=1 << 20,
                        **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
                    # Tee to the log so it stays the full record; progress lines also
                    # update the job that `status` requests read while we run.
                    async for raw_line in process.stdout:
                        log.write(raw_line)
                        log.flush()
                        progress = parse_progress(raw_line.decode("utf-8", errors="replace"))
                        if progress is not None:
                            job["progress"] = progress
                            self._notify(job)
                    code = await process.wait()
            if code:
                detail = failure_detail(job["log_path"])
                raise RuntimeError(f"CutDeck processing failed (exit {code})"
                                   + (f": {detail}" if detail else "")
                                   + f". See {job['log_path']}")
            cuts = json.loads(cuts_path.read_text(encoding="utf-8"))
            if "source_sequence" not in cuts:
                cuts["source_sequence"] = source_snapshot
                cuts_path.write_text(json.dumps(cuts, ensure_ascii=False), encoding="utf-8")
            job["cuts_path"] = str(cuts_path)
            job["report"] = cuts["report"]
            job["state"] = "ready" if cuts["cuts_frames"] else "no_cuts"
        except asyncio.CancelledError:
            if process and process.returncode is None:
                process.terminate()
                await process.wait()
            await self.gpu_worker.kill()
            job["state"] = "failed"
            job["message"] = "Helper stopped during processing; start a new rough cut"
            raise
        except Exception as exc:
            if process and process.returncode is None:
                # e.g. unreadable output: never report idle while the child still holds the GPU.
                process.terminate()
                await process.wait()
            job["state"] = "failed"
            job["message"] = str(exc)
        finally:
            self.active = None
            self._save(job)
            self._notify(job, extra={"cuts": cuts} if cuts is not None else None)

    async def _run_transcribe(self, job):
        """Whole-file ASR in the resident GPU worker (or subprocess fallback); result.json is the record."""
        process = None
        folder = self.directory / job["job_id"]
        try:
            if _use_resident_gpu():
                reply = await self.gpu_worker.run_job(
                    {
                        "op": "transcribe",
                        "folder": str(folder),
                        "log_path": str(job["log_path"]),
                    }
                )
                code = int(reply.get("returncode", 0 if reply.get("ok") else 1))
            else:
                with open(job["log_path"], "wb") as log:
                    process = await asyncio.create_subprocess_exec(
                        sys.executable, "-u", "-m", "cutdeck.ai_worker", str(folder),
                        cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8",
                                       "OPENBLAS_NUM_THREADS": os.environ.get("CUTDECK_WORKER_BLAS_THREADS", "4")},
                        stdout=log, stderr=subprocess.STDOUT,
                        **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
                    code = await process.wait()
            if code:
                raise RuntimeError(f"Transcription failed (exit {code}). See {job['log_path']}")
            json.loads(Path(job["result_path"]).read_text(encoding="utf-8"))
            job["state"] = "ready"
        except asyncio.CancelledError:
            if process and process.returncode is None:
                process.terminate()
                await process.wait()
            await self.gpu_worker.kill()
            job["state"] = "failed"
            job["message"] = "Helper stopped during processing; start a new transcription"
            raise
        except Exception as exc:
            if process and process.returncode is None:
                process.terminate()
                await process.wait()
            job["state"] = "failed"
            job["message"] = str(exc)
        finally:
            self.active = None
            self._save(job)
            self._notify(job)

    async def _run_plan_sync(self, job, clips):
        loop = asyncio.get_running_loop()

        def progress(done, total, stage):  # runs on the worker thread; one dict swap is atomic
            job["progress"] = {"pct": round(100 * done / total) if total else 0,
                               "stage": f"{stage} {done}/{total}"}
            loop.call_soon_threadsafe(self._notify, job)
        try:
            from cutdeck.sync_plan import plan_sync
            plan = await asyncio.to_thread(plan_sync, clips, _load_audio, progress)
            job["plan"] = plan_to_json(plan)
            job["state"] = "ready"
        except asyncio.CancelledError:
            job["state"] = "failed"
            job["message"] = "Helper stopped during sync; start a new sync"
            raise
        except Exception as exc:
            job["state"] = "failed"
            job["message"] = f"Sync matching failed: {exc}"
        finally:
            self.cpu_active = None
            self._save(job)
            self._notify(job)

    async def _run_camera_cuts(self, job):
        cuts_data = None
        try:
            from cutdeck import camera_cuts
            cuts = await asyncio.to_thread(camera_cuts.detect_file, job["media_path"])
            cuts_data = camera_cuts.as_json(cuts)
            cuts_path = self.directory / job["job_id"] / "cuts.json"
            cuts_path.write_text(json.dumps(cuts_data, ensure_ascii=False), encoding="utf-8")
            job["fps"] = cuts.fps
            job["cuts_path"] = str(cuts_path)
            job["state"] = "ready"
        except asyncio.CancelledError:
            job["state"] = "failed"
            job["message"] = "Helper stopped during the scan; start it again"
            raise
        except Exception as exc:
            job["state"] = "failed"
            job["message"] = f"Camera cut scan failed: {exc}"
        finally:
            self.cpu_active = None
            self._save(job)
            self._notify(job, extra={"cuts": cuts_data} if cuts_data is not None else None)


async def serve(jobs: Jobs, port: int = PORT):
    from websockets.asyncio.server import serve as ws_serve

    async def answer(client: Client, raw):
        req_id = None
        try:
            req = json.loads(raw)
            if isinstance(req, dict):
                req_id = req.get("id")
                if req.get("type") == "driver_reply":
                    jobs.driver_reply(req)  # an answer to a call we sent; it gets no reply
                    return
            response = {"ok": True, **await jobs.dispatch(req, client)}
        except Exception as exc:
            response = {"ok": False, "message": str(exc), **getattr(exc, "details", {})}
        if req_id is not None:
            response["id"] = req_id
        try:
            await client.socket.send(json.dumps(response, ensure_ascii=False))
        except Exception:
            return  # the client went away; what it asked for still happened
        if jobs.restarting:
            jobs.stop.set()

    async def connection(socket):
        # Each message is answered in its own task: a long `premiere` call or `frame_bounds`
        # never holds up the `status` or `driver_reply` behind it on the same socket.
        client = Client(socket)
        jobs.clients.add(client)
        answers: set[asyncio.Task] = set()
        try:
            async for raw in socket:
                task = asyncio.create_task(answer(client, raw))
                answers.add(task)
                task.add_done_callback(answers.discard)
        except Exception:
            pass  # a dropped connection ends like a closed one
        finally:
            jobs.disconnect(client)
            if answers:
                await asyncio.wait(answers)

    # Reject ordinary website origins; the local UXP client has no web origin.
    # Listen on both loopbacks: the panel dials "localhost", which Windows tries as ::1 first and
    # only falls back to 127.0.0.1 after ~2 s per connect. IPv4 alone if IPv6 is disabled, or for
    # port 0, where each loopback would get a different ephemeral port.
    options = dict(origins=[None, "null", "file://"], max_size=MAX_MESSAGE)
    if port:
        try:
            return await ws_serve(connection, ["127.0.0.1", "::1"], port, **options)
        except OSError:
            pass
    return await ws_serve(connection, "127.0.0.1", port, **options)


def spawn_replacement(port: int, jobs_dir: Path):
    """Start a fresh helper, windowless, that outlives this one.

    CREATE_NO_WINDOW, not DETACHED_PROCESS: a detached helper has no console at all, so every
    console tool it runs (ffmpeg/ffprobe) gets a NEW visible window from Windows. With a hidden
    console of its own, its children inherit that instead and nothing pops up."""
    log = open(jobs_dir / "helper.log", "ab")
    extra = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
             if os.name == "nt" else {"start_new_session": True})
    subprocess.Popen([sys.executable, "-m", "cutdeck.helper", "--port", str(port), "--jobs-dir", str(jobs_dir)],
                     cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                     stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **extra)


def _record_startup_failure(log: Path, message: str):
    """A helper launched by Start CutDeck (Hidden).vbs has an invisible console, so say why it
    stopped in helper.log, where the panel's start timeout points. A restarted helper's stderr
    already is helper.log (spawn_replacement), so its traceback is enough there."""
    try:
        if log.exists() and os.path.samestat(os.fstat(sys.stderr.fileno()), log.stat()):
            return
    except (OSError, ValueError, AttributeError):
        pass  # no usable stderr: write the line
    import datetime
    with open(log, "a", encoding="utf-8") as out:
        out.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {message}\n")


def _read_bridge_events_sync(jobs: Jobs, loop: asyncio.AbstractEventLoop, stop_ev: threading.Event) -> None:
    """Stream Bridge B10 event pipe lines to connected WS clients with quiet backoff when absent."""
    if os.name != "nt" or not native_bridge._kernel32:
        return
    import ctypes
    from ctypes import wintypes

    k32 = native_bridge._kernel32
    GENERIC_READ = 0x80000000
    while not stop_ev.is_set():
        path = native_bridge.event_pipe_path()
        handle = k32.CreateFileW(path, GENERIC_READ, 0, None, native_bridge.OPEN_EXISTING,
                                 native_bridge.FILE_FLAG_OVERLAPPED, None)
        if handle == wintypes.HANDLE(-1).value:
            stop_ev.wait(1.0)
            continue
        ev = k32.CreateEventW(None, False, False, None)
        ov = native_bridge._Overlapped(event=ev)
        buf = b""
        chunk = ctypes.create_string_buffer(8192)
        done = wintypes.DWORD()
        try:
            while not stop_ev.is_set():
                ok = k32.ReadFile(handle, chunk, len(chunk), None, ctypes.byref(ov))
                if not ok:
                    err = ctypes.get_last_error()
                    if err != native_bridge.ERROR_IO_PENDING:
                        break
                    while not stop_ev.is_set():
                        w = k32.WaitForSingleObject(ev, 250)
                        if w != native_bridge.WAIT_TIMEOUT:
                            break
                    if stop_ev.is_set():
                        k32.CancelIoEx(handle, ctypes.byref(ov))
                        k32.GetOverlappedResult(handle, ctypes.byref(ov), ctypes.byref(done), True)
                        break
                if not k32.GetOverlappedResult(handle, ctypes.byref(ov), ctypes.byref(done), False) or done.value == 0:
                    break
                buf += chunk.raw[:done.value]
                while b"\n" in buf:
                    raw_line, buf = buf.split(b"\n", 1)
                    try:
                        parsed = json.loads(raw_line.decode("utf-8"))
                    except Exception:
                        continue
                    loop.call_soon_threadsafe(jobs.broadcast, {"type": "bridge_event", "event": parsed})
        finally:
            k32.CloseHandle(ev)
            k32.CloseHandle(handle)
        if not stop_ev.is_set():
            stop_ev.wait(0.25)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="CutDeck Premiere helper")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--jobs-dir", type=Path, default=ROOT / "output/premiere")
    args = parser.parse_args()

    async def run():
        jobs = Jobs(args.jobs_dir)
        jobs.on_loss = crash_capture.capture
        try:
            server = await serve(jobs, args.port)
        except OSError as exc:
            _record_startup_failure(jobs.directory / "helper.log",
                                    f"CutDeck could not listen on 127.0.0.1:{args.port}: {exc}. Another "
                                    "CutDeck helper (or another program) already holds the port.")
            raise
        print(f"CutDeck ready on ws://127.0.0.1:{args.port}", flush=True)
        ev_stop = threading.Event()
        ev_task = None
        if os.environ.get("CUTDECK_NO_BRIDGE_EVENTS") != "1":
            ev_task = asyncio.create_task(
                asyncio.to_thread(_read_bridge_events_sync, jobs, asyncio.get_running_loop(), ev_stop)
            )
        async with server:
            await jobs.stop.wait()
            ev_stop.set()
            if ev_task is not None:
                await ev_task
            await jobs.gpu_worker.stop()
            server.close()
            await server.wait_closed()  # free the port before the replacement binds it
        spawn_replacement(args.port, jobs.directory)

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
