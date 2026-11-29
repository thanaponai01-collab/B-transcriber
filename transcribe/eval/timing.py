"""Run the pipeline on one file and return Engine A's raw words and the final cues.

The timing judge (transcribe/eval/judge/prepare.py) calls ``_run``. The ruler that used to live
here scored word edges against onsets read from the same waveform that word_align's snap reads,
so it could not judge the snap. It was removed on 2026-11-29 (docs/MEASUREMENT.md).
"""
from __future__ import annotations

import json
from pathlib import Path


def _run(path: str, config: dict, db: Path) -> tuple[list[dict], list[dict]]:
    from transcribe.db import store
    from transcribe.pipeline import run as pipeline_run
    job_id, cues = pipeline_run.run_file_job(path, config, db)
    conn = store.connect(db)
    try:
        raw = store.get_engine_result(conn, job_id, "a").raw_words_json
    finally:
        conn.close()
    return json.loads(raw) if raw else [], cues
