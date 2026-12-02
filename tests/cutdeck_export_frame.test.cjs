"use strict";
// export_frame writes its check frames beside the .prproj (CutDeck\Frames), not in the panel's
// temp folder, so they stay with the project and the user can clear them (user, 2026-11-22).

const test = require("node:test");
const assert = require("node:assert/strict");
const Module = require("node:module");

function fakeFolder(nativePath, children = {}) {
  return {
    isFolder: true,
    nativePath,
    children,
    getEntry: async (name) => {
      if (children[name]) return children[name];
      throw new Error(`no ${name}`);
    },
    createFolder: async (name) => (children[name] = fakeFolder(`${nativePath}\\${name}`)),
  };
}

const temp = fakeFolder("C:\\Temp\\PluginData");
let projectFolder = null;
// The panel's require('fs'): each read gives the next listed tail bytes (the last one repeats).
const PNG_END = [0x49, 0x45, 0x4e, 0x44, 0xae, 0x42, 0x60, 0x82];
const JPG_END = [0xff, 0xd9];
let tails = [JPG_END];
let tailReads = 0;
const stubs = {
  fs: {
    open: async (path) => path,
    read: async (fd, buffer, offset, length) => {
      new Uint8Array(buffer).set(tails[Math.min(tailReads++, tails.length - 1)].slice(0, length));
      return { bytesRead: length, buffer };
    },
    close: async () => {},
  },
  uxp: {
    storage: {
      localFileSystem: {
        getTemporaryFolder: async () => temp,
        getEntryWithUrl: async () => projectFolder,
      },
    },
  },
};
const realLoad = Module._load;
Module._load = function (request, ...rest) {
  if (Object.prototype.hasOwnProperty.call(stubs, request)) return stubs[request];
  return realLoad.call(this, request, ...rest);
};
test.after(() => { Module._load = realLoad; });

const { controlHandlers } = require("../uxp/cutdeck/timeline/control.js");

function fakePpro(projectPath) {
  const sequence = {
    name: "TT short",
    getPlayerPosition: async () => ({ ticks: "0" }),
    getFrameSize: async () => ({ width: 1080, height: 1920 }),
  };
  const project = { path: projectPath, getActiveSequence: async () => sequence, getSequences: async () => [sequence] };
  const writes = [];
  const ppro = {
    Project: { getActiveProject: async () => project },
    TickTime: { createWithTicks: (t) => ({ ticks: t }) },
    Exporter: {
      exportSequenceFrame: async (seq, at, file, dir, width, height) => {
        writes.push({ file, dir, width, height });
        const folder = [temp, projectFolder, projectFolder && projectFolder.children.CutDeck,
          projectFolder && projectFolder.children.CutDeck && projectFolder.children.CutDeck.children.Frames]
          .find((f) => f && f.nativePath === dir);
        folder.children[file] = { getMetadata: async () => ({ size: 2048 }) };
        return true;
      },
    },
  };
  return { ppro, writes };
}

test("export_frame: default writes .jpg to CutDeck\\Frames beside the .prproj and waits for EOI", async () => {
  projectFolder = fakeFolder("E:\\Show\\PREMIERE PRO");
  tails = [[0x00, 0x00], JPG_END];
  tailReads = 0;
  const { ppro, writes } = fakePpro("E:\\Show\\PREMIERE PRO\\show.prproj");
  const out = await controlHandlers(ppro).export_frame({ ticks: "0" });
  assert.equal(writes[0].dir, "E:\\Show\\PREMIERE PRO\\CutDeck\\Frames");
  assert.equal(writes[0].width, 1080);
  assert.equal(writes[0].height, 1920);
  assert.match(out.path, /^E:\\Show\\PREMIERE PRO\\CutDeck\\Frames\\cutdeck-frame-\d+\.jpg$/);
  assert.equal(out.format, "jpg");
  assert.equal(out.bytes, 2048);
  assert.equal(tailReads, 2);
  // the folder is made once and reused, and back-to-back calls get strictly increasing timestamps
  tails = [JPG_END];
  tailReads = 0;
  const out2 = await controlHandlers(ppro).export_frame({ ticks: "0" });
  assert.equal(writes[1].dir, writes[0].dir);
  const ts1 = Number(/cutdeck-frame-(\d+)\.jpg$/.exec(out.path)[1]);
  const ts2 = Number(/cutdeck-frame-(\d+)\.jpg$/.exec(out2.path)[1]);
  assert.ok(ts2 > ts1, `expected strictly increasing stamp (${ts2} > ${ts1})`);
});

test("export_frame: format 'png' writes .png and waits until it ends with IEND", async () => {
  projectFolder = null;
  tails = [[0, 0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0, 0, 0], PNG_END];
  tailReads = 0;
  const { ppro } = fakePpro("");
  const out = await controlHandlers(ppro).export_frame({ ticks: "0", format: "png" });
  assert.match(out.path, /^C:\\Temp\\PluginData\\cutdeck-frame-\d+\.png$/);
  assert.equal(out.format, "png");
  assert.equal(out.bytes, 2048);
  assert.equal(tailReads, 3);
  tails = [JPG_END];
});

test("export_frame: scale computes even dimensions and passes them to exportSequenceFrame", async () => {
  projectFolder = null;
  tails = [JPG_END];
  tailReads = 0;
  const { ppro, writes } = fakePpro("");
  const out = await controlHandlers(ppro).export_frame({ ticks: "0", scale: 0.5 });
  assert.equal(writes[0].width, 540);
  assert.equal(writes[0].height, 960);
  assert.equal(out.width, 540);
  assert.equal(out.height, 960);
});
