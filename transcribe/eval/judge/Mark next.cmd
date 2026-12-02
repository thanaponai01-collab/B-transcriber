@echo off
rem Opens the next unmarked file of the timing reference in Praat, ready to mark (see README.txt).
start "" "E:\Me\5.Claude\praat\Praat.exe" --new-send --hide-picture --FULL-TRUST "%~dp0mark_next.praat" "%~dp0." 1
