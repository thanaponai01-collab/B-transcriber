"""prproj_reader walks the object graph shapes seen in real .prproj files (2026-09-25)."""

import gzip

from cutdeck.prproj_reader import read_project

T = 254016000000  # Premiere ticks per second

PROJECT = f"""<?xml version="1.0" encoding="UTF-8" ?>
<PremiereData Version="3">
  <Sequence ObjectUID="seq-1">
    <MarkerOwner><Markers ObjectRef="10"/></MarkerOwner>
    <TrackGroups>
      <TrackGroup Index="0"><First>v</First><Second ObjectRef="20"/></TrackGroup>
      <TrackGroup Index="1"><First>a</First><Second ObjectRef="21"/></TrackGroup>
    </TrackGroups>
    <Name>Main</Name>
  </Sequence>
  <Markers ObjectID="10">
    <Markers><Marker Index="0"><First>g</First><Second ObjectRef="11"/></Marker></Markers>
  </Markers>
  <Marker ObjectID="11">
    <DVAMarker>{{"DVAMarker":{{"mStartTime":{{"ticks":{2 * T}}},"mType":"Comment","mName":"hi"}}}}</DVAMarker>
  </Marker>
  <VideoTrackGroup ObjectID="20"><TrackGroup><Tracks><Track Index="0" ObjectURef="vt"/></Tracks></TrackGroup></VideoTrackGroup>
  <AudioTrackGroup ObjectID="21"><TrackGroup><Tracks><Track Index="0" ObjectURef="at"/></Tracks></TrackGroup></AudioTrackGroup>
  <VideoClipTrack ObjectUID="vt"><ClipTrack><Track><Index>0</Index><IsLocked>false</IsLocked><IsMuted>false</IsMuted></Track>
    <ClipItems><TrackItems><TrackItem Index="0" ObjectRef="30"/></TrackItems></ClipItems></ClipTrack></VideoClipTrack>
  <AudioClipTrack ObjectUID="at"><ClipTrack><Track><Index>0</Index><IsLocked>true</IsLocked></Track>
    <ClipItems><TrackItems><TrackItem Index="0" ObjectRef="40"/></TrackItems></ClipItems></ClipTrack>
    <AudioTrack><ComponentOwner><Components ObjectRef="50"/></ComponentOwner></AudioTrack></AudioClipTrack>
  <AudioComponentChain ObjectID="50"><ComponentChain><Components><Component Index="0" ObjectRef="51"/></Components></ComponentChain></AudioComponentChain>
  <AudioFader ObjectID="51"><AudioComponent><Component><Params><Param Index="0" ObjectRef="52"/></Params></Component></AudioComponent></AudioFader>
  <AudioComponentParam ObjectID="52"><CurrentValue>true</CurrentValue><Name>Mute</Name></AudioComponentParam>
  <VideoClipTrackItem ObjectID="30"><ClipTrackItem>
    <ComponentOwner><Components ObjectRef="31"/></ComponentOwner>
    <TrackItem><End>{3 * T}</End></TrackItem><SubClip ObjectRef="32"/></ClipTrackItem></VideoClipTrackItem>
  <VideoComponentChain ObjectID="31"><ComponentChain><Components><Component Index="0" ObjectRef="33"/></Components></ComponentChain></VideoComponentChain>
  <VideoFilterComponent ObjectID="33"><Component><DisplayName>Tint</DisplayName><Bypass>true</Bypass></Component>
    <MatchName>AE.ADBE Tint</MatchName></VideoFilterComponent>
  <SubClip ObjectID="32"><Clip ObjectRef="34"/><Name>shot.mp4</Name></SubClip>
  <VideoClip ObjectID="34"><Clip><Source ObjectRef="35"/><InPoint>{T}</InPoint><OutPoint>{4 * T}</OutPoint></Clip></VideoClip>
  <VideoMediaSource ObjectID="35"><MediaSource><Media ObjectURef="m1"/></MediaSource></VideoMediaSource>
  <Media ObjectUID="m1"><ActualMediaFilePath>C:\\shot.mp4</ActualMediaFilePath></Media>
  <AudioClipTrackItem ObjectID="40"><ClipTrackItem>
    <ComponentOwner><Components ObjectRef="41"/></ComponentOwner>
    <TrackItem><Start>{T}</Start><End>{2 * T}</End></TrackItem><SubClip ObjectRef="42"/><IsMuted>true</IsMuted></ClipTrackItem></AudioClipTrackItem>
  <AudioComponentChain ObjectID="41"><ComponentChain><Components><Component Index="0" ObjectRef="43"/></Components></ComponentChain></AudioComponentChain>
  <AudioFilterComponent ObjectID="43"><AudioComponent><Component><DisplayName>Hard Limiter</DisplayName><Bypass>false</Bypass></Component></AudioComponent></AudioFilterComponent>
  <SubClip ObjectID="42"><Clip ObjectRef="44"/><Name>Nested</Name></SubClip>
  <AudioClip ObjectID="44"><Clip><Source ObjectRef="45"/><InPoint>0</InPoint><OutPoint>{T}</OutPoint></Clip></AudioClip>
  <AudioSequenceSource ObjectID="45"><SequenceSource><Sequence ObjectURef="seq-1"/></SequenceSource></AudioSequenceSource>
</PremiereData>"""


def test_reads_tracks_clips_effects_and_markers(tmp_path):
    path = tmp_path / "p.prproj"
    path.write_bytes(gzip.compress(PROJECT.encode()))

    (seq,) = read_project(path)["sequences"]

    assert seq["name"] == "Main"
    assert seq["markers"] == [{"time": 2.0, "type": "Comment", "name": "hi", "comment": None}]

    (vt,) = seq["video_tracks"]
    assert (vt["muted"], vt["locked"]) == (False, False)
    assert vt["clips"] == [{
        "name": "shot.mp4", "start": 0.0, "end": 3.0, "source_in": 1.0, "source_out": 4.0,
        "disabled": False, "media_path": "C:\\shot.mp4",
        "effects": [{"name": "Tint", "match_name": "AE.ADBE Tint", "bypass": True}],
    }]

    (at,) = seq["audio_tracks"]
    assert (at["muted"], at["locked"]) == (True, True)
    (clip,) = at["clips"]
    assert clip["nested_sequence"] == "Main"
    assert clip["disabled"] is True
    assert clip["effects"] == [{"name": "Hard Limiter", "match_name": None, "bypass": False}]


def test_a_frame_hold_reports_the_held_source_time(tmp_path):
    held = PROJECT.replace(f"<OutPoint>{4 * T}</OutPoint></Clip></VideoClip>",
                           f"<OutPoint>{4 * T}</OutPoint></Clip><FrameHold>4</FrameHold>"
                           f"<FrameHoldStart>{2 * T}</FrameHoldStart></VideoClip>")
    assert held != PROJECT
    path = tmp_path / "p.prproj"
    path.write_text(held, encoding="utf-8")
    (clip,) = read_project(path)["sequences"][0]["video_tracks"][0]["clips"]
    assert (clip["source_in"], clip["frame_hold"]) == (1.0, 2.0)


def test_an_audio_clip_level_is_read_by_param_name(tmp_path):
    level = PROJECT.replace(
        "<DisplayName>Hard Limiter</DisplayName><Bypass>false</Bypass></Component>",
        "<DisplayName>Volume</DisplayName><Params><Param Index=\"1\" ObjectRef=\"90\"/></Params></Component>",
    ).replace("</PremiereData>", "<AudioComponentParam ObjectID=\"90\"><StartKeyframe>"
              "-91445760000000000,0.00398107199,0,0</StartKeyframe><Name>Level</Name>"
              "</AudioComponentParam></PremiereData>")
    assert level != PROJECT
    path = tmp_path / "p.prproj"
    path.write_text(level, encoding="utf-8")
    seq = read_project(path)["sequences"][0]
    (clip,) = [c for t in seq["audio_tracks"] for c in t["clips"]]
    (volume,) = clip["effects"]
    assert volume["params"] == {"Level": {"value": 0.00398107199}}  # -33 dB as Premiere saves it


def test_a_track_lists_its_transitions(tmp_path):
    # Shape of the Glitch transitions on the 1RaceClub Max Short's radio captions (live 2026-11-21).
    with_tr = PROJECT.replace(
        "<ClipItems><TrackItems><TrackItem Index=\"0\" ObjectRef=\"30\"/></TrackItems></ClipItems></ClipTrack></VideoClipTrack>",
        "<ClipItems><TrackItems><TrackItem Index=\"0\" ObjectRef=\"30\"/></TrackItems></ClipItems>"
        "<TransitionItems><TrackItems><TrackItem Index=\"0\" ObjectRef=\"60\"/></TrackItems></TransitionItems>"
        "</ClipTrack></VideoClipTrack>",
    ).replace("</PremiereData>", f"""<VideoTransitionTrackItem ObjectID="60"><TransitionTrackItem>
    <TrackItem><Start>{T}</Start><End>{T + T * 3 // 10}</End></TrackItem><Alignment>0</Alignment>
    <DisplayName>Glitch</DisplayName><MatchName>AE.AE_Impact_Glitch</MatchName>
    <HasOutgoingClip>false</HasOutgoingClip><HasIncomingClip>true</HasIncomingClip></TransitionTrackItem>
    </VideoTransitionTrackItem></PremiereData>""")
    assert with_tr != PROJECT
    path = tmp_path / "p.prproj"
    path.write_text(with_tr, encoding="utf-8")
    seq = read_project(path)["sequences"][0]
    assert seq["video_tracks"][0]["transitions"] == [{
        "name": "Glitch", "match_name": "AE.AE_Impact_Glitch", "start": 1.0, "end": 1.3,
        "alignment": 0, "outgoing": False, "incoming": True}]
    assert "transitions" not in seq["audio_tracks"][0]  # only listed when a track has some


def test_reads_uncompressed_xml(tmp_path):
    path = tmp_path / "p.prproj"
    path.write_text(PROJECT, encoding="utf-8")
    assert read_project(path)["sequences"][0]["name"] == "Main"


# --- Source Text (real blobs pulled from a Premiere 26 project, 2026-09-25) ---

import base64
import json
from pathlib import Path

import pytest

from cutdeck.prproj_reader import parse_source_text

_BLOBS = json.loads((Path(__file__).parent / "fixtures" / "source_text_blobs.json").read_text())


def _blob(name):
    return base64.b64decode(_BLOBS[name])


@pytest.mark.parametrize("name, text, font, size", [
    ("T1_hello_arial_100", "Hello", "ArialMT", 100.0),
    ("T2_size150", "Hello", "ArialMT", 150.0),
    ("T6_thai", "สวัสดี", "Sarabun-Regular", 100.0),
    ("T7_two_lines", "AB\rCD", "ArialMT", 150.0),
    ("T8_mixed_runs", "Hello World", "ArialMT", 150.0),
    ("T10_thai_latin_two_lines", "สวัสดี Hello\rสวัสดี Hello", "Sarabun-Regular", 100.0),
])
def test_parse_source_text(name, text, font, size):
    got = parse_source_text(_blob(name))
    assert (got["text"], got["font"], got["size"]) == (text, font, size)


def test_parse_source_text_runs_carry_their_own_font():
    # Thai + Arial + Arial Italic in one layer: each run's style names its font by index.
    runs = parse_source_text(_blob("T10_thai_latin_two_lines"))["runs"]
    assert [(r["text"], r["font"]) for r in runs] == [
        ("สวัสดี ", "Sarabun-Regular"), ("Hello", "ArialMT"),
        ("\rสวัสดี ", "Sarabun-Regular"), ("Hello", "Arial-ItalicMT")]


def test_parse_source_text_reads_the_json_form():
    # A third-party transition's text layer (HKS 20261120): length-prefixed UTF-16 JSON, not a FlatBuffer.
    got = parse_source_text(_blob("J1_json_centered_two_lines"))
    assert got["text"] == "If the transition isn’t working, visit:\rmisterhorse.com/help/pcadj"
    assert (got["font"], round(got["size"], 2), got["alignment"]) == ("Arial-BoldMT", 56.8, "center")
    assert [r["text"] for r in got["runs"]] == [got["text"]]


def test_parse_source_text_reads_a_layer_with_no_text():
    # 1RaceClub 20261122 - 3, "TT russell wall v3 (Claude)" V5 Graphic: the document leaves out
    # its runs (f0), fonts (f1) and alignment (f4), the defaults of an empty layer.
    got = parse_source_text(_blob("E1_empty_text_layer"))
    assert (got["text"], got["runs"], got["font"], got["size"]) == ("", [], None, 100.0)
    assert (got["alignment"], got["shadow"]) == ("left", False)


def test_an_unreadable_source_text_is_marked_and_the_rest_still_read():
    from cutdeck.prproj_reader import _Objects, _text_of
    from xml.etree import ElementTree as ET

    good = _BLOBS["T1_hello_arial_100"]
    cut = base64.b64encode(_blob("T1_hello_arial_100")[:40]).decode()
    xml = SOURCE_TEXT_PROJECT.replace("START", cut).replace("KF", f"0,{good};254016000000,{cut};")
    objs = _Objects(ET.fromstring(xml))
    got = _text_of(objs, objs.by_id["5"])
    assert got["text"] is None and got["unreadable"]
    first, second = got["keyframes"]
    assert first["text"] == "Hello" and "unreadable" not in first
    assert second["text"] is None and second["unreadable"]


SOURCE_TEXT_PROJECT = """<?xml version="1.0" encoding="UTF-8" ?>
<PremiereData Version="3">
  <VideoFilterComponent ObjectID="5"><Component><DisplayName>Text</DisplayName>
    <Params><Param Index="0" ObjectRef="6"/></Params></Component><MatchName>AE.ADBE Text</MatchName></VideoFilterComponent>
  <ArbVideoComponentParam ObjectID="6"><Name>Source Text</Name>
    <Keyframes>KF</Keyframes>
    <StartKeyframeValue Encoding="base64">START</StartKeyframeValue></ArbVideoComponentParam>
</PremiereData>"""


def test_effects_carry_source_text_and_keyframes(tmp_path):
    from cutdeck.prproj_reader import _Objects, _text_of
    from xml.etree import ElementTree as ET

    kf = _BLOBS["T9_keyframes"]
    xml = SOURCE_TEXT_PROJECT.replace("START", _BLOBS["T1_hello_arial_100"]).replace("KF", kf)
    objs = _Objects(ET.fromstring(xml))
    got = _text_of(objs, objs.by_id["5"])
    assert (got["text"], got["font"], got["size"]) == ("Hello", "ArialMT", 100.0)
    assert [k["text"] for k in got["keyframes"]] == ["Hello", "BYE"]
    assert got["keyframes"][1]["time"] > got["keyframes"][0]["time"]


REAL = Path(__file__).parent.parent / "test_projects" / "probe.prproj"


@pytest.mark.skipif(not REAL.exists(), reason="probe.prproj is a committed fixture")
def test_real_probe_project_text_layers():
    seq = next(s for s in read_project(REAL)["sequences"] if s["name"] == "Sequence 01")
    texts = [e["text"]["text"] for t in seq["video_tracks"] for c in t["clips"]
             for e in c["effects"] if e.get("text")]
    assert "Hello" in texts and "สวัสดี" in texts and "AB\rCD" in texts


@pytest.mark.parametrize("name, fill, stroke", [
    ("T1_hello_arial_100", [255, 255, 255], None),
    ("C1_red", [255, 0, 0], None),
    ("C2_green", [0, 255, 0], None),
    ("C3_200_100_50", [200, 100, 50], None),
    ("C4_red_blue_stroke", [255, 0, 0], [0, 0, 255]),
])
def test_run_fill_and_stroke_colour(name, fill, stroke):
    run = parse_source_text(_blob(name))["runs"][0]
    assert (run["fill"], run["stroke"]) == (fill, stroke)


def test_run_tracking_and_bold():
    plain, world = parse_source_text(_blob("T8_mixed_runs"))["runs"]
    assert (plain["bold"], world["bold"]) == (False, True)
    assert plain["tracking"] == 200.0
    assert parse_source_text(_blob("T1_hello_arial_100"))["runs"][0]["tracking"] == 0.0


@pytest.mark.skipif(not REAL.exists(), reason="probe.prproj is a committed fixture")
def test_keyframe_clip_time_is_time_minus_source_in():
    # Sequence 02: clip at 10.01 s, keyframes set at 0 s, 1 s and 3 s into the clip.
    seq = next(s for s in read_project(REAL)["sequences"] if s["name"] == "Sequence 02")
    (clip,) = seq["video_tracks"][0]["clips"]
    (effect,) = [e for e in clip["effects"] if e.get("text")]
    stamps = [(k["text"], round(k["clip_time"], 2)) for k in effect["text"]["keyframes"]]
    assert stamps == [("a", 0.0), ("b", 1.0), ("c", 3.0)]


def test_run_colours_can_change_mid_word():
    # C3 was coloured per letter: "h" 200,100,50 then "i" 42,0,255 (B omitted = 255).
    h, i = parse_source_text(_blob("C3_200_100_50"))["runs"]
    assert (h["text"], h["fill"], i["text"], i["fill"]) == ("h", [200, 100, 50], "i", [42, 0, 255])


def test_repeated_source_text_blob_is_stored_once_by_hash():
    # Premiere writes an identical binary once; the later copies are empty, keyed by BinaryHash.
    from cutdeck.prproj_reader import _Objects, _text_of
    from xml.etree import ElementTree as ET

    def comp(cid, pid):
        return (f'<VideoFilterComponent ObjectID="{cid}"><Component><Params><Param Index="0" ObjectRef="{pid}"/></Params>'
                f'</Component><MatchName>AE.ADBE Text</MatchName></VideoFilterComponent>')

    xml = ("<PremiereData>" + comp(1, 11) + comp(2, 12)
           + f'<ArbVideoComponentParam ObjectID="11"><Name>Source Text</Name>'
             f'<StartKeyframeValue Encoding="base64" BinaryHash="h1">{_BLOBS["T1_hello_arial_100"]}</StartKeyframeValue></ArbVideoComponentParam>'
           + '<ArbVideoComponentParam ObjectID="12"><Name>Source Text</Name>'
             '<StartKeyframeValue Encoding="base64" BinaryHash="h1"></StartKeyframeValue></ArbVideoComponentParam>'
           + "</PremiereData>")
    objs = _Objects(ET.fromstring(xml))
    assert _text_of(objs, objs.by_id["2"])["text"] == "Hello"


def test_stroke_is_only_reported_when_switched_on():
    # The baseline keeps a stroke colour table but has the stroke flag off.
    (off,) = parse_source_text(_blob("S0_baseline_no_stroke"))["runs"]
    (on,) = parse_source_text(_blob("S1_stroke_w5"))["runs"]
    assert off["stroke"] is None
    assert on["stroke"] is not None


@pytest.mark.parametrize("name, width", [
    ("S0_baseline_no_stroke", 4.0), ("S1_stroke_w5", 5.0), ("S2_stroke_w20", 20.0)])
def test_stroke_width(name, width):
    assert parse_source_text(_blob(name))["runs"][0]["stroke_width"] == width


def test_leading():
    assert parse_source_text(_blob("S5_leading_150"))["leading"] == 150.0
    assert parse_source_text(_blob("S1_stroke_w5"))["leading"] == 0.0


def test_italic_and_underline_flags():
    # Layer set up as: "ab" italic, "cd" underline.
    ab, cd = parse_source_text(_blob("I1_italic_ab_underline_cd"))["runs"]
    assert (ab["italic"], ab["underline"], cd["underline"]) == (True, False, True)
    plain = parse_source_text(_blob("S1_stroke_w5"))["runs"][0]
    assert (plain["italic"], plain["underline"]) == (False, False)


def test_alignment_and_shadow():
    assert parse_source_text(_blob("A1_center"))["alignment"] == "center"   # confirmed by the user
    assert parse_source_text(_blob("S1_stroke_w5"))["alignment"] == "left"  # omitted = left
    assert parse_source_text(_blob("SH_shadow"))["shadow"] is True
    assert parse_source_text(_blob("A1_center"))["shadow"] is False


def _seq04():
    return next(s for s in read_project(REAL)["sequences"] if s["name"] == "Sequence 04")


def _effect(clip, match_name):
    return next(e for e in clip["effects"] if e["match_name"] == match_name)


@pytest.mark.skipif(not REAL.exists(), reason="probe.prproj is a committed fixture")
def test_untouched_clip_has_no_motion_component():
    assert _seq04()["video_tracks"][0]["clips"][0]["effects"] == []


@pytest.mark.skipif(not REAL.exists(), reason="probe.prproj is a committed fixture")
def test_motion_params_and_their_coordinate_spaces():
    # Typed into a 1280x720 clip in a 1920x1080 sequence: Position 100,200 / Anchor 100,200.
    p = _effect(_seq04()["video_tracks"][1]["clips"][0], "AE.ADBE Motion")["params"]
    assert p["position"]["value"] == pytest.approx([100 / 1920, 200 / 1080])
    assert p["anchor"]["value"] == pytest.approx([100 / 1280, 200 / 720])
    assert (p["scale"]["value"], p["scale_width"]["value"], p["rotation"]["value"]) == (50, 80, 15)
    assert [p[k]["value"] for k in ("crop_left", "crop_top", "crop_right", "crop_bottom")] == [10, 20, 30, 40]
    assert _effect(_seq04()["video_tracks"][1]["clips"][0], "AE.ADBE Opacity")["params"]["opacity"]["value"] == 70
    assert "keyframes" not in p["position"]
    assert p["uniform"]["value"] is False  # Scale 50 is then the height, Scale Width 80 the width


@pytest.mark.skipif(not REAL.exists(), reason="probe.prproj is a committed fixture")
def test_motion_keyframes_are_clip_relative():
    p = _effect(_seq04()["video_tracks"][2]["clips"][0], "AE.ADBE Motion")["params"]
    assert [round(k["clip_time"], 3) for k in p["position"]["keyframes"]] == [0.0, 2.002]
    assert p["position"]["keyframes"][1]["value"] == pytest.approx([0.1041667, 0.2777778])


@pytest.mark.skipif(not REAL.exists(), reason="probe.prproj is a committed fixture")
def test_text_clip_transform_group():
    edited, default = (_effect(c, "AE.ADBE Text")["params"]
                       for c in (_seq04()["video_tracks"][3]["clips"][0], _seq04()["video_tracks"][4]["clips"][0]))
    assert (edited["scale"]["value"], edited["rotation"]["value"]) == (92, 9)
    # StartKeyframe, not the stale CurrentValue (92 on a default clip).
    assert (default["scale"]["value"], default["position"]["value"]) == (100, [0.5, 0.5])


def test_key_parses_scalar_and_point_records():
    from cutdeck.prproj_reader import _key
    assert _key(f"{2 * T},50.,0,0,0") == {"time": 2.0, "value": 50.0}
    assert _key(f"{T},0.25:0.5,0,0,5,4") == {"time": 1.0, "value": [0.25, 0.5]}


def test_a_clip_label_colour_is_read_as_its_slot(tmp_path):
    labelled = PROJECT.replace(
        f"<OutPoint>{4 * T}</OutPoint></Clip></VideoClip>",
        f"<OutPoint>{4 * T}</OutPoint></Clip><Node><Properties>"
        f"<asl.clip.label.name>BE.Prefs.LabelColors.1</asl.clip.label.name></Properties></Node></VideoClip>")
    assert labelled != PROJECT
    path = tmp_path / "p.prproj"
    path.write_text(labelled, encoding="utf-8")
    seq = read_project(path)["sequences"][0]
    assert seq["video_tracks"][0]["clips"][0]["label"] == 1
    assert "label" not in seq["audio_tracks"][0]["clips"][0]  # no label saved, no key


def test_subclips_read_range_sides_and_hard_from_the_media_sources(tmp_path):
    # Shapes from a live save (2026-11-30): a soft subclip writes BoundariesAreHard false, a hard
    # one omits it; a master clip's sources have no boundaries; a video-only subclip has no AudioClip.
    xml = f"""<?xml version="1.0" encoding="UTF-8" ?>
<PremiereData Version="3">
  <MasterClip ObjectUID="m"><Clips><Clip Index="0" ObjectRef="1"/></Clips><Name>clip.mp4</Name></MasterClip>
  <MasterClip ObjectUID="s1"><Clips><Clip Index="0" ObjectRef="2"/><Clip Index="1" ObjectRef="3"/></Clips><Name>Soft</Name></MasterClip>
  <MasterClip ObjectUID="s2"><Clips><Clip Index="0" ObjectRef="4"/></Clips><Name>Hard video</Name></MasterClip>
  <VideoClip ObjectID="1"><Clip><Source ObjectRef="11"/></Clip></VideoClip>
  <VideoClip ObjectID="2"><Clip><Source ObjectRef="12"/></Clip></VideoClip>
  <AudioClip ObjectID="3"><Clip><Source ObjectRef="13"/></Clip></AudioClip>
  <VideoClip ObjectID="4"><Clip><Source ObjectRef="14"/></Clip></VideoClip>
  <VideoMediaSource ObjectID="11"><MediaSource><Content></Content></MediaSource></VideoMediaSource>
  <VideoMediaSource ObjectID="12"><MediaSource><Content><StartBoundary>{T}</StartBoundary><EndBoundary>{3 * T}</EndBoundary><BoundariesAreHard>false</BoundariesAreHard></Content></MediaSource></VideoMediaSource>
  <AudioMediaSource ObjectID="13"><MediaSource><Content><StartBoundary>{T}</StartBoundary><EndBoundary>{3 * T}</EndBoundary><BoundariesAreHard>false</BoundariesAreHard></Content></MediaSource></AudioMediaSource>
  <VideoMediaSource ObjectID="14"><MediaSource><Content><StartBoundary>{2 * T}</StartBoundary><EndBoundary>{5 * T}</EndBoundary></Content></MediaSource></VideoMediaSource>
</PremiereData>"""
    path = tmp_path / "p.prproj"
    path.write_bytes(gzip.compress(xml.encode("utf-8")))
    from cutdeck.prproj_reader import subclips
    assert subclips(path) == {
        "Soft": {"start_ticks": str(T), "end_ticks": str(3 * T), "hard": False, "video": True, "audio": True},
        "Hard video": {"start_ticks": str(2 * T), "end_ticks": str(5 * T), "hard": True, "video": True, "audio": False},
    }


def test_a_multicam_clip_reports_its_camera_one_based(tmp_path):
    # Live save 2026-11-30: after Clip > Multi-Camera > [2] the VideoClip held SelectedTrackIndex 1.
    xml = PROJECT.replace("<OutPoint>{0}</OutPoint></Clip></VideoClip>".format(4 * T),
                          "<OutPoint>{0}</OutPoint><IsMulticam>true</IsMulticam><SelectedTrackIndex>1</SelectedTrackIndex></Clip></VideoClip>".format(4 * T))
    assert xml != PROJECT
    path = tmp_path / "p.prproj"
    path.write_bytes(gzip.compress(xml.encode()))
    (seq,) = read_project(path)["sequences"]
    assert seq["video_tracks"][0]["clips"][0]["camera"] == 2
    assert "camera" not in seq["audio_tracks"][0]["clips"][0]
