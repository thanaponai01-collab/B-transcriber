// Owns the Transform panel display state and polling loop; the reads and edits themselves
// live in transform/edit.js (docs/archive/cutdeck-transform-panel-plan.md).
// Must not know: the DOM, UI panels, Rough Cut or Sync job semantics.

const frameBounds = require("../transform/frameBounds.js");
const { activeProjectAndSequence } = require("../host/project.js");
const {
  describeField, readAlignTransform, readAlignState, editLevel, editSummary,
  setField, resetField, setAnchor, alignToFrame, alignToFrameAsGroup, alignToSelection, distribute, parseFieldValue, EDIT_FIELDS,
} = require("../transform/edit.js");
const { PROBES, runProbe, createProbesFeature } = require("./probes.js");

const transformProbe = PROBES.find((p) => p.id === "transform");


// The panel keeps this heartbeat poll even with events: Premiere fires no event for a timeline
// click or a Position drag in Effect Controls, so the poll is what picks those up
// (tests/cutdeck_align_panel.test.cjs pins it).
// Each idle read is a full re-read of every selected clip's params on Premiere's main thread, so
// the idle rate backs off (doubling to MAX_IDLE_POLL_MS) while nothing changes; a change or any
// activity brings it back to IDLE_POLL_MS.
const FAST_POLL_MS = 150;
const IDLE_POLL_MS = 1000;
const MAX_IDLE_POLL_MS = 4000;
const ACTIVITY_WINDOW_MS = 2000;

// Subscribes `handler` to selection changes and sequence switches. EventManager and
// Constants.SequenceEvent {ACTIVATED, SELECTION_CHANGED} are in @adobe/premierepro 26.2.1
// d.ts. Live (2026-09-24): a global ACTIVATED listener fires on sequence switch, but a
// global SELECTION_CHANGED does not — so selection is attached to the active sequence and
// moved on every switch. Returns false if unavailable.
function subscribeSequenceEvents(ppro, handler) {
  const em = ppro && ppro.EventManager;
  const ev = ppro && ppro.Constants && ppro.Constants.SequenceEvent;
  if (!em || typeof em.addGlobalEventListener !== "function" || typeof em.addEventListener !== "function" || !ev) {
    return null;
  }
  let attached = null;
  const attachToActive = async () => {
    try {
      const { sequence } = await activeProjectAndSequence(ppro, { requireProject: false, requireSequence: false });
      if (sequence === attached) return;
      if (attached && typeof em.removeEventListener === "function") {
        try { em.removeEventListener(attached, ev.SELECTION_CHANGED, handler); } catch (_) {}
      }
      attached = sequence || null;
      if (attached) em.addEventListener(attached, ev.SELECTION_CHANGED, handler);
    } catch (error) {
      console.error("CutDeck: could not attach selection listener", error);
    }
  };
  const globalHandler = () => { attachToActive(); handler(); };
  try {
    em.addGlobalEventListener(ev.ACTIVATED, globalHandler);
    attachToActive();
    return () => {
      if (attached && typeof em.removeEventListener === "function") {
        try { em.removeEventListener(attached, ev.SELECTION_CHANGED, handler); } catch (_) {}
        attached = null;
      }
      if (typeof em.removeGlobalEventListener === "function") {
        try { em.removeGlobalEventListener(ev.ACTIVATED, globalHandler); } catch (_) {}
      }
    };
  } catch (error) {
    console.error("CutDeck: sequence event subscribe failed, polling instead", error);
    return null;
  }
}

// Where each typed field lives in the panel state, so the value shows before Premiere confirms.
const FIELD_STATE = {
  "position-x": ["position", "x"], "position-y": ["position", "y"],
  "anchor-x": ["anchor", "x"], "anchor-y": ["anchor", "y"],
  scale: ["scale", "value"], rotation: ["rotation", "value"],
  "scale-width": ["scaleWidth", "value"], "uniform-scale": ["uniformScale", "value"],
  "anti-flicker": ["antiFlicker", "value"], opacity: ["opacity", "value"], "blend-mode": ["blendMode", "value"],
  "crop-left": ["cropLeft", "value"], "crop-top": ["cropTop", "value"],
  "crop-right": ["cropRight", "value"], "crop-bottom": ["cropBottom", "value"],
};

function showTypedValue(st, field, text) {
  const at = FIELD_STATE[field];
  const target = at && st && st.fields && st.fields[at[0]];
  if (!target) return;
  let value;
  try { value = parseFieldValue(EDIT_FIELDS[field], text); } catch (_) { return; }
  target[at[1]] = value;
  if (field === "uniform-scale" && st.fields.scaleWidth) st.fields.scaleWidth.locked = value !== false;
}

function createAlignFeature({ ppro, ctl, uxp = null, rpc = null, transportRpc = null, ensureHelper = null, isMounted = null, isMainBusy = null }) {
  // Copy uses the probes feature's clipboard code, against this panel's own status.
  const copier = createProbesFeature({ ppro, ctl, uxp });
  // Measuring a Graphic's text needs the helper (it compares the two saved frames).
  const measure = rpc && uxp ? async (args) => {
    if (ensureHelper) await ensureHelper();
    return frameBounds.measureDrawnBounds({ ppro, rpc, uxp, ...args });
  } : null;
  // A text Graphic's per-layer blue boxes, from the helper (cutdeck/text_box.py reads the newest
  // save and the font: UXP can't read Source Text). Project.path, Sequence.name,
  // VideoClipTrackItem.getTrackIndex/getStartTime: premierepro.txt:489, 587, 728-729.
  const textBoxes = rpc ? async ({ project, seq, clip }) => {
    if (ensureHelper) await ensureHelper();
    const [track, start] = await Promise.all([clip.item.getTrackIndex(), clip.item.getStartTime()]);
    const reply = await rpc({ type: "text_box", project: project.path, sequence: seq.name, track, start_ticks: start.ticks });
    return reply.layers;
  } : null;
  let alignPollTimer = null;
  let pollInFlight = false;
  let pollAgain = false;
  let lastActivityTime = 0;
  let idlePollMs = IDLE_POLL_MS;

  function noteActivity() {
    lastActivityTime = Date.now();
    idlePollMs = IDLE_POLL_MS;
  }

  let lastStateJson = "";
  if (ctl.state.activeLayerTarget === undefined) {
    ctl.state.activeLayerTarget = 0;
  }
  async function refreshAlignSequence() {
    const next = await readAlignState(ppro, { layerTarget: ctl.state.activeLayerTarget });
    lastStateJson = JSON.stringify(next);
    ctl.state.sequence = next.sequence;
    ctl.state.frame = next.frame;
    ctl.state.transform = next.transform;
    ctl.render();
  }

  let slideInFlight = false;
  let pendingSlide = null;
  let slidePromise = null;

  // Query transport state via Bridge on bridge_lane (zero UXP main-thread calls); fall back to
  // getPlayerPosition when the helper/Bridge is unavailable. Sequence.getPlayerPosition: premierepro.txt:575.
  let lastPlayheadTicks = null;
  const bridgeRpc = transportRpc || rpc;
  async function playheadMoved() {
    if (typeof bridgeRpc === "function") {
      try {
        const reply = await bridgeRpc({ type: "premiere", command: "native_transport", args: {} });
        const transport = reply && reply.result;
        if (transport && typeof transport.play === "boolean") {
          return transport.play;
        }
      } catch (_) {}
    }
    try {
      const { sequence } = await activeProjectAndSequence(ppro, { requireProject: false, requireSequence: false });
      if (!sequence || typeof sequence.getPlayerPosition !== "function") return false;
      const position = await sequence.getPlayerPosition();
      const ticks = position ? String(position.ticks) : null;
      const moved = lastPlayheadTicks !== null && ticks !== lastPlayheadTicks;
      lastPlayheadTicks = ticks;
      return moved;
    } catch (_) {
      return false;
    }
  }

  let emptyPollCount = 0;
  // Coalesces bursts (a drag-select fires many events): one read at a time, plus one
  // follow-up if more arrived meanwhile. A timer read (`skipWhilePlaying`) is skipped while the
  // playhead moves: a full read queues dozens of calls on Premiere's main thread mid-playback.
  async function pollAlignTransform({ forceRefresh = false, skipWhilePlaying = false } = {}) {
    if (ctl.state.busy) return;
    if (typeof isMainBusy === "function" && isMainBusy()) return;
    if (typeof isMounted === "function" && !isMounted()) return;
    if (slideInFlight) return;
    if (pollInFlight) { pollAgain = true; return; }
    pollInFlight = true;
    try {
      if (skipWhilePlaying && await playheadMoved()) return;
      do {
        pollAgain = false;
        const next = await readAlignState(ppro, { layerTarget: ctl.state.activeLayerTarget, forceRefresh });
        // Avoid flapping the UI to disabled on transient empty reads during timeline selection transitions (up to ~300 ms)
        if (!next.transform.available && ctl.state.transform && ctl.state.transform.available && emptyPollCount < 2) {
          emptyPollCount++;
          continue;
        }
        emptyPollCount = 0;
        const nextJson = JSON.stringify(next);
        if (nextJson !== lastStateJson) {
          lastStateJson = nextJson;
          idlePollMs = IDLE_POLL_MS;
          ctl.state.sequence = next.sequence;
          ctl.state.frame = next.frame;
          ctl.state.transform = next.transform;
          ctl.render();
        } else if (forceRefresh) {
          idlePollMs = Math.min(idlePollMs * 2, MAX_IDLE_POLL_MS);
        }
      } while (pollAgain);
    } catch (error) {
      console.error("CutDeck: transform poll failed", error);
    } finally {
      pollInFlight = false;
    }
  }

  let started = false;
  let unsubscribeEvents = null;

  function currentPollInterval() {
    return (Date.now() - lastActivityTime < ACTIVITY_WINDOW_MS) ? FAST_POLL_MS : idlePollMs;
  }

  function startAlignPolling() {
    if (started) return;
    started = true;
    noteActivity();
    unsubscribeEvents = subscribeSequenceEvents(ppro, () => {
      noteActivity();
      pollAlignTransform();
    });
    // The timer ticks at the fast rate; when idle, only every IDLE_POLL_MS of those ticks read.
    // An idle read bypasses the snapshot cache: Premiere fires no event for an Effect Controls
    // drag, so only a fresh read can see one.
    let lastPollTime = 0;
    alignPollTimer = setInterval(() => {
      const now = Date.now();
      if (now - lastPollTime < currentPollInterval()) return;
      lastPollTime = now;
      pollAlignTransform({ forceRefresh: now - lastActivityTime >= ACTIVITY_WINDOW_MS, skipWhilePlaying: true });
    }, FAST_POLL_MS);
  }

  function stopAlignPolling() {
    started = false;
    if (alignPollTimer !== null) {
      clearInterval(alignPollTimer);
      alignPollTimer = null;
    }
    if (typeof unsubscribeEvents === "function") {
      unsubscribeEvents();
      unsubscribeEvents = null;
    }
  }

  async function applySlide(field, text) {
    noteActivity();
    if (slideInFlight) {
      pendingSlide = { field, text };
      return slidePromise;
    }
    slideInFlight = true;
    slidePromise = (async () => {
      try {
        await setField(ppro, field, text, { layerTarget: ctl.state.activeLayerTarget });
      } catch (e) {
        console.error("CutDeck: slide update failed", e);
      } finally {
        slideInFlight = false;
        if (pendingSlide) {
          const next = pendingSlide;
          pendingSlide = null;
          await applySlide(next.field, next.text);
        }
      }
    })();
    return slidePromise;
  }

  function slideField(field, text) {
    return applySlide(field, text);
  }

  async function commitField(field, text) {
    noteActivity();
    pendingSlide = null;
    if (slidePromise) {
      await slidePromise;
    }
    return executeWithOptimisticConfirm(
      () => setField(ppro, field, text, { layerTarget: ctl.state.activeLayerTarget }),
      (st) => showTypedValue(st, field, text),
      (res) => editSummary(`Set ${field}`, res),
      (res) => editLevel(res),
    );
  }

  async function confirmBackgroundSnapshot() {
    try {
      const next = await readAlignState(ppro, { layerTarget: ctl.state.activeLayerTarget });
      const nextJson = JSON.stringify(next);
      if (nextJson !== lastStateJson) {
        lastStateJson = nextJson;
        ctl.state.sequence = next.sequence;
        ctl.state.frame = next.frame;
        ctl.state.transform = next.transform;
        ctl.render();
      }
    } catch (e) {
      console.error("CutDeck: background transform confirm failed", e);
    }
  }

  async function executeWithOptimisticConfirm(writeFn, optimisticMutator, summaryFn, levelFn) {
    noteActivity();
    return ctl.act(async () => {
      if (typeof optimisticMutator === "function" && ctl.state.transform) {
        optimisticMutator(ctl.state.transform);
        ctl.render();
      }
      let result;
      try {
        result = await writeFn();
      } finally {
        await confirmBackgroundSnapshot();
      }
      ctl.setStatus(summaryFn(result), levelFn(result));
    });
  }

  return {
    onRefresh: () => ctl.act(async () => {
      noteActivity();
      frameBounds.clearBoundsCache();
      await refreshAlignSequence();
    }),
    onSelectTextLayer: (target) => ctl.act(async () => {
      noteActivity();
      ctl.state.activeLayerTarget = target;
      await refreshAlignSequence();
    }),
    onSetField: (field, text) => {
      return executeWithOptimisticConfirm(
        () => setField(ppro, field, text, { layerTarget: ctl.state.activeLayerTarget }),
        (st) => showTypedValue(st, field, text),
        (res) => editSummary(`Set ${field}`, res),
        (res) => editLevel(res),
      );
    },
    // One row, or a block's rows reset one after another inside one controller action.
    onResetField: (rowOrRows) => {
      const rows = Array.isArray(rowOrRows) ? rowOrRows : [rowOrRows];
      return executeWithOptimisticConfirm(
        async () => {
          const total = { done: 0, skipped: [] };
          for (const row of rows) {
            const res = await resetField(ppro, row, { layerTarget: ctl.state.activeLayerTarget });
            total.done = Math.max(total.done, res.done);
            for (const s of res.skipped) if (!total.skipped.includes(s)) total.skipped.push(s);
          }
          return total;
        },
        null,
        (res) => editSummary(`Reset ${rows.join(", ")}`, res),
        (res) => editLevel(res),
      );
    },
    onSlideField: (field, text) => slideField(field, text),
    onCommitField: (field, text) => commitField(field, text),
    onAnchor: (target) => {
      return executeWithOptimisticConfirm(
        () => setAnchor(ppro, target, measure, { layerTarget: ctl.state.activeLayerTarget, textBoxes }),
        null,
        (res) => editSummary(`Anchor set to ${target}`, res),
        (res) => editLevel(res),
      );
    },
    onAlign: (edge, to = "frame") => {
      const run = to === "selection" ? alignToSelection : to === "group" ? alignToFrameAsGroup : alignToFrame;
      const suffix = to === "selection" ? " to selection" : to === "group" ? " as group" : "";
      return executeWithOptimisticConfirm(
        () => run(ppro, edge, measure, { layerTarget: ctl.state.activeLayerTarget, textBoxes }),
        null,
        (res) => editSummary(`Aligned ${edge}${suffix}`, res),
        (res) => editLevel(res),
      );
    },
    onDistribute: (kind, to = "frame") => {
      // "As group" has no distribute of its own: spacing the clips is within their outer box.
      if (to === "group") to = "selection";
      return executeWithOptimisticConfirm(
        () => distribute(ppro, kind, measure, to, { textBoxes }),
        null,
        (res) => editSummary(`Distributed ${kind}${to === "frame" ? " across frame" : ""}`, res),
        (res) => editLevel(res),
      );
    },
    onProbe: (name) => ctl.act(async () => {
      noteActivity();
      if (name === "copystatus") {
        await copier.handleProbe("copystatus");
        ctl.setStatus(ctl.state.status.text, "info");
        return;
      }
      await refreshAlignSequence();
      await runProbe(transformProbe, ppro, ctl);
      if (ctl.state.status.level === "ready") ctl.setStatus(ctl.state.status.text, "info");
    }),
    noteActivity,
    currentPollInterval,
    refresh: refreshAlignSequence,
    // The pointer entering the panel reads fresh: an Effect Controls drag made while the idle
    // poll was backed off shows as soon as the user comes back. Not mid-playback: a full read
    // there stutters the preview, and the timer reads once the playhead stops.
    poll: () => {
      noteActivity();
      return pollAlignTransform({ forceRefresh: true, skipWhilePlaying: true });
    },
    startPolling: startAlignPolling,
    stopPolling: stopAlignPolling,
    describeField,
    readAlignTransform: (seq) => readAlignTransform(seq, ppro),
    readAlignState: () => readAlignState(ppro),
  };
}

module.exports = {
  createAlignFeature,
  subscribeSequenceEvents,
};
