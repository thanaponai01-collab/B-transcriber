"""Keep Premiere's own crash data when the CutDeck panel vanishes with a command in flight.

Premiere's crash reporter (Sentry) writes into `%LOCALAPPDATA%\\Temp\\Adobe\\Premiere Pro\\<version>\\SentryIO-db`:
the live run's breadcrumbs (`<id>.run`), and after a crash a dump (`reports`, `attachments`,
`external\\<id>.envelope.acr`) that it uploads and deletes within seconds. The UXP log
(`%APPDATA%\\Adobe\\Premiere Pro\\Logs\\UXPLogs_*.log`) holds the panel's last console lines; only the
ten newest survive. Both paths seen live 2026-11-26 and 2026-11-30 (docs/PREMIERE_FACTS.md).

So: copy at once, then keep copying whatever appears for `watch_s` seconds.
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time

WATCH_S = 30.0
LOG_TAIL = 256 * 1024  # the last 30 s of a UXP log were under 11 KB on 2026-11-30


def sources() -> tuple[list[Path], Path]:
    """Premiere's Sentry databases (one per version) and its log folder."""
    local, roaming = Path(os.environ.get("LOCALAPPDATA", "")), Path(os.environ.get("APPDATA", ""))
    return sorted((local / "Temp/Adobe/Premiere Pro").glob("*/SentryIO-db")), roaming / "Adobe/Premiere Pro/Logs"


def premiere_running() -> bool | None:
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Adobe Premiere Pro.exe"], capture_output=True,
                             text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return "Adobe Premiere Pro.exe" in out


def _mirror(src: Path, dest: Path) -> None:
    """Copy every file under src that dest lacks or holds at another size. A locked or half-written
    file is skipped and tried again on the next pass."""
    for file in src.rglob("*"):
        try:
            if not file.is_file():
                continue
            to = dest / file.relative_to(src)
            if to.exists() and to.stat().st_size == file.stat().st_size:
                continue
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, to)
        except OSError:
            pass


def _log_tails(logs: Path, dest: Path) -> None:
    # two files: a 5 MB log rolls over into a new one under the same Premiere run
    for log in sorted(logs.glob("UXPLogs_*.log"))[-2:]:
        try:
            with open(log, "rb") as f:
                f.seek(max(0, log.stat().st_size - LOG_TAIL))
                tail = f.read()
            dest.mkdir(parents=True, exist_ok=True)
            (dest / log.name).write_bytes(tail)
        except OSError:
            pass


def _run(dest: Path, commands: list[str], watch_s: float) -> None:
    try:
        dbs, logs = sources()
        note = {"time": datetime.now().astimezone().isoformat(timespec="milliseconds"), "in_flight": commands}
        for db in dbs:  # first: the dump is the file that disappears
            _mirror(db, dest / "sentry" / db.parent.name)
        note["premiere_running_at_loss"] = premiere_running()
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "lost.json").write_text(json.dumps(note, indent=1), encoding="utf-8")
        _log_tails(logs, dest / "uxp")
        end = time.monotonic() + watch_s
        while True:
            for db in dbs:
                _mirror(db, dest / "sentry" / db.parent.name)
            if time.monotonic() >= end:
                break
            time.sleep(0.5)
        _log_tails(logs, dest / "uxp")
        note["premiere_running_after_watch"] = premiere_running()
        (dest / "lost.json").write_text(json.dumps(note, indent=1), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - evidence is best effort; the helper must keep serving
        print(f"crash capture: {e}", flush=True)


def capture(folder: Path, commands: list[str], watch_s: float = WATCH_S) -> threading.Thread:
    """Start the capture into `folder/<time>` on its own thread and return at once."""
    dest = folder / datetime.now().strftime("%Y%m%d-%H%M%S")
    print(f"crash capture: {', '.join(commands)} in flight; keeping Premiere's crash data in {dest}", flush=True)
    thread = threading.Thread(target=_run, args=(dest, commands, watch_s), daemon=True)
    thread.start()
    return thread
