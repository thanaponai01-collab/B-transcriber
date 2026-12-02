"""Run the production pipeline on the gold clips with audio; write hyp and ref tokens."""
import json, sys, tempfile
from pathlib import Path
import yaml
from transcribe.db import store
from transcribe.eval import harness
from transcribe.pipeline import run as pipeline_run

out = Path(sys.argv[1])
config = yaml.safe_load(Path("transcribe/config.yaml").read_text(encoding="utf-8"))
db = Path(tempfile.mkdtemp(prefix="text_repair_")) / "scratch.db"
store.init_db(db)
clips = []
for audio, ref in harness._load_goldenset():
    hyp = pipeline_run.run_file(str(audio), config, db)
    clips.append({"clip": audio.name, "ref": ref, "hyp": hyp})
out.write_text(json.dumps(clips, ensure_ascii=False, indent=1), encoding="utf-8")
print("clips", len(clips))
