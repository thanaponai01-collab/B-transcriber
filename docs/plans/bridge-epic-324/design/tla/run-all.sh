#!/bin/sh
# Rerun every check into a new folder: sh run-all.sh OUTDIR
set -u
here=$(cd "$(dirname "$0")" && pwd); out=${1:?give a new output folder}; mkdir -p "$out"
SC=C:/Users/thana/.claude/plugins/cache/cursor-plugins/pstack/0.15.48/skills/statechart/scripts/statechart.ts
run() { node --disable-warning=ExperimentalWarning "$SC" "$here/$1" --config "$here/$2" --view "$here/$3" --out "$out/$4" >/dev/null; echo "$4 exit $?"; }
for c in today-overlap today-serial fixed-overlap fixed-serial fixed-chart; do run CommandJob.tla job-$c.cfg job-view.mjs job-$c; done
for c in draft fixed; do run EventRing.tla ring-$c.cfg ring-view.mjs ring-$c; done
python "$here/mutants.py"
for m in "$here"/mut/*.tla; do b=$(basename "$m" .tla); v=ring-view.mjs; case $b in J*) v=job-view.mjs;; esac
  node --disable-warning=ExperimentalWarning "$SC" "$m" --view "$here/$v" --out "$out/mut-$b" >/dev/null; echo "mut-$b exit $?"; done
# Merged.tla: the design that will be built (PLAN S1 + B10). planned = as written, fixed = with HostFence.
for c in "$here"/merged-*.cfg; do b=$(basename "$c" .cfg); run Merged.tla "$b.cfg" merged-view.mjs "$b"; done
# Built.tla: the design as built in PR #332 (fix/bridge-lifetime at a5c360fd). built-mut-* each remove one safeguard.
for c in "$here"/built-*.cfg; do b=$(basename "$c" .cfg); run Built.tla "$b.cfg" built-view.mjs "$b"; done
