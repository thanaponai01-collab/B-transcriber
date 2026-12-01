---
name: rough-cut
description: "Rough-cut a Premiere sequence with CutDeck: remove the silence of a range on a copy, with one command and a named preset. Load when asked to rough cut, remove silence or dead air, or tighten the pauses of a sequence, and when adding or tuning a Rough Cut preset."
---

# Rough Cut

One command does what the panel's Rough Cut button does: it reads the marked range, finds the
silence, and cuts a copy. The source sequence is never edited.

```bash
python pp.py help rough_cut      # the arguments, and the presets with when to use each
```

Read that first, every time. The presets live in `cutdeck/rough_cut_presets.yaml` (name, when
to use it, the evidence behind it), so this page never lists them. Don't choose from memory.
The helper reads that file on every cut; `help` shows it as of the helper's start, so read the
file itself right after editing it.

## Do it

1. **Look.** `python pp.py list_project depth=1` for the sequence names. For a long-form cut
   (an hour or more), ask the user to save and restart Premiere first: Premiere keeps the memory
   a cut uses until it quits.
2. **Plan.** Analyse without touching the timeline:
   ```bash
   python pp.py rough_cut sequence="<name>" apply=false
   ```
   Add `in_ticks` and `out_ticks` for a range (they set the In/Out marks); without them the marks
   already on the sequence are used, and it refuses when there are none. Read `total_cuts` and
   `removed_seconds` against the range's length. Most of the range removed, or almost nothing,
   means the wrong reference track (`audio_track`, 0-based) or the wrong preset.
3. **Cut.** `python pp.py apply_cuts job_id=<job_id from step 2>` cuts the copy from that plan.
   Don't run `rough_cut` again to apply: that analyses twice. When no look at the plan is needed,
   steps 2 and 3 are one call: `python pp.py rough_cut sequence="<name>"`.
4. **Listen.** `python pp.py timeline_transcript sequence="<copy>" limit=1 -q "r['cuts_in_sound_count']"`.
   `sound` above zero is a cut through audible sound: read those entries before handing over.
5. **Report** the copy's name, the cuts and the seconds removed. Never export.

A long cut outlives a shell call's default two minutes (a 2 h sequence: about a minute to
analyse, one to three to cut, and more when a source is transcribed for the first time). Run
it in the background or with a long timeout. If the call is cut off, **never run it again**:
the helper finishes it anyway. `python pp.py list_project depth=1` shows the copy, and the last
`rough_cut` line of `output/premiere/premiere_commands.jsonl` holds the result and its `job_id`.

Applying saves the open project first. When the goal is to test the command, not to cut the
user's work, run it only in a copied project.

## What it is not

- Fillers (เอ่อ, อืม), repeated lines, restarts: `clean_speech`, after the rough cut.
- Choosing which sentences stay: `keep_words`, `plan_pieces`.
- An HKS draft: load `hks` first; its stage skills decide what is cut.

## When it refuses

It names the guard. Fix the cause; don't work around it.

- No In/Out marks: pass `in_ticks` and `out_ticks`.
- A clip on the reference track at another speed, offline media, or a nested sequence: pick
  another `audio_track`, or cut a copy of the sequence without that clip.
- "already processing": one helper job at a time. Wait for it.
- A cut that fails mid-way leaves a copy named `<name> (FAILED)`: delete it with
  `remove_rough_cuts` and plan again.

## Improve a preset

A preset is one entry in `cutdeck/rough_cut_presets.yaml` plus its overlay file (config keys
laid over `transcribe/config.yaml`). The helper and this command read that list on every cut,
so a new entry works with no code change and no helper restart. The panel's button always uses
`aggressive`.

1. **Start from a complaint about a real cut**: the user re-opened pauses, or tightened further
   by hand. Find that cut's job folder (`output/premiere/<job_id>/sequence.json`).
2. **Replay it offline**, no Premiere needed, with the old and the changed overlay:
   ```bash
   python -m cutdeck.rough_cut output/premiere/<job_id>/sequence.json --dry-run --overlay <overlay.yaml>
   ```
   It prints the cuts and the milliseconds removed. Add `--asr` when the job ran with speech
   protection.
3. **Score it against the user's own cuts.** The pause ruler counts the pause edits the user
   would still make after the preset (pause edits per minute, lower is better), on cuts the user
   made by hand:
   ```bash
   python scripts/timeline_listen/pause_ruler.py run --presets aggressive,<new> --family 1raceclub --split tune
   python scripts/timeline_listen/pause_ruler.py compare aggressive <new> --family 1raceclub --split tune
   ```
   Run it from the main checkout, where its stores are the defaults (from a worktree, pass the
   `--db`/`--levels` lines in PAUSE_RULER.md). It never transcribes. Develop on `tune`; open
   `heldout` once, with the pass line written first
   (`scripts/timeline_listen/PAUSE_RULER.md` says how, and which taste each family holds).
4. **Gate it.** `python -m pytest tests/test_cutdeck_sound_guard.py tests/test_cutdeck_rough_cut_command.py`
   runs every entry in the list: no audible sound inside a cut, silence still removed, the
   overlay file exists, and `help` shows it.
5. **Record it.** Put the numbers in the entry's `evidence`, the reasoning in
   `docs/rough-cut.md`, and a failed idea in `.owner/memory/`. An entry with no measurement is
   not ready for other agents.
6. **Prove it live** on a copied project (`verify-cutdeck`) before telling the user it is better.

A different taste for one show is a new entry with its own name, not a change to `aggressive`.
