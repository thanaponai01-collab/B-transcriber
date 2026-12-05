// Owns the rough cut job lifecycle (capture, prepare, follow, native apply) and job persistence.
// The helper analyses the audio tracks the panel reads natively (workflow.prepare; no XML export
// since docs/archive/arch-design-helper-v2.md move 6); the cuts are applied natively to a copy
// (timeline/nativeCut.js). The XML *output* route is retired (HANDOFF_CUTDECK_NATIVE_ROUGH_CUT Phase 6).
// Must not know: the DOM, UI panels, Adjustment Layer or Effects logic.

const workflow = require("../workflow.js");
const { findUncuttable } = require("../timeline/nativeCut.js");
const { activeProjectAndSequence, allSequences, openAndActivate, runTransaction, withFreshHandles } = require("../host/project.js");
const { TICKS_PER_SECOND } = require("../host/ticks.js");

const KEY = "cutdeck.xml.lastJob";

function lastJob(storage) {
  if (!storage) return null;
  try {
    return JSON.parse(storage.getItem(KEY) || "null");
  } catch (_) {
    return null;
  }
}

function createRoughCutFeature({
  ppro,
  ctl,
  rpc,
  ensureHelper,
  storage = typeof localStorage !== "undefined" ? localStorage : null,
  applyCut = null,
  scanUncuttable = findUncuttable,
  progressText = () => "Processing sequence in helper… Cuts stay inside marked In/Out.",
}) {
  // Shown beside the progress text while the helper analyses: a clip the cut can't go through
  // is refused only after the analysis, so the editor hears about it before waiting.
  let warning = "";
  const withWarning = (text) => text + warning;

  async function warnUncuttable(snap) {
    warning = "";
    try {
      const found = await scanUncuttable(ppro, snap.sequence, snap.context.in_ticks, snap.context.out_ticks);
      if (found.length) {
        warning = `\nWarning: ${found.length} clip(s) in this range can't be cut if a cut lands inside them: `
          + found.slice(0, 3).join("; ") + (found.length > 3 ? `; and ${found.length - 3} more` : "");
      }
    } catch (_) { /* advisory only: the cut itself still refuses what it can't do */ }
  }

  function readSavedJob() {
    return lastJob(storage);
  }

  function save(job) {
    if (storage) storage.setItem(KEY, JSON.stringify(job));
    ctl.state.job = { id: job.job_id, state: job.state };
    ctl.render();
  }

  function clearJob() {
    if (storage) storage.removeItem(KEY);
    ctl.state.job = null;
    ctl.render();
  }

  async function doRefresh() {
    const snap = await workflow.capture(ppro);
    const count = snap.context.audio_track_count;
    ctl.state.sequence = {
      name: snap.context.sequence_name,
      inSeconds: snap.inSeconds,
      outSeconds: snap.outSeconds,
      audioTrackCount: count,
    };
    if (ctl.state.audioTrack !== null && ctl.state.audioTrack >= count) {
      ctl.state.audioTrack = null;
    }
    ctl.render();
    return snap;
  }

  // The helper pushes the job's progress (rpc.watch); nothing polls.
  async function follow(job) {
    if (job.state === "running") {
      ctl.setStatus(withWarning(progressText(job)), "busy");
      job = await rpc.watch(job.job_id, (update) => {
        if (update.state === "running") ctl.setStatus(withWarning(progressText(update)), "busy");
      });
    }
    if (job.state === "failed" || job.state === "interrupted") {
      clearJob();
      ctl.setStatus(job.message, "error");
      throw new Error(job.message);
    }
    if (job.state === "no_cuts") {
      clearJob();
      ctl.setStatus("No cuts found inside this range. Your sequence is unchanged.", "ready");
      return;
    }
    if (job.state !== "ready") {
      ctl.setStatus("Job error: " + job.state, "error");
      throw new Error("Job is not ready: " + job.state);
    }
    if (job.output !== "native") {
      // Started before the XML output route was retired; there is no cut list to apply.
      clearJob();
      throw new Error("That job was started with the old XML Rough Cut, which is retired. Start a new Rough Cut.");
    }
    await nativeCut(job);
  }

  async function cloneForInPlace(project, sequence, resultName) {
    const before = new Set((await allSequences(project)).map((s) => String(s.guid)));
    await withFreshHandles(async () => {
      const freshProj = await ppro.Project.getActiveProject();
      const freshSeq = (await allSequences(freshProj)).find((s) => String(s.guid) === String(sequence.guid)) || sequence;
      runTransaction(freshProj, `CutDeck: copy ${sequence.name}`, (compound) => {
        if (!compound.addAction(freshSeq.createCloneAction())) throw new Error("addAction(copy sequence) returned false");
      });
    });
    const created = await withFreshHandles(async () => (await allSequences(project)).filter((s) => !before.has(String(s.guid))));
    if (created.length !== 1) throw new Error(`Copying "${sequence.name}" gave ${created.length} new sequences.`);
    const copyId = String(created[0].guid);
    await withFreshHandles(async () => {
      const freshProj = await ppro.Project.getActiveProject();
      const target = (await allSequences(freshProj)).find((s) => String(s.guid) === copyId) || created[0];
      const item = await target.getProjectItem();
      runTransaction(freshProj, `CutDeck: name ${resultName}`, (compound) => {
        if (!compound.addAction(item.createSetNameAction(resultName))) throw new Error("addAction(rename) returned false");
      });
    });
    return copyId;
  }

  // Offline compiled cut via duplicate -> save -> stage/verify -> close -> atomic replace -> reopen.
  // Avoids Project.importSequences (which spawns a permanent 8-9 GB PProHeadless.exe per donor path).
  // APIs (reference/adobe/api/premierepro.txt): Project.close (:488), Project.open (:512),
  // CloseProjectOptions (:144-151), OpenProjectOptions (:465-472). Proven live 2026-12-05.
  async function compiledCut(project, sequence, job) {
    const started = Date.now();
    const copyId = await cloneForInPlace(project, sequence, job.result_name);
    await project.save();
    const projectPath = project.path;
    const sliced = await rpc({
      type: "slice_cuts",
      project_path: projectPath,
      sequence_id: copyId,
      sequence_name: job.result_name,
      result_name: job.result_name,
      cuts: job.cuts,
      in_place: true,
      stage_only: true,
    });
    const closeOpts = new ppro.CloseProjectOptions();
    closeOpts.setPromptIfDirty(false);
    closeOpts.setShowCancelButton(false);
    const openOpts = new ppro.OpenProjectOptions();
    openOpts.setAddToMRUList(false);
    openOpts.setShowWarningDialog(false);
    openOpts.setShowConvertProjectDialog(false);
    openOpts.setShowLocateFileDialog(false);
    await project.close(closeOpts);
    let reopened = null;
    try {
      await rpc({
        type: "commit_prproj",
        project_path: projectPath,
        staged_path: sliced.staged_path,
      });
    } finally {
      reopened = await ppro.Project.open(projectPath, openOpts);
    }
    if (reopened) {
      const target = (await reopened.getSequences()).find((s) => String(s.guid) === copyId);
      if (target) await openAndActivate(reopened, target);
    }
    return {
      cuts: sliced.cuts,
      removedTicks: BigInt(sliced.removed_ticks || 0),
      splits: sliced.splits || 0,
      steps: 0,
      name: sliced.name,
      elapsedSeconds: (Date.now() - started) / 1000,
    };
  }

  // The cuts are applied via the offline compiled route (or test-injected applyCut).
  async function nativeCut(job) {
    const { project, sequence } = await activeProjectAndSequence(ppro, {
      sequenceErrorMessage: `Open "${job.context.sequence_name}" to cut it, then Resume — or Dismiss it to start a new Rough Cut.`,
    });
    if (sequence.guid.toString() !== job.context.sequence_id) {
      throw new Error(`Open "${job.context.sequence_name}" to cut it, then Resume — or Dismiss it to start a new Rough Cut.`);
    }
    ctl.setStatus("Cutting a copy of your sequence in Premiere…", "busy");
    let r;
    try {
      r = applyCut
        ? await applyCut(ppro, project, sequence, job.cuts, job.result_name)
        : await compiledCut(project, sequence, job);
    } catch (error) {
      // A copy exists now: resuming would cut the source again into a second one.
      if (error && (error.copyCreated || error.staleSource)) clearJob();
      throw error;
    }
    clearJob();
    const seconds = Number(r.removedTicks * 10n / TICKS_PER_SECOND) / 10;
    ctl.setStatus(`${r.cuts} cuts · ${seconds.toFixed(1)} seconds removed, cut in ${r.elapsedSeconds.toFixed(0)} s.\nOpened ${r.name}`
      + (r.splits ? `\n${r.splits} clips were split: the pieces' audio is not linked to their video (select both to move them).` : "")
      + (r.steps
        ? `\nChecked clip by clip. Undo takes ${r.steps} Ctrl+Z; your original sequence is untouched.`
        : "\nChecked clip by clip. Your original sequence is untouched (project reloaded; backup saved).")
      + (r.timings ? `\nTime: ${Object.entries(r.timings).map(([k, v]) => `${k} ${v.toFixed(1)}`).join(" · ")} s` : ""), "ready");
  }

  async function doCut() {
    // A pending job is finished first, never silently replaced: the cut button resumes it, so
    // recovery never depends on the job banner being visible.
    if (readSavedJob()) {
      ctl.setStatus("Finishing the previous job first…", "busy");
      await doResume();
      return;
    }
    if (ensureHelper) await ensureHelper();
    const snap = await doRefresh();
    await warnUncuttable(snap);
    ctl.setStatus(withWarning("Preparing your sequence…"), "busy");
    const job = await workflow.prepare(
      ppro,
      rpc,
      snap,
      {
        audio_track: ctl.state.audioTrack,
        asr: ctl.state.cutMode === "protected",
        preset: ctl.state.cutPreset || "aggressive",
      },
      save
    );
    await follow(job);
  }

  async function doResume() {
    const saved = readSavedJob();
    if (!saved) return;
    if (ensureHelper) await ensureHelper();
    await rpc({ type: "hello", version: workflow.VERSION });
    let job;
    try {
      job = await rpc({ type: "status", job_id: saved.job_id });
    } catch (error) {
      if (error.message && error.message.startsWith("Unknown job")) clearJob();
      throw error;
    }
    if (job.state === "prepared") {
      if (!saved.exported) {
        clearJob();
        ctl.setStatus("The previous export did not finish. Start a new rough cut.", "ready");
        return;
      }
      job = await rpc({ type: "start", job_id: saved.job_id });
    }
    await follow(job);
  }

  async function doDismiss() {
    clearJob();
    ctl.setStatus("Previous job dismissed. Any running analysis continues in the helper.", "ready");
  }

  return {
    onRefresh: () => ctl.act(async () => {
      await doRefresh();
      ctl.setStatus("Range ready", "ready");
    }),
    onCut: () => ctl.act(doCut),
    onResumeJob: () => ctl.act(doResume),
    onDismissJob: () => ctl.act(doDismiss),
    onCutMode: (mode) => {
      ctl.state.cutMode = mode;
      ctl.render();
    },
    onCutPreset: (preset) => {
      ctl.state.cutPreset = preset;
      ctl.render();
    },
    // Exposed helpers
    refresh: doRefresh,
    follow,
    lastJob: readSavedJob,
    save,
    clearJob,
  };
}

module.exports = {
  createRoughCutFeature,
  lastJob,
  KEY,
};
