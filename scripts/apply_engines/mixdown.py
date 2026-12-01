"""Pass line 3: offline mixdown of a saved sequence (its reference audio track, the first switched-on track
with clips, through cutdeck/audio_extract.py), compared sample for sample after the int16 write.

    python scripts/apply_engines/mixdown.py A.prproj "seq A" B.prproj "seq B"
"""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

import compare_saved  # noqa: E402  (exact-tick reader)
from cutdeck.audio_extract import extract_mixdown  # noqa: E402
from cutdeck.sequence_model import Clip, Sequence, Track  # noqa: E402

TPF = 8467200000
OUT = ROOT / "output" / "apply-engines"


def sequence(path, name, tpf=TPF) -> Sequence:
    s = compare_saved.norm(path, name)
    tracks = tuple(Track(index=t["index"], muted=t["muted"], clips=tuple(
        Clip(path=c.get("media_path"), start_ticks=c["start"], in_ticks=c["source_in"], out_ticks=c["source_out"],
             enabled=not c["disabled"]) for c in t["clips"])) for t in s["audio_tracks"])
    end = max((c.end_ticks for t in tracks for c in t.clips), default=0)
    end = max(end, max((c["end"] for t in s["video_tracks"] for c in t["clips"]), default=0))
    return Sequence(ticks_per_frame=tpf, end_ticks=end, tracks=tracks)


def mix(path, name, tag, tpf=TPF) -> Path:
    wav = OUT / f"mix-{tag}.wav"
    extract_mixdown(sequence(path, name, tpf), str(wav), sample_rate=16000)
    return wav


if __name__ == "__main__":
    a = sf.read(mix(sys.argv[1], sys.argv[2], "a"), dtype="int16")[0]
    b = sf.read(mix(sys.argv[3], sys.argv[4], "b"), dtype="int16")[0]
    same = a.shape == b.shape and np.array_equal(a, b)
    print({"samples": [len(a), len(b)], "equal": bool(same),
           "sha256": [hashlib.sha256(a.tobytes()).hexdigest()[:16], hashlib.sha256(b.tobytes()).hexdigest()[:16]],
           "max_abs_diff": int(np.abs(a.astype(int)[:min(len(a), len(b))] - b.astype(int)[:min(len(a), len(b))]).max()) if len(a) and len(b) else None})
