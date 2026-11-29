/* Phases 2–5 of docs/archive/cutdeck-transform-panel-plan.md: typed field edits, the nine-point
   anchor (Position compensated so the picture stays put) and align to the sequence frame.

   Proven here: the geometry is self-consistent (moving the anchor moves no source pixel; aligned
   bounds land on the frame edge), and the writes go through Premiere's proven rules (built on
   tests/fakes/premiere.cjs: Actions made inside the transaction, point values as PointF, one
   undo step). NOT provable here, and still gated on a live run: that Motion accepts
   createSetValueAction at all (gate 2), that Premiere renders by the same model (rotation sign,
   crop), and that the written values match Effect Controls. */
const test = require("node:test");
const assert = require("node:assert/strict");

const fake = require("./fakes/premiere.cjs");
const geometry = require("../uxp/cutdeck/transform/geometry.js");
const { setAnchor, alignToFrame, alignToFrameAsGroup, alignToSelection, distribute, setField, readAlignTransform } = require("../uxp/cutdeck/transform/edit.js");
const { readSnapshot } = require("../uxp/cutdeck/transform/snapshot.js");
const { createAlignFeature } = require("../uxp/cutdeck/features/align.js");

const close = (a, b, msg) => assert.ok(Math.abs(a - b) < 1e-6, `${msg}: ${a} vs ${b}`);

// --- geometry (pure) ---------------------------------------------------------------------------

const clip = (o = {}) => Object.assign({
  position: { x: 960, y: 540 }, anchor: { x: 640, y: 360 }, scaleX: 1, scaleY: 1, rotation: 0,
}, o);

test("moving the anchor with the compensated Position moves no source pixel", () => {
  const cases = [clip(), clip({ scaleX: 1.5, scaleY: 0.7, rotation: 33 }), clip({ rotation: -90, position: { x: 100, y: -40 } })];
  const source = { width: 1280, height: 720 };
  const rect = geometry.visibleSourceRect(source, { left: 10, top: 0, right: 5, bottom: 20 });
  for (const c of cases) {
    for (const target of Object.keys(geometry.ANCHOR_TARGETS)) {
      const newAnchor = geometry.anchorTargetPoint(rect, target);
      const moved = Object.assign({}, c, { anchor: newAnchor, position: geometry.positionForAnchorMove(c, newAnchor) });
      for (const p of [{ x: 0, y: 0 }, { x: 1280, y: 720 }, { x: 77, y: 500 }]) {
        const before = geometry.sourceToSequence(p, c);
        const after = geometry.sourceToSequence(p, moved);
        close(after.x, before.x, `${target} x`);
        close(after.y, before.y, `${target} y`);
      }
    }
  }
});

test("anchor targets sit on the cropped picture, not the full source", () => {
  const rect = geometry.visibleSourceRect({ width: 1000, height: 500 }, { left: 10, top: 20, right: 30, bottom: 0 });
  assert.deepEqual(geometry.anchorTargetPoint(rect, "top-left"), { x: 100, y: 100 });
  assert.deepEqual(geometry.anchorTargetPoint(rect, "bottom-right"), { x: 700, y: 500 });
  assert.equal(geometry.anchorTargetPoint(rect, "nowhere"), null);
});

test("positive rotation turns clockwise on screen (y down): right of the anchor lands below it", () => {
  // The render model's hypothesis for Premiere's sign; the live gate confirms or flips it.
  const c = clip({ anchor: { x: 0, y: 0 }, position: { x: 0, y: 0 } });
  const right = geometry.sourceToSequence({ x: 100, y: 0 }, Object.assign({}, c, { rotation: 90 }));
  const below = geometry.sourceToSequence({ x: 0, y: 100 }, Object.assign({}, c, { rotation: 90 }));
  close(right.x, 0, "right.x"); close(right.y, 100, "right.y");
  close(below.x, -100, "below.x"); close(below.y, 0, "below.y");
});

test("sequenceToSource undoes sourceToSequence, whatever the scale and rotation", () => {
  for (const c of [clip(), clip({ scaleX: 1.5, scaleY: 0.7, rotation: 33 }), clip({ rotation: -120, position: { x: 5, y: 900 } })]) {
    for (const p of [{ x: 0, y: 0 }, { x: 1280, y: 720 }, { x: 77, y: 500 }]) {
      const back = geometry.sequenceToSource(geometry.sourceToSequence(p, c), c);
      close(back.x, p.x, "x"); close(back.y, p.y, "y");
    }
  }
});

// --- fake Motion on the shared Premiere fake -----------------------------------------------------

// Real Motion order (PREMIERE_FACTS "Motion param indices"): 0 Position, 1 Scale, 2 Scale Width,
// 3 Uniform Scale, 4 Rotation, 5 Anchor Point, 6 Anti-flicker, 7–10 Crop L/T/R/B.
function motionParam(initial, { point = false, keyframed = false } = {}) {
  const p = {
    value: initial,
    isTimeVarying: () => Promise.resolve(keyframed),
    getStartValue: () => Promise.resolve({ value: { value: p.value } }),
    createKeyframe: (v) => ({ value: point ? fake.assertPointValue(v) : v }),
    createSetValueAction: (kf) => fake.action(() => {
      p.value = point ? [kf.value.x, kf.value.y] : kf.value;
    }),
  };
  return p;
}

function motionClip(name, o = {}) {
  // o.graphic: a Premiere Graphic, with Vector Motion in its chain and no project item (live 2026-09-24).
  const v = Object.assign({ position: [0.5, 0.5], scale: 100, scaleWidth: 100, uniform: true, rotation: 0,
    anchor: [0.5, 0.5], crop: [0, 0, 0, 0] }, o);
  const params = [
    motionParam(v.position, { point: true, keyframed: !!o.keyframedPosition }),
    motionParam(v.scale), motionParam(v.scaleWidth), motionParam(v.uniform), motionParam(v.rotation),
    motionParam(v.anchor, { point: true }), motionParam(v.antiFlicker || 0),
    ...v.crop.map((c) => motionParam(c)),
  ];
  const motion = { getMatchName: () => Promise.resolve("AE.ADBE Motion"), getParam: (i) => params[i] || null };
  // Opacity sits at chain index 0 on every clip, its param [0] the percent (PREMIERE_FACTS
  // "Component chain layout").
  // [1] and [2] are both "Blend Mode" (Normal read 18 and 0 live); only [2] is the mode.
  const opacityParams = [motionParam(o.opacity === undefined ? 100 : o.opacity), motionParam(18), motionParam(0)];
  const opacity = { getMatchName: () => Promise.resolve("AE.ADBE Opacity"), getParam: (i) => opacityParams[i] || null };
  // A Graphic's layers: Vector Motion (Motion's first six params) and one Text component per
  // o.texts entry, its Position at param [2] (Check Transform on a Graphic, 2026-09-24).
  const vmParams = [motionParam([0.5, 0.5], { point: true }), motionParam(o.vmScale || 100), motionParam(100),
    motionParam(true), motionParam(o.vmRotation || 0), motionParam([0.5, 0.5], { point: true })];
  const vm = { getMatchName: () => Promise.resolve("AE.ADBE Graphic Group"), getParam: (i) => vmParams[i] || null };
  const texts = (o.texts || []).map((pos, i) => {
    // Text layer Transform: [2] Position, [3] Scale, [4] Horizontal Scale, [5] Uniform,
    // [6] Rotation, [8] Anchor Point; all points as fractions of the canvas (live 2026-09-24).
    const tp = [null, null, motionParam(pos, { point: true, keyframed: !!o.keyframedText }),
      motionParam((o.textScaleValues || [])[i] || 100), motionParam(100), motionParam(true), motionParam(0),
      // [7] the text layer's own Opacity (percent, 100 by default).
      motionParam((o.textOpacities || [])[i] === undefined ? 100 : o.textOpacities[i], { keyframed: !!o.keyframedTextOpacity }),
      motionParam((o.textAnchors || [])[i] || [0, 0], { point: true })];
    return { getMatchName: () => Promise.resolve("AE.ADBE Text"), getParam: (j) => tp[j] || null, position: tp[2], anchor: tp[8], scale: tp[3], rotation: tp[6], opacity: tp[7] };
  });
  const extra = [
    ...(o.shapeLayer ? [{ getMatchName: () => Promise.resolve("AE.ADBE Shape") }] : []),
    ...(o.effect ? [{ getMatchName: () => Promise.resolve(o.effect) }] : []),
  ];
  const chain = [opacity, ...(o.graphic ? (o.noVectorMotion ? [motion, ...texts, ...extra] : [motion, vm, ...texts, ...extra]) : [motion])];
  return {
    name,
    params,
    opacityParams,
    texts: texts.map((t) => t.position),
    textAnchors: texts.map((t) => t.anchor),
    textScales: texts.map((t) => t.scale),
    textRotations: texts.map((t) => t.rotation),
    textOpacities: texts.map((t) => t.opacity),
    source: o.source || "1280 x 720 (1.0)",
    getComponentChain: () => Promise.resolve({ getComponentCount: () => chain.length, getComponentAtIndex: (i) => chain[i] }),
    getProjectItem: () => Promise.resolve(o.graphic ? null : { clipName: name }),
  };
}

function host(items, { aspect = "1:1" } = {}) {
  const { project, undoSteps } = fake.createProject();
  const seq = {
    name: "Seq",
    getSelection: () => Promise.resolve({ getTrackItems: () => Promise.resolve(items) }),
    getSettings: () => Promise.resolve({
      getVideoFrameRect: () => Promise.resolve({ width: 1920, height: 1080 }),
      getVideoPixelAspectRatio: () => Promise.resolve(aspect),
    }),
  };
  project.getActiveSequence = () => Promise.resolve(seq);
  const byName = new Map(items.map((i) => [i.name, i]));
  const ppro = {
    PointF: fake.PointF,
    Project: { getActiveProject: () => Promise.resolve(project) },
    Metadata: {
      getProjectColumnsMetadata: (pi) => Promise.resolve(JSON.stringify([
        { ColumnID: "Column.Intrinsic.VideoInfo", ColumnValue: byName.get(pi.clipName).source },
      ])),
    },
  };
  return { ppro, undoSteps };
}

// --- the three edits, end to end -----------------------------------------------------------------

test("an edit plans from Premiere's values, not a snapshot cached before Premiere's own undo", async () => {
  // Live run 20261122-000256: rotation 7, Edit > Undo, then anchor top-left wrote Position
  // 0.1121, -0.0305 (the corner as if still rotated 7°) and moved the picture.
  const a = motionClip("A");
  const { ppro } = host([a]);
  await setField(ppro, "rotation", "7");
  await readSnapshot(ppro); // the panel's refresh after a write caches rotation 7
  a.params[4].value = 0; // Edit > Undo in Premiere: no CutDeck write, so no cache clear
  await setAnchor(ppro, "top-left");
  close(a.params[0].value[0], 320 / 1920, "position x");
  close(a.params[0].value[1], 180 / 1080, "position y");
});

test("a non-square sequence is refused rather than guessed", async () => {
  const a = motionClip("A");
  const { ppro, undoSteps } = host([a], { aspect: "0.9:1" });
  const result = await setAnchor(ppro, "center");
  assert.equal(result.done, 0);
  assert.deepEqual(undoSteps, []);
});

test("setField writes one axis in pixels, keeping the other axis as it was", async () => {
  const a = motionClip("A", { position: [0.25, 0.5] });
  const { ppro } = host([a]);
  await setField(ppro, "position-y", "108");
  close(a.params[0].value[0], 0.25, "x kept");
  close(a.params[0].value[1], 0.1, "y set");
  await setField(ppro, "anchor-x", "0");
  assert.deepEqual(a.params[5].value, [0, 0.5]);
  await setField(ppro, "scale", " 80 ");
  assert.equal(a.params[1].value, 80);
});

test("setField refuses text that is not a number and skips a keyframed value", async () => {
  const a = motionClip("A", { keyframedPosition: true });
  const { ppro, undoSteps } = host([a]);
  await assert.rejects(setField(ppro, "scale", "abc"), /not a number/);
  const result = await setField(ppro, "position-x", "10");
  assert.equal(result.done, 0);
  assert.match(result.skipped[0], /"A" has this value keyframed/);
  assert.deepEqual(a.params[0].value, [0.5, 0.5]);
  assert.deepEqual(undoSteps, []);
});

// --- Graphics: Anchor and Align use the measured text box ----------------------------------------

// The live measurement: text drawn at x 11-429, y 904-991 in a default Graphic (Motion at
// 960,540, anchor 960,540 of its sequence-sized canvas).
const TEXT_BOX = { left: 11, top: 904, right: 429, bottom: 991 };
const px = (item) => ({ x: item.params[0].value[0] * 1920, y: item.params[0].value[1] * 1080 });

test("Align centre and bottom on a Graphic use the text box, not the canvas", async () => {
  const g = motionClip("Graphic", { graphic: true });
  const { ppro } = host([g]);
  await alignToFrame(ppro, "hcenter", async () => TEXT_BOX);
  close(px(g).x, 960 + (960 - 220), "centre of 11..429 is 220");
  await alignToFrame(ppro, "bottom", async () => TEXT_BOX);
  close(px(g).y, 540 + (1080 - 991), "bottom edge to 1080");
});

test("a Graphic is skipped with a reason when it cannot be measured; other clips still move", async () => {
  const g = motionClip("Graphic", { graphic: true });
  const v = motionClip("Video");
  const { ppro } = host([g, v]);
  const result = await alignToFrame(ppro, "top", async () => { throw new Error("Move the playhead over it first."); });
  assert.equal(result.done, 1);
  assert.deepEqual(result.skipped, ['"Graphic": Move the playhead over it first.']);
  const nothing = await alignToFrame(ppro, "top", async () => null);
  assert.match(nothing.skipped[0], /draws nothing at the playhead/);
  const noHelper = await alignToFrame(ppro, "top");
  assert.match(noHelper.skipped[0], /needs its text measured/);
});

// --- Graphics with text layers: Align moves the text's own Position -----------------------------

// The live Graphic: its text layer at Position 0, 975 (Properties panel), drawn at x 11-429.
const TEXT_AT = [0, 975 / 1080];
const textPx = (t) => ({ x: t.value[0] * 1920, y: t.value[1] * 1080 });

test("Align left on a text Graphic moves the text layer's own Position, not the Graphic's Motion", async () => {
  const g = motionClip("Graphic", { graphic: true, texts: [TEXT_AT] });
  const { ppro, undoSteps } = host([g]);
  const result = await alignToFrame(ppro, "left", async () => TEXT_BOX);
  assert.deepEqual(result, { done: 1, skipped: [] });
  close(textPx(g.texts[0]).x, -11, "text x: the drawn left edge 11 moves to 0");
  close(textPx(g.texts[0]).y, 975, "text y untouched");
  assert.deepEqual(g.params[0].value, [0.5, 0.5], "Motion Position untouched");
  assert.deepEqual(undoSteps, ["CutDeck: Align left"]);
});

test("every text layer in the Graphic moves together", async () => {
  const g = motionClip("Graphic", { graphic: true, texts: [TEXT_AT, [0.25, 0.5]] });
  const { ppro } = host([g]);
  await alignToFrame(ppro, "top", async () => TEXT_BOX);
  close(textPx(g.texts[0]).y, 975 - 904, "first layer up by 904");
  close(textPx(g.texts[1]).y, 540 - 904, "second layer up by 904");
});

test("the shift is undone through Motion and Vector Motion scale", async () => {
  // Motion at 50% and Vector Motion at 200%: a 11 px shift on screen is 11 px in the text layer.
  const g = motionClip("Graphic", { graphic: true, texts: [TEXT_AT], scale: 50, vmScale: 200 });
  const { ppro } = host([g]);
  await alignToFrame(ppro, "left", async () => TEXT_BOX);
  close(textPx(g.texts[0]).x, -11, "x");
  const h = motionClip("Graphic", { graphic: true, texts: [TEXT_AT], scale: 50 });
  const second = host([h]);
  await alignToFrame(second.ppro, "left", async () => TEXT_BOX);
  close(textPx(h.texts[0]).x, -22, "Motion at 50% alone: 11 px on screen is 22 px in the layer");
});

test("a shape layer or a keyframed text Position moves the whole Graphic instead, leaving nothing behind", async () => {
  for (const extra of [{ shapeLayer: true }, { keyframedText: true }]) {
    const g = motionClip("Graphic", Object.assign({ graphic: true, texts: [TEXT_AT] }, extra));
    const { ppro } = host([g]);
    await alignToFrame(ppro, "left", async () => TEXT_BOX);
    assert.deepEqual(g.texts[0].value, TEXT_AT, "text layer untouched");
    close(g.params[0].value[0] * 1920, 960 - 11, "Motion moved instead");
  }
});

// --- Graphics with text layers: Anchor sets the text's own Anchor Point --------------------------

// Live 2026-09-24: text Position 215.1, 939.6 and Anchor Point 215.1, -35.4 (Properties panel),
// stored as [0.1120, 0.8700] and [0.1120, -0.0327]; text drawn at x 11-429, y 904-991.
const LIVE_TEXT = { texts: [[215.1 / 1920, 939.6 / 1080]], textAnchors: [[215.1 / 1920, -35.4 / 1080]] };
const pt = (param) => ({ x: param.value[0] * 1920, y: param.value[1] * 1080 });

test("Anchor centre then Align left still lands the text's left edge on the frame", async () => {
  const g = motionClip("Graphic", Object.assign({ graphic: true }, LIVE_TEXT));
  const { ppro } = host([g]);
  await setAnchor(ppro, "center", async () => TEXT_BOX);
  close(pt(g.texts[0]).x, 220, "text position at the box centre x");
  await alignToFrame(ppro, "left", async () => TEXT_BOX);
  close(pt(g.texts[0]).x, 220 - 11, "moved left by the box's 11 px");
});

test("readAlignTransform on a text Graphic reads the text layer transform, not Motion", async () => {
  const g = motionClip("Graphic", Object.assign({ graphic: true }, LIVE_TEXT));
  const { ppro } = host([g]);
  const seq = await (await ppro.Project.getActiveProject()).getActiveSequence();
  const state = await readAlignTransform(seq, ppro);
  assert.equal(state.available, true);
  assert.equal(state.clipName, "Graphic");
  // LIVE_TEXT: Position [215.1/1920, 939.6/1080], Anchor [215.1/1920, -35.4/1080]
  close(state.fields.position.x, 215.1, "text position x");
  close(state.fields.position.y, 939.6, "text position y");
  close(state.fields.anchor.x, 215.1, "text anchor x");
  close(state.fields.anchor.y, -35.4, "text anchor y");
  assert.equal(state.fields.scale.value, 100);
  assert.equal(state.fields.rotation.value, 0);
});

test("setField on a Graphic with shapeLayer falls back to writing Motion", async () => {
  const g = motionClip("Graphic", Object.assign({ graphic: true, shapeLayer: true }, LIVE_TEXT));
  const { ppro } = host([g]);
  await setField(ppro, "scale", "80");
  assert.equal(g.params[1].value, 80, "Motion scale updated");
  assert.equal(g.textScales[0].value, 100, "text layer scale left untouched");
});

test("consecutive alignments and anchor changes on a Graphic use cached bounds with zero re-measurement", async () => {
  const g = motionClip("Graphic", Object.assign({ graphic: true }, LIVE_TEXT));
  const { ppro } = host([g]);
  let measureCount = 0;
  const measure = async () => {
    measureCount++;
    return TEXT_BOX;
  };

  // First action: measures the clip once
  await alignToFrame(ppro, "left", measure);
  assert.equal(measureCount, 1, "measured on first align");
  // Box (11, 904 - 429, 991) shifted left by 11 px -> left lands at 0
  close(pt(g.texts[0]).x, 215.1 - 11, "aligned left");

  // Second action: Align right -> MUST USE CACHE, measureCount remains 1
  await alignToFrame(ppro, "right", measure);
  assert.equal(measureCount, 1, "did not re-measure for align right");
  // Frame width is 1920, text width is 418 (429 - 11) -> right lands at 1920, left at 1502
  // Position shifted from (215.1 - 11) by +1502 = 1706.1
  close(pt(g.texts[0]).x, 215.1 - 11 + 1502, "aligned right");

  // Third action: Anchor top-left -> MUST USE CACHE, measureCount remains 1
  await setAnchor(ppro, "top-left", measure);
  assert.equal(measureCount, 1, "did not re-measure for anchor change");

  // Fourth action: Align center -> MUST USE CACHE, measureCount remains 1
  await alignToFrame(ppro, "hcenter", measure);
  assert.equal(measureCount, 1, "did not re-measure for align center");

  // Changing scale via setField invalidates the cache for this clip
  await setField(ppro, "scale", "150");
  await alignToFrame(ppro, "left", measure);
  assert.equal(measureCount, 2, "re-measured after scale change");
});

test("bounds cache hits even when clip object reference changes if key (track:start) matches", async () => {
  const g1 = motionClip("Graphic", Object.assign({ graphic: true }, LIVE_TEXT));
  const g2 = motionClip("Graphic", Object.assign({ graphic: true }, LIVE_TEXT));
  g1.getTrackIndex = () => Promise.resolve(0);
  g1.getStartTime = () => Promise.resolve(fake.tickTime(100));
  g2.getTrackIndex = () => Promise.resolve(0);
  g2.getStartTime = () => Promise.resolve(fake.tickTime(100));

  let currentItem = g1;
  const { project } = fake.createProject();
  const seq = {
    name: "Seq",
    getSelection: () => Promise.resolve({ getTrackItems: () => Promise.resolve([currentItem]) }),
    getSettings: () => Promise.resolve({
      getVideoFrameRect: () => Promise.resolve({ width: 1920, height: 1080 }),
      getVideoPixelAspectRatio: () => Promise.resolve("1:1"),
    }),
  };
  project.getActiveSequence = () => Promise.resolve(seq);
  const ppro = {
    PointF: fake.PointF,
    Project: { getActiveProject: () => Promise.resolve(project) },
  };

  let measureCount = 0;
  const measure = async () => {
    measureCount++;
    return TEXT_BOX;
  };

  await alignToFrame(ppro, "left", measure);
  assert.equal(measureCount, 1);

  // Now selection returns g2 (different object instance, but same track and start time)
  g2.getComponentChain = g1.getComponentChain;
  currentItem = g2;
  await alignToFrame(ppro, "right", measure);
  assert.equal(measureCount, 1, "reused cached bounds via key even though object reference changed");
});

test("alignToFrame vcenter on odd-height text does not decrease Y on consecutive clicks", async () => {
  // Odd height: 505 - 384 = 121px. Center is 444.5. Frame height 1080 -> center 540.
  const LIVE_ODD_HEIGHT_BOX = { left: 520, top: 384, right: 1400, bottom: 505 };
  const g = motionClip("Graphic", { graphic: true, texts: [[0.5, 0.5]] });
  const { ppro } = host([g]);

  await alignToFrame(ppro, "vcenter", async () => LIVE_ODD_HEIGHT_BOX);
  const firstY = g.texts[0].value[1];

  // Second click: must be identical, not shifting by 0.5
  await alignToFrame(ppro, "vcenter", async () => LIVE_ODD_HEIGHT_BOX);
  const secondY = g.texts[0].value[1];

  assert.equal(secondY, firstY, "second vertical align click should not shift position");
});

test("consecutive align clicks when already aligned do not add undo steps (noop)", async () => {
  const UNCENTERED_BOX = { left: 100, top: 500, right: 300, bottom: 580 };
  const g = motionClip("Graphic", { graphic: true, texts: [[0.5, 0.5]] });
  const { ppro, undoSteps } = host([g]);

  await alignToFrame(ppro, "hcenter", async () => UNCENTERED_BOX);
  assert.equal(undoSteps.length, 1, "first click adds one undo step");

  await alignToFrame(ppro, "hcenter", async () => UNCENTERED_BOX);
  assert.equal(undoSteps.length, 1, "second click is a noop and creates no additional undo step");
});






// --- Phase 6: align to selection, distribute ----------------------------------------------------

// Rendered box of a scale-only 1280x720 clip in the 1920x1080 frame, from its written Position.
const box = (c) => {
  const w = (1280 * c.params[1].value) / 100;
  const h = (720 * c.params[1].value) / 100;
  const cx = c.params[0].value[0] * 1920;
  const cy = c.params[0].value[1] * 1080;
  return { left: cx - w / 2, right: cx + w / 2, top: cy - h / 2, bottom: cy + h / 2, cx, cy };
};
const at = (x, y = 0.5, scale = 50) => ({ position: [x / 1920, y], scale });

test("alignToSelection needs two clips and writes nothing with one", async () => {
  const a = motionClip("A", at(400));
  const { ppro, undoSteps } = host([a]);
  await assert.rejects(() => alignToSelection(ppro, "left"), /at least 2/);
  assert.deepEqual(undoSteps, []);
});

test("distribute h-centers spaces three clips' centres evenly, in one undo step", async () => {
  const [a, b, c] = [motionClip("A", at(300)), motionClip("B", at(500, 0.4)), motionClip("C", at(1500, 0.6))];
  const { ppro, undoSteps } = host([b, c, a]); // selection order must not matter
  const result = await distribute(ppro, "h-centers");
  assert.equal(result.done, 3);
  close(box(b).cx, (300 + 1500) / 2, "middle centre");
  close(box(a).cx, 300, "leftmost stays"); close(box(c).cx, 1500, "rightmost stays");
  close(box(b).cy, 0.4 * 1080, "y untouched");
  assert.deepEqual(undoSteps, ["CutDeck: Distribute h-centers"]);
});

test("distribute v-gaps makes the vertical gaps equal for clips of different heights", async () => {
  const cs = [motionClip("A", at(960, 0.2, 30)), motionClip("B", at(960, 0.35, 60)), motionClip("C", at(960, 0.9, 40))];
  const { ppro } = host(cs);
  await distribute(ppro, "v-gaps");
  const [a, b, c] = cs.map(box);
  close(b.top - a.bottom, c.top - b.bottom, "gap");
  close(a.top, 0.2 * 1080 - 0.5 * 720 * 0.3, "first stays");
});

test("distribute with to='frame' on single Graphic with 2 text layers distributes across frame", async () => {
  const g = motionClip("Graphic", {
    graphic: true,
    texts: [[0.2, 0.5], [0.8, 0.5]], // 384, 1536
    vectorMotion: { scale: 100, scaleWidth: 100, uniformScale: true, rotation: 0 },
  });
  const { ppro, undoSteps } = host([g]);

  const result = await distribute(ppro, "h-centers", null, "frame");
  assert.equal(result.done, 1);
  // 2 layers: target centers at 1920 / 3 = 640 and 2 * 1920 / 3 = 1280
  close(g.texts[0].value[0] * 1920, 640, "Layer 0 center at 640");
  close(g.texts[1].value[0] * 1920, 1280, "Layer 1 center at 1280");
  assert.deepEqual(undoSteps, ["CutDeck: Distribute h-centers across frame text layers"]);
});

test("setField on a multi-text Graphic preserves relative positions between text layers", async () => {
  const g = motionClip("Graphic", {
    graphic: true,
    texts: [[0.1, 0.5], [0.3, 0.5]],
    vectorMotion: { scale: 100, scaleWidth: 100, uniformScale: true, rotation: 0 },
  });
  const { ppro } = host([g]);

  const res = await setField(ppro, "position-x", "200");
  assert.equal(res.done, 1);

  close(g.texts[0].value[0] * 1920, 200, "Layer 0 moved to 200");
  close(g.texts[1].value[0] * 1920, 584, "Layer 1 moved by same delta (+8px) preserving spacing");
});

test("setAnchor on a multi-text Graphic falls back to Motion anchor and does not collapse text positions", async () => {
  const g = motionClip("Graphic", {
    graphic: true,
    texts: [[0.1, 0.2], [0.5, 0.8]],
    vectorMotion: { scale: 100, scaleWidth: 100, uniformScale: true, rotation: 0 },
  });
  const { ppro } = host([g]);

  const TEXT_BOX = { left: 100, top: 200, right: 900, bottom: 800 };
  const measure = async () => TEXT_BOX;

  await setAnchor(ppro, "top-left", measure);

  close(g.texts[0].value[0], 0.1, "Text 0 position preserved");
  close(g.texts[1].value[0], 0.5, "Text 1 position preserved");
  close(g.params[5].value[0] * 1920, 100, "Motion anchor X matches top-left");
  close(g.params[5].value[1] * 1080, 200, "Motion anchor Y matches top-left");
});

test("setField on multi-text Graphic scales proportionally and rotates with relative delta", async () => {
  const g = motionClip("Graphic", {
    graphic: true,
    texts: [[0.2, 0.5], [0.6, 0.5]],
    vectorMotion: { scale: 100, scaleWidth: 100, uniformScale: true, rotation: 0 },
  });
  // Initially Text 0 is 100%, Text 1 is set to 80% scale, 15° rotation
  g.textScales[1].value = 80;
  g.textRotations[1].value = 15;
  const { ppro } = host([g]);

  // Scale: 100 -> 150 (ratio = 1.5). Text 0 becomes 150, Text 1 becomes 80 * 1.5 = 120
  await setField(ppro, "scale", "150");
  assert.equal(g.textScales[0].value, 150, "Text 0 scale is 150");
  assert.equal(g.textScales[1].value, 120, "Text 1 scale proportionally scaled to 120");

  // Rotation: 0 -> 10 (delta = +10°). Text 0 becomes 10, Text 1 becomes 15 + 10 = 25
  await setField(ppro, "rotation", "10");
  assert.equal(g.textRotations[0].value, 10, "Text 0 rotation is 10");
  assert.equal(g.textRotations[1].value, 25, "Text 1 rotation relatively shifted to 25");
});

test("alignToSelection on a single Graphic with multiple text layers aligns text layers inside the graphic", async () => {
  const g = motionClip("Graphic", {
    graphic: true,
    texts: [[0.2, 0.3], [0.5, 0.6]], // Layer 0: x=384, y=324; Layer 1: x=960, y=648
    vectorMotion: { scale: 100, scaleWidth: 100, uniformScale: true, rotation: 0 },
  });
  const { ppro, undoSteps } = host([g]);

  // Align left: should align Layer 1's X to Layer 0's X (384 px = 0.2)
  const result = await alignToSelection(ppro, "left");
  assert.equal(result.done, 1);
  close(g.texts[0].value[0] * 1920, 384, "Layer 0 stays at 384");
  close(g.texts[1].value[0] * 1920, 384, "Layer 1 moved left to 384");
  assert.deepEqual(undoSteps, ["CutDeck: Align left text layers"]);

  // Align vcenter: should center their Y positions
  await alignToSelection(ppro, "vcenter");
  const expectedCenterY = (324 + 648) / 2; // 486
  close(g.texts[0].value[1] * 1080, expectedCenterY, "Layer 0 Y centered");
  close(g.texts[1].value[1] * 1080, expectedCenterY, "Layer 1 Y centered");
});

test("scrubbing properties updates host live during drag and commits on release", async () => {
  const a = motionClip("A", { scale: 100 });
  const { ppro, undoSteps } = host([a]);
  const ctl = { state: { busy: false }, act: async (fn) => fn(), render() {}, setStatus() {} };
  const feature = createAlignFeature({ ppro, ctl });

  // Intermediate slide steps MUST update host live for live action on Premiere monitor
  await feature.onSlideField("scale", "110");
  assert.equal(a.params[1].value, 110, "Host value updated live to 110 during drag");

  await feature.onSlideField("scale", "120");
  assert.equal(a.params[1].value, 120, "Host value updated live to 120 during drag");

  // Releasing the scrub commits the final value
  await feature.onCommitField("scale", "120");
  assert.equal(a.params[1].value, 120, "Final value committed to host");
  assert.ok(undoSteps.length >= 1, "Undo transactions executed");
  assert.equal(undoSteps[undoSteps.length - 1], "CutDeck: Set scale");
});


test("Slice 2: setAnchor on one clip performs at most 1 full read of sequence / items", async () => {
  const a = motionClip("A");
  let trackItemsReads = 0;
  let sequenceSettingsReads = 0;
  const { project, undoSteps } = fake.createProject();
  const seq = {
    name: "Seq",
    getSelection: () => Promise.resolve({
      getTrackItems: () => {
        trackItemsReads += 1;
        return Promise.resolve([a]);
      },
    }),
    getSettings: () => {
      sequenceSettingsReads += 1;
      return Promise.resolve({
        getVideoFrameRect: () => Promise.resolve({ width: 1920, height: 1080 }),
        getVideoPixelAspectRatio: () => Promise.resolve("1:1"),
      });
    },
  };
  project.getActiveSequence = () => Promise.resolve(seq);
  const ppro = {
    PointF: fake.PointF,
    Project: { getActiveProject: () => Promise.resolve(project) },
    Metadata: {
      getProjectColumnsMetadata: (pi) => Promise.resolve(JSON.stringify([
        { ColumnID: "Column.Intrinsic.VideoInfo", ColumnValue: a.source },
      ])),
    },
  };

  await setAnchor(ppro, "top-left");
  assert.equal(trackItemsReads, 1, "getTrackItems called exactly once via readSnapshot");
  assert.equal(sequenceSettingsReads, 1, "getSettings called exactly once via readSnapshot");
});

test("Slice 4 B1: readAlignTransform and setField on Graphic with shapeLayer target Motion, not text", async () => {
  const g = motionClip("GraphicWithShape", {
    graphic: true,
    texts: [[0.2, 0.3]],
    shapeLayer: true, // onlyText = false
    vectorMotion: { scale: 100, scaleWidth: 100, uniformScale: true, rotation: 0 },
  });
  const { ppro } = host([g]);

  const snap = await readSnapshot(ppro);
  const info = await readAlignTransform(snap, ppro);
  // Should report Motion values, not text values (Motion pos default is [0.5, 0.5])
  close(info.fields.position.x, 960, "Position X reads Motion (960)");
  close(info.fields.position.y, 540, "Position Y reads Motion (540)");

  // setField writes Motion
  await setField(ppro, "position-x", "500");
  close(g.params[0].value[0] * 1920, 500, "Motion position X was written");
  close(g.texts[0].value[0] * 1920, 384, "Text position was untouched (0.2 * 1920 = 384)");
});

test("Slice 4 B2: setField with layerTarget selects specific text layer or all", async () => {
  const g = motionClip("MultiTextGraphic", {
    graphic: true,
    texts: [[0.1, 0.2], [0.3, 0.4]],
    vectorMotion: { scale: 100, scaleWidth: 100, uniformScale: true, rotation: 0 },
  });
  const { ppro } = host([g]);

  // Target layer 1 independently
  await setField(ppro, "position-x", "800", { layerTarget: 1 });
  close(g.texts[0].value[0] * 1920, 192, "Layer 0 untouched (0.1 * 1920 = 192)");
  close(g.texts[1].value[0] * 1920, 800, "Layer 1 set to 800");

  // Target 'all' updates both in tandem
  await setField(ppro, "position-x", "300", { layerTarget: "all" });
  close(g.texts[0].value[0] * 1920, 300, "Layer 0 set to 300 (+108px)");
  close(g.texts[1].value[0] * 1920, 908, "Layer 1 shifted by +108px in tandem");
});

test("Slice 4 B4: unmeasured Graphic text with playhead outside clip returns needPlayheadOver flag", async () => {
  const g = motionClip("TextGraphic", {
    graphic: true,
    texts: [[0.2, 0.4]],
    vectorMotion: { scale: 100, scaleWidth: 100, uniformScale: true, rotation: 0 },
  });
  g.playheadOver = false;
  const { ppro } = host([g]);

  const snap = await readSnapshot(ppro);
  snap.clips[0].playheadOver = false;
  const info = await readAlignTransform(snap, ppro);
  assert.equal(info.needPlayheadOver, true);
  assert.equal(info.tooltip, "Move the playhead over it first to measure text bounds.");
});


// --- the other Effect Controls rows (Motion 2, 3, 6-10 and Opacity) -------------------------------

test("readAlignTransform reports every Effect Controls row, Scale Width locked while Uniform Scale is on", async () => {
  const a = motionClip("A", { scaleWidth: 80, antiFlicker: 0.25, crop: [10, 20, 30, 40], opacity: 65 });
  const { ppro } = host([a]);
  const { fields } = await readAlignTransform(null, ppro);
  assert.deepEqual(fields.uniformScale, { known: true, animated: false, value: true });
  assert.deepEqual(fields.scaleWidth, { known: true, animated: false, value: 80, locked: true });
  assert.equal(fields.antiFlicker.value, 0.25);
  assert.deepEqual([fields.cropLeft.value, fields.cropTop.value, fields.cropRight.value, fields.cropBottom.value], [10, 20, 30, 40]);
  assert.equal(fields.opacity.value, 65);

  const b = motionClip("B", { uniform: false, scaleWidth: 80 });
  const { fields: free } = await readAlignTransform(null, host([b]).ppro);
  assert.equal(free.scaleWidth.locked, undefined);
});

test("setField clamps to each param's range and reads Effect Controls' turns x degrees rotation", async () => {
  const a = motionClip("A");
  const { ppro } = host([a]);
  await setField(ppro, "opacity", "150");
  assert.equal(a.opacityParams[0].value, 100);
  await setField(ppro, "crop-bottom", "-5");
  assert.equal(a.params[10].value, 0);
  await setField(ppro, "anti-flicker", "2");
  assert.equal(a.params[6].value, 1);
  await setField(ppro, "rotation", "1x10.0°");
  assert.equal(a.params[4].value, 370);
  await setField(ppro, "rotation", "-1x-10");
  assert.equal(a.params[4].value, -370);
  await assert.rejects(setField(ppro, "uniform-scale", "maybe"), /not on or off/);
});

test("Opacity on a text Graphic goes to the clip's Opacity, not a text layer", async () => {
  const g = motionClip("G", { graphic: true, texts: [[0.3, 0.4]] });
  const { ppro } = host([g]);
  await setField(ppro, "opacity", "50");
  assert.equal(g.opacityParams[0].value, 50);
  assert.deepEqual(g.texts[0].value, [0.3, 0.4]);
});

// --- Reset: Effect Controls' per-row reset arrow ----------------------------------------------

const { resetField } = require("../uxp/cutdeck/transform/edit.js");
const { clearSnapshotCache } = require("../uxp/cutdeck/transform/snapshot.js");
const { clearBoundsCache } = require("../uxp/cutdeck/transform/frameBounds.js");

test("resetField on a text Graphic resets the text layer's own value; its Position is refused", async () => {
  const g = motionClip("Graphic", Object.assign({ graphic: true, scale: 88 }, LIVE_TEXT));
  const { ppro, undoSteps } = host([g]);
  await resetField(ppro, "anchor");
  assert.deepEqual(g.textAnchors[0].value, [0, 0], "text Anchor Point to [0,0]");
  assert.deepEqual(g.params[5].value, [0.5, 0.5], "Motion anchor untouched");
  g.textScales[0].value = 140;
  await resetField(ppro, "scale");
  assert.equal(g.textScales[0].value, 100);
  assert.equal(g.params[1].value, 88, "Motion Scale untouched");
  const refused = await resetField(ppro, "position");
  assert.equal(refused.done, 0);
  assert.match(refused.skipped[0], /no fixed default/);
  assert.deepEqual(undoSteps, ["CutDeck: Reset Anchor Point", "CutDeck: Reset Scale"]);
});

test("a text Graphic's Horizontal Scale and Uniform rows write its text layer", async () => {
  const g = motionClip("Graphic", Object.assign({ graphic: true, scaleWidth: 81 }, LIVE_TEXT));
  const { ppro } = host([g]);
  const view = await readAlignTransform(await ppro.Project.getActiveProject().then((p) => p.getActiveSequence()), ppro);
  assert.equal(view.layer, "text");
  assert.equal(view.fields.scaleWidth.value, 100, "the text's Horizontal Scale, not Motion's 81");
  await setField(ppro, "uniform-scale", "off");
  await setField(ppro, "scale-width", "120");
  const tp = (await g.getComponentChain()).getComponentAtIndex(3);
  assert.equal(tp.getParam(5).value, false);
  assert.equal(tp.getParam(4).value, 120);
  assert.equal(g.params[2].value, 81, "Motion Scale Width untouched");
});

// --- The cached text box follows every value that moves the text ------------------------------

test("a Motion change made outside CutDeck re-measures the text instead of using a stale box", async () => {
  clearBoundsCache();
  const g = motionClip("Graphic", Object.assign({ graphic: true }, LIVE_TEXT));
  const { ppro } = host([g]);
  let measures = 0;
  const measure = async () => { measures += 1; return TEXT_BOX; };
  await setAnchor(ppro, "top-left", measure);
  await setAnchor(ppro, "center", measure);
  assert.equal(measures, 1, "CutDeck's own anchor move keeps the box: no second measure");
  g.params[1].value = 88; // Effect Controls: Motion Scale 88
  clearSnapshotCache();
  await setAnchor(ppro, "center", measure);
  assert.equal(measures, 2, "Motion Scale changed: measured again");
  g.textAnchors[0].value = [0.05, -0.06]; // Effect Controls: text Anchor Point
  clearSnapshotCache();
  await alignToFrame(ppro, "left", measure);
  assert.equal(measures, 3, "text Anchor Point changed: measured again");
});

test("setField writes Blend Mode to Opacity param [2] only, resets it to Normal, and rounds a typed value", async () => {
  const a = motionClip("A");
  const { ppro, undoSteps } = host([a]);
  assert.equal((await readAlignTransform(null, ppro)).fields.blendMode.value, 0);
  await setField(ppro, "blend-mode", "10");
  assert.equal(a.opacityParams[2].value, 10);
  assert.equal(a.opacityParams[1].value, 18, "param [1] is never written");
  await setField(ppro, "blend-mode", "4.4");
  assert.equal(a.opacityParams[2].value, 4);
  await resetField(ppro, "blend-mode");
  assert.equal(a.opacityParams[2].value, 0);
  assert.equal(undoSteps.length, 3);
});

// --- one text layer of several: measured on its own, with the other text layers hidden --------

// A fake frame measure for a two-layer Graphic: what is drawn is every text layer whose own
// Opacity is above 0 (the real measure diffs the saved frames), so it shows which layers were
// hidden while it ran.
const LAYER_BOXES = [{ left: 100, top: 200, right: 500, bottom: 300 }, { left: 900, top: 600, right: 1300, bottom: 700 }];
function layerMeasure(g, seen = []) {
  return async () => {
    const visible = g.textOpacities.map((o, i) => (o.value > 0 ? i : -1)).filter((i) => i >= 0);
    seen.push(visible);
    return geometry.unionBounds(visible.map((i) => LAYER_BOXES[i]));
  };
}

test("a measured text layer is cached under its own key: a second align on it does not measure", async () => {
  clearBoundsCache();
  const g = motionClip("Graphic", { graphic: true, texts: [[0.1, 0.25], [0.6, 0.6]] });
  g.getStartTime = () => Promise.resolve({ ticks: "0" });
  g.getTrackIndex = () => Promise.resolve(1);
  const { ppro } = host([g]);
  const seen = [];
  await alignToFrame(ppro, "left", layerMeasure(g, seen), { layerTarget: 1 });
  await alignToFrame(ppro, "top", layerMeasure(g, seen), { layerTarget: 1 });
  assert.equal(seen.length, 1, "Text 2's box carried along after CutDeck's own move");
  close(textPx(g.texts[1]).y, 0.6 * 1080 - 600, "Text 2 top edge 600 moved to 0");
  await alignToFrame(ppro, "left", layerMeasure(g, seen), { layerTarget: 0 });
  assert.deepEqual(seen[1], [0], "Text 1 has its own box, measured with Text 2 hidden");
});

test("Anchor top-left on Text 2 sets only its own Anchor Point, on its own box, and it stays put", async () => {
  clearBoundsCache();
  const g = motionClip("Graphic", { graphic: true, texts: [[0.1, 0.25], [0.6, 0.6]] });
  const { ppro } = host([g]);
  await setAnchor(ppro, "top-left", layerMeasure(g), { layerTarget: 1 });
  close(pt(g.textAnchors[1]).x, 900 - 0.6 * 1920, "text 2 anchor x (box corner, in the layer)");
  close(pt(g.textAnchors[1]).y, 600 - 0.6 * 1080, "text 2 anchor y");
  close(pt(g.texts[1]).x, 900, "text 2 position x on the corner"); close(pt(g.texts[1]).y, 600, "text 2 position y");
  assert.deepEqual(g.textAnchors[0].value, [0, 0], "Text 1 anchor untouched");
  assert.deepEqual(g.params[5].value, [0.5, 0.5], "Motion Anchor untouched");
});

test("distribute across the frame inside one Graphic spaces the text layers' measured boxes", async () => {
  clearBoundsCache();
  const g = motionClip("Graphic", { graphic: true, texts: [[0.1, 0.25], [0.6, 0.6]] });
  const { ppro } = host([g]);
  await distribute(ppro, "h-gaps", layerMeasure(g), "frame");
  // Widths 400 + 400 in 1920: three gaps of 373.33. Text 1 left 100 -> 373.33, Text 2 left 900 -> 1146.67.
  close(textPx(g.texts[0]).x, 0.1 * 1920 + (1120 / 3 - 100), "Text 1");
  close(textPx(g.texts[1]).x, 0.6 * 1920 + (1120 / 3 * 2 + 400 - 900), "Text 2");
});

test("a keyframed Opacity on another text layer is refused with a reason, nothing written", async () => {
  clearBoundsCache();
  const g = motionClip("Graphic", { graphic: true, texts: [[0.1, 0.25], [0.6, 0.6]], keyframedTextOpacity: true });
  const { ppro, undoSteps } = host([g]);
  const result = await alignToFrame(ppro, "left", layerMeasure(g), { layerTarget: 1 });
  assert.equal(result.done, 0);
  assert.match(result.skipped[0], /can't hide its other text layers/);
  assert.deepEqual(undoSteps, []);
});

// --- Anchor snaps to Premiere's blue text box (the box its Properties panel aligns by) ---------
//
// `textBoxes` gives each text layer's box and predicted letters (ink) in the layer's own space
// (the helper's text_box rpc, from the saved project and the font). The prediction is trusted
// only when its letters land where the frame measure saw them; otherwise the anchor goes on the
// measured letters as before, with a note saying why. Live numbers, EP35 `Editing`, 2026-10-19:
// Premiere's own Align buttons put Text 2's box at x 0..1149.271, y -177.535..61.081 and Text 1's
// at 0..782.11, -120.817..41.567 (Scale 105).
const T2 = { box: { left: 0, right: 1149.271, top: -177.535, bottom: 61.081 },
  ink: { left: 11.2, right: 1140, top: -136.1, bottom: 40.6 } };
const T1 = { box: { left: 0, right: 782.11, top: -120.817, bottom: 41.567 },
  ink: { left: 7.6, right: 780, top: -77.5, bottom: 23.2 } };
// Where a layer's letters are drawn on screen: Position + Scale · (p − Anchor), Motion default.
const drawnAt = (ink, pos, anchor, s = 1) => ({
  left: Math.round(pos.x + s * (ink.left - anchor.x)), right: Math.round(pos.x + s * (ink.right - anchor.x)),
  top: Math.round(pos.y + s * (ink.top - anchor.y)), bottom: Math.round(pos.y + s * (ink.bottom - anchor.y)),
});
const norm = (p) => [p.x / 1920, p.y / 1080];

test("the box corner is found through the text layer's own Scale (Text 1 at 105%)", async () => {
  clearBoundsCache();
  const pos = { x: 645, y: 521 };
  const anchor = { x: 6.381, y: -78.857 };
  for (const [target, want] of [["top-left", [0, -120.817]], ["bottom-right", [782.11, 41.567]], ["center", [391.055, -39.625]]]) {
    const g = motionClip("Graphic", { graphic: true, texts: [norm(pos)], textAnchors: [norm(anchor)], textScaleValues: [105] });
    const { ppro } = host([g]);
    await setAnchor(ppro, target, async () => drawnAt(T1.ink, pos, anchor, 1.05), { textBoxes: async () => [T1] });
    close(pt(g.textAnchors[0]).x, want[0], `${target} anchor x`);
    close(pt(g.textAnchors[0]).y, want[1], `${target} anchor y`);
    close(pt(g.texts[0]).x, 645 + 1.05 * (want[0] - anchor.x), `${target} position x`);
    close(pt(g.texts[0]).y, 521 + 1.05 * (want[1] - anchor.y), `${target} position y`);
  }
});

test("no box (a reason from the helper, or the helper failing) keeps the letters' corner and says why", async () => {
  for (const textBoxes of [async () => [{ reason: "the text is centre aligned" }], async () => { throw new Error("helper down"); }]) {
    clearBoundsCache();
    const pos = { x: -10.333, y: 352.577 };
    const g = motionClip("Graphic", { graphic: true, texts: [norm(pos)] });
    const { ppro } = host([g]);
    const drawn = drawnAt(T2.ink, pos, { x: 0, y: 0 });
    const result = await setAnchor(ppro, "top-left", async () => drawn, { textBoxes });
    assert.equal(result.done, 1);
    assert.match(result.notes[0], /centre aligned|helper down/);
    close(pt(g.texts[0]).x, drawn.left, "letters' corner x");
  }
});

// --- Align by Premiere's blue text box (the box its own Properties > Align uses) ---------------
//
// Same trusted box as the anchor: Align left / top on Text 2 puts its box edge on the frame
// edge, so the text Position is what Premiere's native Align gives (x 0, y 177.535), not the
// letters' edge (x -11.333 here).

test("Align left / top on a text Graphic (to frame, and as group) moves its blue box to the frame edge", async () => {
  for (const run of [alignToFrame, alignToFrameAsGroup]) {
    for (const [edge, axis, want] of [["left", "x", 0], ["top", "y", 177.535]]) {
      clearBoundsCache();
      const pos = { x: -10.333, y: 352.577 };
      const g = motionClip("Graphic", { graphic: true, texts: [norm(pos)] });
      const { ppro } = host([g]);
      const result = await run(ppro, edge, async () => drawnAt(T2.ink, pos, { x: 0, y: 0 }), { textBoxes: async () => [T2] });
      assert.deepEqual(result, { done: 1, skipped: [] }, `${run.name} ${edge}`);
      close(pt(g.texts[0])[axis], want, `${run.name} ${edge}: text Position ${axis}`);
    }
  }
});

test("Align by the box keeps the bounds cache true: a second align re-uses it and still trusts the box", async () => {
  clearBoundsCache();
  const pos = { x: -10.333, y: 352.577 };
  const g = motionClip("Graphic", { graphic: true, texts: [norm(pos)] });
  const { ppro } = host([g]);
  let measured = 0;
  const measure = async () => { measured += 1; return drawnAt(T2.ink, pos, { x: 0, y: 0 }); };
  const textBoxes = async () => [T2];
  assert.deepEqual(await alignToFrame(ppro, "left", measure, { textBoxes }), { done: 1, skipped: [] });
  assert.deepEqual(await alignToFrame(ppro, "top", measure, { textBoxes }), { done: 1, skipped: [] });
  assert.equal(measured, 1, "the second align used the shifted cache");
  close(pt(g.texts[0]).x, 0, "left by the box");
  close(pt(g.texts[0]).y, 177.535, "top by the box");
});

test("Align with a stale save falls back to the letters, with a note", async () => {
  clearBoundsCache();
  const pos = { x: -10.333, y: 352.577 };
  const g = motionClip("Graphic", { graphic: true, texts: [norm(pos)] });
  const { ppro } = host([g]);
  const drawn = drawnAt(T2.ink, pos, { x: 0, y: 0 });
  const stale = { box: T2.box, ink: Object.assign({}, T2.ink, { right: T2.ink.right + 20 }) };
  const result = await alignToFrame(ppro, "left", async () => drawn, { textBoxes: async () => [stale] });
  assert.equal(result.done, 1);
  assert.match(result.notes[0], /letters/);
  assert.match(result.notes[0], /[Ss]ave the project/);
  close(pt(g.texts[0]).x, pos.x - drawn.left, "the letters' left edge on x = 0");
});

test("Align top to selection lines up two text Graphics' blue boxes", async () => {
  clearBoundsCache();
  const pA = { x: -10.333, y: 352.577 };
  const pB = { x: 645, y: 521 };
  const a = motionClip("A", { graphic: true, texts: [norm(pA)] });
  const b = motionClip("B", { graphic: true, texts: [norm(pB)] });
  const { ppro } = host([a, b]);
  const measure = async ({ item }) => (item === a ? drawnAt(T2.ink, pA, { x: 0, y: 0 }) : drawnAt(T1.ink, pB, { x: 0, y: 0 }));
  const result = await alignToSelection(ppro, "top", measure, { textBoxes: async ({ clip }) => (clip.item === a ? [T2] : [T1]) });
  assert.deepEqual(result, { done: 2, skipped: [] });
  close(pt(a.texts[0]).y, pA.y, "A's box is the top one");
  close(pt(b.texts[0]).y, pA.y + T2.box.top - T1.box.top, "B's box top on A's box top");
});

test("Align left to selection inside one Graphic lines up each text layer's blue box", async () => {
  clearBoundsCache();
  const p1 = { x: 645, y: 521 };
  const p2 = { x: -10.333, y: 352.577 };
  const g = motionClip("Graphic", { graphic: true, texts: [norm(p1), norm(p2)] });
  const { ppro } = host([g]);
  const measure = async () => {
    const visible = g.textOpacities.map((o, i) => (o.value > 0 ? i : -1)).filter((i) => i >= 0);
    return geometry.unionBounds(visible.map((i) => (i === 0 ? drawnAt(T1.ink, p1, { x: 0, y: 0 }) : drawnAt(T2.ink, p2, { x: 0, y: 0 }))));
  };
  const result = await alignToSelection(ppro, "left", measure, { textBoxes: async () => [T1, T2] });
  assert.deepEqual(result, { done: 1, skipped: [] });
  close(pt(g.texts[0]).x, p2.x, "Text 1's box left on Text 2's box left");
  close(pt(g.texts[1]).x, p2.x, "Text 2 already leftmost");
});

test("a block reset through the real controller resets every row it names, not just the first", async () => {
  const { createController } = require("../uxp/cutdeck/features/controller.js");
  const a = motionClip("A", { position: [0.1, 0.9], scale: 40, rotation: 33 });
  const { ppro, undoSteps } = host([a]);
  const ctl = createController({ render() {}, initialState: { sequence: null, transform: null } });
  const feature = createAlignFeature({ ppro, ctl });
  await feature.onResetField(["position", "scale", "rotation"]);
  assert.deepEqual(a.params[0].value, [0.5, 0.5]);
  assert.equal(a.params[1].value, 100);
  assert.equal(a.params[4].value, 0);
  assert.deepEqual(undoSteps, ["CutDeck: Reset Position", "CutDeck: Reset Scale", "CutDeck: Reset Rotation"]);
  assert.equal(ctl.state.status.level, "ready");
});
