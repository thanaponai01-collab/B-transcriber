const test = require("node:test");
const assert = require("node:assert/strict");
const { createController } = require("../uxp/cutdeck/features/controller.js");

test("initializes state with busy false and default Ready status", () => {
  const renders = [];
  const ctl = createController({
    render: (s) => renders.push(JSON.parse(JSON.stringify(s))),
    initialState: { customField: 42 },
  });

  assert.equal(ctl.state.customField, 42);
  assert.equal(ctl.state.busy, false);
  assert.deepEqual(ctl.state.status, { text: "Ready", level: "ready" });
  assert.equal(renders.length, 0);
});

test("a thrown Error's message lands in status with level error", async () => {
  const renders = [];
  const ctl = createController({
    render: (s) => renders.push(JSON.parse(JSON.stringify(s))),
  });

  // Temporarily suppress console.error
  const origError = console.error;
  console.error = () => {};
  try {
    await ctl.act(async () => {
      throw new Error("Something broke in Premiere");
    });
  } finally {
    console.error = origError;
  }

  assert.equal(ctl.state.busy, false);
  assert.deepEqual(ctl.state.status, {
    text: "Something broke in Premiere",
    level: "error",
  });
});

test("status explicitly set to non-busy by fn is preserved", async () => {
  const ctl = createController({
    render: () => {},
  });

  await ctl.act(async () => {
    ctl.setStatus("Completed 12 cuts!", "ready");
  });

  assert.equal(ctl.state.busy, false);
  assert.deepEqual(ctl.state.status, { text: "Completed 12 cuts!", level: "ready" });
});

test("act taking longer than 150ms exposes showBusy: true after delay", async () => {
  const renderedShowBusy = [];
  const ctl = createController({
    render: (s) => renderedShowBusy.push(s.showBusy),
  });

  await ctl.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 200));
  });

  assert.equal(renderedShowBusy.length, 3, "start (false), timeout (true), finish (false)");
  assert.deepEqual(renderedShowBusy, [false, true, false]);
  assert.equal(ctl.state.showBusy, false);
});
