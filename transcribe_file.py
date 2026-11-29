"""One-command entry point: process an audio file and export its subtitles.

Usage:
    python transcribe_file.py path\\to\\audio.wav
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "transcribe" / "config.yaml"
DB = ROOT / "transcriber.db"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser()
    parser.add_argument("audio")
    parser.add_argument("--review-passages", action="store_true", help="Recheck suspicious passages and create a local audio review")
    parser.add_argument("--layout-profile", type=Path, help="Personal subtitle display profile")
    args = parser.parse_args()

    result = subprocess.run(
        [sys.executable, "-m", "transcribe.pipeline.run", args.audio,
         "--config", str(CONFIG), "--db", str(DB)],
        cwd=ROOT,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    print(result.stdout, end="")
    print(result.stderr, end="", file=sys.stderr)
    if result.returncode != 0:
        sys.exit(result.returncode)

    job_id = None
    for line in reversed(result.stdout.splitlines()):
        if line.startswith("JOB_ID="):
            job_id = line.split("=", 1)[1].strip()
            break
    if job_id:
        export_args = [sys.executable, "scripts/export_job.py", job_id, "--db", str(DB)]
        if args.layout_profile:
            export_args += ["--layout-profile", str(args.layout_profile.resolve())]
        subprocess.run(export_args, cwd=ROOT, check=True)
        if args.review_passages:
            subprocess.run([sys.executable, "-m", "tools.recheck_subtitles", job_id,
                            "--db", str(DB), "--config", str(CONFIG),
                            "--output", str(ROOT / "output" / f"review-{job_id}")],
                           cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
