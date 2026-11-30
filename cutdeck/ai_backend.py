"""MCP-facing view of CutDeck's jobs; the jobs themselves live in the :7891 helper.

`cutdeck.helper` owns every job (one job_id space, one GPU lane). This module
only speaks to it over one-shot websocket exchanges, and keeps the two things MCP
promises its agents: the published capabilities and the job-state vocabulary, plus
paged transcript results. Live Premiere commands go through the same helper to the
CutDeck panel, which must be open (docs/archive/arch-design-helper-v2.md move 3).
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from cutdeck.helper_protocol import NOT_RUNNING, PORT, VERSION, caller, checked
from cutdeck.sequence_timing import PPRO_TICKS_PER_SECOND

ROOT = Path(__file__).resolve().parent.parent

# The helper's states, in MCP's published vocabulary. `interrupted` is a job that was
# running when its helper stopped (read back from its job.json by a restarted helper).
MCP_STATE = {"prepared": "queued", "running": "running", "ready": "succeeded",
             "no_cuts": "succeeded", "failed": "failed", "interrupted": "interrupted"}
_KIND = {"cut": "rough_cut", "transcribe": "transcribe", "camera_cuts": "camera_cuts"}


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


class Backend:
    """A client of the running helper. Every call is one request/response exchange."""

    def __init__(self, port: int = PORT):
        self.port = port

    def capabilities(self) -> dict:
        from cutdeck.driver_commands import COMMANDS  # here, not at import: a plain call needs none of it
        return {
            "version": "4", "tools": ["transcribe", "find_camera_cuts", "premiere_status", "premiere_rough_cut",
                                      *(f"premiere_{name}" for name in COMMANDS)],
            "live_premiere_control": True,
            "live_premiere_requires": "The CutDeck panel open in Premiere (premiere_status says)",
            "rough_cut_input": "Live Premiere sequence audio snapshot via premiere_rough_cut",
            "rough_cut_output": ("Cut list: [start_frame, end_frame) spans on the sequence frame "
                                 "grid plus ticks_per_frame; the CutDeck panel's Rough Cut applies "
                                 "these natively. No XML is written."),
            "transcript_timing": "Phrase cues in milliseconds relative to input media",
            "job_states": ["queued", "running", "succeeded", "failed", "interrupted"],
            "serial_processing": True,
        }

    async def _ask(self, request: dict) -> dict:
        from websockets.asyncio.client import connect
        try:
            async with connect(f"ws://127.0.0.1:{self.port}", max_size=1 << 24) as socket:
                for message in ({"type": "hello", "version": VERSION}, request):
                    await socket.send(json.dumps(message))
                    reply = checked(json.loads(await socket.recv()))
        except OSError as exc:
            raise RuntimeError(NOT_RUNNING.format(port=self.port)) from exc
        return reply

    @staticmethod
    def _view(job: dict) -> dict:
        view = {"job_id": job["job_id"], "kind": _KIND.get(job.get("job_type"), job.get("job_type")),
                "state": MCP_STATE[job["state"]], "log_path": job.get("log_path")}
        if job.get("arguments") is not None:
            view["arguments"] = job["arguments"]
        if job["state"] in ("failed", "interrupted"):
            view["error"] = job.get("message", "Processing failed")
        return view

    async def transcribe(self, media_path: str, language: str | None = None) -> dict:
        return self._view(await self._ask({"type": "submit_transcribe", "media_path": media_path,
                                           **({"language": language} if language else {})}))

    async def camera_cuts(self, media_path: str) -> dict:
        return self._view(await self._ask({"type": "camera_cuts", "media_path": media_path}))

    async def premiere_rough_cut(self, speech_protection: bool = True, preset: str = "aggressive",
                                 audio_track: int | None = None) -> dict:
        """Start a rough cut of the ACTIVE Premiere sequence's In/Out range, with no XML export:
        the panel's own read of the audio tracks goes to the helper's `prepare`, exactly as the
        panel's Rough Cut button does. The job is the panel's kind, so premiere_apply_cuts applies it."""
        capture = await self.premiere("read_audio_range")
        job = await self._ask({"type": "prepare", **capture["context"], "audio_track": audio_track,
                               "asr": speech_protection, "preset": preset, "sequence": capture["sequence"]})
        return self._view(await self._ask({"type": "start", "job_id": job["job_id"]}))

    async def status(self, job_id: str) -> dict:
        if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise ValueError("Unknown job_id")
        return self._view(await self._ask({"type": "status", "job_id": job_id}))

    async def premiere_status(self) -> dict:
        reply = await self._ask({"type": "premiere_status"})
        return {"connected": reply["connected"], "commands": reply["commands"]}

    async def premiere(self, command: str, args: dict | None = None):
        """Run one fixed command in Premiere through the CutDeck panel; returns its result."""
        return (await self._ask({"type": "premiere", "command": command, "args": args or {},
                                 "caller": caller()}))["result"]

    async def result(self, job_id: str, offset: int = 0, limit: int = 100) -> dict:
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("offset must be >= 0; limit must be between 1 and 500")
        job = await self._ask({"type": "status", "job_id": job_id})
        view = self._view(job)
        if view["state"] != "succeeded":
            return view
        if job.get("job_type") == "transcribe":
            result = json.loads(Path(job["result_path"]).read_text(encoding="utf-8"))
            cues = result.pop("cues")
            result.update(cues=cues[offset:offset + limit], total_cues=len(cues), offset=offset,
                          next_offset=offset + limit if offset + limit < len(cues) else None)
        elif job.get("job_type") == "cut":
            # A long cut list is thousands of pairs; apply_cuts needs only the job_id, so the
            # frames come in pages like transcript cues, under a summary of what was done.
            cuts = job.get("cuts") or {"cuts_frames": [], "report": job.get("report")}
            frames = cuts.get("cuts_frames", [])
            tpf = cuts.get("ticks_per_frame")
            removed = sum(b - a for a, b in frames)
            result = {"kind": "rough_cut", "preset": job.get("preset", "aggressive"),
                      "speech_protection": bool((job.get("context") or {}).get("asr")),
                      "total_cuts": len(frames),
                      "removed_seconds": round(removed * int(tpf) / PPRO_TICKS_PER_SECOND, 1) if tpf else None,
                      "cuts_frames": frames[offset:offset + limit], "offset": offset,
                      "next_offset": offset + limit if offset + limit < len(frames) else None,
                      "ticks_per_frame": tpf,
                      "sequence_duration_frames": cuts.get("sequence_duration_frames"),
                      "report": cuts.get("report")}
        elif job.get("job_type") == "camera_cuts":
            cuts = job.get("cuts", [])
            result = {"kind": "camera_cuts", "media_path": job["media_path"], "fps": job.get("fps"),
                      "total_cuts": len(cuts),
                      "counts": {k: sum(c["kind"] == k for c in cuts) for k in ("cut", "dissolve", "fade", "flash")},
                      "cuts": cuts[offset:offset + limit], "offset": offset,
                      "next_offset": offset + limit if offset + limit < len(cuts) else None}
        else:
            return view
        return {"job_id": job_id, "state": "succeeded", **result}
