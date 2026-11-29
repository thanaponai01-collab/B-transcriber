# Normal cut: cut on the sequence, not a copy (design, 2026-11-28)

Status: **DESIGN, not built.** Waiting for the owner's OK.

## The problem (owner, 2026-11-28)
"Rough Cut … I only use for cutting the silence part, that's what it's for. Other than that, just a
normal cut." Today every cut an agent makes goes the Rough Cut way. It clones the sequence, renames the
clone `… — CutDeck <id>`, files it in **CutDeck > Rough Cuts** and opens it. `cut_words`, `clean_speech`,
`keep_words` and `cut_copy` all call `cut_copy`, which calls `applyNativeCut`
(uxp/cutdeck/timeline/nativeCut.js:363). So removing three ums leaves a new sequence in the bin and
moves the editor off the sequence they were working on.

## Decision
| Task | Where it cuts | Change |
|---|---|---|
| Rough Cut, silence (panel button, `premiere_rough_cut` + `apply_cuts`) | **copy** in CutDeck > Rough Cuts | none |
| Remove words (`premiere_cut_words`) | **the sequence itself** | new default |
| Clean speech: fillers, repeats, restarts (`premiere_clean_speech`) | **the sequence itself** | new default |
| Cut frame ranges (`premiere_cut_copy` → new `premiere_cut`) | **the sequence itself** | new command; `cut_copy` stays for derivations |
| A Short from a rough cut (`keep_words`), `paste_pieces`, `arrange` | copy | none: these *make a new sequence* (derive-from-parent rule, HKS-X17) |

**Open question for the owner:** should `keep_words` stay a copy? I think yes, because a Short is a new
sequence. If you say no, it moves to the in-place row.

## Route: the Rough Cut engine aimed at the open sequence
A word cut almost always lands *inside* a clip, so it needs a razor. On Premiere 27.0 the options are:

| Route | Inside a clip? | Proof | Verdict |
|---|---|---|---|
| Rough Cut engine (clone-as-razor, then moves) | yes | LIVE on copies, up to 1,407 cuts / 10 lanes | **pick**: same edits, only the target changes |
| `edit_clips` lift/extract composite | no, only a range across an edit | LIVE 11-27 | no |
| Menu Sequence > Extract on In/Out, once per cut | yes | LIVE 11-21, one run, 1-2 s | fallback only: one menu call, In/Out and timeline focus per cut, takes the user's keyboard |
| UXP razor (`createRazorTrackAction`) | yes | 27.1 only, not installed | later: replaces the clone trick |

So `applyNativeCut` gets a `{ inPlace: true }` option. It skips `cloneSequence`, the rename and the move
to the bin, and runs the same `applyPlan`, `moveMarkers` and clip-by-clip read-back on `source`. It does
not open anything, because the sequence is already the one you are on. The source-audio guard and
`planCutApply` refusals run before any edit, as they do now.

## What changes on *your* sequence (true on the copy today too)
- **Split pieces' audio is unlinked from video.** A menu Extract keeps links; this route does not. Accepted
  (Rough Cut copies already work this way). If it bothers you in the edit, the 27.1 razor fixes it.
- **Markers:** a marker after a cut moves back with the cut. A marker inside a removed range is removed.
- **Undo:** a big cut is several Undo steps (razor batches, moves, markers), not one.
- **Fillers parked past the end** are removed again before it finishes, and the read-back checks this.
- **HKS gates:** the cut changes the sequence's cut hash, so it is ungated until the next handover. A copy
  would get a new GUID and be ungated anyway.

## When it fails halfway
On a copy, a failure only marks the copy FAILED. In place, a half-cut sequence is *your* sequence. The
honest safety net:
1. **Save first, always.** If the save fails, the in-place cut **refuses** (the copy route carries on without
   a save; this one must not).
2. The read-back compares every clip with the plan. On a mismatch the error says: "`<sequence>` is
   half-cut. The project was saved just before the cut: close without saving and reopen, or Undo." No
   rename to `(FAILED)`.
3. No Revert route is proven, and one menu Edit > Undo has undone the wrong thing before
   (PREMIERE_FACTS.md:310). So CutDeck does not try to undo for you.
4. The Premiere mid-cut crash is still OPEN. Save-first means a crash costs a restart, not work.

## Routing: make agents stop reaching for the copy
The engine option alone would change nothing, because agents are *told* to use the copy tools:
- `docs/PREMIERE_CONTROL_MAP.md:43` "Cut frame ranges out of a sequence → `premiere_cut_copy`" becomes
  `premiere_cut`. Rows 59-60 lose "on a copy". `cut_copy` gets a row of its own: "a *new* sequence that is
  a cut of another".
- `cutdeck/mcp_server.py` instructions (lines 44-52) say: silence → Rough Cut on a copy; any other cut →
  on the sequence.
- `cut_words` and `clean_speech` no longer need `result_name`. A `result_name` still means "cut a copy
  with this name", so old calls behave as before.
- Rule files that name `cut_copy` for *deriving* (hks-build HKS-X17, projects/hks/rules.md:104,
  1raceclub shorts-rules.md:128) are correct and stay.

## Steps and how each is proven
1. **Engine:** `applyNativeCut(..., { inPlace: true })`.
   Proof: `node --test tests/*.cjs`, plus a new fake-host test. The in-place run matches the frozen native
   golden, no sequence is created, and an unsaveable project refuses before any edit.
2. **Command:** `cut` in `cutdeck/driver_commands.py` ("destructive", one sequence name plus `cuts`) and
   in `features/driver.js`. Proof: helper argument tests, and `tests/cutdeck_route_proof.test.cjs` fails
   until step 4's row exists.
3. **Callers:** `_cut_words` and `clean_speech` call `cut` when there is no `result_name`.
   Proof: `pytest tests/test_cutdeck_mcp_backend.py` plus the word-cut tests.
4. **Live:** verify-cutdeck on a scratch project. Run 3 word cuts and a 400-cut list in place, read back,
   check that markers moved and the bin is untouched. Then add a PREMIERE_FACTS row "Native cut in place"
   and a CONTROL_MAP LIVE row.
5. **Docs/routing:** the CONTROL_MAP rows, the MCP instructions and FEATURES.md.
