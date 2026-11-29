<!-- context-paths: cutdeck/ai_backend.py, cutdeck/audio_extract.py, uxp/cutdeck/main.js -->
# Architecture

Rough Cut's current native analysis/edit flow and recovery rules are mapped in
[Rough Cut](rough-cut.md), traced and tested offline on 2026-10-11. The historical
native-cut handoff includes superseded XML input and split designs.
The shared helper, analysis, extraction and timing now have independent modules;
FCP7 input/output is retired. New cut plans validate source audio before native edits.

## Boundaries and placement
- cutdeck/: shared sequence model, source-audio extraction and helper client/jobs.
- uxp/cutdeck/: Premiere bindings/imports; Adobe API rules remain in CLAUDE.md.
- Tests belong in tests; shared helper behavior in cutdeck. Generated audio/session/evidence belongs under ignored output/.
- Source extraction uses ffmpeg, numpy and soundfile; it omits Premiere effects,
  transitions and gain automation (cutdeck/audio_extract.py module contract).

## Coverage gaps
- Helper -> ASR engines -> SQLite is outside this traced flow; consult SYSTEM_SPEC.md
  and features/transcribe.md, then read the actual chain before changing it.
- Editor :8000, CLI jobs, evaluation, MCP and other panel workflows are inventoried
  in FEATURES.md but not fully traced here. No hosted CI directory was present.
- Mermaid syntax inspected; renderer not run. Whole-system wiring remains partial.
