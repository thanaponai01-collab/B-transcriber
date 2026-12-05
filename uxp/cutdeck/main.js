// Composition root: creates controllers, instantiates features, binds UI seams,
// registers UXP entrypoints, and coordinates panel startup.
// Must not know: Premiere mutation details, status wording, or feature logic.

const ppro = require("premierepro");
const uxp = require("uxp");
const workflow = require("./workflow.js");
const helperStart = require("./helperStart.js");
const { createRpc } = require("./core/rpc.js");
const { progressText } = require("./core/progressText.js");
const panel = require("./core/panel.js");
const alignPanel = require("./core/alignPanel.js");
const { createPresetStore } = require("./presetStore.js");
const { createController } = require("./features/controller.js");
const { createRoughCutFeature, lastJob } = require("./features/roughCut.js");
const { createSyncFeature } = require("./features/sync.js");
const { createTranscriptFeature } = require("./features/transcript.js");
const { createAdjustFeature, loadSettings } = require("./features/adjust.js");
const { createPresetsFeature, loadCustomPresets } = require("./features/presets.js");
const { createAlignFeature } = require("./features/align.js");
const { createProbesFeature } = require("./features/probes.js");
const { createHksFeature } = require("./features/hks.js");
const { createDriver, keepRegistered } = require("./features/driver.js");

const storage = typeof localStorage !== "undefined" ? localStorage : null;

// The panel reopens on the last tab used. Storage can be missing or throw; the FX tab is the default.
const TABS = ["edit", "adj", "transform", "align"];
const TAB_KEY = "cutdeck.tab";
function loadTab() {
  try {
    const saved = storage && storage.getItem(TAB_KEY);
    return TABS.includes(saved) ? saved : "adj";
  } catch (_) {
    return "adj";
  }
}
function saveTab(name) {
  try {
    if (storage) storage.setItem(TAB_KEY, name);
  } catch (_) { /* the tab is a convenience; nothing else depends on it */ }
}
const isToolsTab = (name) => name === "transform" || name === "align";

// The controllers: hold state, serialize actions (act), and notify panel renders.
const mainCtl = createController({
  render: panel.render,
  initialState: {
    sequence: null, tab: loadTab(), cutMode: "protected", audioTrack: null,
    settings: loadSettings(storage), customPresets: loadCustomPresets(storage),
    presetFile: { path: null, error: null }, job: null,
  },
});

const alignCtl = createController({
  render: alignPanel.render,
  initialState: { sequence: null, frame: null, transform: null },
});

const presetStore = createPresetStore({
  localFileSystem: uxp && uxp.storage ? uxp.storage.localFileSystem : null,
  storage,
});

// Helper RPC and lifecycle
const rpc = createRpc({
  onRetry: (attempt, total) => mainCtl.setStatus(`Connecting to helper… attempt ${attempt} of ${total}.`, "busy"),
});
// Liveness probes (hello/restart) try once: the start and restart loops already poll, so retrying
// with backoff inside each probe only stacked seconds onto a helper that isn't up yet.
const quietRpc = createRpc({ attempts: 1 });
let helperRestart = Promise.resolve();

function restartHelperOnStart() {
  if (lastJob(storage)) return;
  helperRestart = helperStart.restartHelper({ rpc: quietRpc, version: workflow.VERSION })
    .then((outcome) => console.log("CutDeck helper on panel start:", outcome))
    .catch((error) => mainCtl.setStatus(error.message, "error"));
}

async function ensureHelper() {
  await helperRestart;
  return helperStart.ensureHelperRunning({
    rpc: quietRpc,
    version: workflow.VERSION,
    onStatus: (msg) => mainCtl.setStatus(msg, "busy"),
  });
}

// Features
const roughCut = createRoughCutFeature({ ppro, ctl: mainCtl, rpc, ensureHelper, storage, progressText });
const sync = createSyncFeature({ ppro, ctl: mainCtl, rpc, ensureHelper, lastJob: roughCut.lastJob });
const transcript = createTranscriptFeature({ ppro, ctl: mainCtl, rpc, ensureHelper, lastJob: roughCut.lastJob });
// HKS gate status: the quiet connection, so a helper that is down never reaches the status dot.
const hks = createHksFeature({ ctl: mainCtl, rpc: quietRpc });
const adjust = createAdjustFeature({ ppro, ctl: mainCtl, storage, rpc: quietRpc });
const presets = createPresetsFeature({ ppro, ctl: mainCtl, presetStore, storage });
const probes = createProbesFeature({
  ppro,
  ctl: mainCtl,
  rpc,
  clipboard: typeof navigator !== "undefined" ? navigator.clipboard : null,
  uxp,
  onCapturePreset: presets.onCapturePreset,
});
const align = createAlignFeature({
  ppro,
  ctl: alignCtl,
  uxp,
  rpc,
  transportRpc: quietRpc,
  ensureHelper,
  // Transform reads run only while the Transform or Align tab is showing (onTab also stops the poll).
  isMounted: () => isToolsTab(mainCtl.state.tab),
  isMainBusy: () => mainCtl.state.busy,
});

// The Premiere driver: MCP agents and scripts reach Premiere through the helper and this panel
// (docs/archive/arch-design-helper-v2.md move 3). Its own quiet connection, re-registered after drops.
const driver = createDriver({ ppro, ctl: mainCtl, teardown });
let driverRegistration = null;
const driverRpc = createRpc({
  attempts: 1,
  onCall: (call) => driver.handle(call),
  onClose: () => driverRegistration && driverRegistration.onClose(),
});
driverRegistration = keepRegistered({ rpc: driverRpc, version: workflow.VERSION, commands: driver.commands });

let sequenceActivatedListener = null;
let tornDown = false;
function teardown() {
  if (tornDown) return;
  tornDown = true;
  try {
    if (sequenceActivatedListener && ppro && ppro.EventManager && typeof ppro.EventManager.removeGlobalEventListener === "function") {
      ppro.EventManager.removeGlobalEventListener(ppro.Constants.SequenceEvent.ACTIVATED, sequenceActivatedListener);
      sequenceActivatedListener = null;
    }
  } catch (_) {}
  try {
    hks.stopPolling();
  } catch (_) {}
  try {
    if (align && typeof align.stopPolling === "function") {
      align.stopPolling();
    }
  } catch (_) {}
  try {
    if (driverRegistration && typeof driverRegistration.stop === "function") {
      driverRegistration.stop();
    }
  } catch (_) {}
  try {
    if (driverRpc && typeof driverRpc.close === "function") {
      driverRpc.close();
    }
  } catch (_) {}
  try {
    if (rpc && typeof rpc.close === "function") {
      rpc.close();
    }
  } catch (_) {}
  try {
    if (quietRpc && typeof quietRpc.close === "function") {
      quietRpc.close();
    }
  } catch (_) {}
}

// Main panel binding
panel.bind({
  onRefresh: roughCut.onRefresh,
  onCut: roughCut.onCut,
  onSync: sync.onSync,
  onImportTranscript: transcript.onImportTranscript,
  onResumeJob: roughCut.onResumeJob,
  onDismissJob: roughCut.onDismissJob,
  onHksRefresh: hks.onRefresh,
  onTab: (name) => {
    mainCtl.state.tab = name;
    saveTab(name);
    mainCtl.render();
    if (!isToolsTab(name)) {
      align.stopPolling();
    } else {
      align.startPolling();
      alignCtl.render();
      align.refresh().catch((error) => alignCtl.setStatus(error.message || String(error), "error"));
    }
  },
  onCutMode: roughCut.onCutMode,
  onAdjust: adjust.onAdjust,
  onColorMatte: adjust.onColorMatte,
  onAddFrameHold: adjust.onAddFrameHold,
  onApplyPreset: adjust.onApplyPreset,
  onRemovePreset: presets.onRemovePreset,
  onRenamePreset: presets.onRenamePreset,
  onChoosePresetFolder: presets.onChoosePresetFolder,
  onCapturePreset: presets.onCapturePreset,
  onSettingChange: adjust.onSettingChange,
  // Copy Status copies the status the dot shows: Transform and Align keep their own.
  onProbe: (name, payload) => (name === "copystatus" && isToolsTab(mainCtl.state.tab)
    ? align.onProbe(name) : probes.onProbe(name, payload)),
  onTeardown: teardown,
});

// Align panel binding
alignPanel.bind({
  onRefresh: align.onRefresh,
  onReset: align.onReset,
  onProbe: align.onProbe,
  onSetField: align.onSetField,
  onResetField: align.onResetField,
  onSlideField: align.onSlideField,
  onCommitField: align.onCommitField,
  onAnchor: align.onAnchor,
  onAlign: align.onAlign,
  onDistribute: align.onDistribute,
  onSelectTextLayer: align.onSelectTextLayer,
  onPoll: align.poll,
});

// Register panels with UXP entrypoints
try {
  const { entrypoints } = uxp;
  entrypoints.setup({
    panels: {
      "cutdeck.panel": { show() {} },
    },
  });
} catch (error) {
  console.error("CutDeck: entrypoints.setup() failed.", error);
}

// Startup
const savedJob = roughCut.lastJob();
mainCtl.state.job = savedJob ? { id: savedJob.job_id, state: savedJob.state } : null;
mainCtl.render();
alignCtl.render();
// The poll and its Premiere listeners run only while the Transform or Align tab shows.
if (isToolsTab(mainCtl.state.tab)) {
  align.startPolling();
  align.refresh().catch((error) => alignCtl.setStatus(error.message || String(error), "error"));
}
restartHelperOnStart();
// HKS status reads the project through the driver, so its first refresh waits for the registration.
helperRestart.finally(() => driverRegistration.start()).then(() => hks.refresh());
hks.startPolling();

setTimeout(async () => {
  await presets.loadPresets();
  try {
    await roughCut.refresh();
  } catch (_) { /* no sequence open yet — the refresh icon retries */ }
  if (mainCtl.state.presetFile.error) mainCtl.setStatus(`Presets: ${mainCtl.state.presetFile.error}`, "error");
  else mainCtl.setStatus("Ready", "ready");
  // The sequence card follows a sequence switch: global SequenceEvent.ACTIVATED fires on switch
  // (PREMIERE_FACTS.md, live 2026-09-24). In/Out changes fire nothing, so the refresh icon stays.
  try {
    sequenceActivatedListener = () => {
      roughCut.refresh().catch(() => { /* no sequence — the refresh icon retries */ });
      hks.refresh();
    };
    ppro.EventManager.addGlobalEventListener(ppro.Constants.SequenceEvent.ACTIVATED, sequenceActivatedListener);
  } catch (error) {
    console.error("CutDeck: sequence switch listener failed; use the refresh icon", error);
  }
}, 50);
