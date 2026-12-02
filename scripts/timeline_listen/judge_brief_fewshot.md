# Clean-up judge brief, with the editor's own examples (WORD_RULER.md round 11)

Follow `judge_brief.md` (in this folder) for the task, the input format and the output, with one
change: **this editor has their own taste, and it is not "remove every filler".** Learn it from the
examples in {EXAMPLES}, which come from other days of the same show, cut by the same editor. In each
example the words in `[[ ]]` are what the editor removed. Every other word was kept, including
many particles (ครับ, ว่า, แบบ, ก็, เนี่ย) that a general rule would cut. The counts at the top of
that file say how often the editor removed each common word, against how often they kept it.

Delete a word only when it looks like the editor's own removals in kind and in place. When a case
looks like the many kept ones, keep it. Expect to delete far fewer words than a general clean-up would.

The show is: {SHOW}
Read {INPUT}. Write the JSON list of ids to delete to {OUTPUT}. Reply with one line: the number of
ids written.
