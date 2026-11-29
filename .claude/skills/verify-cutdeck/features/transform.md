# Transform of selected clips

The panel's Transform tools act on the selected clips: set position, scale or rotation; move the
anchor to one of nine points while the picture stays put; align or distribute clips to the frame
or the selection, or the whole selection to the frame as one group. Agents read the selection
with `inspect_selection` and write Motion with `set_param` (effects.md).

## Sub-features

- `inspect` reads each selected clip's Motion values and sizes.

## How to get to it (user POV)

- The CutDeck panel's Transform page.
- MCP tools `premiere_select_clips` then `premiere_inspect_selection`.

## Driving it with cdv.py

Preconditions:

- Baseline from the index. Nothing selected in any other sequence.

- **Select.** Run `C call select_clips '{"sequence": "CutDeck verify (scratch)", "clips": ["V1@0"]}'`. The reply's `selected` is `["V1@0"]`.
- **Inspect.** Run `C call inspect_selection --label before`. One item, `transform.rotation.value` 0, `source_size` 1080x1920.
- **Deselect.** Run `C call select_clips '{"sequence": "CutDeck verify (scratch)", "clips": []}'`.

Proven 2026-11-22 with this skill (run `20261122-000256-maintain-timeline`): select, inspect, deselect.

## Gotchas

- `inspect_selection` reads the SELECTION in the active sequence, not a named clip. Always select
  on the scratch first and clear the selection at the end.
- With nothing selected, `inspect_selection` lists every video clip; `has_selection` is the truth,
  not `selected_count`.
