/* General Premiere control for agents: the small, typed operations a person does by hand
   (read the timeline, open a sequence, park the playhead, select, move, trim, remove, place,
   add effects and transitions, set any effect parameter or keyframe, remove markers, import,
   save, grab a frame). Each one is a handler of the panel driver
   (features/driver.js); the helper validates arguments first (cutdeck/driver_commands.py).
   The full route map, including what UXP cannot do: docs/PREMIERE_CONTROL_MAP.md.

   A clip is named by an id "V<track>@<start_ticks>" / "A<track>@<start_ticks>" (track 1-based,
   as Premiere shows it; start in sequence ticks), the same id read_timeline prints. Edits run as
   ONE transaction (one Ctrl+Z) and re-read what they changed.

   APIs, each a line of reference/adobe/api/premierepro.txt (status rows in docs/PREMIERE_FACTS.md):
   Project.getSequences/getActiveSequence/getRootItem/importFiles/importSequences/save/name/path; Guid.fromString; Sequence.getPlayerPosition/setPlayerPosition/createSetInPointAction/
   createSetOutPointAction/clearSelection/setSelection/getFrameSize/getTimebase/getInPoint/
   getOutPoint/getEndTime/getProjectItem/get{Video,Audio}Track(Count); {Video,Audio}Track.name/
   isMuted/getTrackItems; {Video,Audio}ClipTrackItem.getName/getStartTime/getEndTime/
   getInPoint/getOutPoint/getSpeed/isDisabled/getIsSelected/isAdjustmentLayer/getProjectItem/
   getComponentChain/createMoveAction/createSetInPointAction/createSetOutPointAction/
   createSetDisabledAction/createSetNameAction; VideoClipTrackItem.createAddVideoTransitionAction;
   AddTransitionOptions constructor + setApplyToStart/setDuration/setForceSingleSided/
   setTransitionAlignment (docs ppro-reference/classes/addtransitionoptions.md "Constructor";
   samples premiere-api/src/transition.ts);
   TransitionFactory.createVideoTransition/getVideoTransitionMatchNames; VideoFilterFactory.
   createComponent/getMatchNames/getDisplayNames; AudioFilterFactory.createComponentByDisplayName/
   getDisplayNames; {Video,Audio}ComponentChain.getComponentCount/getComponentAtIndex/
   createAppendComponentAction; Component.getMatchName/getDisplayName/getParamCount/getParam;
   ComponentParam.displayName/getStartValue/isTimeVarying/getKeyframeListAsTickTimes/
   createKeyframe/createSetValueAction/createSetTimeVaryingAction/createAddKeyframeAction;
   Keyframe.position; SequenceEditor.getEditor/createOverwriteItemAction/
   createInsertProjectItemAction; TrackItemSelection.createEmptySelection/
   addItem (setSelection pattern: samples premiere-api/src/sequence.ts); Markers.getMarkers (static
   and instance)/createRemoveMarkerAction; Marker.getName/getStart/getDuration/getComments/getType/
   getColorIndex; Exporter.exportSequenceFrame;
   uxp.storage.localFileSystem.getTemporaryFolder (reference/adobe/api/uxp.txt).
   Shared with other panel modules and cited there: sequence lookup and open (host/project.js),
   removing a selection (host/trackItems.js), media file paths (host/sequenceRead.js), PointF
   values (host/components.js). */

const { runTransaction, asBinLike, activeProject, sequenceNamed, sequenceWithContent, projectAndSequenceNamed, openAndActivate, withFreshHandles, allSequences, CUTDECK_BIN_NAME, ROUGH_CUTS_BIN_NAME } = require("../host/project.js");
const { getTrackClipItems, isTrackItemSelected, trackItemName, addRemoveItemsAction } = require("../host/trackItems.js");
const { unwrapKeyframeValue, toParamValue } = require("../host/components.js");
const { toTicks } = require("../host/ticks.js");
const { pngWritten, jpgWritten, waitForFile } = require("../host/files.js");
const { projectItemMediaPath } = require("../host/sequenceRead.js");
const { getHoldExportFolder } = require("./frameHold.js");

const CLIP_ID = /^([VA])(\d+)@(\d+)$/;

const clipId = (kind, track, start) => `${kind === "video" ? "V" : "A"}${track + 1}@${start}`;

function parseClipId(id) {
  const m = CLIP_ID.exec(String(id || ""));
  if (!m || Number(m[2]) < 1) throw new Error(`"${id}" is not a clip id like V1@0 or A2@5.`);
  return { kind: m[1] === "V" ? "video" : "audio", track: Number(m[2]) - 1, start: m[3] };
}

const tick = (ppro, ticks) => ppro.TickTime.createWithTicks(String(ticks));
const ticksOf = (t) => toTicks(t).toString();

const track = (seq, kind, index) => (kind === "video" ? seq.getVideoTrack(index) : seq.getAudioTrack(index));
const trackCount = (seq, kind) => (kind === "video" ? seq.getVideoTrackCount() : seq.getAudioTrackCount());

// The track item an id names, read fresh (references go stale across transactions). Right after a
// structural edit a track read can come back without its clips (PREMIERE_FACTS "short read after
// the filler trim"; live 2026-11-26 a second after make_subsequence), so a miss is read again.
const CLIP_READS = 4;
async function findClip(ppro, seq, id) {
  const ref = parseClipId(id);
  if (ref.track >= await trackCount(seq, ref.kind)) throw new Error(`${id}: the sequence has no track ${String(id).split("@")[0]}.`);
  for (let read = 1; read <= CLIP_READS; read++) {
    if (read > 1) await new Promise((resolve) => setTimeout(resolve, 250 * (read - 1)));
    for (const item of await getTrackClipItems(await track(seq, ref.kind, ref.track), ppro)) {
      if (ticksOf(await item.getStartTime()) === ref.start) return { ...ref, id: String(id), item };
    }
  }
  throw new Error(`${id}: no clip starts at ${ref.start} ticks on that track, in ${CLIP_READS} reads.`);
}

/* How many transitions a track holds: getTrackItems(TrackItemType.TRANSITION) (premierepro.txt:780,
   :85). Live 27.0.0.88 every entry is null (PREMIERE_FACTS "getTrackItems(TRANSITION) entries"), so
   UXP gives their number, never their times or settings: the save (prproj_reader) holds those. */
async function transitionCount(ppro, tr) {
  try { return ((await tr.getTrackItems(ppro.Constants.TrackItemType.TRANSITION, false)) || []).length; } catch (_) { return 0; }
}

// Several clip ids at once: one concurrent start-time read per track; an id not found there
// falls back to findClip and its re-reads. Same clips as findClip one by one (speed loop round 4:
// 20 ids on a 7,859-clip sequence 0.44 s -> 0.11 s).
async function findClips(ppro, seq, ids) {
  const byTrack = new Map();
  for (const id of ids) {
    const ref = parseClipId(id);
    const key = `${ref.kind}${ref.track}`;
    if (!byTrack.has(key)) byTrack.set(key, ref);
  }
  const starts = new Map(); // "kind track start" -> item
  await Promise.all([...byTrack.values()].map(async (ref) => {
    if (ref.track >= await trackCount(seq, ref.kind)) return;
    const items = await getTrackClipItems(await track(seq, ref.kind, ref.track), ppro);
    const times = await Promise.all(items.map((item) => item.getStartTime()));
    times.forEach((s, i) => { const k = `${ref.kind} ${ref.track} ${ticksOf(s)}`; if (!starts.has(k)) starts.set(k, items[i]); });
  }));
  const found = [];
  for (const id of ids) {
    const ref = parseClipId(id);
    const item = starts.get(`${ref.kind} ${ref.track} ${ref.start}`);
    found.push(item ? { ...ref, id: String(id), item } : await findClip(ppro, seq, id));
  }
  return found;
}

// A MOGRT text control's start value is a MogrtText (premierepro.txt MogrtText.getText, 27.0;
// live 2026-11-21: reads on After Effects templates, null on Premiere-made Source Text).
async function paramValue(param) {
  try {
    const value = await param.getStartValue();
    if (value && typeof value.getText === "function" && typeof value.getFontName === "function") {
      return { text: value.getText(), font: value.isUniformStyling() ? value.getFontName() : null,
        size: value.isUniformStyling() ? value.getFontSize() : null };
    }
    return unwrapKeyframeValue(value);
  } catch (_) { return null; }
}

async function readChain(item, withParams) {
  const chain = await item.getComponentChain();
  if (!chain) return [];
  const out = [];
  for (let c = 0; c < chain.getComponentCount(); c++) {
    const comp = chain.getComponentAtIndex(c);
    const entry = { index: c, match_name: await comp.getMatchName(), name: await comp.getDisplayName() };
    if (withParams) {
      entry.params = [];
      for (let p = 0; p < comp.getParamCount(); p++) {
        const param = comp.getParam(p);
        let keyframes = 0;
        try { keyframes = param.isTimeVarying() ? (param.getKeyframeListAsTickTimes() || []).length : 0; } catch (_) {}
        entry.params.push({ index: p, name: param.displayName, value: await paramValue(param), keyframes });
      }
    }
    out.push(entry);
  }
  return out;
}

// Null, never a throw: list_project and projectItemForMedia walk bins and sequences too.
async function mediaOf(ppro, projectItem) {
  try { return projectItem ? await projectItemMediaPath(ppro, projectItem) : null; } catch (_) { return null; }
}

// Adds the milliseconds since t0 to clock[key] and returns now (no clock: nothing). Date.now is in
// whole ms; summed over thousands of calls the rounding averages out.
function lap(clock, key, t0) {
  if (!clock) return 0;
  const now = Date.now();
  clock[key] = (clock[key] || 0) + now - t0;
  return now;
}

async function readClip(ppro, kind, t, item, effects) {
  const [start, end, inPoint, outPoint] = await Promise.all([item.getStartTime(), item.getEndTime(), item.getInPoint(), item.getOutPoint()]);
  const startTicks = ticksOf(start);
  const clip = {
    id: clipId(kind, t, startTicks), name: await trackItemName(item),
    start_ticks: startTicks, end_ticks: ticksOf(end), in_ticks: ticksOf(inPoint), out_ticks: ticksOf(outPoint),
    disabled: await item.isDisabled(), selected: await isTrackItemSelected(item),
  };
  try { clip.speed = await item.getSpeed(); } catch (_) {}
  try { clip.reversed = !!(await item.isSpeedReversed()); } catch (_) {}
  if (kind === "video") { try { clip.adjustment_layer = await item.isAdjustmentLayer(); } catch (_) {} }
  clip.media = await mediaOf(ppro, await item.getProjectItem());
  if (effects) clip.effects = await readChain(item, effects === "params");
  return clip;
}

// readClip with every host call issued at once: same calls, same answer, one wait instead of
// eight (speed loop round 2: a 7,859-clip read 2.95 s -> 1.69 s with whole tracks at once).
// A getter readClip tolerates failing (speed, reversed, adjustment layer) still may.
async function readClipBatched(ppro, kind, t, item, effects) {
  const soft = (call) => Promise.resolve().then(call).then((v) => ({ v }), () => null);
  const [[start, end, inPoint, outPoint], name, disabled, selected, speed, reversed, adjustment, media] = await Promise.all([
    Promise.all([item.getStartTime(), item.getEndTime(), item.getInPoint(), item.getOutPoint()]),
    trackItemName(item), item.isDisabled(), isTrackItemSelected(item),
    soft(() => item.getSpeed()), soft(() => item.isSpeedReversed()),
    kind === "video" ? soft(() => item.isAdjustmentLayer()) : null,
    item.getProjectItem().then((projectItem) => mediaOf(ppro, projectItem)),
  ]);
  const startTicks = ticksOf(start);
  const clip = {
    id: clipId(kind, t, startTicks), name,
    start_ticks: startTicks, end_ticks: ticksOf(end), in_ticks: ticksOf(inPoint), out_ticks: ticksOf(outPoint),
    disabled, selected,
  };
  if (speed) clip.speed = speed.v;
  if (reversed) clip.reversed = !!reversed.v;
  if (adjustment) clip.adjustment_layer = adjustment.v;
  clip.media = media;
  if (effects) clip.effects = await readChain(item, effects === "params");
  return clip;
}

async function readMarkers(ppro, seq) {
  const markers = await ppro.Markers.getMarkers(seq);
  return (markers.getMarkers() || []).map((m) => ({
    name: m.getName(), start_ticks: ticksOf(m.getStart()), duration_ticks: ticksOf(m.getDuration()),
    comments: m.getComments(), type: m.getType(), color_index: m.getColorIndex(),
  }));
}

/* read_timeline: the tracks and clips of a sequence, its marks, playhead and markers.
   effects: false | "names" (component chain) | "params" (every parameter's start value).
   tracks: only these ("V1", "A2"); kind: only "video" or only "audio" tracks; from_ticks / to_ticks: only clips overlapping that span, so a
   4,700-clip sequence can be read a piece at a time. */
async function readTimeline(ppro, { sequence: name = null, effects = false, tracks: only = null,
  from_ticks: from = null, to_ticks: to = null, kind: onlyKind = null } = {}) {
  // Milliseconds per phase, returned as `timings` (seconds) so a slow read shows where it went.
  const clock = {};
  const started = Date.now();
  let t0 = started;
  const { project, sequence: seq } = await projectAndSequenceNamed(ppro, name);
  t0 = lap(clock, "sequence", t0);
  const active = await project.getActiveSequence();
  const size = await seq.getFrameSize();
  const out = {
    name: seq.name, sequence_id: String(seq.guid), active: !!active && String(active.guid) === String(seq.guid),
    width: size.width, height: size.height, ticks_per_frame: String(await seq.getTimebase()),
    in_ticks: ticksOf(await seq.getInPoint()), out_ticks: ticksOf(await seq.getOutPoint()),
    end_ticks: ticksOf(await seq.getEndTime()), playhead_ticks: ticksOf(await seq.getPlayerPosition()),
    tracks: [], markers: await readMarkers(ppro, seq),
  };
  lap(clock, "header", t0);
  let clipCount = 0;
  for (const kind of ["video", "audio"]) {
    if (onlyKind && kind !== onlyKind) continue;
    const count = await trackCount(seq, kind);
    for (let t = 0; t < count; t++) {
      if (only && !only.includes(`${kind === "video" ? "V" : "A"}${t + 1}`)) continue;
      t0 = Date.now();
      const tr = await track(seq, kind, t);
      const items = await getTrackClipItems(tr, ppro);
      t0 = lap(clock, "track_items", t0);
      // Every clip of the track at once: the host answers concurrent calls faster than one by one.
      const inRange = async (item) => (from === null || toTicks(await item.getEndTime()) > BigInt(from))
        && (to === null || toTicks(await item.getStartTime()) < BigInt(to));
      const keep = from === null && to === null ? null : await Promise.all(items.map(inRange));
      t0 = lap(clock, "range", t0);
      const clips = await Promise.all(items.filter((_, i) => !keep || keep[i]).map((item) => readClipBatched(ppro, kind, t, item, effects)));
      lap(clock, "read_clips", t0);
      clipCount += clips.length;
      t0 = Date.now();
      let muted = null;
      try { muted = await tr.isMuted(); } catch (_) {}
      lap(clock, "track_items", t0);
      const entry = { id: `${kind === "video" ? "V" : "A"}${t + 1}`, kind, name: tr.name, muted, clips };
      t0 = Date.now();
      const transitions = await transitionCount(ppro, tr);
      lap(clock, "transitions", t0);
      if (transitions) entry.transitions = transitions;
      out.tracks.push(entry);
    }
  }
  clock.total = Date.now() - started;
  out.timings = { clips: clipCount };
  for (const [k, ms] of Object.entries(clock)) out.timings[k] = ms / 1000;
  return out;
}

// A bin's children, or null when `item` is not a bin (FolderItem.cast, host/project.js asBinLike).
async function binItems(item) {
  try {
    const bin = asBinLike(item);
    return bin && typeof bin.getItems === "function" ? (await bin.getItems()) || [] : null;
  } catch (_) { return null; }
}

/* list_project: the project, its sequences, and its bin tree (clips with their media file). */
async function listProject(ppro, { depth = 8 } = {}) {
  const project = await activeProject(ppro);
  const active = await project.getActiveSequence();
  const sequences = (await allSequences(project)).map((s) => ({ name: s.name, sequence_id: String(s.guid),
    active: !!active && String(active.guid) === String(s.guid) }));
  // The Project panel's selection (ProjectUtils.getSelection, ProjectItemSelection.getItems,
  // ProjectItem.getId: premierepro.txt). UXP reads it; nothing in UXP sets it.
  const picked = new Set();
  try { for (const it of (await (await ppro.ProjectUtils.getSelection(project)).getItems()) || []) picked.add(it.getId()); } catch (_) {}
  const walk = async (children, level) => {
    const items = [];
    for (const it of children) {
      const entry = { name: it.name };
      if (picked.size && typeof it.getId === "function" && picked.has(it.getId())) entry.selected = true;
      const media = await mediaOf(ppro, it);
      if (media) entry.media = media;
      else {
        const sub = level < depth ? await binItems(it) : null;
        if (sub) { entry.bin = true; entry.items = await walk(sub, level + 1); }
      }
      items.push(entry);
    }
    return items;
  };
  return { name: project.name, path: project.path, sequences, items: await walk((await binItems(await project.getRootItem())) || [], 1) };
}

async function openSequence(ppro, { sequence: name }) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  const { opened, activated } = await openAndActivate(project, sequence);
  const now = await project.getActiveSequence();
  return { name: sequence.name, opened, activated, active: !!now && String(now.guid) === String(sequence.guid) };
}

/* Delete copies CutDeck made: only sequences filed in CutDeck > Rough Cuts, each named exactly once
   there, never the active one; one transaction. FolderItem.createRemoveItemAction / getItems
   (premierepro.txt:343,349; used the same way in samples premiere-api/src/projectPanel.ts:284). */
async function removeRoughCuts(ppro, { sequences: names }) {
  const project = await activeProject(ppro);
  const childBin = async (parent, name) => {
    const found = ((await asBinLike(parent).getItems()) || []).filter((it) => it && it.name === name);
    const bin = found.length === 1 ? asBinLike(found[0]) : null;
    if (!bin || typeof bin.getItems !== "function") throw new Error(`No bin "${name}"; nothing removed`);
    return bin;
  };
  const bin = await childBin(await childBin(await project.getRootItem(), CUTDECK_BIN_NAME), ROUGH_CUTS_BIN_NAME);
  const inBin = (await bin.getItems()) || [];
  const sequenceNames = new Set((await project.getSequences()).map((s) => s.name));
  const active = await project.getActiveSequence();
  const items = names.map((name) => {
    const found = inBin.filter((it) => it && it.name === name);
    if (found.length !== 1 || !sequenceNames.has(name)) throw new Error(`"${name}" is not one sequence in ${CUTDECK_BIN_NAME} > ${ROUGH_CUTS_BIN_NAME}; nothing removed`);
    if (active && active.name === name) throw new Error(`"${name}" is the active sequence; open another first. Nothing removed`);
    return found[0];
  });
  runTransaction(project, "CutDeck: remove rough cuts", (compound) => {
    for (const item of items) {
      if (!compound.addAction(bin.createRemoveItemAction(item))) throw new Error(`addAction(remove ${item.name}) returned false`);
    }
  });
  const left = new Set((await project.getSequences()).map((s) => s.name));
  return { removed: names.filter((n) => !left.has(n)), still_there: names.filter((n) => left.has(n)) };
}

/* remove_sequences: delete sequences by exact name from whatever bin holds them, each one sequence in
   the project, never the active one; one transaction. Sequence.getProjectItem, ProjectItem.getParentBin,
   FolderItem.createRemoveItemAction (premierepro.txt:542,343), as removePiece does (LIVE 2026-11-24). */
async function removeSequences(ppro, { sequences: names }) {
  await withFreshHandles(async () => {
    const project = await activeProject(ppro);
    const all = await allSequences(project);
    const active = await project.getActiveSequence();
    const plan = [];
    for (const name of names) {
      const found = all.filter((s) => s.name === name);
      if (found.length !== 1) throw new Error(`"${name}" is ${found.length} sequences, not one; nothing removed`);
      if (active && String(active.guid) === String(found[0].guid)) throw new Error(`"${name}" is the active sequence; open another first. Nothing removed`);
      const item = await found[0].getProjectItem();
      plan.push({ name, item, bin: item.getParentBin() });
    }
    runTransaction(project, "CutDeck: remove sequences", (compound) => {
      for (const p of plan) if (!compound.addAction(p.bin.createRemoveItemAction(p.item))) throw new Error(`addAction(remove ${p.name}) returned false`);
    });
  });
  return withFreshHandles(async () => {
    const left = new Set((await allSequences(await activeProject(ppro))).map((s) => s.name));
    return { removed: names.filter((n) => !left.has(n)), still_there: names.filter((n) => left.has(n)) };
  });
}

async function setPlayhead(ppro, { sequence: name = null, ticks }) {
  const { sequence } = await projectAndSequenceNamed(ppro, name);
  const set = await sequence.setPlayerPosition(tick(ppro, ticks));
  return { name: sequence.name, set, playhead_ticks: ticksOf(await sequence.getPlayerPosition()) };
}

async function setInOut(ppro, { sequence: name = null, in_ticks: inTicks = null, out_ticks: outTicks = null }) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  runTransaction(project, "CutDeck: set In/Out", (compound) => {
    if (inTicks !== null && !compound.addAction(sequence.createSetInPointAction(tick(ppro, inTicks)))) throw new Error("addAction(In) returned false");
    if (outTicks !== null && !compound.addAction(sequence.createSetOutPointAction(tick(ppro, outTicks)))) throw new Error("addAction(Out) returned false");
  });
  return { name: sequence.name, in_ticks: ticksOf(await sequence.getInPoint()), out_ticks: ticksOf(await sequence.getOutPoint()) };
}

/* make_subsequence: the range [in, out) of a sequence as a new sequence with every track, clip
   and effect (Premiere's Make Subsequence). Sequence.createSetInPointAction / createSetOutPointAction
   / createSubsequence(true) (premierepro.txt; PREMIERE_FACTS "createSubsequence": WORKS, one undo
   step), then the source's own marks are put back and the new sequence renamed through its project
   item (ProjectItem.createSetNameAction: WORKS). The source's clips are not edited. */
async function makeSubsequence(ppro, { sequence: name = null, in_ticks: inTicks, out_ticks: outTicks, result_name: resultName = null }) {
  let { project, sequence } = await projectAndSequenceNamed(ppro, name);
  // Fresh handles are found by guid (Sequence.guid :610): with no name, a fetch by name takes
  // whatever is active by then.
  const sourceId = String(sequence.guid);
  const fresh = async () => {
    project = await activeProject(ppro);
    sequence = (await allSequences(project)).find((s) => String(s.guid) === sourceId) || sequence;
  };
  if (resultName && (await allSequences(project)).some((s) => s.name === resultName)) throw new Error(`A sequence named "${resultName}" already exists.`);
  const oldIn = ticksOf(await sequence.getInPoint()), oldOut = ticksOf(await sequence.getOutPoint());
  const marks = (a, b, label) => runTransaction(project, label, (compound) => {
    if (!compound.addAction(sequence.createSetInPointAction(tick(ppro, a)))) throw new Error("addAction(In) returned false");
    if (!compound.addAction(sequence.createSetOutPointAction(tick(ppro, b)))) throw new Error("addAction(Out) returned false");
  });
  await withFreshHandles(async () => {
    await fresh();
    marks(inTicks, outTicks, "CutDeck: mark the subsequence range");
  });
  let sub;
  try {
    sub = await sequence.createSubsequence(true);
  } finally {
    await withFreshHandles(async () => {
      await fresh();
      marks(oldIn, oldOut, "CutDeck: put the marks back");
    });
  }
  if (!sub) throw new Error(`createSubsequence returned nothing for "${sequence.name}".`);
  const id = String(sub.guid);
  if (resultName) {
    await withFreshHandles(async () => {
      const item = await ((await allSequences(project)).find((s) => String(s.guid) === id) || sub).getProjectItem();
      runTransaction(project, `CutDeck: name ${resultName}`, (compound) => {
        if (!compound.addAction(item.createSetNameAction(resultName))) throw new Error("addAction(rename) returned false");
      });
    });
  }
  const made = (await allSequences(project)).find((s) => String(s.guid) === id) || sub;
  let clips = 0;
  for (let i = 0; i < await made.getVideoTrackCount(); i++) clips += (await getTrackClipItems(await made.getVideoTrack(i), ppro)).length;
  for (let i = 0; i < await made.getAudioTrackCount(); i++) clips += (await getTrackClipItems(await made.getAudioTrack(i), ppro)).length;
  return { name: made.name, source: sequence.name, in_ticks: String(inTicks), out_ticks: String(outTicks), clips };
}

/* remove_piece: delete a sequence that paste_from made for one piece. Only a name ending in
   PIECE_SUFFIX, never the active one. FolderItem.createRemoveItemAction on its bin (PREMIERE_FACTS
   "Deleting a sequence": WORKS), the bin from ProjectItem.getParentBin (premierepro.txt). */
const PIECE_SUFFIX = " (CutDeck piece)";
async function removePiece(ppro, { name }) {
  if (!String(name).endsWith(PIECE_SUFFIX)) throw new Error(`"${name}" is not a CutDeck piece; nothing removed`);
  // Only the remove itself re-runs on a stale handle; the read after it retries on its own, so a
  // stale read never runs the remove again.
  await withFreshHandles(async () => {
    const project = await activeProject(ppro);
    const found = (await allSequences(project)).filter((s) => s.name === name);
    if (found.length !== 1) throw new Error(`"${name}" is ${found.length} sequences, not one; nothing removed`);
    const active = await project.getActiveSequence();
    if (active && String(active.guid) === String(found[0].guid)) throw new Error(`"${name}" is the active sequence; nothing removed`);
    const item = await found[0].getProjectItem();
    const bin = item.getParentBin();
    runTransaction(project, "CutDeck: remove piece", (compound) => {
      if (!compound.addAction(bin.createRemoveItemAction(item))) throw new Error("addAction(remove piece) returned false");
    });
  });
  return withFreshHandles(async () => ({ removed: !(await allSequences(await activeProject(ppro))).some((s) => s.name === name) }));
}

/* select_clips: replace the timeline selection with `clips` (ids); [] clears it. */
async function selectClips(ppro, { sequence: name = null, clips }) {
  const { sequence } = await projectAndSequenceNamed(ppro, name);
  const found = await findClips(ppro, sequence, clips);
  await sequence.clearSelection();
  let set = true;
  if (found.length) {
    ppro.TrackItemSelection.createEmptySelection((selection) => {
      for (const f of found) selection.addItem(f.item, true);
      set = sequence.setSelection(selection); // a selection is valid only inside its callback
    });
  }
  const selected = [];
  for (const f of found) if (await isTrackItemSelected(f.item)) selected.push(f.id);
  return { name: sequence.name, set, selected };
}

/* edit_clips: a list of {clip, op, ...} done in ONE transaction. ops: move {dt_ticks} (relative;
   linked audio does NOT follow, move it too), trim_in {in_ticks} / trim_out {out_ticks} (media
   time: head trim moves start and In together), enable, disable, rename {name}, remove {ripple}.
   Returns the touched tracks as they read after the edit. */
async function editClips(ppro, { sequence: name = null, edits }) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  const targets = [];
  for (const e of edits) targets.push({ ...e, ...(await findClip(ppro, sequence, e.clip)) });
  const editor = ppro.SequenceEditor.getEditor(sequence);
  runTransaction(project, "CutDeck: edit clips", (compound) => {
    const add = (action, what) => { if (!compound.addAction(action)) throw new Error(`addAction(${what}) returned false`); };
    for (const t of targets) {
      if (t.op === "move") add(t.item.createMoveAction(tick(ppro, t.dt_ticks)), `move ${t.id}`);
      else if (t.op === "trim_in") add(t.item.createSetInPointAction(tick(ppro, t.in_ticks)), `trim_in ${t.id}`);
      else if (t.op === "trim_out") add(t.item.createSetOutPointAction(tick(ppro, t.out_ticks)), `trim_out ${t.id}`);
      else if (t.op === "enable" || t.op === "disable") add(t.item.createSetDisabledAction(t.op === "disable"), `${t.op} ${t.id}`);
      else if (t.op === "rename") add(t.item.createSetNameAction(t.name), `rename ${t.id}`);
      else if (t.op !== "remove") throw new Error(`Unknown op ${t.op}`);
    }
    // Plain removes: one per media type (PREMIERE_FACTS "createRemoveItemsAction(sel, ripple=false,
    // mediaType)"). Ripple removes: ONE action over video and audio together (MediaType.ANY); a
    // ripple per media type shifted later clips twice (PREMIERE_FACTS "ripple=true", live 2026-11-21).
    const removeGroups = [
      ["video", false, ppro.Constants.MediaType.VIDEO],
      ["audio", false, ppro.Constants.MediaType.AUDIO],
      [null, true, ppro.Constants.MediaType.ANY],
    ];
    for (const [kind, ripple, mediaType] of removeGroups) {
      const group = targets.filter((t) => t.op === "remove" && !!t.ripple === ripple && (kind === null || t.kind === kind));
      if (!group.length) continue;
      if (!addRemoveItemsAction(ppro, compound, editor, group.map((t) => t.item), ripple, mediaType)) throw new Error(`addAction(remove${ripple ? " ripple" : ` ${kind}`}) returned false`);
    }
  });
  const tracksAfter = [];
  for (const kind of ["video", "audio"]) {
    for (const t of new Set(targets.filter((x) => x.kind === kind).map((x) => x.track))) {
      const clips = [];
      for (const item of await getTrackClipItems(await track(sequence, kind, t), ppro)) clips.push(await readClip(ppro, kind, t, item, false));
      tracksAfter.push({ id: `${kind === "video" ? "V" : "A"}${t + 1}`, clips });
    }
  }
  return { name: sequence.name, edits: targets.length, tracks_after: tracksAfter };
}

// The project item whose media file is `path`, searching every bin (null when absent).
async function projectItemForMedia(ppro, project, path) {
  const norm = (p) => String(p).replace(/\//g, "\\").replace(/^\\\\\?\\/, "").toLowerCase();
  const want = norm(path);
  const walk = async (children) => {
    for (const it of children) {
      const media = await mediaOf(ppro, it);
      if (media && norm(media) === want) return it;
      if (!media) {
        const sub = await binItems(it);
        const hit = sub && await walk(sub);
        if (hit) return hit;
      }
    }
    return null;
  };
  return walk((await binItems(await project.getRootItem())) || []);
}

/* place_media: put a media file (imported first if no project item uses it) or a sequence (`nest`;
   of several sharing its name, the one with content: host/project.js sequenceWithContent) on the
   timeline at `at_ticks`, video on track `v`, audio on track `a` (0-based; an index equal to the
   track count creates that track, one new track per call). mode overwrite (default; covers and
   splits what is there) or insert (ripples later clips). CATCH: audio -1 is not "no audio", it
   lands on A1 (PREMIERE_FACTS "audio track index -1"). */
async function placeMedia(ppro, { sequence: name = null, media = null, nest = null, at_ticks: at, v, a, mode = "overwrite" }) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  let item;
  if (nest) {
    item = await (await sequenceWithContent(project, nest)).getProjectItem();
  } else {
    item = await projectItemForMedia(ppro, project, media);
    if (!item) {
      if (!(await project.importFiles([media], true, await project.getRootItem(), false))) throw new Error(`Import of ${media} failed.`);
      item = await projectItemForMedia(ppro, project, media);
      if (!item) throw new Error(`${media} was imported but no project item for it was found.`);
    }
  }
  const editor = ppro.SequenceEditor.getEditor(sequence);
  runTransaction(project, `CutDeck: ${mode} ${nest || media}`, (compound) => {
    const action = mode === "insert"
      ? editor.createInsertProjectItemAction(item, tick(ppro, at), v, a, false)
      : editor.createOverwriteItemAction(item, tick(ppro, at), v, a);
    if (!compound.addAction(action)) throw new Error(`addAction(${mode}) returned false`);
  });
  const placed = [];
  for (const [kind, index] of [["video", v], ["audio", a]]) {
    if (index < 0 || index >= await trackCount(sequence, kind)) continue;
    for (const it of await getTrackClipItems(await track(sequence, kind, index), ppro)) {
      if (ticksOf(await it.getStartTime()) === String(at)) placed.push(await readClip(ppro, kind, index, it, false));
    }
  }
  // A committed transaction is no proof (PREMIERE_FACTS "SRT insert / overwrite actions"): nesting
  // 1080x1920 30 fps "TT editing" into a 1920x1080 25 fps sequence committed and placed nothing.
  if (!placed.length) throw new Error(`Premiere accepted the ${mode} but nothing landed at ${at} on V${v + 1}/A${a + 1}.`);
  return { name: sequence.name, mode, placed };
}

/* place_text: insert a .mogrt the helper baked the texts into (cutdeck/mogrt_text.py).
   SequenceEditor.insertMogrtFromPath (premierepro.txt; live 26.5 and 27.0) is a direct call,
   not an Action, so it is its own History step. The chain fills in after load, so the texts are
   read from the re-fetched clip after a short wait (PREMIERE_FACTS "Premiere-authored ...
   MOGRT import"). Text is read back for After Effects templates only (MogrtText). */
async function placeText(ppro, { sequence: name = null, mogrt, at_ticks: at, v, a }) {
  const { sequence } = await projectAndSequenceNamed(ppro, name);
  // insertMogrtFromPath INSERTS: live 2026-11-21 it split the V1 clip at the point and pushed the
  // rest of V1 later, leaving A1 in place (out of sync). So only a track empty from `at` on.
  if (v < await trackCount(sequence, "video")) {
    for (const it of await getTrackClipItems(await track(sequence, "video", v), ppro)) {
      if (BigInt(ticksOf(await it.getEndTime())) > BigInt(at)) {
        throw new Error(`V${v + 1} has a clip at or after ${at} (${ticksOf(await it.getStartTime())}); place_text inserts and would push it later. Use a track that is empty from there on.`);
      }
    }
  }
  const returned = ppro.SequenceEditor.getEditor(sequence).insertMogrtFromPath(mogrt, tick(ppro, at), v, a);
  if (!returned || !returned.length) throw new Error(`Premiere placed nothing from ${mogrt}.`);
  await new Promise((resolve) => setTimeout(resolve, 1500));
  let placed = null;
  for (const it of await getTrackClipItems(await track(sequence, "video", v), ppro)) {
    if (ticksOf(await it.getStartTime()) === String(at)) placed = it;
  }
  if (!placed) throw new Error(`Premiere returned a clip but none starts at ${at} on V${v + 1}.`);
  const clip = await readClip(ppro, "video", v, placed, false);
  const texts = [];
  for (const comp of await readChain(placed, true)) {
    for (const p of comp.params) if (p.value && typeof p.value.text === "string") texts.push({ name: p.name, ...p.value });
  }
  return { name: sequence.name, clip, texts };
}

async function listEffects(ppro) {
  const safe = async (f) => { try { return await f(); } catch (e) { return { error: (e && e.message) || String(e) }; } };
  const [matchNames, displayNames] = await Promise.all([safe(() => ppro.VideoFilterFactory.getMatchNames()), safe(() => ppro.VideoFilterFactory.getDisplayNames())]);
  const video = Array.isArray(matchNames)
    ? matchNames.map((m, i) => ({ match_name: m, name: Array.isArray(displayNames) ? displayNames[i] : null })) : matchNames;
  return {
    video_effects: video,
    audio_effects: await safe(() => ppro.AudioFilterFactory.getDisplayNames()),
    video_transitions: await safe(() => ppro.TransitionFactory.getVideoTransitionMatchNames()),
  };
}

/* add_effect: append a video effect (match name) or an audio effect (display name) to each clip.
   Set its parameters afterwards with set_param (PREMIERE_FACTS "VideoFilterFactory.createComponent
   result": insert, commit, re-fetch). Returns each clip's component chain after. */
async function addEffect(ppro, { sequence: name = null, clips, effect }) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  const found = [];
  for (const id of clips) found.push(await findClip(ppro, sequence, id));
  const staged = [];
  for (const f of found) {
    const component = f.kind === "video" ? await ppro.VideoFilterFactory.createComponent(effect)
      : await ppro.AudioFilterFactory.createComponentByDisplayName(effect, f.item);
    if (!component) throw new Error(`${f.id}: Premiere has no ${f.kind} effect "${effect}" (see list_effects).`);
    staged.push({ f, component, chain: await f.item.getComponentChain() });
  }
  runTransaction(project, `CutDeck: add ${effect}`, (compound) => {
    for (const s of staged) if (!compound.addAction(s.chain.createAppendComponentAction(s.component))) throw new Error(`addAction(add ${effect} to ${s.f.id}) returned false`);
  });
  const result = [];
  for (const f of found) result.push({ clip: f.id, effects: await readChain((await findClip(ppro, sequence, f.id)).item, false) });
  return { name: sequence.name, effect, clips: result };
}

/* set_param: set one component parameter on a clip. component: chain index (video: 0 Opacity,
   1 Motion) or a match name; param: index. value: number, boolean, string or [x, y] (Position is
   normalised to the sequence frame). at_ticks (MEDIA time, as keyframes are): add a keyframe there
   instead, turning keyframing on first in its own transaction. Reads the value back. */
async function setParam(ppro, { sequence: name = null, clip, component, param: paramIndex, value, at_ticks: at = null }) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  const resolve = async () => {
    const { item } = await findClip(ppro, sequence, clip);
    const chain = await item.getComponentChain();
    let comp = null;
    if (typeof component === "number") comp = component < chain.getComponentCount() ? chain.getComponentAtIndex(component) : null;
    else {
      for (let c = 0; c < chain.getComponentCount() && !comp; c++) {
        const candidate = chain.getComponentAtIndex(c);
        if ((await candidate.getMatchName()) === component) comp = candidate;
      }
    }
    if (!comp) throw new Error(`${clip}: no component ${JSON.stringify(component)}.`);
    if (paramIndex >= comp.getParamCount()) throw new Error(`${clip}: component ${JSON.stringify(component)} has ${comp.getParamCount()} params.`);
    return comp.getParam(paramIndex);
  };
  let param = await resolve();
  if (at === null) {
    runTransaction(project, `CutDeck: set ${param.displayName}`, (compound) => {
      if (!compound.addAction(param.createSetValueAction(param.createKeyframe(toParamValue(ppro, value)), true))) throw new Error("addAction(set value) returned false");
    });
  } else {
    if (!param.isTimeVarying()) {
      runTransaction(project, `CutDeck: keyframe ${param.displayName} on`, (compound) => {
        if (!compound.addAction(param.createSetTimeVaryingAction(true))) throw new Error("addAction(time varying) returned false");
      });
      param = await resolve();
    }
    runTransaction(project, `CutDeck: keyframe ${param.displayName}`, (compound) => {
      const keyframe = param.createKeyframe(toParamValue(ppro, value));
      keyframe.position = tick(ppro, at);
      if (!compound.addAction(param.createAddKeyframeAction(keyframe))) throw new Error("addAction(keyframe) returned false");
    });
  }
  const fresh = await resolve();
  let keyframes = [];
  try { keyframes = fresh.isTimeVarying() ? (fresh.getKeyframeListAsTickTimes() || []).map(ticksOf) : []; } catch (_) {}
  return { clip, param: fresh.displayName, value: await paramValue(fresh), keyframes_ticks: keyframes };
}

/* add_transition: a video transition (match name from list_effects) on each clip's start or end.
   single_sided: AddTransitionOptions.setForceSingleSided (reference/adobe/api/premierepro.txt) keeps it
   on this clip when another clip touches that edge.
   set_transition (replace): the transition already at that edge is removed first, in the same
   transaction, by VideoClipTrackItem.createRemoveVideoTransitionAction (premierepro.txt:737) with
   VideoTransition.TRANSITIONPOSITION_START / _END (premierepro.txt:785-786). */
async function addTransition(ppro, { sequence: name = null, clips, transition, duration_ticks: duration = null, at_start: atStart = false, single_sided: singleSided = false, alignment = null }, replace = false) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  const staged = [];
  for (const id of clips) {
    const f = await findClip(ppro, sequence, id);
    if (f.kind !== "video") throw new Error(`${id}: transitions go on video clips only.`);
    staged.push({ f, transition: await ppro.TransitionFactory.createVideoTransition(transition) });
  }
  runTransaction(project, `CutDeck: ${replace ? "set" : "add"} ${transition}`, (compound) => {
    for (const s of staged) {
      if (replace) {
        const at = atStart ? ppro.VideoTransition.TRANSITIONPOSITION_START : ppro.VideoTransition.TRANSITIONPOSITION_END;
        if (!compound.addAction(s.f.item.createRemoveVideoTransitionAction(at))) throw new Error(`addAction(remove transition on ${s.f.id}) returned false`);
      }
      const options = new ppro.AddTransitionOptions();
      options.setApplyToStart(!!atStart);
      if (singleSided) options.setForceSingleSided(true);
      if (alignment !== null) options.setTransitionAlignment(alignment);
      if (duration !== null) options.setDuration(tick(ppro, duration));
      if (!compound.addAction(s.f.item.createAddVideoTransitionAction(s.transition, options))) throw new Error(`addAction(transition on ${s.f.id}) returned false`);
    }
  });
  return { name: sequence.name, transition, clips: staged.map((s) => s.f.id) };
}

/* remove_markers: remove every sequence marker that starts at one of `starts_ticks`. */
async function removeMarkers(ppro, { sequence: name = null, starts_ticks: starts }) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  const markers = await ppro.Markers.getMarkers(sequence);
  const want = new Set(starts.map(String));
  const hit = (markers.getMarkers() || []).filter((m) => want.has(ticksOf(m.getStart())));
  if (hit.length) {
    runTransaction(project, "CutDeck: remove markers", (compound) => {
      for (const m of hit) if (!compound.addAction(markers.createRemoveMarkerAction(m))) throw new Error("addAction(remove marker) returned false");
    });
  }
  return { name: sequence.name, removed: hit.length, markers: await readMarkers(ppro, sequence) };
}

async function importFiles(ppro, { paths }) {
  const project = await activeProject(ppro);
  const imported = await project.importFiles(paths, true, await project.getRootItem(), false);
  const items = [];
  for (const p of paths) items.push({ path: p, in_project: !!(await projectItemForMedia(ppro, project, p)) });
  return { imported, items };
}

// Every project item, with the bin names above it (the root's children have bin []).
async function allItems(project) {
  const out = [];
  const walk = async (children, bins) => {
    for (const it of children) {
      out.push({ item: it, bins });
      const sub = await binItems(it);
      if (sub) await walk(sub, [...bins, it.name]);
    }
  };
  await walk((await binItems(await project.getRootItem())) || [], []);
  return out;
}

/* add_subclip (the panel step of the helper's make_subclip): a subclip of one media file's master clip, start/end in media time
   (ClipProjectItem.createSubClipAction, premierepro.txt; docs clipprojectitem.md "Since 26.3";
   findItemsMatchingMediaPath(path, ignoreSubclips), same file). A subclip shares its master's media
   path, so the master is the one item findItemsMatchingMediaPath returns with subclips ignored.
   The name must be new in the project, so the read-back finds exactly the subclip. */
async function addSubclip(ppro, { media, name, start_ticks: start, end_ticks: end, hard_boundaries: hard = false, video = true, audio = true }) {
  const project = await activeProject(ppro);
  const any = await projectItemForMedia(ppro, project, media);
  if (!any) throw new Error(`No project item uses ${media}: import it first (premiere_import_files).`);
  const norm = (p) => String(p).replace(/\//g, "\\").replace(/^\\\\\?\\/, "").toLowerCase();
  // It matches by substring of Premiere's own path (backslashes): a "/" path matched nothing live.
  const fileName = String(media).split(/[\\/]/).pop();
  const found = await ppro.ClipProjectItem.cast(any).findItemsMatchingMediaPath(fileName, true);
  const masters = [];
  for (const it of found || []) if (norm(await mediaOf(ppro, it)) === norm(media)) masters.push(it);
  if (masters.length !== 1) throw new Error(`${masters.length} master clips use ${media}; make_subclip needs exactly one.`);
  if ((await allItems(project)).some((e) => e.item.name === name)) throw new Error(`A project item is already named "${name}"; pick a new name.`);
  const master = ppro.ClipProjectItem.cast(masters[0]);
  runTransaction(project, `CutDeck: subclip ${name}`, (compound) => {
    if (!compound.addAction(master.createSubClipAction(name, tick(ppro, start), tick(ppro, end), !!hard, { takeVideo: !!video, takeAudio: !!audio }))) {
      throw new Error("addAction(subclip) returned false");
    }
  });
  const made = (await allItems(project)).filter((e) => e.item.name === name);
  if (made.length !== 1) throw new Error(`After the subclip, ${made.length} project items are named "${name}"; read the project back.`);
  // UXP cannot read a subclip's range: its In/Out read unset and its Media is the whole file
  // (live 2026-11-30). make_subclip reads the range from the saved project.
  return { name, media: await mediaOf(ppro, made[0].item), bin: made[0].bins };
}

/* finish_multicam (the panel step of the helper's create_multicam, after Premiere's dialog made
   `created`): checks it is a multicam clip (ClipProjectItem.isMulticamClip), renames it to `name`
   (createSetNameAction), and with `edit_sequence` makes a sequence holding it
   (Project.createSequenceFromMedia). All in premierepro.txt. */
async function finishMulticam(ppro, { created, name, edit_sequence: edit = null }) {
  const project = await activeProject(ppro);
  const hits = (await allItems(project)).filter((e) => e.item.name === created);
  if (hits.length !== 1) throw new Error(`${hits.length} project items are named "${created}"; expected the one the dialog made.`);
  const clip = ppro.ClipProjectItem.cast(hits[0].item);
  if (!(await clip.isMulticamClip())) throw new Error(`"${created}" is not a multicam clip.`);
  if (name !== created) {
    if ((await allItems(project)).some((e) => e.item.name === name)) throw new Error(`A project item is already named "${name}".`);
    runTransaction(project, `CutDeck: name multicam ${name}`, (compound) => {
      if (!compound.addAction(clip.createSetNameAction(name))) throw new Error("addAction(rename) returned false");
    });
  }
  const out = { name, bin: hits[0].bins, multicam: true };
  if (edit) {
    const seq = await project.createSequenceFromMedia(edit, [clip]);
    if (!seq) throw new Error(`createSequenceFromMedia("${edit}") returned nothing.`);
    out.edit_sequence = { name: seq.name, sequence_id: String(seq.guid) };
  }
  return out;
}

/* import_sequences: bring named sequences of a saved .prproj into the open project.
   Project.importSequences (premierepro.txt:508; samples premiere-api/src/import.ts) and
   Guid.fromString (premierepro.txt:389). Ids are always passed: the sample passes them, and an
   import without them is unproven. Reports the sequences that were not there before. */
async function importSequences(ppro, { path, sequence_ids }) {
  const project = await activeProject(ppro);
  const before = new Set((await project.getSequences()).map((s) => String(s.guid)));
  const imported = await project.importSequences(path, sequence_ids.map((id) => ppro.Guid.fromString(id)));
  const sequences = (await project.getSequences()).filter((s) => !before.has(String(s.guid)))
    .map((s) => ({ name: s.name, sequence_id: String(s.guid) }));
  return { imported, sequences };
}

/* create_project: a new empty project at `path` (Project.createProject, premierepro.txt:490, static),
   for a scratch project the user asked for. Says which project is active afterwards. */
async function createProject(ppro, { path }) {
  const created = await ppro.Project.createProject(path);
  const active = await ppro.Project.getActiveProject();
  return { created: !!created, path: created ? created.path : null, active: active ? active.path : null };
}

async function saveProject(ppro) {
  const project = await activeProject(ppro);
  return { saved: await project.save(), path: project.path };
}

/* close_project / open_project: silent close and reopen of the active project for in-place
   compiled .prproj updates (avoids Project.importSequences's PProHeadless.exe RAM leak).
   APIs (reference/adobe/api/premierepro.txt): Project.close (:488), Project.open (:512),
   CloseProjectOptions (:144-151), OpenProjectOptions (:465-472). Proven live 2026-12-05 (27.0.0.88). */
async function closeProject(ppro) {
  const project = await activeProject(ppro);
  const path = project.path;
  const opts = new ppro.CloseProjectOptions();
  opts.setPromptIfDirty(false);
  opts.setShowCancelButton(false);
  const closed = await project.close(opts);
  return { closed, path };
}

async function openProject(ppro, { path }) {
  const opts = new ppro.OpenProjectOptions();
  opts.setAddToMRUList(false);
  opts.setShowWarningDialog(false);
  opts.setShowConvertProjectDialog(false);
  opts.setShowLocateFileDialog(false);
  const opened = await ppro.Project.open(path, opts);
  return { opened: !!opened, path: opened ? opened.path : null };
}

/* export_frame: the sequence at `ticks` (default: the playhead) as a JPEG (default) or PNG
   (Exporter.exportSequenceFrame supports bmp, dpx, gif, jpg, exr, png, tga, tif per
   reference/adobe/docs/ppro-reference/classes/exporter.md:19 and
   reference/adobe/api/premierepro.txt:339) in `CutDeck\Frames` beside the .prproj (next to the
   frame holds, so check frames stay with the project and the user can clear them); the panel's
   temp folder only for an unsaved project. Waits for the file: exportSequenceFrame resolves
   before it exists (PREMIERE_FACTS). */
let lastFrameStamp = 0;

async function frameFolder(project) {
  const { folder, inProjectFolder } = await getHoldExportFolder(project);
  if (!inProjectFolder) return folder;
  try {
    const frames = await folder.getEntry("Frames"); // uxp.txt:3034 Folder.getEntry
    if (frames && frames.isFolder) return frames;
  } catch (_) { /* getEntry throws while it does not exist yet */ }
  return folder.createFolder("Frames"); // uxp.txt:3032 Folder.createFolder
}

async function exportFrame(ppro, { sequence: name = null, ticks = null, format = "jpg", scale = 1 }) {
  const { project, sequence } = await projectAndSequenceNamed(ppro, name);
  const folder = await frameFolder(project);
  const at = ticks === null ? await sequence.getPlayerPosition() : tick(ppro, ticks);
  const size = await sequence.getFrameSize();
  const ext = format === "png" ? "png" : "jpg";
  const scaled = typeof scale === "number" && scale > 0 && scale < 1;
  const w = scaled ? Math.max(2, Math.round((size.width * scale) / 2) * 2) : size.width;
  const h = scaled ? Math.max(2, Math.round((size.height * scale) / 2) * 2) : size.height;
  const stamp = Math.max(Date.now(), lastFrameStamp + 1);
  lastFrameStamp = stamp;
  const file = `cutdeck-frame-${stamp}.${ext}`;
  if (!(await ppro.Exporter.exportSequenceFrame(sequence, at, file, folder.nativePath, w, h))) {
    throw new Error("exportSequenceFrame returned false");
  }
  const path = `${String(folder.nativePath).replace(/[\\/]$/, "")}\\${file}`;
  const bytes = await waitForFile(folder, file, { timeoutMs: 20000, intervalMs: 10, stablePolls: 2,
    done: (written) => (ext === "png" ? pngWritten(path, written) : jpgWritten(path, written)) });
  return { name: sequence.name, ticks: ticksOf(at), width: w, height: h, format: ext, path, bytes };
}

function controlHandlers(ppro) {
  return {
    read_timeline: (args) => readTimeline(ppro, args),
    list_project: (args) => listProject(ppro, args),
    open_sequence: (args) => openSequence(ppro, args),
    remove_rough_cuts: (args) => removeRoughCuts(ppro, args),
    remove_sequences: (args) => removeSequences(ppro, args),
    set_playhead: (args) => setPlayhead(ppro, args),
    set_in_out: (args) => setInOut(ppro, args),
    make_subsequence: (args) => makeSubsequence(ppro, args),
    remove_piece: (args) => removePiece(ppro, args),
    select_clips: (args) => selectClips(ppro, args),
    edit_clips: (args) => editClips(ppro, args),
    place_media: (args) => placeMedia(ppro, args),
    place_text: (args) => placeText(ppro, args),
    list_effects: () => listEffects(ppro),
    add_effect: (args) => addEffect(ppro, args),
    add_transition: (args) => addTransition(ppro, args),
    set_transition: (args) => addTransition(ppro, args, true),
    set_param: (args) => setParam(ppro, args),
    remove_markers: (args) => removeMarkers(ppro, args),
    import_files: (args) => importFiles(ppro, args),
    import_sequences: (args) => importSequences(ppro, args),
    add_subclip: (args) => addSubclip(ppro, args),
    finish_multicam: (args) => finishMulticam(ppro, args),
    save_project: () => saveProject(ppro),
    close_project: () => closeProject(ppro),
    open_project: (args) => openProject(ppro, args),
    create_project: (args) => createProject(ppro, args),
    export_frame: (args) => exportFrame(ppro, args),
  };
}

module.exports = { controlHandlers, parseClipId, clipId };
