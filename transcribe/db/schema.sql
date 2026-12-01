CREATE TABLE IF NOT EXISTS media (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    path        TEXT    NOT NULL,
    duration_ms INTEGER,
    sha256      TEXT    NOT NULL UNIQUE,
    -- Timebase (GAP-1): the source media's true rational frame rate. NULL until
    -- probed. fps stored as an integer pair only — never a decimal fps.
    fps_num     INTEGER,
    fps_den     INTEGER,
    is_vfr      INTEGER NOT NULL DEFAULT 0,  -- GAP-2: variable-frame-rate flag
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS job (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id         INTEGER NOT NULL REFERENCES media(id),
    engine_a         TEXT    NOT NULL,
    engine_b         TEXT    NOT NULL,
    pipeline_version TEXT    NOT NULL,
    created_at       TEXT    NOT NULL DEFAULT (datetime('now')),
    status           TEXT    NOT NULL DEFAULT 'pending',
    -- status: pending | running | done | failed
    -- job_phase (4.1, resumability GAP-8): last completed pipeline phase, so a
    -- re-run of a 'failed' job for the same media can skip finished (expensive,
    -- GPU-bound) engine passes instead of redoing everything from a crash at
    -- minute 45. NULL until the first phase completes.
    -- phase: engine_a_done | engine_b_done | reconciled | written
    job_phase        TEXT,
    -- When transcribe() last returned this job, new or cached. The timeline tools read a
    -- file's most recently chosen transcript, so asking again (e.g. language="en") switches
    -- them back to it. NULL until then (created_at counts instead).
    chosen_at        TEXT,
    -- NULL on legacy jobs: these cannot resume into a fingerprinted run.
    resume_fingerprint TEXT
);

CREATE TABLE IF NOT EXISTS token (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id        INTEGER NOT NULL REFERENCES job(id),
    idx           INTEGER NOT NULL,
    text          TEXT    NOT NULL,
    start_ms      INTEGER NOT NULL,
    end_ms        INTEGER NOT NULL,
    script        TEXT    NOT NULL CHECK (script IN ('thai', 'latin', 'other', 'mixed')),
    confidence    REAL,
    source_engine TEXT    NOT NULL CHECK (source_engine IN ('a', 'b', 'both', 'reconciler')),
    speaker_id    TEXT,   -- nullable, reserved for v2 diarization
    UNIQUE (job_id, idx)
);

CREATE TABLE IF NOT EXISTS correction (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id         INTEGER NOT NULL REFERENCES job(id),
    token_idx      INTEGER NOT NULL,
    raw_text       TEXT    NOT NULL,
    corrected_text TEXT    NOT NULL,   -- full corrected cue (audit + editor display)
    -- 5.3: minimal changed word/phrase extracted from the cue diff. This — not the
    -- whole ~7s cue — is the unit the flywheel promotes to a bias term. NULL on
    -- pre-5.3 rows; promotion falls back to corrected_text for those.
    corrected_span TEXT,
    error_type     TEXT,
    source_engine  TEXT    NOT NULL,
    -- GAP-7: coarse reason tag (misheard | spelling | code-switch boundary |
    -- name-term | style | other). Optional — never blocks a save. Feeds the
    -- level-2 taste rubric later.
    reason         TEXT,
    created_at     TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- VAD master timeline (GAP-3). Silero speech/silence spans persisted so CutDeck
-- and the hallucination filter can use them. One row per span, ordered by idx.
CREATE TABLE IF NOT EXISTS speech_span (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id    INTEGER NOT NULL REFERENCES job(id),
    idx       INTEGER NOT NULL,
    start_ms  INTEGER NOT NULL,
    end_ms    INTEGER NOT NULL,
    kind      TEXT    NOT NULL CHECK (kind IN ('speech', 'silence')),
    UNIQUE (job_id, idx)
);

-- CutDeck Layer-4 artifact (Part B). The proposed/edited rough cut for a job,
-- stored as versioned CutPlan JSON. One row per proposal; status tracks the
-- round-trip lifecycle. plan_json is the single source of truth for the spans —
-- the columns are denormalized handles for listing and the flywheel.
CREATE TABLE IF NOT EXISTS cut_plan (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id       INTEGER NOT NULL REFERENCES job(id),
    plan_version TEXT    NOT NULL,
    plan_json    TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'proposed'
                 CHECK (status IN ('proposed', 'reviewed', 'exported', 'reimported')),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS bias_term (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    term      TEXT NOT NULL,
    term_type TEXT NOT NULL CHECK (term_type IN ('brand', 'asset', 'technical', 'person', 'loanword')),
    script    TEXT,
    added_by  TEXT NOT NULL CHECK (added_by IN ('manual', 'flywheel')),
    weight    REAL NOT NULL DEFAULT 1.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (term)
);

-- Per-engine transcription output (4.1/4.2, GAP-8). Persisted so a resumed job
-- never re-runs a completed engine pass, and so the raw per-word timestamp list
-- (EngineResult.raw["words"]) survives for CutDeck Phase 5 filler excision
-- instead of being discarded after the reconciler consumes cue-level tokens.
CREATE TABLE IF NOT EXISTS engine_result (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id            INTEGER NOT NULL REFERENCES job(id),
    engine_slot       TEXT    NOT NULL CHECK (engine_slot IN ('a', 'b')),
    engine_name       TEXT    NOT NULL,
    tokens_json       TEXT    NOT NULL,  -- list of RecognizedToken dicts, global-timestamped
    timestamps_final  INTEGER NOT NULL DEFAULT 0,
    raw_words_json    TEXT,              -- nullable: per-word timestamps (5.4/CutDeck Phase 5)
    raw_segments_json TEXT,              -- nullable: per-segment avg_logprob/no_speech_prob/compression_ratio
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (job_id, engine_slot)
);

CREATE TABLE IF NOT EXISTS eval_run (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    config_hash         TEXT    NOT NULL,
    wer                 REAL    NOT NULL,  -- overall word-level WER (coarse signal)
    boundary_error_rate REAL    NOT NULL,  -- temporal switch-point error (1 - F1)
    cer_thai            REAL    NOT NULL DEFAULT 1.0,  -- primary Thai signal (char error rate)
    wer_latin           REAL    NOT NULL DEFAULT 1.0,  -- primary Latin signal (word error rate)
    -- Attribution (A.2): make a regression traceable to the pipeline build,
    -- the active engine pair, and the bias index that produced it. 'kind'
    -- separates transcriber runs from CutDeck cut-quality runs (Part B eval).
    kind                TEXT    NOT NULL DEFAULT 'transcribe',
    pipeline_version    TEXT,
    engine_pair         TEXT,
    bias_hash           TEXT,
    -- A/B experiment runs (e.g. `harness --engine-b X`) are gated against the
    -- production baseline but must never BECOME it — get_last_passing_eval
    -- excludes them, so a passing experiment can't shift what production
    -- config changes are compared against.
    is_experiment       INTEGER NOT NULL DEFAULT 0 CHECK (is_experiment IN (0, 1)),
    -- Which metric definitions produced these numbers (metrics.METRICS_VERSION).
    -- Scores from different versions are incomparable, so the regression gate
    -- only reads baselines of the version it is about to write. DEFAULT 1:
    -- rows that predate the column were computed under v1 rules.
    metrics_version     INTEGER NOT NULL DEFAULT 1,
    -- Cue-structure signals (metrics v3, HANDOFF_CEILING_BREAK §3.1). Gated:
    -- cue_boundary_error_rate joins cer_thai/wer_latin/boundary_error_rate in
    -- the regression check. Descriptive-only (trend-watching, not gated):
    -- cue_count_delta, shortest_cue_ms, nonzero_gap_count. Hard invariant
    -- (must be 0 on every passing run, not tolerance-checked): overlapping_cues.
    cue_boundary_error_rate REAL    NOT NULL DEFAULT 0.0,
    overlapping_cues        INTEGER NOT NULL DEFAULT 0,
    cue_count_delta         INTEGER,
    shortest_cue_ms         REAL,
    nonzero_gap_count       INTEGER,
    -- Bootstrap CIs + RTF (HANDOFF_ONE_ENGINE §3.1, Phase A). Descriptive only
    -- (no metrics_version bump — the metric *definitions* didn't change):
    -- 95% percentile-bootstrap band per gated metric (metrics.bootstrap_ci,
    -- clip-level resampling) plus wall-clock-decode ÷ audio-duration. NULL on
    -- rows predating this column (old runs simply have no band recorded).
    -- gate_unresolved: metrics whose paired delta CI straddles the allowed
    -- regression margin, or whose matching baseline evidence is unavailable.
    -- These runs never pass or replace the production baseline.
    cer_thai_ci_lo              REAL,
    cer_thai_ci_hi              REAL,
    wer_latin_ci_lo             REAL,
    wer_latin_ci_hi             REAL,
    boundary_error_rate_ci_lo   REAL,
    boundary_error_rate_ci_hi   REAL,
    cue_boundary_error_rate_ci_lo REAL,
    cue_boundary_error_rate_ci_hi REAL,
    rtf                 REAL,
    gate_unresolved      TEXT,
    -- Paired gate evidence; NULL for runs predating paired comparisons.
    baseline_eval_id     INTEGER REFERENCES eval_run(id),
    paired_delta_ci_json TEXT,
    gate_status          TEXT CHECK (gate_status IN ('pass', 'regression', 'unresolved')),
    -- Cue-legality lint (docs/archive/HANDOFF_THAI_BREAK_ATOMS.md §5): count of hypothesis
    -- cues whose break the BreakLexicon says is illegal (particle-initial,
    -- digit-final, a split classifier+demonstrative pair, a split exception-
    -- lexicon term). Descriptive only for now (no gate, no METRICS_VERSION
    -- bump) — gate it once a few runs show it stable at 0 on the current
    -- lexicon, per the handoff's own instruction. NULL on rows predating
    -- this column.
    cue_legality_violations INTEGER,
    -- Coverage signals (metrics v4, docs/archive/arch-design-transcription-engine.md #1).
    -- Gated: speech_coverage_miss = reference cue time no hypothesis cue overlaps
    -- / total reference cue time. Descriptive: orphan_cues.
    speech_coverage_miss    REAL    NOT NULL DEFAULT 0.0,
    orphan_cues             INTEGER,
    speech_coverage_miss_ci_lo REAL,
    speech_coverage_miss_ci_hi REAL,
    -- Metrics v5. Descriptive: cer_thai split into substitution, deletion and insertion rates
    -- (they sum to cer_thai). Robustness runs (kind = 'robustness') also gate cer_thai_spread,
    -- the largest minus smallest corpus cer_thai across recording conditions.
    cer_thai_sub            REAL,
    cer_thai_del            REAL,
    cer_thai_ins            REAL,
    cer_thai_spread         REAL,
    cer_thai_spread_ci_lo   REAL,
    cer_thai_spread_ci_hi   REAL,
    ran_at              TEXT    NOT NULL DEFAULT (datetime('now')),
    passed              INTEGER NOT NULL CHECK (passed IN (0, 1))
);

-- Full per-clip rates AND aggregation counts: paired draws recompute micro-F1.
CREATE TABLE IF NOT EXISTS eval_clip (
    eval_run_id INTEGER NOT NULL REFERENCES eval_run(id) ON DELETE CASCADE,
    clip_key    TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    PRIMARY KEY (eval_run_id, clip_key)
);

-- The primary outcome (cutdeck/edit_distance.py, docs/MEASUREMENT.md): one agent build against the
-- user's final save, both read from content-addressed snapshots (tools/harvest.py). A new save of
-- either side, or a change to the scoring code (scorer_sha256), is a new row; old rows stay.
CREATE TABLE IF NOT EXISTS outcome (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    project        TEXT    NOT NULL,  -- hks, cfd, ...
    day            TEXT    NOT NULL,  -- YYYYMMDD of the day folder
    build_sequence TEXT    NOT NULL,
    build_sha256   TEXT    NOT NULL,  -- the .prproj save the build was read from
    final_sequence TEXT    NOT NULL,
    final_sha256   TEXT    NOT NULL,
    scorer_sha256  TEXT    NOT NULL,  -- the scoring code (tools/harvest.py SCORER)
    per_min        REAL    NOT NULL,  -- edits per final body minute
    edits          INTEGER NOT NULL,
    body_min       REAL    NOT NULL,
    dialogue_edges INTEGER NOT NULL,
    cover_edges    INTEGER NOT NULL,
    moves          INTEGER NOT NULL,
    build_pieces   INTEGER NOT NULL,
    final_pieces   INTEGER NOT NULL,
    created_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (build_sha256, build_sequence, final_sha256, final_sequence, scorer_sha256)
);
