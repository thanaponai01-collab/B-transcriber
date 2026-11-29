# Premiere coverage rounds: what each live probe should show, written before it ran

## Round 2b (tool): ledger model from goldens

Offline only. The two LIVE-MODELLED rows had null preconditions, effect, undo and cost although their
goldens hold them; the four Effect Controls goldens (`cutdeck:*`) were in no table.
Pass: `ledger.py --check`, the features drift test and the offline replay all pass after regeneration.

## Round 3 (command): transitions in Effect Controls, read and set in place

Written 2026-11-29 before the live run, on a fresh fixture copy, `fixture simple` (V1 0-6 s, A1 0-6 s).

| Probe | Expect | Pass line | Wrong if |
| --- | --- | --- | --- |
| P1 read: `add_transition` Cross Dissolve (`AE.AE_Impact_Dissolve`) on V1@0 end, then `read_timeline effects=params` | V1 lists one transition `V1~<5 s>`, 5.0-6.0 s, with a name and match name; its effects show the 19 params the save holds (Ease In 34) | id and times equal the save's transition start/end | no transition listed, or times differ from the save |
| P2 set own setting: `set_param` on `V1~<start>`, component `AE.AE_Impact_Dissolve`, Ease In -> 50 | the save's transition Ease In 34 -> 50, nothing else; one Undo returns the save to the state before | save diff = one changed transition param; Undo diff empty | getComponentChain is null or throws on a transition item; or the save does not change (DID-NOTHING) |
| P3 audio transition: `menu_command` `Sequence > Apply Audio Transition` (`cmd.sequence.applydefaultaudiotransition`), `focus: null`, after `open_sequence`; grid: playhead on an A1 edit (after Add Edit at 3 s) or not, A1 targeted or not | an audio transition at the A1 edit in the save | save diff adds an A1 transition; Undo diff empty | empty save diff in every cell (DID-NOTHING), or a change off A1 |
