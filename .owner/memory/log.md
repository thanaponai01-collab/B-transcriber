# Memory log

## [2026-11-28] record | second-opinion-from-one-engine | new topic: pooling same-session recordings and a shifted-decode vote, both failed

## [2026-11-29] record | cutdeck-command-speed | new topic: round 1 ruler and live replay baseline

## [2026-11-29] update | cutdeck-command-speed | round 2: concurrent read_timeline kept

## [2026-11-29] update | cutdeck-command-speed | round 3: transcript reads audio-only kept

## [2026-11-29] update | cutdeck-command-speed | round 4: grouped clip lookup for select_clips kept

## [2026-11-29] update | cutdeck-command-speed | round 5: menu_command replay case

## [2026-11-29] update | cutdeck-command-speed | round 6: focus check replaces the 0.4 s menu sleep

## [2026-11-29] update | cutdeck-command-speed | poll logged only on change

## [2026-11-29] update | cutdeck-command-speed | paste_pieces saves kept (user's choice)

## [2026-11-29] update | cutdeck-command-speed | round 7: export_frame batching measured, not worth it

## [2026-11-29] update | cutdeck-command-speed | frame pixels identical; only XMP differs

## [2026-11-29] update | cutdeck-command-speed | frame bench rerun with pixel check: all equal
## [2026-11-29] record | window-token-cap | new topic: 224-token window cap found and lifted; four re-decode variants failed
## [2026-11-29] record | piece-edge-placement | new topic: 10-cut edge ruler, In pad 30 ms kept, Out pad search no gain
## [2026-11-29] update | piece-edge-placement | In pad 30 proved live in Premiere (run 20261129-093046-pad-in-30)
## [2026-11-29] update | piece-edge-placement | branch pointers → merge commit 002516e (#199 merged)
## [2026-12-01] record | premiere-crash-after-command | new topic: crash ledger, replay passed twice, helper crash capture proven live
## [2026-12-02] record | clean-speech | new topic: word ruler round 1, P1/P2 exact, HKS scorable, 1RaceClub under the size line
## [2026-12-02] update | clean-speech | round 2 oracles: placement (quiet-frame gate, word-edge spill) is the limit, not finding
## [2026-12-02] update | clean-speech | round 3: user stumble edges sit at level dips (48% vs 17% control), stored word edges uninformative; dip placement may be built in round 4 with a residue count
## [2026-12-02] update | clean-speech | round 4 failed: dip placement 160 ms halves heldout sum (2.99 -> 1.28 under perfect finding) but leaves stumble sound on 21.5% of hits (line 20%)
## [2026-12-02] update | clean-speech | round 5: 92% of the dip's leftover stumble sound is wordless sound outside the stored words' span; round 6 widens findings over it
## [2026-12-02] update | clean-speech | round 6 failed: wordless reach leaves the dip's residue at 19.6%; 55% of the leftover lies under a neighbouring stored word
## [2026-12-02] update | clean-speech | round 7 failed: a word-level text finder touches 21 of 310 HKS tune stumbles with 930 findings; the stumbles are rarely text-patterned
## [2026-12-02] update | clean-speech | round 8: user self-agreement on stumbles ~78% (7 HKS re-cut pairs); HKS stumbles are mostly discourse particles (ครับ, ว่า, แบบ), not hesitations
## [2026-12-02] update | clean-speech | round 9 failed: zero-shot agent judge finds 24.5% of HKS tune stumbles with 7% precision (+6.77 wrong cuts/min)
## [2026-12-02] update | clean-speech | round 10: 1RaceClub long-form not scorable (all 31 raw recordings deleted); one outcome candidate 20261124-4 awaits the user's label
## [2026-12-02] update | clean-speech | round 11 failed: a few-shot judge (user's own examples) deletes 60% less but precision stays ~7%
## [2026-12-02] update | clean-speech | round 12: CTC re-timing moves HKS word edges 50 ms nearer the user's cuts, but judge precision stays ~6%; text-based finding on HKS closed
## [2026-12-02] update | clean-speech | round 13 failed: dip placement on CTC words leaves more stumble sound (25-27% of hits) than on stored words (19-20%)
## [2026-12-02] update | clean-speech | round 14 failed narrowly: sound features separate removed HKS particles at AUC 0.70 (drawn out, after a pause); text alone could not
## [2026-12-02] update | clean-speech | round 15 failed: richer sound features do not beat AUC 0.70 for removed HKS particles
## [2026-12-02] update | clean-speech | round 16: wordless stumble sound is mostly non-speech; CTC hears unwritten hesitations (อ่า, อือ) and ครับ tails in some (~0.2/kept min)
## [2026-12-02] update | clean-speech | round 17: particle sound model is neither a viable cut nor marker (precision 18% at 20% coverage)
## [2026-12-02] update | clean-speech | round 18: cutting restarts barely helps on HKS and is wrong on 1RaceClub; restarts stay marked
## [2026-12-02] update | clean-speech | round 19: every scored tune base is a raw one-clip timeline, so the word ruler scores clean_speech before a rough cut (production runs it after)
## [2026-12-02] update | clean-speech | round 20: after a rough cut, clean_speech finds 2.6x more (all markers or wrong: lines joined by removed pauses); ruler now scores on the rough-cut base
## [2026-12-02] update | clean-speech | round 21 passed: find in source time, cut on the rough cut (source_gaps) cuts CHECK markers 58% on heldout; default flip pending live verify
## [2026-12-02] update | clean-speech | round 22: clean_speech source_gaps argument wired (off by default); live proof waits on Premiere
## [2026-12-02] update | clean-speech | round 23: source_gaps live-proved on a 1RaceClub Rough Cut copy (CHECK 15->12, same cuts, no cut in sound); now the clean_speech default
## [2026-12-02] decision | clean-speech | user: particles neutral (keep or cut), automatic cut OK when the sentence keeps its meaning, score against the user's finals
## [2026-12-02] update | clean-speech | round 24: particles neutral removes 0.40 misses/min (tune); heldout default 2.25, new 10x line 0.218; misses still 82% of the gap
## [2026-12-02] update | clean-speech | round 25: first outcome reading (1RaceClub 20261130-4, user's 7-min hand pass): CutDeck clean saves 22% of edits, 0 cuts undone, misses dominate
## [2026-12-02] update | clean-speech | round 26: 1RaceClub hand removals are asides/abandoned phrases (16/24), not restarts; 2 skipped line-start fillers were cut by the user
## [2026-12-02] decision | clean-speech | user: line-start เอ่อ with no quiet frame may be cut if the next words are heard the same
## [2026-12-02] update | clean-speech | round 27 failed: cutting no-quiet fillers at the word edge adds wrong cuts and heard joins on HKS (user keeps 44/45); per-show question asked
## [2026-12-02] update | premiere-crash-after-command | first real dump read: execute fault in a call made by WININET, no Adobe frame on the stack, 9 ms after list_project began (55 min idle before); reader at output/premiere/crash-evidence/tools/read_dump.py (not in git)
## [2026-12-02] update | premiere-crash-after-command | imports read: no module registers a WinINet status callback; crash call is a completion callback for 95 bytes = the list_project WebSocket frame, on a socket idle 55 min
## [2026-12-02] update | premiere-crash-after-command | idle-socket run failed to reproduce: 56 min idle then the same 95-byte read, Premiere survived (1 run)
## [2026-12-03] update | premiere-crash-after-command | six more idle runs survived (7 in all, small project, two Premiere starts; another session restarted Premiere at 00:15, so they ran on its copy); untried: HKS project with media
## [2026-11-28] record | text-repair-after-decode | new topic: blind text repair of English terms after decoding, recall up, invention line failed
## [2026-12-03] record | acoustic-hotwords | issue 302: pyctcdecode hotwords over Thai CTC safe but fix 2 of 9+ name misses (CTC hears the same sounds); sherpa-onnx has no Thai+Latin hotword model
## [2026-12-03] update | acoustic-hotwords | probe c (prereg ctc-hotwords-02): hotwords invent names from music and silence at weight 16, none at 8; premise of issue 302 false
## [2026-12-03] update | acoustic-hotwords | gate ctc-hotwords-03: dolphin and omnilingual CTC write F1 terms in Latin 0/66 and 1/66 at weight 0; issue 302 closed
## [2026-12-03] record | ctc-aligner-model | judge T13: Dolphin CTC as word_align model, tune 67.9 -> 67.5%, reverted
## [2026-12-03] record | timeline-focus | Window > Timelines stale in Premiere's own menu; keys.run_focused now focuses with open_sequence; paste_from + paste_attributes live on new sequences
