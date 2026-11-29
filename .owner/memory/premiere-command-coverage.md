---
name: premiere-command-coverage
status: open
updated: 2026-11-29
---

# Mapping Premiere's internal command layer (coverage ledger, Round 1)

## What we know

- Premiere ships its menus as plain text: `Settings/EveScripts/Menus/*.eve` map every menu label to its internal command (`idName: 'cmd.sequence.lift'`, or a numeric `id:`). `*.adam.eve` beside them are the dialog and preferences templates, each control in file order. No decompiling is needed for names, ids or dialog fields.
- The user's `.kys` lists every bindable command (1,516 on 27.0.0.88), bound or not; the factory `.kys` lists only bound ones (410). `cutdeck.keys.load` skips unbound items, so it is not a catalogue.
- Non-menu commands have no display name keyed by command name in the zdictionary; that join lives in code. Leave `display` empty rather than guess.
- The live Win32 menu (462 items) joins the `.eve` by path for 70% of items (308 of 440 kept); the rest are added at runtime (File > New > Project..., Team Project, labels renamed by the user). They keep their Win32 id as `menu:<path>` rows. `list_menu` caps its reply at 400 items; `cutdeck.menu.items()` does not.
- Live menu items hold private data (recent file paths, sequence names under Window > Timelines, the account email under Help > Sign Out): `catalogue.PRIVATE` drops them. Never commit a raw live menu read.
- The command log is a weak use signal for internal commands (16 Undo calls is the top): it records CutDeck calls, not hand edits. Agent use by CutDeck command: hks_status, list_project, then set_param (762).
- The idle-clock probe (`GetLastInputInfo` vs an injected F24) was INCONCLUSIVE on 2026-11-29: the control (no key) also read under 1 s of idle, because someone was giving input.
- The 1,417-command Control Surface read of 2026-10-16 is gone; the `harness-temp/commands-*.json` files are the synthetic harness's own output (`test.command.N`), not that read.

## Tried

- 2026-11-29: catalogue + ledger + snapshot/diff + offline replay built, no Premiere used except one read-only `menu.items()`. Ledger baseline: LIVE 30, DID-NOTHING 3, REFUSED-by-rule 82, GAP 665, lead-only 1,001, LIVE-MODELLED 0. Tools: `file:tools/premiere/catalogue.py`, `file:tools/premiere/ledger.py`, `file:tools/premiere/replay.py`.

## When to retry

- Re-run `tools/premiere/catalogue.py` and `ledger.py` on every Premiere update (27.1 Beta); `cdv.py doctor` flags a changed build or command table.
- Re-run the idle probe when the user is away (idle > 5 min before it starts).
