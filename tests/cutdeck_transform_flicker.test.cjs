/* Tests verifying that the Transform panel does not thrash the host with redundant bounds
   measures or component chain reads. */
const test = require("node:test");
const assert = require("node:assert/strict");
const { getCachedBounds, setCachedBounds } = require("../uxp/cutdeck/transform/frameBounds.js");

test("cached bounds hold only while the transform signature is unchanged", () => {
  const { updateCachedBounds } = require("../uxp/cutdeck/transform/frameBounds.js");
  const item = {};
  setCachedBounds(item, { left: 10, top: 20, right: 100, bottom: 200 }, "0:100", "sig-a");
  assert.deepEqual(getCachedBounds(item, "0:100", "sig-a"), { left: 10, top: 20, right: 100, bottom: 200 });

  // CutDeck's own move: shifted box, new values adopted.
  updateCachedBounds(item, 5, -2, "0:100", "sig-b");
  assert.deepEqual(getCachedBounds({}, "0:100", "sig-b"), { left: 15, top: 18, right: 105, bottom: 198 });

  // Anything else changed a value (Effect Controls, Motion Scale...): measure again.
  assert.equal(getCachedBounds(item, "0:100", "sig-c"), null);
  assert.equal(getCachedBounds(item, "0:100", "sig-b"), null, "a stale entry is dropped, not kept");
});

test("readAlignTransform inspects component chain only once per item", async () => {
  const { readAlignTransform } = require("../uxp/cutdeck/transform/edit.js");
  let chainCalls = 0;
  const item = {
    getName: async () => "Title",
    getIsSelected: async () => true,
    getProjectItem: async () => null,
    getComponentChain: async () => {
      chainCalls++;
      return {
        getComponentCount: () => 3,
        getComponentAtIndex: (i) => ({
          getMatchName: async () => ["AE.ADBE Motion", "AE.ADBE Graphic Group", "AE.ADBE Text"][i],
          getParam: (p) => ({
            getStartValue: async () => ({ value: { value: p === 2 ? [0.2, 0.3] : (p === 8 ? [0.2, 0.3] : 100) } }),
            isTimeVarying: async () => false,
          }),
        }),
      };
    },
  };
  const seq = {
    getSelection: async () => ({ getTrackItems: async () => [item] }),
    getSettings: async () => ({ getVideoFrameRect: async () => ({ width: 1920, height: 1080 }) }),
  };
  const ppro = {
    Metadata: { getProjectColumnsMetadata: async () => "[]" },
  };

  const state = await readAlignTransform(seq, ppro);
  assert.equal(state.available, true);
  assert.ok(chainCalls <= 1, `getComponentChain called ${chainCalls} times for a single item! Must be <= 1 for efficiency`);
});

