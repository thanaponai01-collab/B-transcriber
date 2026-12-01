"""One decode pass over the TVSpeech test wavs with the production pipeline (run_file_job,
resident Engine A, word_align off, scratch DB). Writes out/<name>.jsonl:
{audio_id, final (production text, cues joined by space), raw (engine-A cue tokens, same run), secs}.
usage: run_pass.py --name N --db scratch.db --model PATH [--set k=v ...] [--limit N] [--direct N]
Run from the repo worktree (cwd) so `transcribe` imports from it."""
import argparse, sys, json, time, yaml, os, copy
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
R2 = Path(os.environ.get("TVSPEECH_DIR", "output/tvspeech"))
p = argparse.ArgumentParser()
p.add_argument("--name", required=True); p.add_argument("--db", required=True)
p.add_argument("--model", required=True); p.add_argument("--config", default="transcribe/config.yaml")
p.add_argument("--set", action="append", default=[]); p.add_argument("--limit", type=int, default=0)
p.add_argument("--direct", type=int, default=0, help="also call the adapter directly on the first N utterances")
a = p.parse_args()
db = Path(a.db)
assert not db.exists(), "fresh DB required (no cache)"
assert "transcriber.db" not in str(db)
import torch
from transcribe.db import store
from transcribe.pipeline import run as pipeline_run, engine_run
from transcribe.contracts import EngineInput
cfg = yaml.safe_load(Path(a.config).read_text(encoding="utf-8"))
cfg["word_align"]["enabled"] = False
cfg["store"] = {"path": str(db)}
cfg["engines"]["faster_whisper"]["model_id"] = a.model
for o in a.set:
    d, _, raw = o.partition("="); *par, leaf = d.split("."); n = cfg
    for x in par: n = n.setdefault(x, {})
    n[leaf] = yaml.safe_load(raw); print(f"[override] {d} = {n[leaf]!r}", flush=True)
assert cfg["engine_a"] == "faster_whisper" and cfg["engine_b"] == "passthrough"
assert not (cfg.get("self_ensemble") or {}).get("enabled") and not (cfg.get("coverage_guard") or {}).get("enabled")
print("[engine cfg]", json.dumps(cfg["engines"]["faster_whisper"]), "batch", cfg["engine_batch_size"], flush=True)
meta = json.load(open(R2 / "out" / "meta.json", encoding="utf-8"))
if a.limit: meta = meta[:a.limit]
store.init_db(db)
device = "cuda"
t_load = time.perf_counter()
eng = engine_run.build_engine("faster_whisper", device, cfg); eng.load()
print(f"[load] {time.perf_counter()-t_load:.1f}s", flush=True)
out = open(R2 / "out" / f"{a.name}.jsonl", "w", encoding="utf-8")
t0 = time.perf_counter()
try:
    for i, m in enumerate(meta):
        wav = str(R2 / "wav" / (m["audio_id"] + ".wav"))
        t = time.perf_counter()
        sha = store.sha256_of_file(wav)
        job_id, toks = pipeline_run.run_file_job(wav, cfg, db, sha256=sha, engine_a=eng)
        conn = store.connect(db)
        er = store.get_engine_result(conn, job_id, "a"); conn.close()
        raw = [x["text"] for x in json.loads(er.tokens_json)]
        rec = dict(audio_id=m["audio_id"], final=" ".join(x["text"] for x in toks), raw=" ".join(raw),
                   secs=time.perf_counter() - t)
        if i < a.direct:
            res = eng.transcribe(EngineInput(audio_path=wav, language_hint="th"))
            rec["direct"] = " ".join(x.text for x in res.tokens)
        out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()
        if i % 20 == 0:
            print(f"[{i+1}/{len(meta)}] {rec['secs']:.1f}s total {time.perf_counter()-t0:.0f}s", flush=True)
finally:
    out.close(); eng.unload()
    print(f"[done] pass wall {time.perf_counter()-t0:.0f}s (excl. load)", flush=True)
