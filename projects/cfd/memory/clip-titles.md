---
name: clip-titles
description: How the per-clip title on the long form's banner is written and typed (two weights, length limit, keys)
type: preference
status: current
updated: 2026-12-04
---
Each clip on the long form has a title Graphic over the `Copy of Artboard 2.png` banner (CFD100: V9 over V8;
CFD 97/98: V7; CFD 99: V8), one text layer, **centred** between the logo and the heart, two runs.

**Wording** (seen across CFD 97-99, the user's own titles): a short setup, then the twist, from the caller's
story, never the YouTube title copied. Concrete facts and numbers ("คบกันมา 7 ปี", "ท้องอยู่ 8 เดือน").
CFD 97-99 wrote `setup...twist`; the CFD100 template's sample has no "..." ("แฟนขอมีกิ๊ก 3 เดือนเพราะอยากสนุกก่อน").

**Weights:** CFD 99 = bold setup (`DBAdmanX` 163.6) + light "...twist" (`DBAdmanX-Light` 132). CFD100 template =
light setup + **bold twist**, no "...". CFD100 followed the template (agent's choice, user asleep, 2026-12-04;
not yet confirmed by the user).

**Length:** the text is centred (rendered 2026-12-04: centres within ~40 px, ends 1605-1765 px) and must
stay clear of the Club Friday logo on the left and the heart on the right: about light graphemes + 1.24 × bold
graphemes ≤ 31 (the sample is 32). Check each title on screen (CFD-R12).

**How to type it (Premiere UI, live 2026-12-04):** playhead in the clip, double-click the title in the Program
Monitor, Ctrl+Home, Shift+Right × the light run's grapheme count (Premiere moves by grapheme: 20 for the sample),
type the setup; wait 2 s; Ctrl+End, Shift+Left × the bold run's count (10 for the sample), type the twist,
Escape. Typed text takes the style of the selection's first character, so each run keeps its weight.
`edit_text` can't do this (one style). Pitfalls: without the wait one title kept 4 old letters; a second
double-click on already-edited text left the caret somewhere else; **Delete** removed the wrong text (undo
fixed it), use BackSpace. Read back from the save: `prproj_reader` runs (text, font, size).

CFD100 titles, clips 1-9 (agent's): หาเซฟโซนนอกบ้าน|จนเผลอใจให้รุ่นพี่, สามีรับลูกคนอื่น|แต่เธอแอบทักพ่อเด็ก,
จะเซอร์ไพรส์ว่าท้อง|แต่เขาขอเลิก, อ้างว่าเป็นแค่ญาติ|แต่นอนห้องเดียวกัน, คบกันสิบกว่าปี|ทุกคนรู้ยกเว้นเรา,
ปลอบใจเพื่อนทุกคืน|จนเกินคำว่าเพื่อน, แอบอัดเสียงในรถสามี|เจอน้องสาวแท้ๆ, น้าที่คอยดูแลแฟน|คือคนในคลิปลับ,
ดูแลหลานสะใภ้อย่างดี|เธอแย่งสามีไป.
**The user rewrote two** (seen 2026-12-04): clip 2 → ต่างคนต่างไปมีคนใหม่|แต่พลาดเป็นเรื่อง, clip 7 →
สามีแอบมีอะไรกับ|น้องสาวแท้ๆ. Both name the plain situation, where the agent's picked one scene (the
voice recording, the father of the child). *(guess at why: the twist reads at a glance; ask)*

Related: [[wording-check]], [[long-form-layout]], [[cold-open-titles]]
