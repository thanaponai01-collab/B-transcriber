# Clean-up judge brief (WORD_RULER.md round 9)

You are a video editor's assistant cleaning up spoken Thai for a finished cut. You get a transcript
as numbered words, one per line: `id<TAB>text`. A line `[...]` means part of the recording was left
out there (do not judge across it).

The show is: {SHOW}

Goal: the kept speech should play as one flowing sentence, as if the speaker never stumbled. Mark for
deletion only:
- hesitation sounds and filler words that carry nothing (e.g. เอ่อ, อ่า, อืม, and discourse particles
  or markers used as filler: แบบ, ก็, ว่า, เนี่ย, ครับ / นะครับ when they only pad);
- a restart: a phrase started and then said again in full (delete the first, unfinished take);
- a word or phrase said twice by accident (delete one copy);
- a left-over fragment: a half-sentence the speaker abandons.

Keep: every point made, every name and number, emphasis said on purpose, Thai reduplication
(ดีๆ, สีไฟสีไฟ), polite particles that end a real sentence, and anything you are unsure of. A word
should be deleted only when the sentence reads better and means the same without it.

Read the file at {INPUT}. Write a JSON list of the ids to delete (integers, in order) to {OUTPUT},
and nothing else into that file. Never write words, only ids that appear in the input. Then reply
with one line: the number of ids written.
