# Rough Cut: current design and recovery

Current owner request (2026-10-11): improve reliability when Rough Cut stops midway
and leaves a failed sequence; leave enough context to recover the design next time.
Follow-up owner authorization: retire XML-file routes, separate shared services,
and improve the native path. This is a local source change; live confirmation is pending.

## Requirements
- Analyze the marked range; apply cuts to a copy, preserving the source sequence.
- Recover stale Premiere handles by reading fresh handles, including the first
  action of a split/move batch and the first action after a partial commit.
- Allow at most three fresh-read retries without progress; then report the stage
  and action, mark the copy FAILED, and prevent Resume from duplicating that copy.
- Only announce success after clip-by-clip read-back matches the pure cut plan.
- Newly analysed cuts carry source audio data; changed media, timing, speed, enabled state,
  track state or sequence duration must refuse before creating a copy.

## Current flow (source-traced)
```mermaid
flowchart LR
  button["Rough Cut / Resume"] --> feature["roughCut.js: job lifecycle"]
  feature --> workflow["workflow.js: capture audio tracks"]
  workflow --> helper["helper.py: persisted analysis job"]
  helper --> analysis["rough_cut.py: cut frames"]
  helper --> feature
  feature --> guard["workflow.js: compare source audio snapshot"]
  guard --> native["nativeCut.js: copy and edit"]
  native --> plan["cutPlanApply.js: pure plan and comparison"]
  native --> host["Premiere: fresh handles and transactions"]
  host --> native
```

| Edge / responsibility | Source |
|---|---|
| Button routing and feature construction | uxp/cutdeck/main.js:71,165-169 |
| Capture, persisted job and Resume | uxp/cutdeck/features/roughCut.js:90,151,180 |
| Native audio input; prepare/start | uxp/cutdeck/workflow.js:40,63 |
| Compare source audio before any copy/edit | uxp/cutdeck/workflow.js:84 |
| Persist sequence.json; launch analysis; return cuts | cutdeck/helper.py:277,440 |
| Pure cut plan and verification | uxp/cutdeck/timeline/cutPlanApply.js:132,163 |
| Native edit entry point (panel and agent calls) | uxp/cutdeck/timeline/nativeCut.js:294; uxp/cutdeck/features/driver.js:105 |
| Transactions owned in one place | uxp/cutdeck/host/project.js:26 |

## Failure and repair
Recorded live failures: stale move handles on 2026-10-01/06 and stale razor handles
on 2026-10-10 (nativeCut.js comments; git commits 6c1e185 and earlier).
The old recovery condition required an earlier action in the batch. At action 1,
it threw immediately; the copy was marked FAILED. This case is reproduced offline.
Both split and move loops now abort the empty transaction, reread, and retry the
same pending action. Partial batches still advance by the committed count.
Retries stop after three fresh reads without progress; progress resets the budget.
Other errors remain failures. No new Adobe API, queue, datastore or plugin seam.

The alternative was shrinking all 3,000-action batches. That may reduce handle age,
but does not repair a stale first action and adds transactions/reads to every run.
The chosen change keeps the existing batch sizes and adds bounded recovery.
This is reversible code, without a stored-data or public-API migration.

## Verification and remaining work
- Recipe: verification/rough-cut.md; tests use an exact XML-recut golden fixture.
- Includes first-action/mid-batch recovery, persistent failure, source preservation,
  432-cut/5-track scale, refusal, job persistence and failed-copy handling.
- Live Premiere remains required: offline fakes cannot prove host commit semantics.
- New cuts include source_sequence: native apply rereads audio and compares a canonical
  signature before cloning. Enumeration order is ignored; both panel and agent use this guard.
- Stale-source errors discard the panel result so a new cut reanalyses. Wrong sequence identity
  stays resumable. Older saved JSON results without snapshots retain the old checks.
- Filler setup/removal errors and commit failures are not automatically retried.
- Native razor is announced for 27.1 but unproven here (PREMIERE_FACTS.md:205).
  Replacing overwrite-as-razor requires an installed-host probe first.
- Historical docs/archive/HANDOFF_CUTDECK_NATIVE_ROUGH_CUT.md describes retired XML input and
  earlier split proposals; use this current map and workflow.js for today's flow.


## XML retirement
The helper is `python -m cutdeck.helper`; analysis is `cutdeck/rough_cut.py`,
source extraction is `cutdeck/audio_extract.py`, and tick/frame/window math lives in
`cutdeck/sequence_timing.py`. `sequence_model.py` validates JSON only.
The XML-file MCP `rough_cut` tool and helper submit route are retired; use
`premiere_rough_cut`, then `premiere_apply_cuts`. Prepared/ready XML jobs fail with a
replacement message. JSON jobs retain their persisted format. Protocol version is cutdeck-6.

`cutdeck.xml_bridge` is a compatibility launcher; `cutdeck.xml_recut` and cut_xml.ps1
are retirement messages. Production contains no FCP7 parser or rewrite engine.
The panel's installed manifest ID and saved-job key retain their historical names
to preserve installation and recovery identity; they do not select an XML route.
Historical XML fixtures are read only by tests/sequence_fixture.py; native output
remains checked against the frozen native golden. Project-file XML for .prproj
inspection, adjustment layers and color mattes remains a separate supported workflow.

Verification contract: verification/rough-cut-retirement.md; command:
`python scripts/check_rough_cut.py`. Reload the panel and restart the helper after this change.

## Sound guard: cut silence only (2026-10-12)
Problem: silence was whatever Silero VAD and the RMS gate did not call speech, so a held
vowel ("ahhhh") that scored as non-speech was cut, and a short island of real sound could be
dropped by the min-clip merge.
- `ingest.sound_runs` judges by loudness alone: a window 15 dB above the file's own noise
  floor (5th-percentile level, clamped to -65..-35 dB) seeds a run; the run grows while it stays
  6 dB above the floor (fading tails) and needs 100 ms of seed (clicks do not count).
  It reads the pre-denoise audio.
- `ingest(sound_guard_db=...)` unions those runs into the speech segments; the runs also
  travel on `IngestResult.sound_runs` into `build_cut_spans(protect=...)`, so
  `apply_min_clip_merge` never drops an island that overlaps one.
- Config: `cut.sound_guard_db/tail_db/min_ms` (config.yaml, on by default; null disables).
  `cutdeck.rough_cut.analysis_ingest_kwargs` is the single mapping used by analysis.
- The aggressive overlay uses 150 ms VAD/gate/silence thresholds and 60/40 ms pads, which are
  only safe because of the guard. Measured on 120 s of real audio: 10.6 s removed vs 5.2 s for
  standard, 0 audible 20 ms windows inside cuts. Aggressive is the default everywhere (panel, helper, MCP); standard stays selectable.
- Check: `python -m pytest tests/test_cutdeck_sound_guard.py` (synthetic held vowel, VAD blind
  to it, both presets; fails with the guard off). Not yet heard in live Premiere.

## Lag and the ripple question (2026-10-12)
- The razor is overwrite-by-clone: two 1-frame clones per cut per track, all removed again, then one
  move per surviving piece. Tens of thousands of edits on a long run, all kept in Premiere's undo.
- Panel bug fixed: the Transform tab polled every 150 ms even when idle (40 reads in 6 s); now 1 s.
  Check: `node --test tests/cutdeck_align_poll_rate.test.cjs`. Whether Premiere's own load is the
  rest of the post-cut lag is unmeasured.
- Native razor (27.1) remains the route that removes the clones; installed Premiere is 26.5.2.

## Speech protection from the sources' own transcripts (2026-11-22)
- With speech protection on (`--asr`), `analyze` first tries `_mapped_transcript` (cutdeck/rough_cut.py):
  when every enabled clip on the reference track plays a source file with a finished transcript in the
  shared store, those words are mapped through the clips onto the analysed range
  (cutdeck/timeline_transcript.py) and no ASR pass runs. Otherwise it transcribes the extracted WAV as before.
- Why: the WAV is a new file for every range, so its sha256 cache never hit, and transcribing cut audio
  gives different words from run to run (docs/TIMELINE_LISTEN.md).
- It takes the newest finished transcript of the file by sha256, **whatever engine, settings or age**
  (`store.latest_transcript_job`); word times are tightened to the source audio first.
- Not used when the caller passes its own mixdown (`mixdown_wav`): that audio is theirs.
- A source with no transcript yet is transcribed **whole, once** (base config, not the cut overlay) when
  the cut uses at least half of it (`SOURCE_SHARE`), the usual rough cut of a whole recording. So the
  owner's order (rough cut first) leaves every source transcribed for `premiere_timeline_transcript`.
  Below that share, the analysed WAV is transcribed as before.
- Live 2026-11-22, a 6-min scratch range: the same 119 cut spans, frame for frame, as the ASR run, in 15 s
  with no GPU. Test: `tests/test_cutdeck_timeline_transcript.py::test_rough_cut_maps_stored_source_transcripts_into_the_window`.

## Leaner rough cut: fewer micro-cuts, a short agent result (2026-11-22)
Owner request: make Rough Cut faster, more accurate and cheaper for agents; it crashed a lot lately; say
what the agent's call actually does.
- **What `premiere_rough_cut` does:** silence removal only, on one preset (all 16 recent jobs ran
  `aggressive`). Fillers, repeats and retakes are off in `config.yaml`; content choices are
  `premiere_keep_words`. The tool's description now says so.
- **No cut under 150 ms in `aggressive`:** `min_silence_ms` 119 → 249. A cut is the pause minus 100 ms of
  pads, so 119 left cuts of 1-4 frames. Measured on the real 32-min `YT editing v4 (Claude)` range
  (job e705c7bb; the old setting reproduced the stored 596 cuts exactly): 596 → 401 cuts, 441.6 → 428.5 s
  removed, analysis 35 s either way. Second check, the 2 h range of job 3826e209 (no speech protection; old
  setting again exact): 1,731 → 1,407 cuts, 3,886.9 → 3,861.6 s removed. Every dropped cut was a jump cut on every track and two razor
  clones per track plus a move per piece. Not yet heard or applied in live Premiere.
- **`get_result` for a rough cut** returns `total_cuts`, `removed_seconds`, `preset`, `speech_protection` and
  one page of `cuts_frames` (the transcript `offset`/`limit`, default 100). Before, it returned the whole
  list: 9 KB for 596 cuts, 29 KB for 1,731. `apply_cuts` needs only the `job_id`, and the server
  instructions now say poll, then apply. Test: `tests/test_cutdeck_mcp_backend.py::test_cut_job_result_is_the_cut_list`.
- **Timings log:** `applyNativeCut` printed `timings (s): [object Object]`; it now prints the JSON.
- **Crash (still OPEN, PREMIERE_FACTS.md):** the two crashes of 2026-11-22 died within one second of the
  first clone commits on a fresh copy: at 15:12:46 on the read right after "make razor fillers" (10
  actions), at 14:44:55 before the first razor batch finished building, in a Premiere session started 40 s earlier.
  So neither batch size nor "use a fresh session" explains it. Untested hypothesis: editing the copy before
  Premiere settles after a commit. Fewer cuts mean fewer edits, not a crash fix.
- **Live 2026-11-22, run `20261122-162003-rough-cut-crash-hw`** (`Editing`, 2 h, 10 lanes, 27.0.0):
  - The 150 ms cut list (1,407 cuts) applied twice with a clean clip-by-clip read-back.
  - Five heavy runs back to back, no crash: the crash is not reproduced, so it stays OPEN.
  - Where a run's time goes (new timings line): re-reading the copy between batches 50-79 s, the razor 33-43 s,
    removing pieces 3-5 s, 17,000 moves under 1 s, read-back 4-5 s, opening the copy 7-10 s.
  - **Hardware.** Premiere does not give back what a cut uses: after the five runs it held 32.1 GB private,
    more than the 31.7 GB of RAM, and every run was slower than the last (103 → 190 s for the same list).
    Analysis of the same 2 h range (offline, no speech protection): 70 s on one CPU core of 24, no GPU,
    4.4 GB peak in Python (freed when it ends; the 16 kHz audio itself is 0.46 GB).
  - So: run a long-form rough cut in a freshly started Premiere, saved first, and not after other heavy cuts
    in the same session. `apply_cuts` and `cut_copy` now say so to agents. The clean-session numbers (memory
    before and after one cut) still need a run right after a Premiere restart.
- **Clean session, run `20261122-165442-rough-cut-clean-memory`** (Premiere restarted, commit sampled):
  the project alone held 25.0 GB once open. One 2 h cut (1,407 cuts) took 74 s (reads 34 s, razor 26 s)
  against 120-137 s for the same list in the loaded session, and added 6.6 GB that deleting the copy did
  not give back. Rule: one long-form cut per Premiere session, saved first.
- **`remove_rough_cuts`** (new, destructive): deletes copies from CutDeck > Rough Cuts by exact name, never the
  active sequence, one undo step (`FolderItem.createRemoveItemAction`). Used live to delete the eight test copies.
  Test: `tests/cutdeck_control.test.cjs` "remove_rough_cuts deletes only copies...".

## One command and a preset list for agents (2026-12-01)
Owner request: Rough Cut felt fixed to the panel; make it easy for agents and able to improve.
- **Gap found:** since the MCP server was removed (#277) no command started a rough cut. An agent had to
  write Python (`Backend().premiere_rough_cut`, poll `status`, then `apply_cuts`), and the two presets were
  names hardcoded in `helper.py`.
- **`rough_cut`** (`cutdeck/commands/rough_cut.py`): read the range → `prepare` → `start` → wait → `apply_cuts`,
  one `pp.py` call. `apply: false` returns the plan and its `job_id`. `sequence`, `in_ticks`, `out_ticks` remove
  the need for someone to set the timeline up first. It uses the panel button's own job requests, so the
  one-job lane, the source guards and the stale-source check are the same.
- **Presets are data:** `cutdeck/rough_cut_presets.yaml` (name, overlay file, description, use_when, evidence).
  The helper's check and the overlay it passes read it on every cut, so a new preset is a file edit; the
  command's help lists the presets as of the helper's start. The panel's button still always sends `aggressive`. `tests/test_cutdeck_sound_guard.py` and `tests/test_cutdeck_rough_cut_command.py` run every entry.
- **Skill:** `.claude/skills/rough-cut/SKILL.md` holds the steps and the improve-a-preset loop, and points at
  `pp.py help rough_cut` for values instead of copying them.
- A command's `run` gets the helper's dispatch only when its `Command.jobs` is true (`cutdeck/commands/core.py`).
- `Backend.premiere_rough_cut` stays as the start-and-return call the job tests use.
- Live: PREMIERE_FACTS route proof row `rough_cut` (plan-only, then the full default call on a copied project).
  Not run live: a long-form cut and a first-time source transcription through this command.

## Pause ruler: presets against the user's own cuts (2026-12-01)
- `scripts/timeline_listen/pause_ruler.py` counts the pause edits the user would still make after a preset,
  on the user's hand cuts with no CutDeck rough cut (`edge_set.json`'s sources). Rules, pass lines and results:
  `scripts/timeline_listen/PAUSE_RULER.md`; the skill's "Improve a preset" loop uses it.
- Round 1, vertical 1RaceClub cuts: aggressive 16.9, standard 23.8 pause edits per kept minute on heldout
  (+6.9 [+1.6, +11.8]). The user cuts tighter than both: most left is Rough Cut's own 40/60 ms pads beside
  pauses it cut (97 of 131 runs for aggressive), then pauses under 250 ms (34).
- HKS finals cannot be scored yet (raw broadcast parked on A1), and no long-form YouTube hand cut is in the set.
