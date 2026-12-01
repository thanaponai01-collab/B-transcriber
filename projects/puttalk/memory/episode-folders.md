---
name: episode-folders
description: Puttalk episode folders, Premiere project, sequence and frame rate per episode
type: fact
status: current
updated: 2026-11-30
---
Episode folder: `F:\Me\Works\YYYYMMDD - พุธทอล์คพุธโทร <ep>` (the show's Thai name), with the CFD template
tree `1. FOOTAGE` … `8. THUMBNAIL`. The Premiere project is in `4. PROJECTS\1. PREMIERE PRO\<folder name>.prproj`.

| Ep | Folder | Clips | Sequence | Frame rate |
|---|---|---|---|---|
| 241 | `F:\Me\Works\20261130 - พุธทอล์คพุธโทร 241` | 3 (`1 - …`, `2 - …`, `3 - …` .mp4, 1920×1080) | `Editing`: the 3 clips untrimmed on V1/A1 from 56.14 s | **50 fps** |

**Why it matters:** the frame rate comes from the project, not a fixed value (user, 2026-11-30: "frame
rate on the project"). The source clips are not all 50 fps.
**How to apply:** read the sequence's frame rate from the project (the saved `.prproj` `VideoTrackGroup`
`FrameRate`, or live) for every episode and pass it to SRT exports (`--fps`). Add a row per episode.
Related: PT-R2, PT-R3
