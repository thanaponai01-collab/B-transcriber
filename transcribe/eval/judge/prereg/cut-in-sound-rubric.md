# Verdict rubric (written before any PNG was opened)

Each PNG shows 1 s of the SOURCE audio around one clip edge the owner made: waveform (top),
spectrogram 0-6 kHz (middle), word spans (bottom: blue = untouched store, orange = re-timed store).
Red line = the cut. Grey = the side the edit throws away. White = the side that plays.
IN edge: playback starts at the red line. OUT edge: playback stops at the red line.

The question: is the flag right, i.e. does this cut make an AUDIBLE CLIP OF VOICED SPEECH?

- **RIGHT**: speech energy with harmonics/formants (or a clear fricative/plosive of a syllable)
  runs across the red line, so the played side starts (IN) or stops (OUT) partway through a
  syllable. The syllable is sliced: loud on the played side right at the line and still loud
  (same syllable continuing) on the grey side.
- **WRONG / tail**: the played side holds only the faint decay of a syllable that already ended,
  or the faint lead-in before an onset; no harmonics at the line, level falling toward the floor.
- **WRONG / boundary**: running speech, but the line sits in a dip between two syllables or
  words (energy trough, formants break); neither syllable is cut through. A tight cut, not a clip.
- **WRONG / nonspeech**: the sound at the line is breath, laugh, cough, music, SFX, crowd or
  room noise, not a syllable.
- **UNSURE**: cannot tell from the picture (state why in 5 words).

Tie-breakers: judge from the waveform and spectrogram, never from the word bars (the bars are
what is being tested). A syllable whose last 1-2 pitch periods are lost counts as boundary,
not RIGHT; RIGHT needs clear voiced energy on both sides of the line within ~20 ms.
F2 is right exactly when the same edge is RIGHT.
