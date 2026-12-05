# System Plan: External-Brain Editing & Edit-Learning Architecture

**Goal:** Evolve `Transcriber_v2` + `CutDeck` into a two-layer system where **our external engine is the source of truth** (media index, timeline state, AI rough-cut planner, QC linter, and style memory) and **Premiere Pro is the interactive UI & finishing/export shell**. Every human edit in Premiere feeds back into a structured **edit-learning loop** that honors `M-1` (*learn the why, not presets*) and `M-6` (*a correction isn't learned until it's a gate*).

---

## 1. What We Already Have (Do Not Rebuild)

The repo already has strong foundations that we build directly on top of:

| Layer | Existing Asset | What It Gives Us Today |
|---|---|---|
| **Media & ASR DB** | [`transcribe/db/schema.sql`](../../transcribe/db/schema.sql), [`transcribe/service.py`](../../transcribe/service.py) | `sha256`-deduped `media` (rational `fps_num`/`fps_den`, `is_vfr`), `speech_span` (VAD), `token` (phrase cues + reserved `speaker_id`), `engine_result` (per-word timestamps), `cut_plan`, and `eval_run` (with `kind` already ready for CutDeck). |
| **Offline `.prproj` Reader** | [`cutdeck/prproj_reader.py`](../../cutdeck/prproj_reader.py) | Fast, read-only parser (backed by `cutdeck_core.PrprojDoc`) that extracts sequences, tracks, clips, source timecodes, and effects from saved `.prproj` files without opening Premiere. |
| **Timeline ↔ Transcript Map** | [`cutdeck/timeline_transcript.py`](../../cutdeck/timeline_transcript.py) | Maps stored transcripts through a sequence's audio clips in exact ticks (speed-aware) with 10 ms level envelopes. |
| **Premiere Command Bus** | [`cutdeck/driver_commands.py`](../../cutdeck/driver_commands.py), `pp.py` | Proven, route-gated command table (`uxp`, `menu`, `keys`, `premiere_ui`, `pixels`, `native` Control Surface pipe) + transactional copy-first execution. |
| **Principles & Memory** | [`projects/PRINCIPLES.md`](../../projects/PRINCIPLES.md) | `M-1` (learn the why), `M-2` (user exports), `M-4` (each point once), `M-5` (check the frame), `M-6` (corrections become gates). |

---

## 2. Target Architecture: External Brain + Premiere Shell

```mermaid
flowchart TD
    Raw["Raw Footage & Past .prproj"] --> Ingest["1. Ingest & Semantic Index<br/>(VAD + Word ASR + Speakers + Shots + Audio)"]
    Ingest --> DB[("2. Canonical Brain DB<br/>(SQLite: Media, Transcripts,<br/>Timeline Snapshots, Diffs, Edit Memory)")]
    DB --> Planner["3. Rough-Cut Planner & Linter<br/>(Uses Style Profile + Retrieved 'Why' Memory)"]
    Planner --> Compiler["4. Premiere Adapter / Command Bus<br/>(Copy-First + Template Bin + Primitives)"]
    Compiler --> Premiere["Premiere Pro<br/>(Interactive UI, Timing Polish, Color, Mix, Export)"]
    Premiere -- "Save final .prproj" --> Reader["5. Read-Back & Diff Engine<br/>(prproj_reader → Canonical Timeline → Diff)"]
    Reader --> DB
    Reader --> Learn["6. Edit-Learning Loop<br/>(Profile Extraction + 'Why' Annotation + Eval Gate)"]
    Learn --> DB
```

### Key Architectural Rules
1. **Premiere is never the master database.** Every project has canonical timeline snapshots stored in SQLite (`raw` → `ai_rough` → `human_final`), always aligned to source media `sha256` and exact ticks.
2. **Reuse Premiere, never rebuild it.** The compiler operates natively on Premiere via **Copy-First sequence cloning**, a **Template Bin** of real Premiere assets (effects, MOGRTs, adjustment layers, audio chains), and **composable primitives** in `driver_commands.py`. Everything it creates is a 100% normal, editable Premiere clip/effect with full source handles.
3. **Never overwrite human edits.** Compiling always targets a new sequence version (`ep12_ai_v1`) or adds non-destructive layers on top of a read-back sequence. Original and human-edited sequences are never clobbered.
4. **One GPU owner.** All local AI models (ASR, diarization, shot/vision indexing) run sequentially in the external worker with strict `load → run → unload → empty_cache` VRAM discipline, never competing with Premiere.
5. **Learn intent, prove with gates.** Every learned pattern is calibrated against your real finished `.prproj` cuts before it is trusted as a rule or linter check.

---

## 3. The 4 Missing Pieces to Build

### Piece A — Canonical Timeline Snapshots & Diff Engine
Turn [`cutdeck/prproj_reader.py`](../../cutdeck/prproj_reader.py) from a one-off inspection script into a structured persistence + diff layer:
* **New DB tables** (in `schema.sql`, additive migration):
  * `timeline_snapshot`: `(id, project_name, sequence_name, stage ['raw'|'ai_rough'|'human_final'], prproj_path, prproj_sha256, fps_num, fps_den, created_at)`
  * `timeline_clip`: normalized clips per snapshot (`track_type`, `track_idx`, `media_sha256`, `seq_in_ticks`, `seq_out_ticks`, `src_in_ticks`, `src_out_ticks`, `speed`, `scale`, `pos_x`, `pos_y`, `gain_db`, `effects_json`)
  * `timeline_diff`: structured diff between two snapshots (`from_snapshot_id`, `to_snapshot_id`, `op ['kept'|'deleted'|'restored'|'trimmed'|'reordered'|'reframed'|'sfx_added']`, `src_span`, `delta_ms`, `transcript_excerpt`)
* **What this unlocks immediately:**
  * Version history & branching across `.prproj` milestones.
  * Exact comparison of `raw → human_final` (from your archive of past projects) and `ai_rough → human_final` (from every new project).

### Piece B — Unified Ingest & Semantic Media Index
Extend `transcribe/service.py` so ingesting a project folder produces a complete, queryable index per source file:
* **Already built:** rational FPS/VFR probe, Silero VAD (`speech_span`), word-level ASR (`engine_result.raw_words_json`), 10 ms audio envelope.
* **Add cleanly (modular, VRAM-sequential):**
  * **Speaker diarization** → fills the already-reserved `token.speaker_id` column.
  * **Shot / scene boundary index** (`media_shot` table) → detects camera cuts, reframes, and static vs. motion segments.
  * **Beat / utterance index** → groups words into semantic beats (topic, speaker, energy, pause before/after) so both rough-cut planning and edit-learning operate on *meaningful beats*, not just raw timestamps.

### Piece C — Edit-Learning Loop (3 Progressive Stages)
Directly implements `M-1` (*why, not presets*) and `M-6` (*gates*):

1. **Stage 1 — Measured Style Profile (works on your existing `.prproj` archive right away):**
   * Run `learn_profile` over past `(raw, final)` or `final` projects aligned to transcripts.
   * Extracts real distributions per project type (e.g., `1RaceClub` vs `HKS`):
     * Kept vs. cut pause thresholds (ms)
     * J-cut / L-cut audio-video overlap (frames)
     * Pacing / shot-length curve across intro, body, climax
     * Punch-in / scale-change triggers & timing relative to speech
     * Track layout conventions (dialogue, B-roll, graphics, SFX, music)
   * **Gate calibration:** Automatically tests every candidate QC rule against your own finished cuts. If a rule flags your own shipped edit as "wrong," it is rejected or tuned.

2. **Stage 2 — "Why" Decision Memory (RAG over Past Edits):**
   * New table `edit_decision`: `(id, project_type, diff_id, context_summary, action_taken, intent_why, principle_ref, embedding_or_tags)`
   * After you finish polishing an AI rough cut in Premiere, a short **post-edit debrief** surfaces only the top 5–10 largest diffs (`ai_rough → human_final`) and asks *"why did you change these?"*
   * Your answers are stored as searchable decision memory. On the next episode, the rough-cut planner retrieves similar past beats + their *why* before deciding what to keep, cut, or emphasize.

3. **Stage 3 — CutDeck Edit Eval Harness (`eval_run.kind = 'cutdeck'`):**
   * Mirrors `transcribe/eval/harness.py`, using your past `(raw, human_final)` projects as the gold set.
   * Replays the rough-cut planner on raw footage and scores:
     * **Keep/Cut F1** (did it keep the beats you kept and drop what you dropped?)
     * **Boundary error** (how close are cut edges in ms/frames to yours?)
     * **Audio/frame lint score** (audible cut pops, overlapping captions, blank/bad frames)
   * Any change to rough-cut rules, prompts, or learned profiles must pass this eval gate without regressing.

### Piece D — Planner → Premiere-Native Compiler → Linter Workflow
* **Planner** produces a canonical `CutPlan` / `TimelineGraph` in SQLite (pure Python, fast, testable without Premiere).
* **Linter** runs pre-flight checks on the plan + source frames/audio (`M-5` frame check, loudness, cut-in-word check, duplicate-point check `M-4`) and produces a clickable report.
* **Premiere-Native Compiler (Template Bin + Composable Primitives):**
  * **Copy-First from Working Sequence:** Clones your real synced sequence (preserving tracks, audio routing, Lumetri, adjustment layers, and raw-backup layer) into a new versioned sequence — never mutating your original or human-edited sequence (`M-3`).
  * **Template Bin Reuse:** Effects, transitions, blurs, adjustment layers, audio chains, and MOGRTs are authored *once* in Premiere inside a `Templates` bin / reference sequence. The compiler clones those real Premiere objects onto the timeline and parameterizes them (timing, text, scale, position, gain), so third-party plugins and Premiere-native controls stay 100% editable.
  * **Composable Primitives & Recipes:** Built on proven routes in `cutdeck/driver_commands.py` (structure, transform/speed, audio, template cloning, markers). New editing moves (e.g., *"punch-in + whoosh SFX + caption pop"*) are composed as reusable Recipes from existing primitives or Template Bin clips — no compiler rewrite needed.
  * **Honest Fallback & Uncertainty Markers:** If an action isn't exposed by a proven Premiere route yet, or if the AI isn't confident on a beat, the compiler drops a color-coded marker (`TODO` / review flag) at that exact frame rather than faking or corrupting the timeline.

---

## 4. Phased Build Plan (Verifiable Vertical Slices)

Each phase ships something useful on its own and has a concrete verification check before starting the next.

| Phase | Deliverable | Scope & Primary Files | Verification Check |
|---|---|---|---|
| **Phase 1: Snapshot & Diff Core** | Parse any `.prproj` into canonical SQLite snapshots + compute `snapshot A → snapshot B` diffs aligned to transcripts. | `transcribe/db/schema.sql`, `store.py`, new `cutdeck/timeline_store.py`, `cutdeck/timeline_diff.py` | Run on 2 real `.prproj` pairs (`raw`/`ai_rough` vs `final`); verify 100% clip round-trip accuracy and readable kept/deleted/trimmed transcript diff. |
| **Phase 2: Style Profile & CutDeck Eval** | Extract measured editing profile from past finished `.prproj` files + baseline `eval_run (kind='cutdeck')` harness. | new `cutdeck/learn/profile.py`, `cutdeck/eval/harness.py` | Extract profile from ≥3 past projects; verify every calibrated lint rule passes on the user's own finished cuts (0 false positives on gold cuts). |
| **Phase 3: Ingest Enrichment & Decision Memory** | Add speaker diarization (`token.speaker_id`) + shot detection + post-edit "why" debrief & retrieval memory. | `transcribe/audio/` or `cutdeck/ingest/`, new `cutdeck/learn/memory.py` | Complete 1 full loop on a real episode: `ai_rough` → human polish in Premiere → read-back diff → log 5 "why" decisions → retrieve them on a second episode. |
| **Phase 4: Closed-Loop Planner & Linter** | Upgrade rough-cut planner to consume Style Profile + Decision Memory, gated by CutDeck Eval + pre-handover Linter. | `cutdeck/rules.py`, `cutdeck/commands/rough_cut.py`, new `cutdeck/lint.py` | Re-run CutDeck Eval harness; prove measurable improvement in Keep/Cut F1 & boundary error vs. Phase 2 baseline, and live-verify sequence build in Premiere via `cdv.py`. |

*(External procedural graphics/captions renderer and companion web UI can slot cleanly in as **Phase 5** once Phases 1–4 are solid, since they read from the exact same SQLite Brain DB.)*

---

## 5. Open Questions to Confirm Before Phase 1

1. **Past project inventory:** Do you have 3–5 past projects (e.g., from `1RaceClub` or `HKS`) that have both the **finished `.prproj`** and **raw source media** on disk so we can use them as the first gold set for Phase 1 & 2?
2. **Project-type separation:** Should learned profiles & decision memory be **per-project-type** (e.g., `1RaceClub` Shorts vs. `HKS` episodes) with a shared global layer (just like `projects/PRINCIPLES.md`)? *(Recommended: yes.)*
3. **Database location:** Keep the new timeline/learning tables inside `transcriber.db` (single source of truth, joins directly to `media`/`token`/`eval_run`), or split into a separate `cutdeck.db`? *(Recommended: keep in `transcriber.db` so SQL joins across media, tokens, snapshots, and eval runs stay simple and atomic.)*
