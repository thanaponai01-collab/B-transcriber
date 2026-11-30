---
name: clip-structure
description: How a Puttalk clip runs (highlight, jingle, greeting, body, outro) and where the trims go
type: fact
status: current
updated: 2026-11-30
---
Seen on all 3 clips of 241: **highlight** (a few seconds of the call; clip 3 had none) → sung **jingle**
"พุธทอล์ค พุธโทร … อย่าลืมโทรนะ" → **body** from the host's greeting or question to the caller
("คุณไลค์สวัสดีค่ะ", "คุณแพงค่ะ", "มีเรื่องไรจ๊ะวันนี้") → **outro** "คุยกันได้ทุกรุ่น คุยกันได้ทุกเรื่อง แล้วก็อย่าลืม…
กด Like กด Share กด Subscribe … ขอบคุณค่ะ" + "พุทโธ พุทโธ อย่าลืมโทรนะ".
Hosts named on air in 241: พี่เผือก, พี่อ้อม, พี่เติ้ล, พี่หอม (which three are the regulars: not known).
Some calls are trivia, not problems (241 clip 3: is ต้มจืด the same as แกงจืด?), so they carry no advice.

**Why it matters:** the trims (PT-R3) cut before the greeting and from the first "คุยกันได้ทุกรุ่น".
**How to apply:** find the greeting and the outro phrase with `timeline_transcript` (query); cut with
`cut_copy` frames, not `cut_words`, when the first clip sits after an empty head (PREMIERE_FACTS).
Related: [[episode-folders]], PT-R3
