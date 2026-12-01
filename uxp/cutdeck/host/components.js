// Shared low-level Premiere component-chain access and keyframe value unwrap.
// Moved to host/components.js as part of Move 5 (issue #53, docs/archive/arch-design-cutdeck-panel.md).

// Every plain video clip and Adjustment Layer carries these fixed effects in Premiere's own
// Effect Controls panel — never something a user added. Matched by display name because this
// build's real matchNames were not confirmed when effects.js was written (Adobe's own sample
// only shows a NEW effect landing at chain index 2 on a plain clip, which implies but does not
// document two fixed entries before it). Run the "Check Effect Chain" probe (capabilityProbe.js)
// against a plain, effect-free Adjustment Layer to get the real matchNames for this build, then
// prefer matching on matchName here instead — it's stable across UI language, display name isn't.
const FIXED_EFFECT_DISPLAY_NAMES = new Set(["motion", "opacity", "time remapping"]);

function isFixedComponent(displayName) {
  return FIXED_EFFECT_DISPLAY_NAMES.has(String(displayName || "").trim().toLowerCase());
}

// Confirmed at runtime (transform-panel-plan.md Part 1 item 3, and independently by
// effects.js's capture path): a resolved Keyframe's `.value` is itself a generic
// `{value: <actual>}` holder for every param type (PointF, boolean, number) — logged output was
// `{"value": {"value": [0.5, 0.5]}}` instead of the raw `[0.5, 0.5]`. This is documented in
// Adobe's own types (`Keyframe.value: { value: ... }`), so the unwrap is a contract, not a guess.
function unwrapKeyframeValue(keyframe) {
  if (keyframe === null || keyframe === undefined) return null;
  // A colour param's getStartValue() resolves to a bare Color (premierepro-27.0.0.d.ts:1122, the
  // getStartValue union), not a {value} holder: read it as [red, green, blue, alpha], each 0-1.
  if (["red", "green", "blue", "alpha"].every((k) => typeof keyframe[k] === "number")) {
    return [keyframe.red, keyframe.green, keyframe.blue, keyframe.alpha];
  }
  const raw = keyframe.value !== undefined ? keyframe.value : null;
  return (raw && typeof raw === "object" && !Array.isArray(raw) && "value" in raw) ? raw.value : raw;
}

/* Point params (Anchor Point, Position) take only a real PointF in createKeyframe: a plain
   [x, y] array throws "Illegal Parameter type" (PREMIERE_FACTS "createKeyframe(value) for point
   params"; UXPLogs, 2026-09-23: every Anchor Point / Position in every applied preset). A
   two-number array or an {x, y} becomes a PointF (premierepro.txt PointF); every other value
   passes through unchanged. */
function toParamValue(ppro, value) {
  const isPair = Array.isArray(value) && value.length === 2 && value.every((n) => typeof n === "number");
  const isXY = value && typeof value === "object" && !Array.isArray(value)
    && typeof value.x === "number" && typeof value.y === "number";
  if ((isPair || isXY) && ppro && typeof ppro.PointF === "function") {
    return isPair ? new ppro.PointF(value[0], value[1]) : new ppro.PointF(value.x, value.y);
  }
  // Four numbers are a colour: new ppro.Color(red, green, blue, alpha), each 0-1
  // (premierepro-27.0.0.d.ts:1108-1118; docs/ppro-reference/classes/color.md).
  const isRgba = Array.isArray(value) && value.length === 4 && value.every((n) => typeof n === "number");
  if (isRgba && ppro && typeof ppro.Color === "function") return new ppro.Color(value[0], value[1], value[2], value[3]);
  return value;
}

module.exports = {
  FIXED_EFFECT_DISPLAY_NAMES,
  isFixedComponent,
  unwrapKeyframeValue,
  toParamValue,
};
