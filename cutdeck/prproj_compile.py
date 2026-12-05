"""prproj_compile.py — offline .prproj sequence compiler for ``import_sequences``.

Compiles a declarative sequence spec (compatible with ``hks_assemble.py``'s ``build_sequence``
item layout, plus ``like``, ``disabled``, ``motion``, and ``effects``) onto a seed sequence
of an existing ``.prproj`` file, preserving Adobe's undocumented XML boilerplate byte-for-byte.

    python -m cutdeck.prproj_compile SRC.prproj DST.prproj --spec spec.json
        [--seed-sequence NAME] [--name NEW_NAME] [--verify]
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import ntpath
import re
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from cutdeck._native_core import get_core
from cutdeck.prproj_donor import _MOTION, _NUMERIC, _object_text, _replace_once, _video_clip
from cutdeck.prproj_reader import PPRO_TICKS_PER_SECOND, _LazyObjects, _LazyRoot, _Objects, read_project

_POINT = {"position", "anchor"}
_MOTION_PARAMS = _NUMERIC | _POINT | {"uniform"}
_DEFAULT_MOTION_VALUES = {
    "position": [0.5, 0.5],
    "scale": 100.0,
    "scale_width": 100.0,
    "uniform": True,
    "rotation": 0.0,
    "anchor": [0.5, 0.5],
    "crop_left": 0.0,
    "crop_top": 0.0,
    "crop_right": 0.0,
    "crop_bottom": 0.0,
}
_LINK_CLASS_ID = "149d4ea5-a7d4-4b34-9bb7-16d783904bf2"
_TOL = 1e-4


def _norm_path(path: str) -> str:
    return ntpath.normcase(ntpath.normpath(path.replace("/", "\\")))


def _parse_ticks(value, what: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{what} must be a non-negative integer number of ticks")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    raise ValueError(f"{what} must be a non-negative integer number of ticks, got {value!r}")


_OBJ_HEAD_RE = re.compile(r'<([A-Za-z_][\w.-]*)\s+(ObjectID|ObjectUID)="([^"]+)"')
_DUPLICATE_SPAN = (-1, -1)


def _find_element_end(xml: str, tag: str, head_end: int) -> int:
    gt = xml.find(">", head_end)
    if gt == -1:
        raise ValueError(f"unterminated <{tag}> element")
    if xml[gt - 1] == "/":
        return gt + 1
    open_prefix = f"<{tag}"
    close_tag = f"</{tag}>"
    c = xml.find(close_tag, gt + 1)
    if c == -1:
        raise ValueError(f"missing closing {close_tag}")
    if xml.find(open_prefix, gt + 1, c) == -1:
        return c + len(close_tag)
    depth = 1
    pos = gt + 1
    while depth > 0:
        o = xml.find(open_prefix, pos)
        c = xml.find(close_tag, pos)
        if c == -1:
            raise ValueError(f"missing closing {close_tag}")
        if o != -1 and o < c:
            nxt = xml[o + len(open_prefix):o + len(open_prefix) + 1]
            if nxt in (" ", "\t", "\r", "\n", "/", ">"):
                gt2 = xml.find(">", o + len(open_prefix))
                if gt2 == -1:
                    raise ValueError(f"unterminated <{tag}> element")
                if xml[gt2 - 1] != "/":
                    depth += 1
                pos = gt2 + 1
            else:
                pos = o + len(open_prefix)
        else:
            depth -= 1
            pos = c + len(close_tag)
    return pos


def _index_object_spans(
    xml: str,
) -> tuple[dict[tuple[str, str], tuple[int, int]], dict[tuple[str, str], tuple[int, int]]]:
    """Single-pass index of top-level XML objects keyed by (tag, ObjectID) and (tag, ObjectUID)."""
    oid_spans: dict[tuple[str, str], tuple[int, int]] = {}
    uid_spans: dict[tuple[str, str], tuple[int, int]] = {}
    cursor = 0
    for m in _OBJ_HEAD_RE.finditer(xml):
        start = m.start()
        if start < cursor:
            continue
        tag, attr, key = m.group(1), m.group(2), m.group(3)
        end = _find_element_end(xml, tag, m.end())
        cursor = end
        target = oid_spans if attr == "ObjectID" else uid_spans
        k = (tag, key)
        target[k] = _DUPLICATE_SPAN if k in target else (start, end)
    return oid_spans, uid_spans


def _uid_object_text(xml: str, el: ET.Element) -> str:
    """The raw text of a top-level object keyed by ``ObjectUID``."""
    tag, uid = el.tag, el.get("ObjectUID")
    if not uid:
        raise ValueError(f"<{tag}> has no ObjectUID")
    found = re.findall(rf'<{tag} ObjectUID="{re.escape(uid)}"(?:[^>]*/>|[^>]*>[\s\S]*?</{tag}>)', xml)
    if len(found) != 1:
        raise ValueError(f"expected one <{tag} ObjectUID={uid}>, found {len(found)}")
    return found[0]


def _format_motion_value(param: str, value) -> str:
    if param in _POINT:
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError(f"Motion {param} must be [x, y], got {value!r}")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
            raise ValueError(f"Motion {param} coordinates must be finite numbers, got {value!r}")
        return f"{float(value[0])!r}:{float(value[1])!r}"
    if param == "uniform":
        if not isinstance(value, bool):
            raise ValueError(f"Motion uniform must be bool, got {value!r}")
        return "true" if value else "false"
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Motion {param} must be a finite number, got {value!r}")
    return repr(float(value))


def _volume_level_param(objs: _Objects, chain: ET.Element | None) -> ET.Element | None:
    """The clip Volume ``Level`` param of an audio chain (golden keys-increase-clip-volume:
    ``AudioFilterComponent`` with ``FilterMatchName`` ``Internal Volume …``, param ``Level``, linear)."""
    for comp_ref in chain.findall("ComponentChain/Components/Component") if chain is not None else []:
        comp = objs.ref(comp_ref)
        if comp is None or not (comp.findtext("FilterMatchName") or "").startswith("Internal Volume"):
            continue
        for p in comp.findall("AudioComponent/Component/Params/Param"):
            param = objs.ref(p)
            if param is not None and param.findtext("Name") == "Level":
                return param
    return None


def _patch_start_keyframe(param_xml: str, old_start: str, formatted: str) -> str:
    fields = old_start.split(",")
    fields[1] = formatted
    return _replace_once(
        param_xml,
        f"<StartKeyframe>{old_start}</StartKeyframe>",
        f"<StartKeyframe>{','.join(fields)}</StartKeyframe>",
        "StartKeyframe",
    )


def _set_clip_points(clip_xml: str, in_ticks: int, out_ticks: int) -> str:
    if re.search(r"<InPoint>\d+</InPoint>", clip_xml):
        clip_xml = re.sub(r"<InPoint>\d+</InPoint>", f"<InPoint>{in_ticks}</InPoint>", clip_xml, count=1)
    else:
        clip_xml = _replace_once(clip_xml, "<ClipID>", f"<InPoint>{in_ticks}</InPoint>\n\t\t\t<ClipID>", "ClipID anchor")
    if re.search(r"<OutPoint>\d+</OutPoint>", clip_xml):
        clip_xml = re.sub(r"<OutPoint>\d+</OutPoint>", f"<OutPoint>{out_ticks}</OutPoint>", clip_xml, count=1)
    else:
        clip_xml = _replace_once(clip_xml, "<InPoint>", f"<OutPoint>{out_ticks}</OutPoint>\n\t\t\t<InPoint>", "InPoint anchor")
    return re.sub(
        r"<ClipID>[0-9a-fA-F-]+</ClipID>",
        f"<ClipID>{uuid.uuid4()}</ClipID>",
        clip_xml,
        count=1,
    )


def _set_track_item_timing(item_xml: str, node_id: str, at_ticks: int, end_ticks: int, disabled: bool) -> str:
    # Replace TrackItem/Node/ID (numeric) without touching AudioClipTrackItem's top-level UUID <ID>.
    item_xml = re.sub(
        r"(<TrackItem\b[\s\S]*?<Node\b[\s\S]*?<ID>)\d+(</ID>)",
        rf"\g<1>{node_id}\g<2>",
        item_xml,
        count=1,
    )
    # Normalize <Start>: Premiere omits <Start> when at_ticks == 0.
    item_xml = re.sub(r"\n?\s*<Start>\d+</Start>", "", item_xml, count=1)
    if at_ticks > 0:
        item_xml = re.sub(r"(\s*<End>)", f"\n\t\t\t\t<Start>{at_ticks}</Start>\\1", item_xml, count=1)
    item_xml = re.sub(r"<End>\d+</End>", f"<End>{end_ticks}</End>", item_xml, count=1)
    # Normalize <IsMuted> inside ClipTrackItem.
    item_xml = re.sub(r"\n?\s*<IsMuted>(?:true|false)</IsMuted>", "", item_xml, count=1)
    if disabled:
        item_xml = _replace_once(
            item_xml,
            "</ClipTrackItem>",
            "\t<IsMuted>true</IsMuted>\n\t\t</ClipTrackItem>",
            "</ClipTrackItem>",
        )
    # AudioClipTrackItem carries its own GUID <ID>.
    return re.sub(
        r"(<ID>)[0-9a-fA-F]{8}-[0-9a-fA-F-]+(</ID>)",
        rf"\g<1>{uuid.uuid4()}\g<2>",
        item_xml,
        count=1,
    )


def _collect_subgraph(objs: _Objects, root_el: ET.Element, what: str) -> list[ET.Element]:
    """Return ``root_el`` and all ``ObjectID``-reachable descendants, refusing ``ObjectURef``."""
    order, seen, todo = [], set(), [root_el]
    while todo:
        el = todo.pop()
        oid = el.get("ObjectID")
        if oid is None:
            raise ValueError(f"{what} reaches <{el.tag}> without ObjectID")
        if oid in seen:
            continue
        seen.add(oid)
        order.append(el)
        for d in el.iter():
            if d.get("ObjectURef"):
                raise ValueError(f"{what} reaches an object by GUID; only ObjectID objects can be copied")
            ref = d.get("ObjectRef")
            if ref:
                target = objs.by_id.get(ref)
                if target is None:
                    raise ValueError(f"{what} has dangling ObjectRef={ref}")
                todo.append(target)
    return order


def _index_prototypes(root: ET.Element, objs: _Objects) -> tuple[dict[tuple[str, str], ET.Element], dict[tuple[str, str], list[str]]]:
    """Index existing timeline VideoClipTrackItem and AudioClipTrackItem prototypes by media path."""
    by_path: dict[tuple[str, str], ET.Element] = {}
    basenames: dict[tuple[str, str], list[str]] = {}
    for kind, tag in (("v", "VideoClipTrackItem"), ("a", "AudioClipTrackItem")):
        for item in root.findall(tag):
            sub = objs.ref(item.find("ClipTrackItem/SubClip"))
            clip = objs.ref(sub.find("Clip")) if sub is not None else None
            src = objs.ref(clip.find("Clip/Source")) if clip is not None else None
            media = objs.ref(src.find("MediaSource/Media")) if src is not None else None
            if media is None:
                continue
            raw_path = media.findtext("ActualMediaFilePath") or media.findtext("FilePath")
            if not raw_path:
                continue
            norm = _norm_path(raw_path)
            if (kind, norm) not in by_path:
                by_path[(kind, norm)] = item
                base = ntpath.basename(norm)
                paths = basenames.setdefault((kind, base), [])
                if norm not in paths:
                    paths.append(norm)
    return by_path, basenames


@dataclass
class _Compiler:
    xml: str
    root: ET.Element
    objs: _Objects
    next_oid: int
    next_node_id: int
    proto_by_path: dict[tuple[str, str], ET.Element]
    proto_basenames: dict[tuple[str, str], list[str]]
    oid_spans: dict[tuple[str, str], tuple[int, int]] = field(default_factory=dict)
    uid_spans: dict[tuple[str, str], tuple[int, int]] = field(default_factory=dict)
    appended: list[str] = field(default_factory=list)
    _default_motion_comp: ET.Element | None = None
    _checked_default_motion: bool = False
    _doc: object | None = None

    @classmethod
    def _from_doc(cls, doc, *, index_prototypes: bool = True) -> _Compiler:
        root = _LazyRoot(doc)
        objs = _LazyObjects(doc)
        next_oid = doc.max_oid + 1
        next_node_id = doc.max_node_id + 1
        by_path, basenames = _index_prototypes(root, objs) if index_prototypes else ({}, {})
        return cls(doc.xml, root, objs, next_oid, next_node_id, by_path, basenames, _doc=doc)

    @classmethod
    def from_path(cls, path: str | Path, *, index_prototypes: bool = True) -> _Compiler:
        core = get_core()
        if core is not None:
            return cls._from_doc(core.PrprojDoc.open(str(path)), index_prototypes=index_prototypes)
        xml = gzip.decompress(Path(path).read_bytes()).decode("utf-8")
        return cls.from_xml(xml, index_prototypes=index_prototypes)

    @classmethod
    def from_xml(cls, xml: str, *, index_prototypes: bool = True) -> _Compiler:
        core = get_core()
        if core is not None:
            return cls._from_doc(core.PrprojDoc.from_xml(xml), index_prototypes=index_prototypes)
        root = ET.fromstring(xml)
        objs = _Objects(root)
        next_oid = max((int(k) for k in objs.by_id if k.isdigit()), default=0) + 1
        node_ids = [
            int(n.text)
            for n in root.iter("ID")
            if n.text and n.text.isdigit() and int(n.text) < 4_000_000_000
        ]
        next_node_id = max(node_ids, default=1_000_000) + 1
        by_path, basenames = _index_prototypes(root, objs) if index_prototypes else ({}, {})
        oid_spans, uid_spans = _index_object_spans(xml)
        return cls(xml, root, objs, next_oid, next_node_id, by_path, basenames, oid_spans, uid_spans)

    def object_span(self, el: ET.Element) -> tuple[int, int]:
        tag, oid = el.tag, el.get("ObjectID")
        if self._doc is not None:
            if not oid:
                raise ValueError(f"expected one <{tag} ObjectID={oid}>, found 0")
            return self._doc.object_span(tag, oid, False)
        span = self.oid_spans.get((tag, oid)) if oid else None
        if span is None:
            raise ValueError(f"expected one <{tag} ObjectID={oid}>, found 0")
        if span == _DUPLICATE_SPAN:
            raise ValueError(f"expected one <{tag} ObjectID={oid}>, found >1")
        return span

    def object_text(self, el: ET.Element) -> str:
        if self._doc is not None:
            tag, oid = el.tag, el.get("ObjectID")
            if not oid:
                raise ValueError(f"expected one <{tag} ObjectID={oid}>, found 0")
            return self._doc.object_text(tag, oid, False)
        start, end = self.object_span(el)
        return self.xml[start:end]

    def uid_span(self, el: ET.Element) -> tuple[int, int]:
        tag, uid = el.tag, el.get("ObjectUID")
        if not uid:
            raise ValueError(f"<{tag}> has no ObjectUID")
        if self._doc is not None:
            return self._doc.object_span(tag, uid, True)
        span = self.uid_spans.get((tag, uid))
        if span is None:
            raise ValueError(f"expected one <{tag} ObjectUID={uid}>, found 0")
        if span == _DUPLICATE_SPAN:
            raise ValueError(f"expected one <{tag} ObjectUID={uid}>, found >1")
        return span

    def alloc_oid(self) -> str:
        oid = str(self.next_oid)
        self.next_oid += 1
        return oid

    def alloc_node_id(self) -> str:
        nid = str(self.next_node_id)
        self.next_node_id += 1
        return nid

    def sequence_by_name(self, name: str) -> ET.Element:
        matches = [el for el in self.root.findall("Sequence") if el.findtext("Name") == name]
        if len(matches) != 1:
            raise ValueError(f"expected one sequence named {name!r}, found {len(matches)}")
        return matches[0]

    def resolve_media_prototype(self, kind: str, media: str, *, with_level: bool = False) -> ET.Element:
        norm = _norm_path(media)
        if (kind, norm) not in self.proto_by_path:
            base = ntpath.basename(norm)
            candidates = self.proto_basenames.get((kind, base), [])
            if len(candidates) > 1:
                raise ValueError(f"ambiguous {kind} media basename {media!r}: matches {candidates}")
            if not candidates:
                raise ValueError(f"no {kind} prototype clip found in source project for media {media!r}")
            norm = candidates[0]
        proto = self.proto_by_path[(kind, norm)]
        if not with_level or self._level_param(proto) is not None:
            return proto
        # A level is patched, never created: take a clip of the same media that has a Volume Level.
        for item in self.root.findall("AudioClipTrackItem"):
            if self._level_param(item) is not None and self._media_path(item) == norm:
                return item
        raise ValueError(f"no audio clip of {media!r} in the source project has a clip Volume Level to set; "
                         "set its level once in Premiere and save")

    def _media_path(self, item: ET.Element) -> str | None:
        sub = self.objs.ref(item.find("ClipTrackItem/SubClip"))
        clip = self.objs.ref(sub.find("Clip")) if sub is not None else None
        src = self.objs.ref(clip.find("Clip/Source")) if clip is not None else None
        media = self.objs.ref(src.find("MediaSource/Media")) if src is not None else None
        raw = media is not None and (media.findtext("ActualMediaFilePath") or media.findtext("FilePath"))
        return _norm_path(raw) if raw else None

    def _level_param(self, item: ET.Element) -> ET.Element | None:
        return _volume_level_param(self.objs, self.objs.ref(item.find("ClipTrackItem/ComponentOwner/Components")))

    def static_motion_template(self) -> ET.Element:
        if not self._checked_default_motion:
            self._checked_default_motion = True
            for comp in self.root.findall("VideoFilterComponent"):
                if comp.findtext("MatchName") != "AE.ADBE Motion":
                    continue
                params = [self.objs.ref(p) for p in comp.findall("Component/Params/Param")]
                if any(p is not None and p.findtext("Keyframes") for p in params):
                    continue
                self._default_motion_comp = comp
                break
        if self._default_motion_comp is None:
            raise ValueError("no static AE.ADBE Motion component template found in source project")
        return self._default_motion_comp

    def _clone_component(self, comp_el: ET.Element, used_comp_ids: list[int], match_name: str) -> tuple[str, dict[str, str], dict[str, str]]:
        """Clone ``comp_el`` and all its descendants; return (root_oid, id_map, xml_by_new_oid)."""
        order = _collect_subgraph(self.objs, comp_el, match_name)
        id_map = {el.get("ObjectID"): self.alloc_oid() for el in order}
        swap = lambda m: f'{m.group(1)}="{id_map.get(m.group(2), m.group(2))}"'
        cloned: dict[str, str] = {}
        for el in order:
            new_oid = id_map[el.get("ObjectID")]
            cloned[new_oid] = re.sub(r'(ObjectID|ObjectRef)="(\d+)"', swap, self.object_text(el))
        new_root_oid = id_map[comp_el.get("ObjectID")]
        new_comp_id = max(used_comp_ids, default=0) + 1
        used_comp_ids.append(new_comp_id)
        old_comp_id = comp_el.findtext("Component/ID")
        cloned[new_root_oid] = _replace_once(
            cloned[new_root_oid],
            f"<ID>{old_comp_id}</ID>",
            f"<ID>{new_comp_id}</ID>",
            "component ID",
        )
        return new_root_oid, id_map, cloned

    def _append_component_ref(self, chain_xml: str, next_index: int, comp_oid: str) -> str:
        entry = f'<Component Index="{next_index}" ObjectRef="{comp_oid}" />'
        if "</Components>" in chain_xml:
            return _replace_once(chain_xml, "</Components>", f"\t{entry}\n\t\t\t</Components>", "</Components>")
        return _replace_once(
            chain_xml,
            "</ComponentChain>",
            f'\t<Components Version="1">\n\t\t\t\t{entry}\n\t\t\t</Components>\n\t\t</ComponentChain>',
            "</ComponentChain>",
        )

    def _patch_motion(
        self,
        motion_spec: dict,
        chain_el: ET.Element,
        chain_oid: str,
        cloned: dict[str, str],
        id_map: dict[str, str],
        used_comp_ids: list[int],
        next_comp_idx: int,
    ) -> int:
        # Look for an existing AE.ADBE Motion component on the prototype chain.
        motion_comp_el = None
        for comp_ref in chain_el.findall("ComponentChain/Components/Component"):
            comp = self.objs.ref(comp_ref)
            if comp is not None and comp.findtext("MatchName") == "AE.ADBE Motion":
                motion_comp_el = comp
                break

        if motion_comp_el is not None:
            param_src_by_idx = {
                int(p.get("Index")): self.objs.ref(p)
                for p in motion_comp_el.findall("Component/Params/Param")
            }
            for param_name, val in motion_spec.items():
                p_el = param_src_by_idx.get(_MOTION[param_name])
                if p_el is None:
                    raise ValueError(f"Motion component missing param {param_name!r}")
                if p_el.findtext("Keyframes"):
                    raise ValueError(f"Motion {param_name} is keyframed; only a static value can be patched")
                start = p_el.findtext("StartKeyframe")
                if not start:
                    raise ValueError(f"Motion {param_name} has no StartKeyframe")
                new_p_oid = id_map[p_el.get("ObjectID")]
                cloned[new_p_oid] = _patch_start_keyframe(
                    cloned[new_p_oid], start, _format_motion_value(param_name, val)
                )
            return next_comp_idx

        if chain_el.findtext("DefaultMotion") != "true":
            raise ValueError("clip has neither AE.ADBE Motion nor DefaultMotion")

        tpl = self.static_motion_template()
        comp_oid, comp_id_map, comp_cloned = self._clone_component(tpl, used_comp_ids, "AE.ADBE Motion")
        merged_motion = {**_DEFAULT_MOTION_VALUES, **motion_spec}
        param_src_by_idx = {
            int(p.get("Index")): self.objs.ref(p)
            for p in tpl.findall("Component/Params/Param")
        }
        for param_name, val in merged_motion.items():
            p_el = param_src_by_idx.get(_MOTION[param_name])
            if p_el is None:
                raise ValueError(f"Motion template missing param {param_name!r}")
            start = p_el.findtext("StartKeyframe")
            new_p_oid = comp_id_map[p_el.get("ObjectID")]
            comp_cloned[new_p_oid] = _patch_start_keyframe(
                comp_cloned[new_p_oid], start, _format_motion_value(param_name, val)
            )
        cloned.update(comp_cloned)
        chain_xml = cloned[chain_oid]
        chain_xml = re.sub(r"\n?\s*<DefaultMotion>true</DefaultMotion>", "", chain_xml, count=1)
        chain_xml = re.sub(r"\n?\s*<DefaultMotionComponentID>\d+</DefaultMotionComponentID>", "", chain_xml, count=1)
        cloned[chain_oid] = self._append_component_ref(chain_xml, next_comp_idx, comp_oid)
        return next_comp_idx + 1

    def clone_track_item(
        self,
        proto_item: ET.Element,
        *,
        in_ticks: int,
        out_ticks: int,
        at_ticks: int,
        disabled: bool,
        clip_name: str | None,
        motion: dict | None,
        effects: list[dict] | None,
        default_from_seq: str,
        level: float | None = None,
    ) -> str:
        proto_sub = self.objs.ref(proto_item.find("ClipTrackItem/SubClip"))
        proto_clip = self.objs.ref(proto_sub.find("Clip")) if proto_sub is not None else None
        proto_chain = self.objs.ref(proto_item.find("ClipTrackItem/ComponentOwner/Components"))
        if proto_sub is None or proto_clip is None or proto_chain is None:
            raise ValueError(f"prototype <{proto_item.tag} ObjectID={proto_item.get('ObjectID')}> is incomplete")

        chain_order = _collect_subgraph(self.objs, proto_chain, proto_chain.tag)
        all_els = [proto_item, proto_sub, proto_clip, *chain_order]
        id_map = {el.get("ObjectID"): self.alloc_oid() for el in all_els}
        swap = lambda m: f'{m.group(1)}="{id_map.get(m.group(2), m.group(2))}"'
        cloned = {
            id_map[el.get("ObjectID")]: re.sub(r'(ObjectID|ObjectRef)="(\d+)"', swap, self.object_text(el))
            for el in all_els
        }

        new_item_oid = id_map[proto_item.get("ObjectID")]
        new_sub_oid = id_map[proto_sub.get("ObjectID")]
        new_clip_oid = id_map[proto_clip.get("ObjectID")]
        new_chain_oid = id_map[proto_chain.get("ObjectID")]

        end_ticks = at_ticks + (out_ticks - in_ticks)
        cloned[new_item_oid] = _set_track_item_timing(
            cloned[new_item_oid], self.alloc_node_id(), at_ticks, end_ticks, disabled
        )
        cloned[new_clip_oid] = _set_clip_points(cloned[new_clip_oid], in_ticks, out_ticks)
        if clip_name is not None:
            old_name = proto_sub.findtext("Name") or ""
            cloned[new_sub_oid] = _replace_once(
                cloned[new_sub_oid],
                f"<Name>{escape(old_name)}</Name>",
                f"<Name>{escape(clip_name)}</Name>",
                "SubClip Name",
            )

        present = proto_chain.findall("ComponentChain/Components/Component")
        next_comp_idx = len(present)
        used_comp_ids = [
            int(t)
            for t in (
                proto_chain.findtext("DefaultMotionComponentID"),
                proto_chain.findtext("DefaultOpacityComponentID"),
            )
            if t and t.isdigit()
        ]
        used_comp_ids += [
            int(self.objs.ref(r).findtext("Component/ID"))
            for r in present
            if self.objs.ref(r) is not None and (self.objs.ref(r).findtext("Component/ID") or "").isdigit()
        ]

        if level is not None:
            p_el = _volume_level_param(self.objs, proto_chain)
            if p_el is None:
                raise ValueError(f"prototype <{proto_item.tag} ObjectID={proto_item.get('ObjectID')}> has no Volume Level")
            if p_el.findtext("Keyframes") or p_el.findtext("IsTimeVarying") == "true":
                raise ValueError("Volume Level is keyframed; only a static value can be patched")
            new_p_oid = id_map[p_el.get("ObjectID")]
            text = cloned[new_p_oid]
            if p_el.findtext("StartKeyframe"):
                text = _patch_start_keyframe(text, p_el.findtext("StartKeyframe"), repr(float(level)))
            if p_el.findtext("CurrentValue"):
                text = _replace_once(text, f"<CurrentValue>{p_el.findtext('CurrentValue')}</CurrentValue>",
                                     f"<CurrentValue>{float(level)!r}</CurrentValue>", "Level CurrentValue")
            cloned[new_p_oid] = text

        if motion:
            next_comp_idx = self._patch_motion(
                motion, proto_chain, new_chain_oid, cloned, id_map, used_comp_ids, next_comp_idx
            )

        for eff in effects or ():
            from_seq = self.sequence_by_name(eff.get("from_sequence") or default_from_seq)
            src_clip = _video_clip(self.objs, from_seq, eff["from_track"], eff["from_clip"])
            src_chain = self.objs.ref(src_clip.find("ClipTrackItem/ComponentOwner/Components"))
            matches = [
                self.objs.ref(r)
                for r in src_chain.findall("ComponentChain/Components/Component")
                if self.objs.ref(r) is not None and self.objs.ref(r).findtext("MatchName") == eff["match_name"]
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"expected one {eff['match_name']} on V{eff['from_track']} clip {eff['from_clip']}, found {len(matches)}"
                )
            comp_oid, _, comp_cloned = self._clone_component(matches[0], used_comp_ids, eff["match_name"])
            cloned.update(comp_cloned)
            cloned[new_chain_oid] = self._append_component_ref(cloned[new_chain_oid], next_comp_idx, comp_oid)
            next_comp_idx += 1

        self.appended.extend(cloned.values())
        return new_item_oid


def _validate_items(spec_items: list, n_video: int, n_audio: int) -> list[dict]:
    if not isinstance(spec_items, list):
        raise ValueError("spec['items'] must be a list")
    normalized = []
    video_spans: dict[int, list[tuple[int, int, int]]] = {}
    audio_spans: dict[int, list[tuple[int, int, int]]] = {}

    for idx, item in enumerate(spec_items):
        if not isinstance(item, dict):
            raise ValueError(f"item {idx} must be an object")
        v = item.get("v")
        a = item.get("a")
        if v is None and a is None:
            raise ValueError(f"item {idx} must specify at least one of 'v' or 'a'")
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < n_video):
            raise ValueError(f"item {idx} video track index {v!r} out of range 0..{n_video - 1}")
        if a is not None and (isinstance(a, bool) or not isinstance(a, int) or not 0 <= a < n_audio):
            raise ValueError(f"item {idx} audio track index {a!r} out of range 0..{n_audio - 1}")

        in_ticks = _parse_ticks(item.get("in_ticks"), f"item {idx} in_ticks")
        out_ticks = _parse_ticks(item.get("out_ticks"), f"item {idx} out_ticks")
        at_ticks = _parse_ticks(item.get("at_ticks"), f"item {idx} at_ticks")
        if in_ticks < 0 or at_ticks < 0 or out_ticks <= in_ticks:
            raise ValueError(
                f"item {idx} invalid ticks: at={at_ticks}, in={in_ticks}, out={out_ticks}"
            )
        end_ticks = at_ticks + (out_ticks - in_ticks)

        like = item.get("like")
        media = item.get("media")
        if like is not None:
            if v is None:
                raise ValueError(f"item {idx} 'like' requires a video track 'v'")
            if not isinstance(like, dict) or not isinstance(like.get("track"), int) or not isinstance(like.get("clip"), int):
                raise ValueError(f"item {idx} 'like' must have integer 'track' and 'clip'")
            if like["track"] < 1 or like["clip"] < 1:
                raise ValueError(f"item {idx} 'like' track and clip are 1-based")
        elif v is not None and not media:
            raise ValueError(f"item {idx} video placement requires 'media' or 'like'")
        if a is not None and not media:
            raise ValueError(f"item {idx} audio placement requires 'media'")

        motion = item.get("motion")
        if motion is not None:
            if v is None:
                raise ValueError(f"item {idx} 'motion' requires a video track 'v'")
            if not isinstance(motion, dict) or not set(motion) <= _MOTION_PARAMS:
                bad = sorted(set(motion) - _MOTION_PARAMS) if isinstance(motion, dict) else motion
                raise ValueError(f"item {idx} unsupported motion param(s): {bad}")

        level = item.get("level")
        if level is not None:
            if a is None:
                raise ValueError(f"item {idx} 'level' requires an audio track 'a'")
            if isinstance(level, bool) or not isinstance(level, (int, float)) or not math.isfinite(level) or level < 0:
                raise ValueError(f"item {idx} 'level' must be a linear Volume Level >= 0, got {level!r}")

        effects = item.get("effects")
        if effects is not None:
            if v is None:
                raise ValueError(f"item {idx} 'effects' requires a video track 'v'")
            if not isinstance(effects, list):
                raise ValueError(f"item {idx} 'effects' must be a list")
            for eff in effects:
                if not isinstance(eff, dict) or not eff.get("match_name"):
                    raise ValueError(f"item {idx} effect entry requires 'match_name'")
                if not isinstance(eff.get("from_track"), int) or eff["from_track"] < 1:
                    raise ValueError(f"item {idx} effect requires 1-based 'from_track'")
                if not isinstance(eff.get("from_clip"), int) or eff["from_clip"] < 1:
                    raise ValueError(f"item {idx} effect requires 1-based 'from_clip'")

        if v is not None:
            video_spans.setdefault(v, []).append((at_ticks, end_ticks, idx))
        if a is not None:
            audio_spans.setdefault(a, []).append((at_ticks, end_ticks, idx))

        normalized.append({
            **item,
            "in_ticks": in_ticks,
            "out_ticks": out_ticks,
            "at_ticks": at_ticks,
            "end_ticks": end_ticks,
            "disabled": bool(item.get("disabled", False)),
        })

    for prefix, spans_by_track in (("V", video_spans), ("A", audio_spans)):
        for track_idx, spans in spans_by_track.items():
            ordered = sorted(spans)
            for (s1, e1, i1), (s2, _, i2) in zip(ordered, ordered[1:]):
                if e1 > s2:
                    raise ValueError(
                        f"overlap on {prefix}{track_idx + 1} between item {i1} (ends {e1}) and item {i2} (starts {s2})"
                    )
    return normalized


def _patch_track_xml(track_xml: str, item_oids: list[str]) -> str:
    def _replace_clip_items(match: re.Match) -> str:
        body = re.sub(r"\n?\s*<TrackItems\b[\s\S]*?</TrackItems>", "", match.group(2))
        if item_oids:
            entries = "\n".join(f'\t\t\t\t\t<TrackItem Index="{i}" ObjectRef="{oid}" />' for i, oid in enumerate(item_oids))
            block = f'\n\t\t\t\t<TrackItems Version="1">\n{entries}\n\t\t\t\t</TrackItems>'
            return f"{match.group(1)}{block}{body}{match.group(3)}"
        return f"{match.group(1)}{body}{match.group(3)}"

    track_xml = re.sub(
        r"(<ClipItems\b[^>]*>)([\s\S]*?)(</ClipItems>)",
        _replace_clip_items,
        track_xml,
        count=1,
    )
    # Drop any stale transitions copied from the seed track.
    return re.sub(
        r"(<TransitionItems\b[^>]*>)[\s\S]*?(</TransitionItems>)",
        lambda m: m.group(1) + re.sub(r"\n?\s*<TrackItems\b[\s\S]*?</TrackItems>", "", m.group(0)[len(m.group(1)):-len(m.group(2))]) + m.group(2),
        track_xml,
        count=1,
    )


def _build_links_block(links: list[tuple[str, str, str]]) -> str:
    if not links:
        return '\t\t<PersistentGroupContainer Version="1">\n\t\t\t<LinkContainer Version="1">\n\t\t\t</LinkContainer>\n\t\t</PersistentGroupContainer>'
    refs = "\n".join(f'\t\t\t\t\t<Link Index="{i}" ObjectRef="{oid}" />' for i, (oid, _, _) in enumerate(links))
    return (
        '\t\t<PersistentGroupContainer Version="1">\n'
        '\t\t\t<LinkContainer Version="1">\n'
        '\t\t\t\t<Links Version="1">\n'
        f"{refs}\n"
        "\t\t\t\t</Links>\n"
        "\t\t\t</LinkContainer>\n"
        "\t\t</PersistentGroupContainer>"
    )


def _link_object_xml(link_oid: str, v_oid: str, a_oid: str) -> str:
    return (
        f'<Link ObjectID="{link_oid}" ClassID="{_LINK_CLASS_ID}" Version="1">\n'
        '\t\t<TrackItemGroup Version="1">\n'
        '\t\t\t<TrackItems Version="1">\n'
        f'\t\t\t\t<TrackItem Index="0" ObjectRef="{v_oid}" />\n'
        f'\t\t\t\t<TrackItem Index="1" ObjectRef="{a_oid}" />\n'
        "\t\t\t</TrackItems>\n"
        "\t\t</TrackItemGroup>\n"
        "\t</Link>\n"
    )


def verify_compiled(src: str | Path, dst: str | Path, spec: dict, *, name: str) -> list[str]:
    """Verify XML integrity and read-back fidelity of ``dst`` against ``spec``."""
    problems: list[str] = []
    core = get_core()
    if core is not None:
        src_doc = core.PrprojDoc.open(str(src))
        dst_doc = core.PrprojDoc.open(str(dst))
        if dst_doc.duplicate_oid_count:
            problems.append(f"duplicate ObjectID count: {dst_doc.duplicate_oid_count}")
        extra_dangling = set(dst_doc.dangling_refs()) - set(src_doc.dangling_refs())
        if extra_dangling:
            problems.append(f"new dangling ObjectRef(s): {sorted(extra_dangling)}")
    else:
        src_root = ET.fromstring(gzip.decompress(Path(src).read_bytes()).decode("utf-8"))
        dst_root = ET.fromstring(gzip.decompress(Path(dst).read_bytes()).decode("utf-8"))

        ids = [el.get("ObjectID") for el in dst_root if el.get("ObjectID")]
        if len(ids) != len(set(ids)):
            problems.append(f"duplicate ObjectID count: {len(ids) - len(set(ids))}")

        dangling = lambda r: {
            d.get("ObjectRef")
            for d in r.iter()
            if d.get("ObjectRef") and d.get("ObjectRef") not in _Objects(r).by_id
        }
        extra_dangling = dangling(dst_root) - dangling(src_root)
        if extra_dangling:
            problems.append(f"new dangling ObjectRef(s): {sorted(extra_dangling)}")

    proj = read_project(dst)
    seqs = [s for s in proj["sequences"] if s["name"] == name]
    if len(seqs) != 1:
        return problems + [f"expected one sequence named {name!r}, found {len(seqs)}"]
    seq = seqs[0]

    expected_v: dict[int, list[dict]] = {}
    expected_a: dict[int, list[dict]] = {}
    for item in spec.get("items", []):
        if item.get("v") is not None:
            expected_v.setdefault(item["v"], []).append(item)
        if item.get("a") is not None:
            expected_a.setdefault(item["a"], []).append(item)

    for prefix, tracks, expected_map in (
        ("V", seq["video_tracks"], expected_v),
        ("A", seq["audio_tracks"], expected_a),
    ):
        for t_idx, track in enumerate(tracks):
            exp_list = sorted(expected_map.get(t_idx, []), key=lambda it: _parse_ticks(it["at_ticks"], "at_ticks"))
            got_list = track["clips"]
            if len(got_list) != len(exp_list):
                problems.append(f"{prefix}{t_idx + 1}: expected {len(exp_list)} clips, got {len(got_list)}")
                continue
            for c_idx, (exp, got) in enumerate(zip(exp_list, got_list)):
                in_t = _parse_ticks(exp["in_ticks"], "in_ticks")
                out_t = _parse_ticks(exp["out_ticks"], "out_ticks")
                at_t = _parse_ticks(exp["at_ticks"], "at_ticks")
                end_t = at_t + (out_t - in_t)
                for field_name, exp_sec, got_sec in (
                    ("start", at_t / PPRO_TICKS_PER_SECOND, got["start"]),
                    ("end", end_t / PPRO_TICKS_PER_SECOND, got["end"]),
                    ("source_in", in_t / PPRO_TICKS_PER_SECOND, got["source_in"]),
                    ("source_out", out_t / PPRO_TICKS_PER_SECOND, got["source_out"]),
                ):
                    if abs(exp_sec - got_sec) > 1e-6:
                        problems.append(f"{prefix}{t_idx + 1} clip {c_idx} {field_name}: {got_sec} != {exp_sec}")
                if bool(exp.get("disabled", False)) != bool(got.get("disabled", False)):
                    problems.append(f"{prefix}{t_idx + 1} clip {c_idx} disabled mismatch")
                exp_unlinked = exp.get("v") is None or exp.get("a") is None
                if exp_unlinked != bool(got.get("unlinked", False)):
                    problems.append(f"{prefix}{t_idx + 1} clip {c_idx} unlinked mismatch")
                if prefix == "V" and exp.get("motion"):
                    motion_eff = next((e for e in got["effects"] if e["match_name"] == "AE.ADBE Motion"), None)
                    if motion_eff is None:
                        problems.append(f"V{t_idx + 1} clip {c_idx} missing AE.ADBE Motion")
                    else:
                        for p_name, p_val in exp["motion"].items():
                            got_p = motion_eff["params"].get(p_name, {}).get("value")
                            if isinstance(p_val, (list, tuple)):
                                if not isinstance(got_p, list) or len(got_p) != 2 or any(abs(a - b) > _TOL for a, b in zip(p_val, got_p)):
                                    problems.append(f"V{t_idx + 1} clip {c_idx} Motion {p_name}: {got_p} != {p_val}")
                            elif isinstance(p_val, bool):
                                if got_p is not p_val:
                                    problems.append(f"V{t_idx + 1} clip {c_idx} Motion {p_name}: {got_p} != {p_val}")
                            elif not isinstance(got_p, (int, float)) or abs(float(p_val) - float(got_p)) > _TOL:
                                problems.append(f"V{t_idx + 1} clip {c_idx} Motion {p_name}: {got_p} != {p_val}")
                if prefix == "A" and exp.get("level") is not None:
                    got_level = next((e["params"]["Level"]["value"] for e in got["effects"]
                                      if "Level" in (e.get("params") or {})), None)
                    if got_level is None or abs(float(got_level) - float(exp["level"])) > 1e-7:  # -33 dB is 0.00398
                        problems.append(f"A{t_idx + 1} clip {c_idx} Volume Level: {got_level} != {exp['level']}")
                if prefix == "V" and exp.get("effects"):
                    got_names = [e["match_name"] for e in got["effects"]]
                    for eff in exp["effects"]:
                        if eff["match_name"] not in got_names:
                            problems.append(f"V{t_idx + 1} clip {c_idx} missing effect {eff['match_name']}")
    return problems


def compile_sequence(
    src: str | Path,
    dst: str | Path,
    spec: dict,
    *,
    seed_sequence: str | None = None,
    name: str | None = None,
    verify: bool = False,
    in_place: bool = False,
) -> dict:
    """Compile ``spec`` onto ``seed_sequence`` from ``src``, writing a donor ``.prproj`` at ``dst``."""
    seed = seed_sequence or spec.get("seed_sequence")
    seq_name = name or spec.get("name")
    if not seed or not isinstance(seed, str):
        raise ValueError("seed_sequence is required")
    if not seq_name or not isinstance(seq_name, str):
        raise ValueError("output sequence name is required")
    if not in_place and seq_name == seed:
        raise ValueError("output sequence name must differ from seed_sequence")

    comp = _Compiler.from_path(src, index_prototypes=True)
    seed_el = comp.sequence_by_name(seed)

    video_tracks: list[ET.Element] = []
    audio_tracks: list[ET.Element] = []
    for group_ref in seed_el.findall("TrackGroups/TrackGroup/Second"):
        group = comp.objs.ref(group_ref)
        if group is None:
            continue
        if group.tag == "VideoTrackGroup":
            video_tracks = [comp.objs.ref(t) for t in group.findall("TrackGroup/Tracks/Track") if comp.objs.ref(t) is not None]
        elif group.tag == "AudioTrackGroup":
            audio_tracks = [comp.objs.ref(t) for t in group.findall("TrackGroup/Tracks/Track") if comp.objs.ref(t) is not None]

    items = _validate_items(spec.get("items", []), len(video_tracks), len(audio_tracks))
    v_placed: dict[int, list[tuple[int, str]]] = {}
    a_placed: dict[int, list[tuple[int, str]]] = {}
    links: list[tuple[str, str, str]] = []
    duration_ticks = 0

    for item in items:
        v_oid = a_oid = None
        if item["v"] is not None:
            if item.get("like") is not None:
                like = item["like"]
                like_seq = comp.sequence_by_name(like.get("sequence") or seed)
                proto_v = _video_clip(comp.objs, like_seq, like["track"], like["clip"])
            else:
                proto_v = comp.resolve_media_prototype("v", item["media"])
            v_oid = comp.clone_track_item(
                proto_v,
                in_ticks=item["in_ticks"],
                out_ticks=item["out_ticks"],
                at_ticks=item["at_ticks"],
                disabled=item["disabled"],
                clip_name=item.get("name"),
                motion=item.get("motion"),
                effects=item.get("effects"),
                default_from_seq=seed,
            )
            v_placed.setdefault(item["v"], []).append((item["at_ticks"], v_oid))

        if item["a"] is not None:
            proto_a = comp.resolve_media_prototype("a", item["media"], with_level=item.get("level") is not None)
            a_oid = comp.clone_track_item(
                proto_a,
                in_ticks=item["in_ticks"],
                out_ticks=item["out_ticks"],
                at_ticks=item["at_ticks"],
                disabled=item["disabled"],
                clip_name=item.get("name"),
                motion=None,
                effects=None,
                default_from_seq=seed,
                level=item.get("level"),
            )
            a_placed.setdefault(item["a"], []).append((item["at_ticks"], a_oid))

        if v_oid is not None and a_oid is not None:
            links.append((comp.alloc_oid(), v_oid, a_oid))
        duration_ticks = max(duration_ticks, item["end_ticks"])

    out_xml = comp.xml
    edits: list[tuple[int, int, str]] = []
    for t_idx, track_el in enumerate(video_tracks):
        oids = [oid for _, oid in sorted(v_placed.get(t_idx, []), key=lambda p: p[0])]
        start, end = comp.uid_span(track_el)
        edits.append((start, end, _patch_track_xml(out_xml[start:end], oids)))

    for t_idx, track_el in enumerate(audio_tracks):
        oids = [oid for _, oid in sorted(a_placed.get(t_idx, []), key=lambda p: p[0])]
        start, end = comp.uid_span(track_el)
        edits.append((start, end, _patch_track_xml(out_xml[start:end], oids)))

    seq_start, seq_end = comp.uid_span(seed_el)
    old_seq = out_xml[seq_start:seq_end]
    links_block = _build_links_block(links)
    if "<PersistentGroupContainer" in old_seq:
        new_seq = re.sub(
            r"\s*<PersistentGroupContainer\b[\s\S]*?</PersistentGroupContainer>",
            f"\n{links_block}",
            old_seq,
            count=1,
        )
    else:
        new_seq = _replace_once(old_seq, "<TrackGroups", f"{links_block}\n\t\t<TrackGroups", "<TrackGroups")
    edits.append((seq_start, seq_end, new_seq))

    edits.sort(key=lambda e: e[0])
    parts: list[str] = []
    pos = 0
    for start, end, repl in edits:
        if start < pos:
            raise ValueError(f"overlapping XML span edit at {start} < {pos}")
        parts.append(out_xml[pos:start])
        parts.append(repl)
        pos = end
    parts.append(out_xml[pos:])
    out_xml = "".join(parts)

    old_id = seed_el.get("ObjectUID")
    if in_place:
        new_id = old_id
    else:
        old_tag, new_tag = f"<Name>{escape(seed)}</Name>", f"<Name>{escape(seq_name)}</Name>"
        if old_tag not in out_xml:
            raise ValueError(f"no {old_tag} to rename")
        out_xml = out_xml.replace(old_tag, new_tag)
        new_id = str(uuid.uuid4())
        out_xml = out_xml.replace(old_id, new_id)

    link_blocks = [_link_object_xml(oid, v_oid, a_oid) for oid, v_oid, a_oid in links]
    added_text = "".join(f"\t{blk}\n" for blk in [*comp.appended, *link_blocks])
    out_xml = _replace_once(out_xml, "</PremiereData>", added_text + "</PremiereData>", "</PremiereData>")

    core = get_core()
    if core is not None:
        core.write_gzip(str(dst), out_xml.encode("utf-8"), 1)
    else:
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(gzip.compress(out_xml.encode("utf-8"), compresslevel=1))

    if verify:
        problems = verify_compiled(src, dst, spec, name=seq_name)
        if problems:
            raise ValueError("compiled sequence failed verification: " + "; ".join(problems))

    return {
        "sequence_id": new_id,
        "name": seq_name,
        "path": str(dst),
        "video_clips": sum(len(v) for v in v_placed.values()),
        "audio_clips": sum(len(a) for a in a_placed.values()),
        "links": len(links),
        "duration_ticks": duration_ticks,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Compile a sequence spec offline onto a seed .prproj.")
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--spec", required=True, help="JSON file with seed_sequence, name, and items")
    p.add_argument("--seed-sequence")
    p.add_argument("--name")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args(argv)
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    result = compile_sequence(
        args.src,
        args.dst,
        spec,
        seed_sequence=args.seed_sequence,
        name=args.name,
        verify=args.verify,
    )
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
