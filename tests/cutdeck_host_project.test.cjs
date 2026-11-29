const test = require("node:test");
const assert = require("node:assert/strict");
const {
  CUTDECK_BIN_NAME,
  runTransaction,
  getOrCreateBin,
  activeProjectAndSequence,
} = require("../uxp/cutdeck/host/project.js");

// --- CUTDECK_BIN_NAME --------------------------------------------------------

test("CUTDECK_BIN_NAME is 'CutDeck'", () => {
  assert.equal(CUTDECK_BIN_NAME, "CutDeck");
});

// --- runTransaction ----------------------------------------------------------

test("runTransaction preserves and rethrows exception from executeTransaction", () => {
  const project = {
    executeTransaction: () => {
      throw new Error("Custom transaction error");
    },
  };
  assert.throws(
    () => runTransaction(project, "Throwing Action", () => {}),
    /Custom transaction error/
  );
});

test("runTransaction throws if project is missing", () => {
  assert.throws(
    () => runTransaction(null, "No project", () => {}),
    /Open a Premiere project first/
  );
});

// --- getOrCreateBin ----------------------------------------------------------

function createFakeBin(name, initialItems = []) {
  const items = [...initialItems];
  return {
    name,
    getItems: async () => items,
    createBinAction: (childName) => ({ __createBin: true, childName, parent: name }),
    _items: items,
  };
}

function createFakeProject(root) {
  let transactionsRun = 0;
  return {
    getRootItem: async () => root,
    executeTransaction: (build, label) => {
      transactionsRun++;
      const compound = {
        addAction: (action) => {
          if (action && action.__createBin) {
            const newBin = createFakeBin(action.childName);
            // Add to the right parent items
            action.parentBinRef._items.push(newBin);
            return true;
          }
          return false;
        },
      };
      // We pass the parent bin ref through wrapper if needed
      build(compound);
      return true;
    },
    transactionsRun: () => transactionsRun,
  };
}

test("getOrCreateBin returns root if pathArray is empty", async () => {
  const root = createFakeBin("Root");
  const project = { getRootItem: async () => root };
  const bin = await getOrCreateBin(project, []);
  assert.equal(bin, root);
});

test("getOrCreateBin throws if project is missing or pathArray is invalid", async () => {
  await assert.rejects(getOrCreateBin(null, ["CutDeck"]), /Open a Premiere project first/);
  await assert.rejects(getOrCreateBin({}, "invalid"), /pathArray must be an array/);
});

// --- activeProjectAndSequence ------------------------------------------------

for (const [name, project, error] of [
  ["activeProjectAndSequence throws if project is null (requireProject: true)", null, /Open a Premiere project first/],
  ["activeProjectAndSequence throws default sequence error when sequence is missing",
    { getActiveSequence: async () => null }, /Open a sequence first/],
]) {
  test(name, async () => {
    await assert.rejects(activeProjectAndSequence({ Project: { getActiveProject: async () => project } }), error);
  });
}

test("activeProjectAndSequence returns nulls if project is null and requireProject is false", async () => {
  const ppro = { Project: { getActiveProject: async () => null } };
  const res = await activeProjectAndSequence(ppro, { requireProject: false });
  assert.deepEqual(res, { project: null, sequence: null });
});

// --- sequenceWithContent (place_media nest, duplicate_sequence) ---------------

test("sequenceWithContent takes a lone name as is, else the one same-named sequence with content", async () => {
  const { sequenceWithContent } = require("../uxp/cutdeck/host/project.js");
  const seq = (name, end) => ({ name, getEndTime: async () => ({ ticks: String(end) }) });
  const sequences = [seq("3 SQUARE SELECT D1", 0), seq("3 SQUARE SELECT D1", 15230000000000), seq("blank", 0),
    seq("FB", 5), seq("FB", 5)];
  const project = { getSequences: async () => sequences };
  assert.equal(await sequenceWithContent(project, "3 SQUARE SELECT D1"), sequences[1]);
  assert.equal(await sequenceWithContent(project, "blank"), sequences[2]);
  await assert.rejects(sequenceWithContent(project, "FB"), /2 of the 2 sequences named "FB" have content/);
  await assert.rejects(sequenceWithContent(project, "none"), /No sequence named "none"/);
});
