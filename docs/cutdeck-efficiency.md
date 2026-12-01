# CutDeck helper and commands: where the time goes (2026-11-29)

A profile of the helper, the panel and every `premiere_*` command, and the changes it points to.
The loop that carries these out is in [rsi-cutdeck-speed-prompt.md](rsi-cutdeck-speed-prompt.md).

## What was measured

- **Source:** the helper's command log, `output/premiere/premiere_commands.jsonl` and `.1`:
  15,682 finished calls from 2026-11-25 12:22 to 2026-11-29 02:22.
- **Two views.** "All" is every call. "Real" leaves out the bench and stress scripts
  (`short_route_bench.py`, `soak.py`, `stale_exp.py`, `animate.py`, `paste.py`, `paste2.py`,
  `cdv.py`) and the panel's own polling: 3,422 calls, 1,881 s of waiting. It still holds the
  inline calls those same sessions made between bench runs. Rankings below use
  "real" unless they say otherwise. The per-call figures in findings 2 (cost by cut count),
  4 and 5 use all callers, because the bench scripts add samples of the same commands.
- **Nesting.** A command the helper runs (such as `paste_pieces`) calls panel commands on the
  way. Each call was attached to the call that contains it, so a command's time splits into its
  children and its own time.
- **Live.** Only the helper round trip was timed live. Premiere had a template project with no
  sequence open and is shared between sessions, so nothing was opened to probe it.
- **Labels.** "Measured" means the number comes from the log or a live timing. "Read from code"
  means the cause was found by reading the code and has not been timed yet.

`tools/helper_log.py` gives the per-command table. The nesting view, the split by caller and the
size buckets came from a one-off script; folding them into `tools/helper_log.py` is round 1 of
the loop.

## Findings

### 1. `read_timeline` is the largest cost (measured)

| View | Calls | Seconds | Share of waiting |
|---|---|---|---|
| All | 1,941 | 2,042 | 36% |
| Real | 566 | 610 | 32% |

- Time follows the size of the answer. Real reads over 1 MB: 107 calls, 494 s, 5.0 s at the
  median. Reads under 200 KB: 346 calls, 47 s.
- Only 28 of 555 real reads asked for a range (`from_ticks` / `to_ticks`). The rest read the
  whole sequence.
- It dominates the commands built on it:

| Command | Mean per run | Spent in `read_timeline` |
|---|---|---|
| `timeline_transcript` | 3.9 s | 91% |
| `paste_from` | 8.6 s | 62% (5 reads) |
| `cut_words` | 34.4 s | 33% (2 reads, 5.6 s each) |
| `paste_pieces` | 20 to 32 s | 17 to 21% (10 reads) |

Why it is slow (read from code, `uxp/cutdeck/timeline/control.js` `readClip` and
`readTimeline`):

- Every clip costs 11 to 12 host calls, most awaited one after another: start, end, in, out,
  name, disabled, selected, speed, reversed, adjustment layer, project item, media path.
- The media path is looked up again for every clip. A sequence of 7,900 clips cut from a few
  files asks for the same few paths 7,900 times.
- A ranged read still visits every clip, but pays 1 to 2 calls for a clip outside the range
  instead of 12.
- The panel already has a second reader, `host/sequenceRead.js` `readSequence`, that reads a
  track's clips together, caches the media lookup and can skip fields. Rough Cut and Sync use
  it. The agent-facing command does not.
- The helper commands use little of what they read:
  - `paste_from` needs each clip's track, start and end, and the sequence's end. It reads the
    whole source once and the whole target three times to get them.
  - `timeline_transcript` uses audio tracks only, and of each clip its position, in, out,
    speed, disabled, reversed and media. With no `track` argument it reads every video track
    too. It needs the media path, so its gain is the single lookup per project item and the
    skipped video tracks, not a geometry-only read. Each page of a long transcript (`offset`,
    `limit`) reads the whole timeline again.

### 2. Half of `cut_copy` is spent before the cut is applied (measured)

- Real: 28 calls, 355 s, 12.4 s at the median. It is 65% of `cut_words` and 26 to 32% of
  `paste_pieces`.
- Each answer carries `elapsed_seconds`, a clock the panel starts after it has read the
  source, saved the project, copied the sequence, renamed the copy and filed it in its bin.
  The call's duration minus that clock is the cost of those five steps. Over the 74 logged
  runs it is 54% of all `cut_copy` time:

| Cuts in the run | Runs | Whole call | Before the cut is applied | Applying and reading back |
|---|---|---|---|---|
| 1 to 2 | 25 | 3.4 s | 2.5 s | 1.0 s |
| 3 to 9 | 18 | 10.1 s | 5.3 s | 4.8 s |
| 10 to 29 | 5 | 20.9 s | 8.1 s | 12.9 s |
| 30 to 79 | 25 | 12.5 s | 6.9 s | 5.6 s |

- The time before the cut does not follow the number of cuts. It follows the sequence: its
  size sets the source read, the save and the copy. Which of the five steps is largest is
  not in the log.
- The panel already times each of them (`nativeCut.js`, `timings`). `cutCopy` in
  `features/driver.js` drops `timings` from its answer. Returning it is a one-line change and
  splits the remaining unknown.

### 3. Saves stack up inside `paste_pieces` (read from code, sizes measured)

- `paste_pieces` saves the project before and after. The `cut_copy` it runs saves again before
  cutting. That is three saves a run.
- A save is 0.5 s at the median and 3.1 s at the 90th percentile. In the two real
  `paste_pieces` runs, its own two saves were 4.3 s of 20 s.
- The save inside `cut_copy` is one of the five steps in finding 2, so part of that cost may
  be this one.
- The saves exist because Premiere has quit mid-cut (PREMIERE_FACTS "Native Rough Cut,
  Premiere crash"). Which of the three is needed is a risk decision, not only a speed one. See
  "Choices for the user".

### 4. `select_clips` and `edit_clips` look up clips the slow way (read from code, sizes measured)

- `findClip` reads the whole track and asks every clip for its start, once per id. Selecting
  n clips on a track of m clips costs about n × m host calls.
- Measured: 200 or more ids take 5.3 s on average.
- 5 to 20 ids take 1.15 s on average, more than 60 to 200 ids do. Two causes fit and neither
  is timed: a few ids on a very long track (the n × m lookup), or the retry waits (250, 500,
  750 ms) after a short read, which PREMIERE_FACTS records right after `make_subsequence`.
- It is a small share: about 2% of real waiting.

### 5. `menu_command` has a 0.5 s floor (measured; cause read from code)

- 636 calls, 0.74 s at the median, 77% of it the helper's own time.
- `keys.run_focused` sleeps a fixed 0.4 s after focusing the timeline through
  `Window > Timelines > <name>`.
- PREMIERE_FACTS records menu items that returned and did nothing. So the wait should become
  a check that the focus landed, repeated until it has. It should not simply be removed.

### 6. The panel's status poll fills the command log (measured)

- The panel asks `hks_status` every 30 s, whether or not anyone is editing: 2,441 polls.
- `hks_status` is tabled as a `write`, so its whole answer is logged every time.
  `hks_status` is 75% of the current log's bytes and its `list_project` child another 13%.
  Both shares are of the current file; the older file was filled in about a day by bench runs.
- The log rotates at 10 MB and keeps one older file. On a day without bench runs most of
  what it holds is poll records, so it reaches back days where it could reach back weeks
  (an estimate, not measured). `cutdeck/save_diff.py` and `tools/helper_log.py` both read
  that log, so their history is as short.
- The poll also met "panel is busy" twice.

### 7. Most failures were two incidents (measured)

- 412 of 15,682 calls failed. 214 of those were one incident on 2026-11-26: for 75 minutes
  the panel polled `hks_status` and the helper answered "Unknown Premiere command", so the
  running helper's table lacked it. The `hello` version check did not catch the mismatch.
- About 100 were "The script object is no longer valid" on 2026-11-26, from one session's
  `stale_exp.py` and `live_review.py` runs.
- What remains is small: bad arguments, duplicate sequence names, a panel reload mid-call.

### Not bottlenecks (measured; do not spend a round on these)

| Suspect | Result |
|---|---|
| Helper round trip | 1.0 ms with the standard-library client, 2 ms through `Backend`. |
| A new connection per MCP call | Included in the 2 ms above. |
| Caching reads in the helper | The same read repeated with no logged write in between: 101 reads, 213 s (11%). That is an upper bound, because the user's own edits are not in the log, and a cache that misses one returns a wrong timeline. |
| `list_project`, `read_sequence`, `set_param`, `set_playhead` | 0.01 to 0.03 s each. |
| MCP server start | 1.3 s, once per session. |

### Not looked into

- `export_frame`: 735 real calls, 229 s, 0.24 s each. It is the second-largest real cost by
  total. Whether agents ask for frames in runs that one call could serve was not checked;
  round 1 of the loop checks it.
- `edit_text` (5.9 s, 85% its own time, 16 calls) and `export_sequence` (16 calls, up to 32 s).

## Improvements, in order of expected gain

Each is a candidate until a round of the loop measures it.

| # | Change | Where | What it should move |
|---|---|---|---|
| 1 | Add the nesting view, caller split and size buckets to `tools/helper_log.py`. Return `timings` from `cut_copy`. Time the phases of `read_timeline` in the panel and return them. Extend `tools/short_route_bench.py`, which already replays the paste routes on a scratch project, into a fixed replay of the read, cut and select commands. Check whether `export_frame` calls come in runs. | `tools/`, `features/driver.js`, `timeline/control.js` | Nothing by itself. It is the ruler for every row below. |
| 2 | One timeline reader in the panel with a choice of fields. A geometry read (track, start, end, in) skips name, selection, speed and media. Media is looked up once per project item. | `timeline/control.js`, `host/sequenceRead.js` | `read_timeline` on a large sequence. `timeline_transcript` gains from the media lookup, not from the geometry read. |
| 3 | Helper commands ask only for what they use: ranged and geometry-only reads in `paste_from`, `paste_pieces` and `arrange`; audio tracks only in `timeline_transcript` and the words commands built on it. | `cutdeck/commands/pieces.py`, `cutdeck/driver_commands.py` | `paste_from` (62% reads), `cut_words` (33%), `timeline_transcript` (91%), `paste_pieces`. |
| 4 | Split the time before a cut is applied (finding 2) with `timings`, then cut the largest of its five steps. | `timeline/nativeCut.js` | Every `cut_copy`, most on small cuts; `paste_pieces`, `cut_words`. |
| 5 | One pass over a track to resolve all ids in `select_clips` and `edit_clips`. A short poll instead of fixed retry waits. | `timeline/control.js` `findClip` | Large selections; the 1 s cost after `make_subsequence`. |
| 6 | Replace the fixed 0.4 s focus wait with a repeated check that the focus landed. | `cutdeck/keys.py` `run_focused` | About 0.4 s on each of 636 menu calls. |
| 7 | Keep the status poll out of the command log, or log it only when its answer changes. Poll only while the HKS section is shown. | `cutdeck/commands/hks.py`, `features/hks.js` | Log history from about 4 days to weeks; no speed change. |
| 8 | Make `hello` fail when the panel's command list and the helper's table differ. | `cutdeck/helper.py`, `helper_protocol.py` | The 75-minute version-skew incident cannot repeat silently. |

Architecture notes:

- The helper-side orchestration is sound. A composite is 13 to 32 round trips at 1 ms each;
  its cost is what each trip asks the panel to do, not the trips.
- The panel has two timeline readers with different speed and different fields (finding 1).
  One reader with field selection removes the slow path and the duplication together.
- `cutdeck/driver_commands.py` is 1,649 lines. Moving the remaining command families into
  `cutdeck/commands/` is already planned from the 2026-11-28 cleanup and is not repeated here.

## Choices for the user

These are not settled by an experiment.

1. **How many saves `paste_pieces` makes.** Three today. Fewer is faster; each one removed
   widens what a Premiere crash can lose.
2. **Whether the status poll is logged at all.** Logging it only on change keeps the record of
   gate state and gives the log its history back.
3. **How much a faster read may change `read_timeline`'s default answer.** A new optional
   `fields` argument changes nothing for existing callers. Making the light read the default
   is faster for agents that forget the argument, and changes what they get back.
