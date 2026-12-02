---
name: static-person-finder
status: mixed
updated: 2026-12-02
---

# Can the agent find HKS studio shots of a person who is on screen but not talking (Backup covers)?

## What we know

The user asked for it on 20261202 (K80 on HKS-X77, fourth time after K1, K10, K65): use the shot-change
detector to find static-person shots for `Backup`. The 20261123 attempt picked listener shots by voice labels
and showed people talking out of sync (rules.md, "A cutaway must be genuinely silent").

The user's own studio covers in the YT body of the 8 tuning days are the reference: 77 covers, 76 in studio
layout. They are short (0.3-7.3 s, median about 1.5 s), mostly from a few seconds before the cut they cover
(two thirds within 10 s in source), and are wide table shots, masked or hooded guests, or one listening
close-up; a few are full-screen graphics that `hks_layout` calls studio.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-02 | Rank studio shots (between `camera` cut points, in `studio` layout) by motion in the cached 64x36 thumbs (lag 0.2 s; whole frame, centre, p90) and see where the user's covers fall | 2129 shots, 62 hold a user cover (68 of 77 covers); the user's shots sit at the 0.55-0.58 percentile on every motion feature (quartiles 0.30-0.82): no separation. Shot length 0.65 | failed (the user picks by moment, not stillness; thumbs cannot see a mouth) | scratch `sp_exp.py`, rows `sp_rows.json` (session 35d5452d) |

| 2026-12-02 | MediaPipe Face Landmarker (user's pick), lip gap / face height and jawOpen, std over 2 s windows at 4 fps: the user's covers with a face vs 300 random 2 s studio windows (tuning days) | AUC 0.83 on the lip gap; at gap_sd < 0.006 and jaw_sd < 0.04, 23 of 25 user covers kept, 29 of 103 random windows; by eye the 29 are listening faces, masked guests, a host reading (one doubtful two-shot) | worked (as a mouth test on a close-up) | scratch `mouth_ruler.py`, sheets `ms_S0/1.jpg` |
| 2026-12-02 | `cutdeck/hks_still_people.py`: studio shots between camera cut points, windows of listening / wide (faces only in the native quarters) / no_face; recall of the user's studio covers | Tuning 63 of 73 (86%; 16 listening, 19 wide, 28 no_face); holdout run once 28 of 38 (74%; 6 / 5 / 17). But not selective: on 20261202 it flags 3067 of 4724 s of studio shots (listening 136 s, wide 1883 s, no_face 1048 s). By eye the 50 listening runs of 20261202 include two-shots where a guest may talk, a face-blurred press clip that `hks_layout` calls studio, and runs crossing a missed camera change | mixed: a shortlist that finds most of the user's picks; `listening` is narrow but holds only 1 in 5 of them; the eye check stays | `python -m cutdeck.hks_still_people --all G:\Me\Works --check [--holdout]` |

Precision by eye, 20261202 (the first real use): of the 50 `listening` runs, 10 were clean still people and went
into `Backup` (V1 from 2621.12 s, light green). The rest: guests talking with their hands in a two-shot where
only one face was detected (the talking one, in profile, was missed), runs crossing a camera change the cut
detector missed, the host mid-sentence, and 5 runs of a face-blurred press clip read as studio. So `listening`
precision is about 20% on a two-guest table day; the misses come from undetected profile faces, not the
mouth test.

The `day_setup` gate (`hks_gates.day_setup` with `still_people_of`) counts only `listening` and `wide` runs:
counting `no_face` let two 20261202 inserts (footage read as studio) pass it.

## Next

- Make the mouth test trust only faces big enough to read (face height in frame); small faces go to `wide`.
- `no_face` is the user's most common pick (hooded guests) and the least selective class: a mask or hood
  detector, or a person detector, would split it from the empty set and from footage read as studio.
- Score precision, not only recall: label the finder's runs of one day by eye (talks / still) and keep that file.
