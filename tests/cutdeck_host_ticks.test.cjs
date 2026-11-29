const test = require("node:test");
const assert = require("node:assert/strict");

const {
  TICKS_PER_SECOND,
  toTicks,
  ticks,
  makeTickTime,
} = require("../uxp/cutdeck/host/ticks.js");

test("TICKS_PER_SECOND equals 254016000000n", () => {
  assert.equal(TICKS_PER_SECOND, 254016000000n);
  assert.equal(typeof TICKS_PER_SECOND, "bigint");
});

test("toTicks refuses decimal strings and unparsable garbage", () => {
  assert.throws(() => toTicks("12.0", "In point"), /not an exact tick value: "12.0"/);
  assert.throws(() => toTicks("254016000000.0"), /not an exact tick value/);
  assert.throws(() => toTicks("12.5"), /not an exact tick value/);
  assert.throws(() => toTicks("garbage"), /not an exact tick value: "garbage"/);
  assert.throws(() => toTicks(""), /not an exact tick value/);
  assert.throws(() => toTicks(null, "In point"), /not an exact tick value: null/);
  assert.throws(() => toTicks(undefined), /not an exact tick value: undefined/);
  assert.throws(() => toTicks({}), /not an exact tick value: {}/);
});

test("toTicks unwraps TickTime objects", () => {
  // TickTime object with BigInt ticks
  assert.equal(toTicks({ ticks: 254016000000n }), 254016000000n);
  // TickTime object with integer number
  assert.equal(toTicks({ ticks: 42 }), 42n);
  // TickTime object with integer string
  assert.equal(toTicks({ ticks: "254016000000" }), 254016000000n);
  assert.equal(toTicks({ ticks: "  100  " }), 100n);
  // TickTime object with Premiere's decimal string ending in .0
  assert.equal(toTicks({ ticks: "254016000000.0" }), 254016000000n);
  assert.equal(toTicks({ ticks: "0.00" }), 0n);
  // TickTime object with seconds
  assert.equal(toTicks({ seconds: 1 }), 254016000000n);
  assert.equal(toTicks({ seconds: 0.5 }), 127008000000n);
  // TickTime object with getSeconds()
  assert.equal(toTicks({ getSeconds: () => 2 }), 508032000000n);

  // Inexact TickTime objects throw
  assert.throws(() => toTicks({ ticks: 1.5 }), /not a whole number of ticks/);
  assert.throws(() => toTicks({ ticks: "12.5" }), /not an exact tick value/);
  assert.throws(() => toTicks({ ticks: "bad" }), /not an exact tick value/);
  assert.throws(() => toTicks({ ticks: null }), /not an exact tick value/);
  assert.throws(() => toTicks({ ticks: undefined }), /not an exact tick value/);
  assert.throws(() => toTicks({ ticks: "" }), /not an exact tick value/);
  assert.throws(() => toTicks({ seconds: NaN }), /not an exact tick value/);
  assert.throws(() => toTicks({ seconds: Infinity }), /not an exact tick value/);
  assert.throws(() => toTicks({ seconds: -Infinity }), /not an exact tick value/);
});

test("makeTickTime creates TickTime factory from host ppro", () => {
  assert.equal(makeTickTime(null), null);
  assert.equal(makeTickTime({}), null);

  // createWithTicks priority
  const mockWithTicks = {
    TickTime: {
      createWithTicks: (str) => ({ type: "withTicks", val: str }),
    },
  };
  const fnTicks = makeTickTime(mockWithTicks);
  assert.deepEqual(fnTicks(254016000000n), { type: "withTicks", val: "254016000000" });

  // No lossy fallback: a host without createWithTicks gets null, and callers refuse.
  assert.equal(makeTickTime({ TickTime: { createWithSeconds: (sec) => sec } }), null);
});
