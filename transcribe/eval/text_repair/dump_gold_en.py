"""English second listen of the gold clips: per Thai hyp cue, the English-decode cue text overlapping it.

Run from the main checkout (it has the models and gold audio): dump_gold_en.py gold_dump.json out.json"""
import json, sys, tempfile
from pathlib import Path
import yaml
from transcribe.db import store
from transcribe.eval import harness
from transcribe.pipeline import run as pipeline_run

clips = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
config = yaml.safe_load(Path("transcribe/config.yaml").read_text(encoding="utf-8"))
config["language"] = "en"
db = Path(tempfile.mkdtemp(prefix="text_repair_en_")) / "scratch.db"
store.init_db(db)
audio = {a.name: a for a, _ in harness._load_goldenset()}
out = []
for c in clips:
    en = pipeline_run.run_file(str(audio[c["clip"]]), config, db)
    cues = []
    for i, t in enumerate(c["hyp"]):
        heard = " ".join(e["text"] for e in en if e["end_ms"] > t["start_ms"] and e["start_ms"] < t["end_ms"])
        cues.append({"id": f"{c['clip']}#{i}", "text": t["text"], "english_listen": heard})
    out.append({"file": c["clip"], "cues": cues})
Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
