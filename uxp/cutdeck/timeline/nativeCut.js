/* Native rough cut Route A (docs/archive/HANDOFF_CUTDECK_NATIVE_ROUGH_CUT.md 3.2): apply the helper's
   cut list to a COPY of the editor's sequence with live Premiere edits, then prove it by
   read-back. The source sequence is never edited.

   Built only on what the "Test Native Cut" probe proved live (TODO_LEDGER 2026-09-24):
     - createMoveAction is RELATIVE; linked audio does NOT follow, so every item moves itself.
     - createRemoveItemsAction(ripple=false, <its media type>) removes just that item.
     - createSetInPointAction trims the head, createSetOutPointAction the tail (media time).
       createSetEndAction is broken on this build — never used.
     - a clone OVERWRITES the time it lands on — used here as the razor (see applyPlan).
     - items read before a transaction can go stale, so every step re-reads the copy.
   Five undo steps plus one per extra 3,000-action batch, said in the status line. */

const { runTransaction, cloneSequence, openAndActivate, getOrCreateBin, asBinLike, CUTDECK_BIN_NAME, ROUGH_CUTS_BIN_NAME } = require("../host/project.js");
const { TICKS_PER_SECOND, toTicks } = require("../host/ticks.js");
const { readSequence } = require("../host/sequenceRead.js");
const { addRemoveItemsAction } = require("../host/trackItems.js");
const { cutsToTicks, planCutApply, verifyReadBack, createFastShiftFor, isInsideCut, overlapsCut, unsupportedReason, timecode, shiftFor } = require("./cutPlanApply.js");

const CLONE_GAP = 2n * TICKS_PER_SECOND;
const MOVE_BATCH = 3000;
const SPLIT_BATCH = 3000;
const STALE_READ_RETRIES = 3;

const kindOf = (c) => c.kind; // "video" | "audio" from readSequence
const itemKey = (c) => `${kindOf(c)}|${c.track}|${c.start}`;
const asPlanItem = (c, extra = {}) => ({ id: itemKey(c), name: c.path ? String(c.path).split(/[\\/]/).pop() : "clip",
  mediaType: kindOf(c), track: c.track, startTicks: c.start, endTicks: c.end, inTicks: c.inPoint, ...extra });

/* Everything the planner's whole-plan refusal needs, read from the host. The refusal only
   looks at clips a cut lands inside, so speed/reversed/nested/multicam (up to 5 host calls
   each) are read for those alone; `cuts: null` skips them and the transitions entirely, for
   a read-back that only needs positions. */
async function readItems(ppro, seq, cuts) {
  const s = await readSequence(ppro, seq);
  // All clips at once: the four per-clip reads for a clip a cut lands in were awaited one by one.
  const items = await Promise.all([...s.video, ...s.audio].map(async (c) => {
    let speed = 1, reversed = false, isNested = false, isMulticam = false;
    if (!cuts || !overlapsCut(c.start, c.end, cuts)) return asPlanItem(c, { raw: c });
    try { speed = await c.item.getSpeed(); } catch (_) { /* not reported: treat as normal */ }
    try { reversed = !!(await c.item.isSpeedReversed()); } catch (_) { /* idem */ }
    try {
      const pi = ppro.ClipProjectItem && ppro.ClipProjectItem.cast ? ppro.ClipProjectItem.cast(await c.item.getProjectItem()) : await c.item.getProjectItem();
      if (pi && typeof pi.isSequence === "function") isNested = !!(await pi.isSequence());
      if (pi && typeof pi.isMulticamClip === "function") isMulticam = !!(await pi.isMulticamClip());
    } catch (_) { /* graphics / adjustment layers have no clip project item */ }
    return asPlanItem(c, { speed, reversed, isNested, isMulticam, raw: c });
  }));
  const transitions = [];
  if (!cuts) return { items, transitions, videoTracks: s.videoTracks, audioTracks: s.audioTracks };
  const type = ppro.Constants.TrackItemType.TRANSITION;
  for (const [kind, count, get] of [["video", s.videoTracks, (i) => seq.getVideoTrack(i)], ["audio", s.audioTracks, (i) => seq.getAudioTrack(i)]]) {
    for (let t = 0; t < count; t++) {
      const track = await get(t);
      // Null entries come back here as they do for clips (host/trackItems.js); a null has no position.
      const found = track ? ((await track.getTrackItems(type, false)) || []).filter((x) => x != null) : [];
      if (!found.length) continue;
      const trackTransitions = await Promise.all(found.map(async (x) => {
        const [startTick, endTick] = await Promise.all([x.getStartTime(), x.getEndTime()]);
        return {
          id: `${kind}-transition-${t}`,
          name: "transition",
          mediaType: kind,
          track: t,
          isTransition: true,
          startTicks: toTicks(startTick),
          endTicks: toTicks(endTick),
          inTicks: 0n,
        };
      }));
      transitions.push(...trackTransitions);
    }
  }
  return { items, transitions, videoTracks: s.videoTracks, audioTracks: s.audioTracks };
}

/* Before the analysis runs: the clips inside In/Out that applyNativeCut would refuse if a cut lands
   inside them, as short descriptions ("name (video track 1) at 00:00:05.000 is a nested sequence").
   Cut positions are not known yet, so this is a warning, never a refusal. */
async function findUncuttable(ppro, seq, inTicks, outTicks) {
  const range = [[toTicks(inTicks), toTicks(outTicks)]];
  const { items, transitions } = await readItems(ppro, seq, range);
  const found = [];
  for (const item of [...items, ...transitions]) {
    if (!overlapsCut(item.startTicks, item.endTicks, range)) continue;
    const why = unsupportedReason(item);
    if (why) found.push(`${item.name || "clip"} (${item.mediaType} track ${item.track + 1}) at ${timecode(item.startTicks)} is ${why}`);
  }
  return found;
}

/* Applies the cuts to `copy`, whose clips are `items`. Returns the undo-step count.

   Splits use Premiere's own overwrite as the razor. Live run 2 (2026-09-24) showed the first
   design — one full-length clone per extra piece, parked past the end — cannot scale: 432 cuts
   on a 25-minute clip meant ~431 full-length clones per track, and pieces went missing. Instead:
     1. one filler per track: clone that track's clip past the end,
     2. trim it to ONE frame,
     3. clone the filler onto every cut edge that falls inside a clip — an overwrite splits the
        clip under it, so the kept pieces are the original clip, effects and all,
     4. remove everything now lying inside a cut (the fillers too),
     5. move every survivor left by what was removed before it. */
async function applyPlan(ppro, project, copy, items, cuts, tpf, timed = (_, fn) => fn(), { split_batch: splitBatchArg, reuse_fillers: reuseFillers, reuse_after_remove: reuseAfterRemove } = {}) {
  const splitBatch = splitBatchArg || SPLIT_BATCH;
  const note = (n) => `${cuts.length} cuts, ${n} actions`;
  const tick = (n) => ppro.TickTime.createWithTicks(n.toString());
  const editor = () => ppro.SequenceEditor.getEditor(copy);
  // Actions must be CREATED inside the transaction callback — built outside it, Premiere throws
  // "The script object is no longer valid." (live run 2026-09-24). So each step passes a list
  // of builders, not actions.
  const tx = (label, builders, { allowPartial = false } = {}) => {
    if (!builders.length) return { steps: 0, count: 0 };
    const ed = editor();
    let completed = 0;
    try {
      timed(label, () => runTransaction(project, `CutDeck: ${label}`, (compound) => {
        const len = builders.length;
        for (let i = 0; i < len; i++) {
          const build = builders[i];
          let action, added;
          // Live 2026-09-24: one clone of 7,650 in the razor step came back undefined and the same
          // cut list went through on a rerun, so an empty result is asked for once more (still inside
          // this callback, as required) before failing. The read-back still checks every piece.
          for (let attempt = 0; attempt < 2 && !action; attempt++) {
            try { action = build(ed); } catch (e) {
              if (allowPartial && e.message && e.message.includes("is no longer valid")) {
                // Stale handle mid-batch (live 2026-10-06, action 179 of 3000): commit what succeeded
                // so far; the caller re-reads the copy and continues with fresh handles.
                if (completed > 0) return;
                // Abort an empty batch; retry only after the caller acquires fresh handles.
                throw Object.assign(e, { staleHandle: true });
              }
              const where = `${label}: action ${i + 1} of ${len}${build.what ? ` (${build.what})` : ""}`;
              throw new Error(`${where} failed to build: ${e.message}`);
            }
          }
          if (!action) {
            const where = `${label}: action ${i + 1} of ${len}${build.what ? ` (${build.what})` : ""}`;
            throw new Error(`${where}: Premiere returned no action (${action}), twice`);
          }
          try { added = compound.addAction(action); } catch (e) {
            const where = `${label}: action ${i + 1} of ${len}${build.what ? ` (${build.what})` : ""}`;
            throw new Error(`${where} was refused: ${e.message}`);
          }
          if (!added) {
            const where = `${label}: action ${i + 1} of ${len}${build.what ? ` (${build.what})` : ""}`;
            throw new Error(`${where}: addAction returned false`);
          }
          completed++;
        }
        // Premiere has quit mid-step with no dump (live 2026-11-02, 11-10, 11-21): this line says
        // whether it died while we built the actions or while Premiere committed them.
        console.log(`CutDeck ${label}: built ${completed} of ${len} actions, committing (${cuts.length} cuts)`);
      }, note(builders.length)));
    } catch (error) {
      if (!(allowPartial && completed === 0 && error.staleHandle)) throw error;
    }
    return { steps: completed > 0 ? 1 : 0, count: completed };
  };
  // Positions only. The two reads after the razor see every piece (~8,700 on a 1,735-cut run,
  // 16 s live), so they read just what their step uses.
  const read = (fields = {}, phase = "") => timed(phase ? `reads ${phase}` : "reads", () => readSequence(ppro, copy, { paths: false, ...fields }));
  const all = (seq) => [...seq.video, ...seq.audio];
  const lane = (c) => `${c.kind || c.mediaType}|${c.track}`;
  let steps = 0;
  let stalledReads = 0;
  const advance = (label, result, at, total) => {
    if (result.count > 0) { stalledReads = 0; return result.count; }
    if (++stalledReads > STALE_READ_RETRIES) {
      throw new Error(`${label}: stalled at action ${at + 1} of ${total} after ${STALE_READ_RETRIES} fresh reads (Premiere handles are still invalid)`);
    }
    console.log(`CutDeck ${label}: stale first handle; fresh read ${stalledReads} of ${STALE_READ_RETRIES} at action ${at + 1}`);
    return 0;
  };

  // Where each track needs a razor: every cut edge strictly inside a clip. The edge at b is cut
  // by a one-frame filler ending there, so the filler itself lies inside the cut.
  const edges = new Map(); // lane -> Set of filler starts
  const sourceOf = new Map(); // lane -> an item on that track to make the filler from
  for (const it of items) {
    for (const [a, b] of cuts) {
      if (!(a < it.endTicks && b > it.startTicks)) continue;
      const at = new Set(edges.get(lane(it)) || []);
      if (a > it.startTicks) at.add(a);
      if (b < it.endTicks) at.add(b - tpf);
      if (at.size) { edges.set(lane(it), at); if (!sourceOf.has(lane(it))) sourceOf.set(lane(it), it); }
    }
  }
  const endNow = items.reduce((m, it) => (it.endTicks > m ? it.endTicks : m), 0n);
  const park = ((endNow + CLONE_GAP) / tpf) * tpf;
  const findIn = (seq, key, start) => all(seq).find((c) => lane(c) === key && c.start === start);
  // Nothing else lies past the timeline's end, so the clip there is the lane's filler, wherever it
  // landed: an audio-only clip Native Sync placed between frames is cloned by a between-frames
  // offset, and that clone did not land on `park` (live, "razor filler on audio track 0 did not land").
  const fillerIn = (seq, key) => all(seq).find((c) => lane(c) === key && c.start > endNow);

  // 1-2. fillers: clone each lane's source clip to `park`, then trim it to one frame.
  let seq = await read();
  steps += tx("make razor fillers", [...sourceOf].map(([key, it]) => {
    const src = findIn(seq, key, it.startTicks);
    if (!src) throw new Error(`clip on ${key.replace("|", " track ")} vanished`);
    const dt = tick(park - it.startTicks);
    return (ed) => (ed || editor()).createCloneTrackItemAction(src.item, dt, 0, 0, false, false);
  })).steps;
  seq = await read();
  const landed = (key) => {
    const f = fillerIn(seq, key);
    if (!f) throw new Error(`razor filler on ${key.replace("|", " track ")} did not land (nothing past the timeline end on that track)`);
    if (f.start !== park) console.log(`CutDeck razor filler on ${key.replace("|", " track ")} landed ${f.start - park} ticks from park`);
    return f;
  };
  // A filler between frames would put every razor clone between frames too: move it right to the
  // next whole frame (AudioClipTrackItem.createMoveAction, premierepro.txt:44; audio moves by part
  // of a frame, PREMIERE_FACTS.md). Not a head trim: a clone floors its in-point to a whole frame
  // and lands early by what it dropped (live 2026-11-02), so the in-point must stay on a frame.
  const offFrame = [...sourceOf.keys()].map((key) => landed(key)).filter((f) => f.start % tpf !== 0n);
  steps += tx("align razor fillers", offFrame.map((f) => () => f.item.createMoveAction(tick(tpf - (f.start % tpf))))).steps;
  if (offFrame.length) seq = await read();
  for (const key of sourceOf.keys()) {
    const f = landed(key);
    if (f.inPoint % tpf !== 0n) throw new Error(`razor filler on ${key.replace("|", " track ")} has its in-point ${f.inPoint % tpf} ticks off a frame; its clones would land early`);
  }
  steps += tx("trim razor fillers", [...sourceOf.keys()].map((key) => {
    const f = landed(key);
    const dt = tick(f.inPoint + tpf);
    return () => f.item.createSetOutPointAction(dt);
  })).steps;

  // 3. razor: one filler clone per cut edge. Batched like step 5 (live 2026-10-01: a 55 s commit and
  // stale handles on a 16k-action run), each batch from a fresh read; the filler stays at `park`.
  // Live 2026-10-10: a handle still went stale mid-batch (action 2585 of 3000), so like step 5 a
  // batch commits what it built and the next one re-reads and continues from there.
  const cutAt = [];
  for (const [key, at] of edges) for (const p of at) cutAt.push([key, p]);
  seq = null;
  // Live 2026-11-25: the read right after the filler trim was wrong on audio track 0 (the saved
  // copy held every filler one frame long at park), so a filler missing from a read, or read at
  // another length, is read again, as close gaps and the read-back do.
  const badFiller = (s) => [...sourceOf.keys()].find((key) => { const f = fillerIn(s, key); return !f || f.end - f.start !== tpf; });
  let fillers = new Map();
  for (let from = 0; from < cutAt.length;) {
    // Prototype (reuse_fillers): the razor only needs each lane's filler handle, so later batches
    // reuse the handles of the first read and read again only after a batch stalls.
    if (reuseFillers && fillers.size && stalledReads === 0) {
      const res = tx("split at cut edges", cutAt.slice(from, from + splitBatch).map(([key, p]) => {
        const f = fillers.get(key);
        const dt = tick(p - f.start);
        return Object.assign((ed) => (ed || editor()).createCloneTrackItemAction(f.item, dt, 0, 0, false, false),
          { what: `${key.replace("|", " track ")}, reused filler, edge at ${Number(p) / Number(TICKS_PER_SECOND)}s` });
      }), { allowPartial: true });
      steps += res.steps;
      from += advance("split at cut edges", res, from, cutAt.length);
      continue;
    }
    seq = await read({ inPoint: false }, "razor");
    for (let attempt = 1; attempt <= STALE_READ_RETRIES && badFiller(seq); attempt++) {
      console.log(`CutDeck split at cut edges: razor filler on ${badFiller(seq).replace("|", " track ")} missing or not one frame in the read; fresh read ${attempt} of ${STALE_READ_RETRIES}`);
      await new Promise((resolve) => setTimeout(resolve, 500 * attempt));
      seq = await read({ inPoint: false }, "razor");
    }
    fillers = new Map();
    const want = (key) => {
      if (!fillers.has(key)) {
        const f = fillerIn(seq, key);
        if (!f) throw new Error(`razor filler on ${key.replace("|", " track ")} is missing from ${STALE_READ_RETRIES + 1} reads`);
        if (f.end - f.start !== tpf) throw new Error(`razor filler on ${key.replace("|", " track ")} is ${f.end - f.start} ticks long in ${STALE_READ_RETRIES + 1} reads, not one frame (${tpf})`);
        if (f.start % tpf !== 0n) throw new Error(`razor filler on ${key.replace("|", " track ")} sits ${f.start % tpf} ticks off a frame after aligning`);
        fillers.set(key, f);
      }
      return fillers.get(key);
    };
    if (reuseFillers) for (const key of edges.keys()) want(key);
    const razor = cutAt.slice(from, from + splitBatch).map(([key, p]) => {
      const f = want(key);
      const dt = tick(p - f.start);
      return Object.assign((ed) => (ed || editor()).createCloneTrackItemAction(f.item, dt, 0, 0, false, false),
        { what: `${key.replace("|", " track ")}, filler from ${f.path || "no media"}, edge at ${Number(p) / Number(TICKS_PER_SECOND)}s, offset ${p - f.start}` });
    });
    const res = tx("split at cut edges", razor, { allowPartial: true });
    steps += res.steps;
    from += advance("split at cut edges", res, from, cutAt.length);
  }

  // 4. remove everything inside a cut, and the fillers — per media type.
  seq = await read({ inPoint: false }, "remove");
  const inside = (c) => c.start > endNow || isInsideCut(c.start, c.end, cuts);
  let doomed = all(seq).filter(inside);
  // Prototype (reuse_after_remove): the survivors' handles from this read are used for the moves.
  const survivors = reuseAfterRemove ? { video: seq.video.filter((c) => !inside(c)), audio: seq.audio.filter((c) => !inside(c)) } : null;
  if (doomed.length) {
    steps += 1;
    const MT = ppro.Constants.MediaType;
    const ed = editor();
    timed("remove cut pieces", () => runTransaction(project, "CutDeck: remove cut pieces", (compound) => {
      for (const kind of ["video", "audio"]) {
        const these = doomed.filter((c) => c.kind === kind);
        if (!these.length) continue;
        if (!addRemoveItemsAction(ppro, compound, ed, these.map((c) => c.item), false, kind === "video" ? MT.VIDEO : MT.AUDIO)) throw new Error(`addAction(remove ${kind}) returned false`);
      }
    }, note(doomed.length)));
    doomed.length = 0;
    doomed = null;
  }

  // 5. close the gaps, left to right so nothing lands on a piece not yet moved away.
  seq = survivors || await read({ end: false, inPoint: false }, "gaps");
  const fastShift = createFastShiftFor(cuts);
  // Live 2026-10-01: one transaction of 16,506 moves failed at action 13,845 with "script object is
  // no longer valid" (handles read minutes earlier). So the moves go in batches, each from a fresh
  // read. A piece not yet moved still sits at its original start, so it is found by lane + start.
  // Live 2026-10-06: handles can still go stale mid-batch (e.g. action 179 of 3000). allowPartial
  // commits what succeeded so far, then the next iteration re-reads for fresh handles.
  const moves = all(seq).map((c) => ({ key: `${lane(c)}|${c.start}`, start: c.start, by: fastShift(c.start) })).filter((m) => m.by > 0n)
    .sort((x, y) => (x.start < y.start ? -1 : x.start > y.start ? 1 : 0));
  let at = 0;
  let fresh = null;
  while (at < moves.length) {
    // Prototype (reuse_after_remove): moves are keyed by original start, so one map of the survivors
    // serves every batch; a fresh read only after a stall.
    if (!(reuseAfterRemove && fresh && stalledReads === 0)) {
      if (at > 0 || stalledReads > 0) seq = await read({ end: false, inPoint: false }, "gaps");
      fresh = new Map();
      for (const c of all(seq)) {
        const k = `${lane(c)}|${c.start}`;
        const list = fresh.get(k);
        if (list) list.push(c);
        else fresh.set(k, [c]);
      }
    }
    const batch = moves.slice(at, at + MOVE_BATCH);
    console.log(`CutDeck close gaps: starting batch ${at}..${at + batch.length} of ${moves.length} moves (${fresh.size} distinct positions on timeline)`);
    const found = batch.map(({ key }) => { const list = fresh.get(key); return list && list.shift(); });
    // Live 2026-10-25: the read after a committed 3,000-move batch lacked ~370 clips that had not
    // moved. Moves only go left, so a clip not yet moved is still there: read again before failing.
    const lost = found.findIndex((c) => !c);
    if (lost >= 0) {
      const missing = found.filter((c) => !c).length;
      if (++stalledReads > STALE_READ_RETRIES) {
        throw new Error(`close gaps: clip at ${batch[lost].key.replace("|", " track ")} vanished (batch item ${lost} of ${batch.length}, global ${at + lost}; `
          + `${missing} of ${batch.length} missing after ${STALE_READ_RETRIES} fresh reads)`);
      }
      console.log(`CutDeck close gaps: ${missing} of ${batch.length} clips missing from the read; fresh read ${stalledReads} of ${STALE_READ_RETRIES}`);
      await new Promise((resolve) => setTimeout(resolve, 500 * stalledReads));
      continue;
    }
    const builders = batch.map(({ key, by, start }, batchIdx) => {
      const c = found[batchIdx];
      const dt = tick(-by);
      return Object.assign(() => c.item.createMoveAction(dt), {
        what: `${key.replace("|", " track ")}, shift ${-by} ticks from start ${start}`,
      });
    });
    const res = tx("close gaps", builders, { allowPartial: true });
    steps += res.steps;
    console.log(`CutDeck close gaps: batch committed ${res.count} of ${batch.length} moves (total done ${at + res.count} of ${moves.length})`);
    at += advance("close gaps", res, at, moves.length);
  }
  moves.length = 0;
  seq = null;
  return steps;
}

/* The clone keeps the source's sequence markers at their old times. Each moves back by what was cut
   before it (Markers.createMoveMarkerAction, premierepro.txt:423: an absolute time, PREMIERE_FACTS);
   one inside a cut marked removed material and is removed (createRemoveMarkerAction :424, as
   remove_markers). One undo step, none when nothing changes. */
async function moveMarkers(ppro, project, seq, cuts) {
  const owner = await ppro.Markers.getMarkers(seq);
  const changes = [];
  for (const marker of owner.getMarkers() || []) {
    const t = toTicks(marker.getStart());
    const inside = cuts.some(([a, b]) => a < t && t < b);
    const by = shiftFor(t, cuts);
    if (inside || by > 0n) changes.push({ marker, inside, to: t - by });
  }
  if (!changes.length) return 0;
  runTransaction(project, "CutDeck: move markers", (compound) => {
    for (const { marker, inside, to } of changes) {
      const action = inside ? owner.createRemoveMarkerAction(marker)
        : owner.createMoveMarkerAction(marker, ppro.TickTime.createWithTicks(to.toString()));
      if (!compound.addAction(action)) throw new Error("addAction(marker) returned false");
    }
  });
  return 1;
}

/* The whole Route A: copy, plan, apply, verify, open. Throws before any edit on a refusal. */
async function applyNativeCut(ppro, project, source, cutsJson, resultName, exp = {}) {
  if (cutsJson.source_sequence) {
    const { assertSourceAudioUnchanged } = require("../workflow.js");
    await assertSourceAudioUnchanged(ppro, source, cutsJson.source_sequence);
  }
  // Seconds per step, summed by label, so a slow run shows where its time went.
  const timings = {};
  // Works for sync steps (transactions: errors must throw where they happen) and async reads.
  const timed = (label, fn) => {
    // Live 2026-11-02: Premiere crashed mid-run and the log stopped at the last line logged, so the
    // crashing call could not be named. Each step now says it is starting.
    console.log(`CutDeck rough cut step: ${label}`);
    const t = Date.now();
    const done = () => { timings[label] = (timings[label] || 0) + (Date.now() - t) / 1000; };
    let out;
    try { out = fn(); } catch (e) { done(); throw e; }
    if (out && typeof out.then === "function") return out.finally(done);
    done();
    return out;
  };
  const callStarted = Date.now();
  const cuts = cutsToTicks(cutsJson, await source.getTimebase());
  const before = await timed("read source", () => readItems(ppro, source, cuts));
  const refusal = planCutApply(before.transitions, cuts).refusal || planCutApply(before.items, cuts).refusal;
  if (refusal) throw new Error(`Cannot cut natively: ${refusal}`);

  // Premiere has quit mid-cut, about once in 20 to 40 one-cut copies and for a cause inside
  // Premiere (PREMIERE_FACTS.md, "Native Rough Cut, Premiere crash"). So the project is saved
  // first (Project.save, premierepro.txt:516; WORKS in PREMIERE_FACTS.md): a crash then costs a
  // restart, not work. A project that will not save is still cut.
  let saved = false;
  try { saved = !!(await timed("save project", () => project.save())); } catch (e) {
    console.log(`CutDeck rough cut: the project could not be saved first (${e.message})`);
  }

  const created = await timed("copy sequence", () => cloneSequence(project, source, "CutDeck: copy sequence"));
  if (!created.length) throw new Error("Copying the sequence gave no new sequence; nothing was cut");
  // From here a copy exists, so every failure goes through the catch below.
  const copy = created[0];
  try {
    if (created.length !== 1) throw new Error(`Copying the sequence gave ${created.length} new sequences; nothing was cut`);
    const copyItem = await copy.getProjectItem();
    timed("name copy", () => runTransaction(project, "CutDeck: name copy", (compound) => {
      if (!compound.addAction(copyItem.createSetNameAction(resultName))) throw new Error("addAction(rename) returned false");
    }));
    // File it under CutDeck > Rough Cuts (FolderItem.createMoveItemAction d.ts:1271, called on the
    // item's current parent as alLibrary does; ProjectItem.getParentBin d.ts:2515). It is opened
    // only once cut (or failed), so Premiere does not redraw it for every edit.
    const bin = asBinLike(await timed("file in bin", () => getOrCreateBin(project, [CUTDECK_BIN_NAME, ROUGH_CUTS_BIN_NAME])));
    timed("file in bin", () => runTransaction(project, "CutDeck: file rough cut", (compound) => {
      const parent = asBinLike(copyItem.getParentBin());
      if (!compound.addAction(parent.createMoveItemAction(copyItem, bin))) throw new Error("addAction(move to bin) returned false");
    }));
    const started = Date.now();
    // The copy is a clone of the source, so the source read stands in for it; applyPlan finds
    // each item on the copy by position and throws if one is not there.
    const items = before.items;
    const plan = planCutApply(items, cuts);
    let steps, actual, problems;
    try {
      steps = await applyPlan(ppro, project, copy, items, cuts, toTicks(await copy.getTimebase()), timed, exp);
      steps += await timed("move markers", () => moveMarkers(ppro, project, copy, cuts));
      // Live 2026-10-27: right after the last close-gaps batch the read-back was short 370 clips, all
      // "missing" — the same short read close gaps retries. Only a read with nothing but missing
      // clips is retried; a misplaced or extra clip is a real mismatch.
      for (let attempt = 0; ; attempt++) {
        actual = (await timed("read-back", () => readItems(ppro, copy, null))).items;
        problems = verifyReadBack(items, plan, actual);
        if (!problems.length || attempt >= STALE_READ_RETRIES || !problems.every((p) => p.startsWith("missing "))) break;
        console.log(`CutDeck read-back: ${problems.length} clips missing from the read; fresh read ${attempt + 1} of ${STALE_READ_RETRIES}`);
        await new Promise((resolve) => setTimeout(resolve, 500 * (attempt + 1)));
      }
    } finally {
      await timed("open copy", () => openAndActivate(project, copy));
    }
    const elapsedSeconds = (Date.now() - started) / 1000;
    before.items = null;
    before.transitions = null;
    actual = null;
    if (problems.length) {
      // The message names only the first problem; the console gets all of them, so a failed run
      // shows whether clips are missing (overwritten) or misplaced, and on which lanes.
      const kinds = problems.reduce((n, p) => { const k = p.split(" ")[0]; n[k] = (n[k] || 0) + 1; return n; }, {});
      console.log("CutDeck read-back mismatches", kinds, problems);
      throw new Error(`The cut copy "${resultName}" does not match the plan (${problems.length} problem(s); first: ${problems[0]}). `
        + "It is left open for inspection; your original sequence is untouched.");
    }
    const splits = plan.edits.filter((e) => e.op === "split").length;
    timings.total = (Date.now() - callStarted) / 1000; // the rest of total is untimed steps
    console.log(`CutDeck rough cut timings (s) [${cuts.length} cuts${Object.keys(exp).length ? `, experiment ${JSON.stringify(exp)}` : ""}]: ${JSON.stringify(timings)}`);
    return { cuts: cuts.length, removedTicks: plan.removedTicks, splits, steps, name: resultName, elapsedSeconds, timings, saved };
  } catch (error) {
    // A half-cut copy must not pass for the result, nor collide with the next attempt's name.
    for (const seq of created) {
      try {
        const item = await seq.getProjectItem();
        runTransaction(project, "CutDeck: mark failed copy", (compound) => {
          compound.addAction(item.createSetNameAction(`${resultName} (FAILED)`));
        });
      } catch (_) { /* the error below is the one that matters */ }
    }
    error.copyCreated = true;
    throw error;
  }
}

module.exports = { applyNativeCut, findUncuttable };
