/* What the active sequence's tracks give back for transitions (coverage Round 3, P1).
   Members, each a line of reference/adobe/api/premierepro.txt: Project.getActiveProject /
   getActiveSequence (:496-497), Sequence.get{Video,Audio}Track(Count) (:592-608),
   Constants.TrackItemType (:301, value not in the typings: probed here),
   VideoClipTrackItem.TRACKITEMTYPE_* (:765), {Video,Audio}Track.getTrackItems (:780, :85), and the
   VideoClipTrackItem getters (:744-757). Read only; every call is recorded, never thrown. */
const { attempt } = require("./capabilityProbe.js");

const GETTERS = ["getName", "getMatchName", "getType", "getStartTime", "getEndTime", "getDuration", "getInPoint", "getOutPoint", "getIsSelected", "getTrackIndex"];
const show = (v) => (v && typeof v === "object" && v.ticks !== undefined ? `ticks ${v.ticks}` : v);

async function probeTransitionItems(ppro) {
  const project = await ppro.Project.getActiveProject();
  const seq = await project.getActiveSequence();
  const types = { constants: {}, statics: {} };
  for (const k of ["EMPTY", "CLIP", "TRANSITION", "PREVIEW", "FEEDBACK"]) types.constants[k] = String(ppro.Constants.TrackItemType[k]);
  for (const k of ["TRACKITEMTYPE_CLIP", "TRACKITEMTYPE_TRANSITION", "TRACKITEMTYPE_EMPTY"]) types.statics[k] = String(ppro.VideoClipTrackItem[k]);
  const candidates = [["Constants.TRANSITION", ppro.Constants.TrackItemType.TRANSITION], ["static TRANSITION", ppro.VideoClipTrackItem.TRACKITEMTYPE_TRANSITION], ["number 2", 2], ["number 1", 1]];
  const tracks = [];
  for (const [kind, count, get] of [["V", await seq.getVideoTrackCount(), (i) => seq.getVideoTrack(i)], ["A", await seq.getAudioTrackCount(), (i) => seq.getAudioTrack(i)]]) {
    for (let t = 0; t < count; t++) {
      const track = await get(t);
      const byType = {};
      for (const [label, type] of candidates) {
        const got = await attempt(label, () => track.getTrackItems(type, false));
        if (!got.ok) { byType[label] = { error: got.error }; continue; }
        const list = got.value || [];
        const entry = { length: list.length, nulls: list.filter((x) => x == null).length, items: [] };
        for (const item of list.filter((x) => x != null).slice(0, 3)) {
          const read = {};
          for (const g of GETTERS) {
            const r = await attempt(g, () => item[g]());
            read[g] = r.ok ? show(r.value) : `ERR ${r.error}`;
          }
          const chain = await attempt("getComponentChain", () => item.getComponentChain());
          read.chain = chain.ok ? (chain.value ? `${chain.value.getComponentCount()} components` : "null") : `ERR ${chain.error}`;
          entry.items.push(read);
        }
        byType[label] = entry;
      }
      tracks.push({ track: `${kind}${t + 1}`, byType });
    }
  }
  return { sequence: seq.name, types, tracks };
}

const formatTransitionItemsReport = (r) => JSON.stringify(r, null, 1);

module.exports = { probeTransitionItems, formatTransitionItemsReport };
