"""Harness golden master for the debloat passes: per-clip metrics of one eval run, exactly.

    python tools/debloat/golden.py --main <main checkout> OUT.json

Runs the eval harness as an experiment against a copy of the main checkout's database (no
baseline row is written there), with the main checkout's gold audio and models, and writes
every clip's metrics. Two captures at one head must be identical; a debloat PR must match.
"""
import argparse, json, shutil, sqlite3, subprocess, sys
from pathlib import Path

ROOT = Path.cwd()  # the checkout being measured; run from its root


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--main", type=Path, required=True)
    ap.add_argument("out", type=Path)
    a = ap.parse_args()
    gold = ROOT / "transcribe/eval/goldenset"
    for f in (a.main / "transcribe/eval/goldenset").iterdir():
        if f.suffix.lower() in (".wav", ".mp3", ".flac") and not (gold / f.name).exists():
            shutil.copy2(f, gold / f.name)
    if not (ROOT / "models").exists():
        subprocess.run(["cmd", "/c", "mklink", "/J", str(ROOT / "models"), str(a.main / "models")],
                       check=True, capture_output=True)
    db = a.out.with_suffix(".db")
    shutil.copy2(a.main / "transcriber.db", db)
    run = subprocess.run([sys.executable, "-m", "transcribe.eval.harness", "--config",
                          "transcribe/config.yaml", "--db", str(db), "--experiment"], cwd=ROOT,
                         env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    con = sqlite3.connect(db)
    rid = con.execute("SELECT max(id) FROM eval_run").fetchone()[0]
    clips = {k: json.loads(m) for k, m in con.execute(
        "SELECT clip_key, metrics_json FROM eval_clip WHERE eval_run_id=? ORDER BY clip_key", (rid,))}
    con.close()
    a.out.write_text(json.dumps({"exit": run.returncode, "clips": clips}, indent=1, sort_keys=True,
                                ensure_ascii=False), encoding="utf-8")
    db.unlink()
    print(f"exit {run.returncode}, {len(clips)} clips -> {a.out}")


if __name__ == "__main__":
    main()
