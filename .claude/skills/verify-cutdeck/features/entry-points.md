# Ways in for agents and scripts

Every Premiere command has one way in, the helper, reached two ways: the terminal
`python pp.py` (or `from pp import pp` in Python), and `Backend().premiere(command, args)`.
Both must reach panel and helper-run commands alike.

## Sub-features

- `cli` (`pp.py`) runs a tabled command from a terminal and prints JSON. Every command takes its
  arguments as key=value (JSON or text, typed by the helper's table) or one JSON object; the
  helper refuses a key the command does not take. `help` lists the commands, `help <command>` one.
- `backend` is the Python call scripts use; `cdv.py call` is built on it.
- `helper-run` commands run in the helper, not the panel. screenshot, list_menu and
  list_key_commands work without the panel; menu_command/key_command with focus timeline,
  set_speed and edit_text also call panel commands, so they need it.

## How to get to it (user POV)

- `python pp.py <command> [key=value ...]`.

## Driving it with cdv.py

Preconditions:

- `C doctor` exits 0.

- **CLI, panel command.** Run `python pp.py read_sequence`. Exit 0 and JSON with the active sequence's `name`.
- **CLI, helper command.** Run `python pp.py list_menu query="Edit > Undo"`. Exit 0, `count` 1, keys `Ctrl+Z`.
- **Backend call.** Run `python -c "import asyncio;from cutdeck.ai_backend import Backend;print(asyncio.run(Backend().premiere('list_key_commands', {'query': 'undo'})))"`. The text names the user's `.kys` file.
- **Recorded.** Run `C call screenshot --label helper-only`. The recorded file holds a PNG path; open it to see Premiere.

Proven 2026-11-22 with this skill (run `20261122-000256-maintain-timeline`): CLI both kinds, MCP
list (48) and call through the real helper, recorded screenshot; `premiere_cli set_speed` failed its argument check (premiere_cli is
since replaced by `pp.py`, which takes key=value for every command).

## Gotchas

- A running helper answers from the table it loaded at start: after a table change, restart
  the helper before testing through it.
- `premiere_status` lists only panel commands; helper-run ones are not in it.
- The AI Assistant command spends the user's Adobe credits: do not run it to verify routing.
