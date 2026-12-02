# Puttalk workflow log

The evidence: what the user did, step by step, and the reason they gave.

Each step: **Do** / **Input → output** / **Decisions** (the rule) / **Time** / **Automate?**

## 2026-11-30 — Puttalk 241 trims and host quotes (agent; user: "Yes, start 241")

- `Editing` (50 fps): 3 clips untrimmed on V1/A1 from 56.14 s; the user's After Effects linked comp
  (`Untitled Project.aep`) on V2 0–4 s. The 3 clips transcribed (Thai), 7,142 words.
- Clip structure, same in all 3: highlight (clips 1–2 only) → sung jingle "พุธทอล์ค พุธโทร … อย่าลืมโทรนะ" →
  body from the host's greeting ("คุณไลค์สวัสดีค่ะ", "คุณแพงค่ะ"; clip 3 "มีเรื่องไรจ๊ะวันนี้") → outro
  "คุยกันได้ทุกรุ่น คุยกันได้ทุกเรื่อง … อย่าลืมกด Like กด Share …" + jingle. See [memory/clip-structure.md](memory/clip-structure.md).
- Trims on a copy, `Editing (trimmed)` (PT-R2/R3): cut_copy frames 2807–4054, 24728–27198, 78563–80000,
  108959–110125 (126.4 s). Clips now 56.14–469.62, 469.62–1496.92, 1496.92–2076.1; gap and AE comp kept.
  A first try with `cut_words` also removed the 56 s head gap and cut the AE comp to 0.14 s; that copy was
  deleted (PREMIERE_FACTS row). Clip 3's out (src 584.48) lands on sound: the outro starts with no pause.
- Quotes (PT-R6/R6a): 12 Basic Title graphics on V3, centred default text, two lines where long, each at the
  host's words (4.92 s or until the next), word for word from the transcript: clip 1 = 3 hosts (mumble
  256.6/264.3; watch it first and tell them 340.2/343.9; chant in Pali 400.0/408.1); clip 2 = 4 turns
  (พี่เผือก "อ้างพ่ออ้างแม่…" 1070.9; results not money 1255.4/1258.5; sell back 1331.6; "ยังไม่ซื้อค่ะ"
  1346.8/1357.7); clip 3 = trivia (ต้มจืด vs แกงจืด), no advice → no text (CFD-3; judged from a keyword scan
  and its last minutes, not a full read). A first pass dropped words from 5 quotes and missed the พี่เผือก
  turn; those were re-placed. Speaker per quote is read from the talk turns, not checked: the 4 clip-2
  frames from 1255 s on all show the same woman on camera. Wording is the engine's with obvious fixes
  (บารี→บาลี, รีแอด→รีแอค), not cross-checked with other models or by ear.
- Silences (PT-R4): only one gap ≥1.5 s in the body, 2.8 s at 31:58.66; listed, not cut.
- The user edited `Editing (trimmed)` live during the run (confirmed 2026-11-30): moved the AE comp from V2 to V1
  and lengthened the 264.3 graphic from 4.92 s to 6.62 s. Re-read before every write.

## 2026-11-30 — Puttalk 241 highlights and advice turns split up to V2 (user: "cut where it could be the highlight, split and up to v2 … when each host talk")

- User's choices: a real **move** (gap left on V1), highlights = best moments in place, also usable for a cold
  open; host pieces = **one per advice turn**.
- On `Editing (trimmed)`: Add Edit (menu) at 21 edges snapped to word pauses (cuts V1 and A1), then
  `build_sequence` into: clone video only up one track (`v_offset` 1, dt 0) and lift from V1; A1 stays whole.
  Each V2 piece renamed:
  HL1 spoiler 173.14–192.92 · ADVICE 1 mumble 242.20–301.12 · ADVICE 2 watch first 301.12–361.94 ·
  ADVICE 3 chant Pali 375.22–469.62 · HL2 15000 cash 624.68–633.46 · HL3 hard sell 667.20–691.58 ·
  ADVICE 4 Phueak 1051.88–1142.92 · ADVICE 5 Tle 1146.80–1301.12 · ADVICE 6 Hom 1302.08–1338.90 ·
  ADVICE 7 say no 1339.30–1488.32 · HL4 the question 1496.92–1502.52 · HL5 same thing 1951.76–1967.98.
- HL1 and HL3 are the stretches the show itself used as each clip's opening highlight; HL2, HL4, HL5 are the
  agent's picks. Turn edges come from the talk (who is asked next), not from the picture; host names per turn are
  guesses. Frames at 185 and 1400 render the V2 pieces (wide shots show 3 hosts per clip).
- The user was editing V3 during the run (the 408 s quote removed, two quotes shortened); V3 was not touched.

## 2026-11-30 — Puttalk 241 intro-card frames cut (user: "at the beginning of clip3 … there is a intro cut it out")

- The trims at the host's greeting left a few frames of the show's poster card (the jingle's picture) at each clip
  head, and 2 frames of an ad card ("ติดต่อโฆษณา คุณบี 081-…") at clip 2's tail, found by rendering frame by frame.
  Removed in place on `Editing (trimmed)` with one `edit_clips` extract each (trim the clips at the edge, move every
  later clip on every track): clip 3 head 6 frames (1496.92–1497.04), clip 2 tail 2 frames (1496.88–1496.92),
  clip 2 head 7 frames (469.62–469.76), clip 1 head 2 frames (56.14–56.18). No word was cut (first words start at or
  after each new edge). 25 video pieces still match A1 in source and length; sequence end 2075.76.
- **Rule for next time (PT-R3):** after trimming at the greeting, render the first and last frames of each clip;
  the card can run a few frames past the jingle's sound.
- Clip 3 end: the last 2 frames (2075.72–2075.76) were the outro card (show logo, hosts' photo, "ติดต่อโฆษณา"), and the audio cut landed on the outro's sound rising. Trimmed V1 and A1 to end at 2075.72 (src 584.44), the quiet dip (−37.7 dB) between "กูนอนไม่หลับแล้วเนี่ย" and the outro. Last frames rendered: studio only. Sequence now ends at 2075.72.
- Clip 3 text (user: "it can be like host answer question"): clip 3 is a caller's question (ต้มจืดกับแกงจืด เหมือนกันมั้ย), so each answer gets one quote on V3, word for word, Basic Title centred, default 4.92 s: 1528.40 "ผมคิดว่าเหมือนกัน", 1547.14 "คำว่าแกง / ควรมีเครื่องแกง", 1592.38 "ใช้ได้ทั้งคู่", 1957.28 the chef's verdict read on air "แต่ในกรณีต้มจืดกับแกงจืด / เหมือนกันครับ", 2060.60 "ทั้งต้มและแกง / เป็นคำไทยแท้ใช้ตั้งแต่โบราณ". Speakers not identified by name. Frames rendered under each: all show.
- After the end trim, timeline_transcript still flags clip 3's out edge (2075.72) as "sound", with no quiet point near it: −37.7 dB is a dip, not silence, and the outro sound follows.
- User's own edits seen 2026-11-30: `Transition 2026.mp4` between clips (V1/V2 + A2), lower-third PNGs on V6 (`PT26-LW3.png`) and V7 (`Lowerthird 2026.png`), and a top-banner title Graphic per clip on V8. All 3 titles still read an old episode's ("หัวหน้า หรือ Trainer เพิ่งเข้าทำงานก็โดนสั่งลดน้ำหนัก 10 โล?").
- Titles set with `edit_text` (same style, the caller's problem as a question), rendered and checked:
  clip 1 "รุ่นพี่ที่ทำงานติดซีรีส์จีน เล่าสปอยล์ทุกเช้า จะดีลยังไงดี?", clip 2 "โดนเซลล์ดักขายคอร์สความงาม จนยอมจ่ายเงินสด 15,000?", clip 3 "ต้มจืดกับแกงจืด เหมือนกันมั้ย?". Written by the agent from each caller's question; the user may reword.
- Clip 1 title reworded on the user's lead: "โดนพี่ที่ทำงานสปอยซีรีส์จีนทุกเช้า ทำไงดี?". `edit_text` failed 3 times with the Premiere window narrow (Program Monitor too small to find the text); it worked first time with the window maximized (user's OK), and the window was restored afterwards. Rendered and checked.
- Title banner (V7 `Lowerthird 2026.png`, Scale 162, one clip per episode clip) moved left to fit each title: Motion Position x set with `set_param` so the banner's right edge (PNG opaque edge x 1056, rendered at 1676 before) sits ~120 px past the title's right edge (the old title's gap). Title right edges measured on rendered frames: clip 1 1060, clip 2 1496, clip 3 824. Position x: −0.0163 → −0.2746 / −0.0475 / −0.3975 (y unchanged). Rendered and checked.
- User split the 400 s quote into 3 pieces on V3 (441.86 / 443.54 / 445.24–448.92) and asked for each to match the audio. Retyped with `edit_text`: "คือแทนที่จะงึมๆ อย่างเดียว", "ก็งึมๆ ในโทนเสียงพี่เผือก", "แต่ให้มีโทนของบาลี แล้วเราก็ทำกุศลไปด้วยไง" (words from the transcript, 441.89–448.93). Rendered and checked.
  Catches on the way: the V6–V8 overlays (title Graphic, two full-frame PNGs) sit above V3 and took the double-click, so they were disabled while typing and re-enabled after (read back). The old text was 2 lines, which `edit_text`'s finder could not match (see PREMIERE_FACTS); worked with a scratch patch that also matches stacked lines.
- `edit_text` now handles 2-line text and clips covering it (stacked-line finder, click on a letter, higher video clips off while typing); tests on the live capture, proved live on the scratch sequence. The running helper still has the old code until it restarts.
- Text at the user's In/Out (1455.24–1460.66, clip 2 ADVICE 7): "แล้วมันก็เป็นการฝึก แพงด้วยนะ / ในเรื่องของการปฏิเสธในสิ่งที่เราไม่ต้องการ", the words spoken there (1455.29–1460.48). Basic Title on **V4** (V3 has later quotes and `place_text` inserts), trimmed to the Out exactly (read back), frame rendered. Placed after another session's live verify run closed (its Edit > Undo is project-wide).
- Cold open (user's In/Out 0–18.96, clip 3 caller + hosts) transcribed and put in text: 5 Basic Title cues on **V9** (empty, top), split at the picture cuts and trimmed end to end (read back): 0–2.96 "หนูก็ซื้อกับข้าวมา / แล้วหนูก็เถียงกับแฟน", 2.96–6.48 "เพราะว่าแฟนคิดว่าแกงจืดกับต้มจืด / มันคืออย่างเดียวกัน", 6.48–9.92 "แต่ต้มจืดกับแกงจืด / มันเหมือนกันไหมคะ พวกพี่คิด", 9.92–12.42 "เอ้ย แต่ว่านี่กรุงเทพเนทีฟ / นี่เรียกต้มจืด", 12.42–18.96 "เออ อันนี้เรียกแกงว่ะ / อุ้ย อุ้ย อุ้ย". One ASR fix: "กับข้า" → "กับข้าว". Frames rendered.
