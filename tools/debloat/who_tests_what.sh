#!/bin/sh
# Who tests what, captured at one head: per-test Python coverage contexts and per-file
# V8 coverage for the CutDeck node tests. Run at the baseline head, before any deletion.
#   sh tools/debloat/who_tests_what.sh OUT_DIR
set -e
OUT=${1:?out dir}; mkdir -p "$OUT/v8"
cat > "$OUT/.coveragerc" <<RC
[run]
dynamic_context = test_function
data_file = $OUT/.coverage
source = cutdeck,transcribe,subtitle_desk,tools,scripts,projects,.claude
RC
python -m coverage run --rcfile="$OUT/.coveragerc" -m pytest -q -p no:cacheprovider tests > "$OUT/pytest.txt" 2>&1 || true
python -m coverage json --rcfile="$OUT/.coveragerc" --show-contexts -o "$OUT/py_contexts.json" > /dev/null
for t in tests/*.cjs; do
  NODE_V8_COVERAGE="$OUT/v8/$(basename "$t" .cjs)" node --test "$t" > /dev/null 2>&1 || echo "FAIL $t"
done
git rev-parse HEAD > "$OUT/HEAD"
