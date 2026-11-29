# Personal subtitle layout

Display formatting has its own entry point. It trains no model and imports no
reference answers into recognition prompts.

## Learn and apply display preferences

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tools.subtitle_layout learn 'output/Short1 mine.srt' 'output/Short2 mine.srt' 'output/Short3 mine.srt' --output output/style.json
.\.venv\Scripts\python.exe -X utf8 -m tools.subtitle_layout apply source.srt --profile output/style.json --output formatted.srt
```

The profile learns a wrap threshold and typical line size from manual captions.
It records reference hashes and descriptive cue-duration statistics, but does not
learn word replacements or impose new timings. Wrapping uses the existing Thai
bound-unit rules, keeps Latin words intact, and preserves existing authored line
breaks. It is a display preference model, not a learned semantic phrase model or
speaker diarization system. Maximum two generated lines; an indivisible long term
may remain longer than the preferred line size.

The normal entry point applies a profile:

```powershell
.\.venv\Scripts\python.exe transcribe_file.py clip.mp3 --layout-profile output/style.json
```

`scripts/export_job.py --layout-profile output/style.json` also applies the layout
to SRT/VTT exports. Its exports honor saved corrections.

## CFD 95 layout evaluation, 2026-09-18

The layout profile was fitted on three older corrected clips: 65 captions,
26 multiline; target line size 16 characters, wrap threshold 26 characters.
CFD 95 was excluded from profile fitting. On its corrected text and cue timings,
the layout-only evaluation finds 20 of 22 multiline cues, adds six extra wraps,
misses two, and matches 59/79 layouts exactly. This is not end-to-end ASR accuracy.
The separately formatted 63-cue machine transcript has 29 multiline captions;
its words and timing remain unchanged.

Artifacts: `output/shorts-targeted-review/layout-profile.json`, `layout-evaluation.json`,
`shorts.layout.srt`.
