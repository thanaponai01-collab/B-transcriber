# Timing reference: open each unmarked pair (NN_xxxx.wav + .TextGrid) in number order, ready to mark.
# Mark onsets (tier 2) and offsets (tier 3) inside "label" as README.txt says, then press
# "Save & next". "Save & stop" saves this file and ends. A file with any point on tier 2 or 3
# counts as marked and is skipped, so you can stop and come back at any time.
form Mark the timing reference
    folder Folder E:/Me/5.Claude/timing-judge-labels/
    boolean Interactive 1
endform
if right$ (folder$, 1) <> "/" and right$ (folder$, 1) <> "\"
    folder$ = folder$ + "/"
endif
wavs = Create Strings as file list: "wavs", folder$ + "*.wav"
Sort
n = Get number of strings
done = 0
for i to n
    selectObject: wavs
    wav$ = Get string: i
    base$ = wav$ - ".wav"
    grid = Read from file: folder$ + base$ + ".TextGrid"
    marks = Get number of points: 2
    marks += Get number of points: 3
    if marks > 0
        done += 1
        removeObject: grid
    else
        sound = Read from file: folder$ + wav$
        selectObject: grid
        a = Get start time of interval: 1, 2
        if interactive
            selectObject: sound, grid
            View & Edit
            editor: grid
                Spectrogram settings: 0, 8000, 0.005, 70
                Zoom: a - 0.2, a + 2.8
            endeditor
            beginPause: "Timing reference " + base$
                comment: "File " + string$ (i) + " of " + string$ (n) + " (" + string$ (done) + " marked before this)."
                comment: "Mark onsets (tier 2) and offsets (tier 3) inside 'label', then press Save & next."
            clicked = endPause: "Save & stop", "Save & next", 2
        else
            clicked = 2
        endif
        selectObject: grid
        Save as text file: folder$ + base$ + ".TextGrid"
        removeObject: sound, grid
        done += 1
        if clicked = 1
            removeObject: wavs
            exitScript: "Saved " + base$ + ". Run the script again to go on."
        endif
    endif
endfor
marked = 0
for i to n
    selectObject: wavs
    wav$ = Get string: i
    base$ = wav$ - ".wav"
    grid = Read from file: folder$ + base$ + ".TextGrid"
    pts = Get number of points: 2
    pts += Get number of points: 3
    marked += pts > 0
    removeObject: grid
endfor
removeObject: wavs
writeInfoLine: marked, " of ", n, " files have marks."
if marked < n
    appendInfoLine: "Run the script again to open the ones without marks."
else
    appendInfoLine: "All done: tell Claude to collect them."
endif
