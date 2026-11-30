# Compile a sequence offline (compile_sequence)

Builds a whole new sequence from a spec offline, from the saved `.prproj`, onto a seed
sequence's tracks. It then imports it in one `importSequences` call, so one Edit > Undo removes it.
Nothing is placed through the panel one clip at a time. The HKS draft (`cutdeck/hks_assemble.py`)
is built this way.

## Sub-features

- Body, covers and bed: each item copies a clip of `media` already on some timeline of the saved
  project, re-timed to `in_ticks`/`out_ticks` at `at_ticks` on track `v` / `a`; a `v` + `a` item is linked.
- `like`: copy a video clip by position (Graphics, titles, adjustment layers).
- `motion`, `effects`, `disabled` on video; `level` (linear Volume Level) on audio.
- The seed gives tracks and settings only; its clips are not copied.

## How to get to it (user POV)

- MCP tool `premiere_compile_sequence`; `python -m cutdeck.premiere_cli compile_sequence req.json`.
- HKS: `python -m cutdeck.hks_assemble <day> --check --out req.json`, then the line above.

## Driving it with cdv.py

It reads the **saved** project and writes a new sequence into it, so run it on a fixture copy (ask
the user before `fixture-copy`), never on the user's project: `save: true` saves the active project.

Preconditions:

- `C start --label compile-sequence`, then `C fixture-copy` (the copy is the active project).
- `C call read_timeline '{"sequence": "fixture simple", "effects": "params"}'`: note the A1 clip id
  and its Volume component (`Internal Volume …`) and Level param index.

- **Give the media a level.** `C call set_param '{"sequence": "fixture simple", "clip": "<A1 id>", "component": <Volume>, "param": <Level>, "value": 0.0112}'`, then read back Level 0.0112.
- **Compile.** `C call compile_sequence '{"seed_sequence": "fixture layered", "name": "CutDeck verify compile", "save": true, "items": [{"media": "verify-clip-1080x1920-30fps.mp4", "in_ticks": "0", "out_ticks": "508032000000", "at_ticks": "0", "v": 0, "a": 0, "level": 0.00398}, {"media": "verify-clip-1080x1920-30fps.mp4", "in_ticks": "0", "out_ticks": "508032000000", "at_ticks": "508032000000", "v": null, "a": 1, "level": 0.0447}]}'`. Reply: `video_clips` 1, `audio_clips` 2, `links` 1.
- **Read it back.** `C call read_timeline '{"sequence": "CutDeck verify compile", "effects": "params"}'`: V1/A1 2 s at 0 linked, A2 2 s at 2 s, Level 0.00398 on A1 and 0.0447 on A2 (-33 / -12 dB).
- **Source untouched.** `fixture simple` A1 still reads Level 0.0112.
- **Remove it.** `C call menu_command '{"path": "Edit > Undo", "focus": null}'` once; `C call list_project '{"depth": 1}'` has no `CutDeck verify compile`. Undo once more for the `set_param`, read back.
- `C cleanup`; tell the user the fixture copy stays open.

Without a fixture master (`fixture.py build` refuses when the local test clip's hash differs from
the manifest), the same proof runs in a throwaway project: `C call create_project` under
`output/verify-cutdeck/compile-proof/`, then the compile with `src` = a copy of the golden
`keys-increase-clip-volume/after.prproj` whose media paths point at `output/verify-cutdeck/media`
(no `save`, no `set_param`: its `fixture simple` A1 already has a level). Proven that way
2026-11-30 (run `20261130-162253-compile-sequence-level`): Levels 0.00398 / 0.0447 read back, one
Undo left the project empty. That project stays active afterwards, so `cleanup` cannot reopen the
user's sequence: tell the user to switch back. The body, a `like`-cloned Graphic, Motion and a grafted effect were proven 2026-11-30 (run
`20261130-145812-compile-sequence`, PREMIERE_FACTS "compile_sequence").

## Gotchas

- `level` is set on a copy of a clip that already has a Volume Level; if no clip of that media has
  one, it is refused ("set its level once in Premiere and save").
- Media must sit on a timeline in the saved project: a file only in a bin is refused.
- The seed needs as many tracks as the items use (HKS: 2 video, 6 audio).
- `name` must differ from the seed. Every `<Name>` equal to the seed's in the file is renamed in
  the compiled copy, so don't seed from a sequence whose name is also a bin or clip name.
