# Unified System Architecture & Performance Migration Plan

**Status:** Phases 1–4 implemented & live-proven (2026-12-05 on Premiere 27.0.0.88).
**Measured on:** Windows · 24 logical cores · 34.1 GB RAM · NVIDIA RTX 3070 (8.6 GB VRAM) · Python 3.13.4 · Premiere Pro 27.0.

> [!IMPORTANT]
> **Core Principle:** Move to a **Thin Python Brain + Unified Native Action Engine + Native Muscle (Rust + C++)** stack. Do **not** rewrite 24,000 LOC of working business logic or 196 test suites out of Python — keep `pp.py`, `helper.py` RPC, `transcribe/contracts.py`, and all existing tests working identically while eliminating RAM crashes, cascading multi-file command edits, and Python/UXP bottlenecks.

---

## 1. The Real Codebase Truth Today

### Inventory & Runtime Reality
- **`cutdeck/` + `cutdeck/commands/`:** 102 Python files (~24,000 LOC) — ~85% of the repo.
- **`transcribe/`:** 52 Python files (~9,500 LOC) + `transcriber.db` (144.55 MB, 114k tokens, 102k speech spans, 180 `engine_result` rows).
- **`uxp/cutdeck/`:** 49 JS files (~14,352 LOC) — 38 of 72 commands (`PANEL_COMMANDS`), isolated from Native Bridge (only 1 `rpc({type:"premiere"})` call in the entire panel).
- **`tools/native-cutdeck/` (C++ `CutDeckBridge.acsrf` v0.1.1):** Named pipe `\\.\pipe\CutDeckNative`, 14 C++ verbs, 82 routed `SPECS` + 2 focus specs, 84 live proofs (`foreground: kept`, `table_hash: null`).
  - *Already merged from Bridge Epic #324:* C1, S1, B1, B2, B3/B3b, B4, B8, B9a/B9c.
  - *Still unbuilt:* **B5** (O(1) hash + generated `DenyList.h` + `table_hash`), **B6** (`batch` + `{to}` absolute setters), **B7** (ColorGrade Suite3), **B10** (event stream pipe), **B11** (mixer inserts/meters/automation), **B12** (`Navigate` + remaining transport actions).
- **`tools/native-transmit/` (C++ `CutDeckTransmit`):** Shared-memory Program Monitor frames (~38 ms vs ~115 ms UXP `export_frame`, 32/32 pixel-identical), **not yet wired into any helper command**.
- **Concurrency across all 477 `.py` files:** `ProcessPoolExecutor` / `multiprocessing` = **0 uses** across 24 CPU cores (`ThreadPoolExecutor` = 1).

### Where Python Is GOOD — Keep It
| Area | Why keep Python | Measured baseline |
|---|---|---|
| **CLI & RPC** (`pp.py`, `helper.py` router) | Stdlib-only client; agent tool-call floor is ~2.29 s anyway. | `import pp`: **24 ms**, **16.8 MB WS**, **9.4 MB commit** |
| **ASR Engine A** (`faster_whisper.py`) | Thin wrapper over C++ CTranslate2 fp16 on GPU. | 600 s audio = **15.1 s** (~40× RT; full pipeline **27.2 s**, ~22× RT) |
| **Cue split, normalization, cut rules, eval** | Business logic + C `rapidfuzz`; 196 test files. | `cue_split`: **0.4 s**, `snap+retime`: **0.02 s** / 10 min |
| **Vectorized NumPy/SciPy** (`hks_layout`, `hks_breaks`) | Already drops GIL / runs in C & PocketFFT. | Fast once decoded |

### Measured Hardware, Speed & Architecture Pain Points

1. **Premiere Live-Cut RAM Bloat & Crashes (Premiere UXP + Python Commit Bloat):**
   - Premiere's UXP clone-razor (`cut_copy` / `nativeCut.js`) leaks **+4.0 to +8.0 GB private memory per 2-hour rough cut** (18–22 undo steps, 10k–16k UXP actions, never freed until Premiere quits). 17 `paste_pieces` runs pushed Premiere **16.7 → 41.1 GB** until **0.6 GB commit** remained (`PREMIERE_FACTS.md`). UXP `libdynamic-napi.dll` also hits `0xc0000005` GC crashes under heavy read/write cycles.
   - In `output/premiere/premiere_commands.jsonl`, **`paste_pieces` failed 5 of 8 recent runs** even at 3–13 pieces (stale handles, audio off-frame in-point, commit refusal).
   - **Silent Python commit bloat on 24 cores:** Bare `import numpy` reserves **792.6 MB Windows Commit** (OpenBLAS 32 MB × 24 cores). Idle `cutdeck.helper` holds **807.1 MB Commit** (45.4 MB WS) because `driver_commands.py` eagerly imports `premiere_ui` → `numpy`. Setting `OPENBLAS_NUM_THREADS=1` drops `import numpy` to **17.2 MB Commit (46× smaller)** (`=4` → **118.5 MB**). `helper.py` also retains completed `cuts` + `source_sequence` JSONs in `self.jobs` RAM forever.
2. **`.prproj` XML Processing — #1 Speed & RAM Disaster:**
   - Real `.prproj` files decompress to **187–306 MB XML** (381k–603k nodes). On a real 214.4 MB file:
     - `ET.fromstring`: **3,782 ms** | **2,056 MB Peak WS** | **1,622 MB Commit**
     - `lxml.fromstring`: **2,384 ms** | **2,561 MB Peak WS** | **2,170 MB Commit**
     - `gzip.compress` level 9 (default): **1,336 ms** vs level 1: **453 ms** (**3× faster**)
   - **`compile_sequence` averaged 390.2 s (6.5 min)** in `premiere_commands.jsonl` (341 s / 363 s / 466 s) because `prproj_compile.py` runs `re.findall` across the entire 214–306 MB string for *every* object of *every* clip subgraph. A single-pass index takes **758 ms** in Python (~150 ms in Rust).
3. **Why "Change One Command = Change 6–8 Files" & Fragmented Native Bridge:**
   - 5 separate control planes (`UXP`, `Bridge`, `Menu/Keys/UI`, `Transmit`, `.prproj`) with no unified dispatcher: `native_routes.py` only shims `menu_command`/`key_command`, `multicam.py` re-implements Bridge→menu fallback, `commands/native.py` only adds settle+`undo_receipt` for 2 of 82 commands, `keys.py` owns focus (`run_focused`), and `premiere_ui.py`/`dialog.py` duplicate raw `PostMessageW`.
   - Changing 1 command touches up to 8 places (`CutDeckBridge.cpp` hardcoded `neverRun()`, `deny.json`, `native_registry.py` loaded once at import time, `native-proofs.json`, `commands/native.py` hardcoded allow-lists, `driver_commands.py` manual `routes`, `PREMIERE_FACTS.md` where `paste_pieces` has already drifted, and stale `PREMIERE_CONTROL_MAP.md`).
   - Routing through Bridge currently wraps a 10 ms native call in 2–3 UXP focus round-trips and breaks panel-free execution; UXP panel buttons (`adjust.js` Frame Hold, `align.js` playhead-polling) can't call Bridge during `ctl.act(...)` due to `ctl.state.busy` deadlock.
4. **Subprocess Cold Starts, Uncached Hot Commands & Single-Core Pipelines:**
   - `helper.py` spawns fresh Python subprocesses for `transcribe` / `rough_cut`: `import faster_whisper` (**2.4 s warm / 12.0 s cold** + **1.5 GB commit**) + model loads (**3.4 s**) wasted every run.
   - `ocr.py` spawns `powershell.exe` (`ocr.ps1`) + temp PNG on every call (~1–2 s).
   - `timeline_transcript.source_words` has **zero in-memory cache** (`plan_pieces` ran 72× = 180.3 s, avg **2.50 s**), re-parsing `raw_words_json` twice and writing multi-MB `full_path` JSON even on `keep_words=True`.
   - `ai_backend.py` (`Backend`, 207 ms startup) duplicates `helper_protocol.py` (60 ms).
   - `ingest.py` runs `vad_lanes=0` in `run.py` (despite `vad_lanes=32` existing) + Python frame-loop decode + `librosa.resample`; `word_align.py` runs `batch_size=1` GPU CTC; `sync.py` runs single-threaded float64 FFT (**10–13 GB RAM** on 2 h); `hks_still_people.py` spawns hundreds of sequential `ffmpeg`/`ffprobe` calls on 1 of 24 cores; audio is decoded 4–5× separately across HKS modules; `camera_cuts.py` pipes 33 GB RGB24 through Python.

---

## 2. Target Architecture

```mermaid
flowchart TD
    Clients["Clients: pp.py (24 ms) · Unified helper_protocol · UXP Panel buttons"]
    Helper["Control Plane: cutdeck/helper.py (~20 MB commit, ws://127.0.0.1:7891)\n• Canonical Native-First Action Engine (cutdeck/actions.py)\n• FocusManager + Verified Write Middleware (read-back + undo_receipt)\n• Execution Lanes: bridge_lane | panel_lane | ui_input_lane | gpu_lane | cpu_lane\n• LRU Transcript Cache + B10 Event Stream WS Fan-Out"]

    GPU["Resident GPU Worker (Python)\nWarm faster-whisper + CTC + Silero\nAuto-evicts VRAM after idle timeout"]
    Rust["Native Extension: cutdeck_core.pyd (Rust + PyO3)\n• Streaming .prproj reader, compiler & sequence slicer\n• In-process WinRT OCR (windows crate)\n• Optional 64x36 frame-diff scanner"]
    Bridge["C++ Premiere Plugins: CutDeckBridge v0.2 + CutDeckTransmit\n• O(1) cmd table + generated DenyList.h + table_hash (B5)\n• 64-op batch tick & {to} setters (B6) + Event pipe (B10)\n• ColorGrade (B7), Mixer DSP (B11), Transport/Navigate (B12)\n• Direct shared-memory frames via Transmit (~38 ms)"]
    UXP["Thin UXP Panel (uxp/cutdeck/)\n• Small live DOM edits ONLY\n• Calls Helper bridge_lane for native actions (zero busy deadlock)\n• NEVER runs 1,000-cut clone-razor loops"]

    Clients --> Helper
    Helper --> GPU
    Helper --> Rust
    Helper --> Bridge
    Helper --> UXP
```

### Stack Justification
| Layer | Tech | Why it is the best fit |
|---|---|---|
| **Orchestration, Action Engine, HKS rules, Tests** | **Python 3.13** (lean) | Preserves 196 test files & fast rule iteration; fixing OpenBLAS + lazy imports + LRU cache drops commit **807 MB → ~20 MB** and hot commands **50×**. |
| **ASR / ML** | **Python + C++/CUDA** (resident worker) | PyTorch, CTranslate2, torchaudio, PyThaiNLP, Silero, SpeechBrain, MediaPipe are Python-native & already C++/CUDA underneath. |
| **`.prproj` Engine, OCR & Media Scan** | **Rust (`PyO3` + `maturin`)** *(approved to install)* | `quick-xml` + `zlib-ng` + `rayon` (24 cores) streams 214–306 MB `.prproj` with **zero DOM** (**~150 ms / ~100 MB RAM** vs 3.8 s / 2.1 GB — 20× faster, 20× less RAM) + memory safety. `windows` crate runs WinRT OCR in-process (**~20 ms** vs 1.5 s PowerShell). Compiles to `cutdeck_core.pyd` — zero caller breakage. |
| **Live Premiere Control & Frames** | **C++20 Premiere SDK** (`CutDeckBridge` + `Transmit`) | Native DLL inside `Adobe Premiere Pro.exe` (VS 2022 + TLA+ proofs ready). Zero UXP `libdynamic-napi.dll` crash surface; 50 batched ops in 15.6 ms; 38 ms direct frames. |
| **Small Live DOM Edits** | **Thin UXP JS** | Only for small single-transaction DOM ops that the C++ SDK lacks. |

---

## 3. Finalized Command Routing Policy

| Category | Commands | Route | Why |
|---|---|---|---|
| **Always Compiled** | `rough_cut`, `apply_cuts`, `paste_pieces`, `arrange`, `build_sequence` (new builds) | **`compile_sequence`** (`save_project` → offline compile/slice → 1 `import_sequences`) | Eliminates +1.4 to +8.0 GB Premiere RAM leak, 1 Undo step, fixes 5/8 `paste_pieces` failures, preserves masks/effects/audio `Level`. |
| **Auto-Routed by Size** | `cut_words`, `clean_speech`, `keep_words`, `cut_copy` | **Live** when `< 50` cuts **AND** `< 300` clips on sequence · **Compiled** when `>= 50` cuts **OR** `>= 300` clips | Fixing a wrong word on a Short stays instant (**0.5–2.5 s, live**); running on a 1–2 h timeline avoids Premiere RAM bloat & crashes at the same ~13–15 s wall time (`import_sequences` is 1.7–2.1 s on small projects, 11–16 s on 214 MB projects). |
| **100% Live — Native Action Engine First** | All `cmd.*`, `mixer.*`, `lumetri.*`, `colorgrade.*`, `transport.*`, `add_video_track`, `delete_empty_tracks`, `multicam_cut`, `export_frame`/`read_frame` (Transmit-first), UXP panel Frame Hold & play state | **CutDeckBridge / Transmit** → fallback UXP → Menu → Keys → UI | Single canonical action definition; proving or speeding up a native action upgrades every agent, composite, and UXP button automatically. |
| **100% Live — Thin UXP DOM** | `edit_clips`, `set_param`, `add_effect`, `add_transition`, `set_transition`, `place_media`, `place_text`, `add_markers`, `remove_markers`, `select_clips`, `set_playhead`, `set_in_out`, `open_sequence`, `save_project`, `read_timeline`, `read_sequence`, `list_project`, `import_sequences`, `export_sequence`, `remove_sequences`, `remove_rough_cuts`, `srt_subtitles` | **UXP Panel (`panel_lane`)** | Fast, single-transaction DOM edits. |
| **100% Live — Premiere UI** | `edit_text`, `set_speed`, `paste_attributes`, `set_transition_setting`, `dialog` | **Premiere UI (`ui_input_lane`)** | Only where no Bridge/UXP API exists. |

---

## 4. Unified 4-Phase Execution Plan

### Phase 1 — Immediate RAM, Speed & Client Hygiene (Pure Python, Zero Reinstalls)
1. **OpenBLAS commit diet + lazy imports:** Set `OPENBLAS_NUM_THREADS=1` (or `4` in math workers) before `import numpy`; lazy-import `premiere_ui`/`numpy`/`keys`/`menu`/`srt_subtitles` in `driver_commands.py` → idle helper commit **807 MB → ~20 MB**.
2. **`helper.py` RAM & client cleanup:** Evict finished `cuts` & `source_sequence` blobs from `self.jobs` RAM; back `ai_backend.py` (`Backend`) onto `helper_protocol.py` (207 ms → 60 ms).
3. **`timeline_transcript.py` LRU cache:** Cache `(words, levels, gaps, holes)` by `(media_sha, job_id, corrections_count)` + skip writing `full_path` JSON on `keep_words=True` → `plan_pieces` Python side **2.5 s → <50 ms**.
4. **Fix `prproj_compile.py` regex bug:** Single-pass `oid -> (start, end)` span index + `gzip level 1` → `compile_sequence` **390 s → ~3–5 s**.
5. **Low-risk ASR & HKS pipeline wins:**
   - `cutdeck/sync.py`: `scipy.fft.rfft(..., workers=-1)` in `float32` (~50% less RAM, 10–20× faster).
   - `transcribe/pipeline/ingest.py` + `run.py`: enable `vad_lanes=32` + `av.AudioResampler`.
   - `transcribe/pipeline/word_align.py`: batch GPU `ThaiCTCAligner` (batch 16–32) + hoist imports.
   - `cutdeck/hks_still_people.py`: cache `ffprobe` dims, single streamed decode, `ProcessPoolExecutor` across shots (8–15× faster) + shared audio-prime pass for HKS audio analyzers.

### Phase 2 — Unified Native-First Helper Architecture (Pure Python, No Premiere Reinstall)
1. **Canonical Action Engine (`cutdeck/actions.py`) + `FocusManager`:**
   - Invert `native_routes` / `keys.run_focused` / `multicam.py` / `commands/native.py` into one Native-First dispatcher (`Bridge → UXP → Menu → Keys → UI`).
   - Track active `(panel, sequence)` in `FocusManager` (focus once per burst, not 40×); honor `focus=None` panel-free on Bridge; add `native_*` to `PANEL_FREE`.
2. **Explicit Helper Execution Lanes:** Split `helper.py` into `bridge_lane`, `panel_lane`, `ui_input_lane`, `gpu_lane`, `cpu_lane` → fixes UXP `ctl.state.busy` deadlock and `ERROR_PIPE_BUSY` races; wire UXP panel buttons (`adjust.js` Frame Hold, `align.js` transport state) into `bridge_lane`.
3. **Generic Verified Write Middleware:** Lift settle-poll + read-back + `undo_receipt` out of the 2 track commands so **all 82+ proved native actions** support `verify=True` and `native_undo(receipt)`; remove `menu.open_projects()` coupling.
4. **Single Source of Truth (Kill 6–8 Files/Command Tax):**
   - Hot-reload `native-proofs.json` by `mtime` in `native_registry.py` (no helper restart after `prove-native`).
   - Derive transitive composite routes in `check_routes.py` and auto-generate `PREMIERE_CONTROL_MAP.md` tables.
   - Drive `native_*` action allow-lists from proof metadata instead of hardcoded Python tuples.
5. **Wire `CutDeckTransmit` into `export_frame` / `read_frame`:** Transmit shared-memory first (**~38 ms**) → fallback UXP `exportSequenceFrame` (**~115 ms**).

### Phase 3 — Migrate Heavy Sequence Commands to Compiled Route *(Done & live-proven 2026-12-05)*
1. **Build offline Sequence Slicer (`cutdeck/prproj_slice.py`):** Clones existing saved sequence clip subgraphs (`slice_cuts`, `slice_arrange`, `slice_pieces`), trims `<InPoint>`/`<OutPoint>`/`<Start>`/`<End>` around cut spans or reordered pieces, preserving effects, masks, keyframes, disabled state, N-way links, non-overlapping transitions, and shifted markers.
2. **Wire Always-Compiled & Auto-Routed policy (`cutdeck/compiled_routes.py`, `cutdeck/helper.py`, `cutdeck/commands/pieces.py`):**
   - Always compiled: `apply_cuts`, `paste_pieces`, `arrange`, `build_sequence` (new builds).
   - Auto-routed (`< 50` cuts & `< 300` clips = live; else compiled): `cut_copy` (covering `cut_words`, `clean_speech`, `keep_words`).
3. **Live Premiere proof (`cdv.py`) & `nativeCut.js` big-cut retirement:** Proved compiled `cut_copy` (55 cuts → 56 V1+A1 pieces, 0-tick read-back, `undo_steps: 1`, 20.1 s), `arrange`, and `paste_pieces` (1 `Edit > Undo` removal, Premiere private 11.9 → 13.3 GB across all 3 imports, WS 4.98 → 4.26 GB) in `output/verify-cutdeck/runs/20261205-114404-phase3-compiled-routes`; retired `>= 50` cuts / `>= 300` clips from `nativeCut.js` and routed `roughCut.js` via helper `slice_cuts` RPC + `importSequences`.

### Phase 4 — Native Muscle (Rust `cutdeck_core` + Resident GPU Worker + C++ `CutDeckBridge` v0.2)
1. **Install Rust (`rustup` + `maturin`) & build `tools/cutdeck-core/` (`cutdeck_core.pyd`) *(v1–v3 done 2026-12-05)*:**
   - **v1 *(done)*:** Streaming `.prproj` index/gzip (`quick-xml` + `flate2` `zlib-rs`) wired via `cutdeck/_native_core.py` (`CUTDECK_NO_RUST=1` fallback) into `prproj_reader.py`, `prproj_compile.py`, `prproj_slice.py` — `hks_spike.prproj` `slice_cuts+verify` **3,379.7 ms → 945.0 ms (3.6×)**.
   - **v2 *(done)*:** In-process WinRT OCR (`windows` crate) in `cutdeck_core.ocr_rgba` replacing `ocr.ps1` — **402.9 ms → 10.2 ms (39.5×)**.
   - **v3 *(done)*:** 64×36 frame-diff scanner (`cutdeck_core.scan_rgb_batch` in `tools/cutdeck-core/src/scan.rs`) wired into `cutdeck/camera_cuts.py` with bit-identical NumPy parity across batch boundaries.
2. **Resident idle-evicting GPU Worker under `helper.py` *(done 2026-12-05)*:** `cutdeck/gpu_worker.py` (`ResidentGpuWorker`, `CUTDECK_NO_RESIDENT_GPU=1` fallback) keeps `torch`/`faster_whisper`/`silero` imported once across jobs, streams `PROGRESS:` events over an isolated fd, and auto-evicts CUDA cache after `CUTDECK_GPU_IDLE_SEC` (default 60 s).
3. **Complete C++ `CutDeckBridge` v0.2 (`tools/native-cutdeck/`) *(live-proven 2026-12-05 on Premiere 27.0.0.88 in `output/verify-cutdeck/runs/20261205-141637-phase4-native-muscle/phase4-proof.json`)*:**
   - **B5 *(done)*:** O(1) `CommandCache` hash lookup + `gen_deny_header.py` → `DenyList.h` from `cutdeck/deny.json` + real `tableHash` and `denyHash` in `host.info`.
   - **B6 *(done)*:** `batch` verb (up to 64 ops in 1 tick, `native_bridge.batch`) + `{to}` / `{delta}` setters (`lumetri.set`, `mixer.set`).
   - **B10 *(done)*:** Event stream pipe (`\\.\pipe\CutDeckNativeEvents`, `CUTDECK_NATIVE_EVENTS_PIPE`) + `helper.py` `_read_bridge_events_sync` WS `bridge_event` fan-out (`CUTDECK_NO_BRIDGE_EVENTS=1` opt-out).
   - **B7 + B11 + B12 *(done)*:** Suite3 `ColorGrade` (`colorgrade.*`), mixer meters/components/automation (`mixer.meters`, `mixer.components`, `mixer.component_get`/`set`, `mixer.automation`), and `select_next` / `select_prev` / `track_controls_mode` on `mixer.set`.

---

## 5. Verification Gates
- **Every phase is independently shippable and reversible.**
- **`transcribe/` changes** must pass `transcribe/eval/harness.py` with zero accuracy regression.
- **`cutdeck/` & `uxp/cutdeck/` changes** must pass `pytest`, `node --test tests/*.cjs`, and live Premiere proof (`cdv.py`) measuring wall time + Windows Commit + Premiere private bytes before/after.
