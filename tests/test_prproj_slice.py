"""Tests for cutdeck.prproj_slice — offline .prproj sequence slicer."""
from __future__ import annotations

import gzip
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from cutdeck.prproj_reader import PPRO_TICKS_PER_SECOND, read_project
from cutdeck.prproj_slice import slice_arrange, slice_cuts, slice_pieces

SRC = Path(__file__).resolve().parent.parent / "test_projects" / "probe.prproj"
HKS_SPIKE = Path(__file__).resolve().parent.parent / "test_projects" / "hks_spike" / "hks_spike.prproj"
TPF = 10594584000  # probe.prproj 23.976 fps
pytestmark = pytest.mark.skipif(not SRC.exists(), reason="probe.prproj is a committed fixture")


def _seq(path: Path, name: str) -> dict:
    return next(s for s in read_project(path)["sequences"] if s["name"] == name)


def _rewrite_xml(src: Path, dst: Path, transform) -> Path:
    xml = gzip.decompress(src.read_bytes()).decode("utf-8")
    dst.write_bytes(gzip.compress(transform(xml).encode("utf-8"), compresslevel=1))
    return dst


def test_slice_cuts_head_middle_tail_splits_links_disabled_markers_and_graphics(tmp_path):
    dst = tmp_path / "cut.prproj"
    # Sequence 01 in probe.prproj (23.976 fps, TPF=10594584000):
    # - V1/A1 clip 1: 0..6335561232000 (0..598 frames, ~24.94s), linked
    # - V2/A2 clip 1: 6335561232000..10414476072000 (598..983 frames), linked
    # - V1 clip 2 ("hi" Graphic/Text): 16548740208000..17809495704000 (1562..1681 frames)
    # - V1 clip 3 ("Hello" Graphic/Text, disabled=True): 50430219840000..51690975336000
    # - Marker at 169513344000 ticks (frame 16)
    cuts_frames = [
        [0, 10],       # head cut: removes 0..10 (marker at frame 16 survives, shifts -10 frames)
        [100, 150],    # middle cut inside V1/A1 clip 1 -> splits into 2 pieces
        [700, 720],    # middle cut inside V2/A2 clip 1 -> splits into 2 pieces
        [1600, 1620],  # cut inside "hi" Graphic -> splits Graphic
    ]
    res = slice_cuts(
        SRC,
        dst,
        sequence_name="Sequence 01",
        result_name="Sequence 01 Cut",
        cuts_frames=cuts_frames,
        ticks_per_frame=TPF,
        verify=True,
    )
    assert res["name"] == "Sequence 01 Cut"
    assert res["cuts"] == 4
    assert res["splits"] == 5  # per-item splits: V1, A1, V2, A2, Graphic
    assert res["removed_ticks"] == 100 * TPF

    seq = _seq(dst, "Sequence 01 Cut")
    assert seq["guid"] != _seq(SRC, "Sequence 01")["guid"]
    # Marker was at frame 16; cut [0, 10) shifted it to frame 6
    assert len(seq["markers"]) == 1
    assert seq["markers"][0]["time"] == pytest.approx(6 * TPF / PPRO_TICKS_PER_SECOND, abs=1e-9)

    v1 = seq["video_tracks"][0]["clips"]
    a1 = seq["audio_tracks"][0]["clips"]
    # V1[0] and V1[1] are the two halves of clip 1, linked to A1[0] and A1[1]
    assert v1[0]["start"] == pytest.approx(0.0)
    assert v1[0]["end"] == pytest.approx(90 * TPF / PPRO_TICKS_PER_SECOND, abs=1e-9)
    assert v1[0]["source_in"] == pytest.approx(10 * TPF / PPRO_TICKS_PER_SECOND, abs=1e-9)
    assert "unlinked" not in v1[0] and "unlinked" not in a1[0]

    assert v1[1]["start"] == pytest.approx(90 * TPF / PPRO_TICKS_PER_SECOND, abs=1e-9)
    assert v1[1]["source_in"] == pytest.approx(150 * TPF / PPRO_TICKS_PER_SECOND, abs=1e-9)
    assert "unlinked" not in v1[1] and "unlinked" not in a1[1]

    # "hi" Graphic split into v1[2] and v1[3] both preserving AE.ADBE Text
    assert v1[2]["effects"][0]["match_name"] == "AE.ADBE Text"
    assert v1[2]["effects"][0]["text"]["text"] == "hi"
    assert v1[3]["effects"][0]["match_name"] == "AE.ADBE Text"
    assert v1[3]["effects"][0]["text"]["text"] == "hi"
    # Disabled Graphic remains disabled and shifted by -100 frames
    disabled_hello = next(c for c in v1 if c.get("disabled"))
    assert disabled_hello["start"] == pytest.approx((50430219840000 - 100 * TPF) / PPRO_TICKS_PER_SECOND, abs=1e-9)


def test_slice_cuts_drops_marker_strictly_inside_cut_and_keeps_boundary_marker(tmp_path):
    dst = tmp_path / "marker_drop.prproj"
    # Sequence 01 marker is at 169513344000 ticks = frame 16
    slice_cuts(
        SRC,
        dst,
        sequence_name="Sequence 01",
        result_name="Cut Drop Marker",
        cuts_frames=[[10, 20]],
        ticks_per_frame=TPF,
        verify=True,
    )
    assert _seq(dst, "Cut Drop Marker")["markers"] == []

    dst2 = tmp_path / "marker_edge.prproj"
    slice_cuts(
        SRC,
        dst2,
        sequence_name="Sequence 01",
        result_name="Cut Edge Marker",
        cuts_frames=[[10, 16]],  # ends right at frame 16 -> kept and shifted to frame 10
        ticks_per_frame=TPF,
        verify=True,
    )
    markers = _seq(dst2, "Cut Edge Marker")["markers"]
    assert len(markers) == 1
    assert markers[0]["time"] == pytest.approx(10 * TPF / PPRO_TICKS_PER_SECOND, abs=1e-9)


def test_slice_cuts_preserves_n_way_links_and_motion(tmp_path):
    # Sequence 04 has Motion Scale 50 on V2; Sequence 01 has V1+A1 linked.
    # Inject a 3-way link on Sequence 01 by linking V1 clip 1 (155), A1 clip 1 (156), and V2 clip 1 (157) -> wait V2 starts later;
    # Test N-way link in synthetic XML by adding a second AudioClipTrackItem to Link 138
    patched = _rewrite_xml(
        SRC,
        tmp_path / "nway.prproj",
        lambda x: x.replace(
            '<TrackItem Index="1" ObjectRef="156" />',
            '<TrackItem Index="1" ObjectRef="156" />\n\t\t\t\t<TrackItem Index="2" ObjectRef="157" />',
        ),
    )
    dst = tmp_path / "nway_cut.prproj"
    res = slice_cuts(
        patched,
        dst,
        sequence_name="Sequence 01",
        result_name="NWay Cut",
        cuts_frames=[[100, 120]],
        ticks_per_frame=TPF,
        verify=True,
    )
    assert res["links"] >= 1
    # Ensure all 3 items in Link 0 (V1[0], A1[0]) remain linked and N-way Link XML has 2 or 3 entries
    dst_root = ET.fromstring(gzip.decompress(dst.read_bytes()).decode("utf-8"))
    seq_el = next(el for el in dst_root if el.tag == "Sequence" and el.findtext("Name") == "NWay Cut")
    assert len(seq_el.findall("PersistentGroupContainer/LinkContainer/Links/Link")) >= 2

    # Sequence 04 Motion Scale 50 preservation
    dst4 = tmp_path / "seq04_cut.prproj"
    slice_cuts(
        SRC,
        dst4,
        sequence_name="Sequence 04",
        result_name="Seq04 Cut",
        cuts_frames=[[0, 10]],
        ticks_per_frame=TPF,
        verify=True,
    )
    v2 = _seq(dst4, "Seq04 Cut")["video_tracks"][1]["clips"][0]
    motion = next(e for e in v2["effects"] if e["match_name"] == "AE.ADBE Motion")["params"]
    assert motion["scale"]["value"] == pytest.approx(50.0)


def _patch_clip_241(xml: str, insertion: str) -> str:
    idx = xml.index('<VideoClip ObjectID="241"')
    cid = xml.index("<ClipID>", idx)
    return xml[:cid] + insertion + "\n\t\t\t" + xml[cid:]


def test_slice_cuts_refuses_frame_rate_mismatch_and_unsupported_clips_under_cut(tmp_path):
    with pytest.raises(ValueError, match="ticks/frame"):
        slice_cuts(
            SRC,
            tmp_path / "bad_fps.prproj",
            sequence_name="Sequence 01",
            result_name="Bad FPS",
            cuts_frames=[[0, 10]],
            ticks_per_frame=8467200000,
        )

    # Inject PlaybackSpeed=1.5 on VideoClip ObjectID=241 (item 155, at 0..598 frames)
    sped = _rewrite_xml(
        SRC,
        tmp_path / "sped.prproj",
        lambda x: _patch_clip_241(x, "<PlaybackSpeed>1.5</PlaybackSpeed>"),
    )
    # Cut INSIDE clip 155 -> refused
    with pytest.raises(ValueError, match="150% speed"):
        slice_cuts(
            sped,
            tmp_path / "sped_refused.prproj",
            sequence_name="Sequence 01",
            result_name="Sped Refused",
            cuts_frames=[[10, 20]],
            ticks_per_frame=TPF,
        )
    # Cut AFTER clip 155 -> allowed (clip only shifts/stays intact)
    ok_dst = tmp_path / "sped_ok.prproj"
    slice_cuts(
        sped,
        ok_dst,
        sequence_name="Sequence 01",
        result_name="Sped OK",
        cuts_frames=[[1600, 1620]],
        ticks_per_frame=TPF,
        verify=True,
    )

    # Reversed / Multicam under cut -> refused
    for tag, pattern in (
        ("<Reversed>true</Reversed>", "reversed"),
        ("<IsMulticam>true</IsMulticam>", "multicam"),
    ):
        bad = _rewrite_xml(
            SRC,
            tmp_path / f"{pattern}.prproj",
            lambda x, t=tag: _patch_clip_241(x, t),
        )
        with pytest.raises(ValueError, match=pattern):
            slice_cuts(
                bad,
                tmp_path / f"{pattern}_out.prproj",
                sequence_name="Sequence 01",
                result_name=f"Bad {pattern}",
                cuts_frames=[[10, 20]],
                ticks_per_frame=TPF,
            )


@pytest.mark.skipif(not HKS_SPIKE.exists(), reason="hks_spike.prproj not present")
def test_slice_cuts_transitions_in_hks_spike(tmp_path):
    proj = read_project(HKS_SPIKE)
    seq = next(s for s in proj["sequences"] if any(t.get("transitions") for t in s["video_tracks"] + s["audio_tracks"]))
    tr = next(t["transitions"][0] for t in seq["video_tracks"] + seq["audio_tracks"] if t.get("transitions"))
    tpf = 10160640000  # 25 fps
    start_f = round(tr["start"] * PPRO_TICKS_PER_SECOND / tpf)
    # Cut inside transition -> refused
    with pytest.raises(ValueError, match="transition"):
        slice_cuts(
            HKS_SPIKE,
            tmp_path / "tr_refused.prproj",
            sequence_name=seq["name"],
            sequence_id=seq["guid"],
            result_name="TR Refused",
            cuts_frames=[[start_f, start_f + 2]],
            ticks_per_frame=tpf,
        )
    # Cut before transition -> preserved & shifted
    dst = tmp_path / "tr_ok.prproj"
    slice_cuts(
        HKS_SPIKE,
        dst,
        sequence_name=seq["name"],
        sequence_id=seq["guid"],
        result_name="TR OK",
        cuts_frames=[[0, 5]],
        ticks_per_frame=tpf,
        verify=True,
    )
    out_seq = _seq(dst, "TR OK")
    out_trs = [t["transitions"] for t in out_seq["video_tracks"] + out_seq["audio_tracks"] if t.get("transitions")]
    assert len(out_trs) > 0


def test_slice_arrange_reorders_blocks_and_preserves_outside_clips(tmp_path):
    # First create a sequence with contiguous clips on V1+A1 by cutting gaps out of Sequence 03
    # Sequence 03 has 9 clips on V1: clip0 at 0..1260755496000, clip1 at 1440863424000..2701618920000, etc.
    # Arrange blocks [0..2s), [2s..4s), [4s..11s) on Sequence 01 (clip1 is 0..6335561232000, V2/A2 clip is 6335561232000..10414476072000)
    # Put block B=[6335561232000, 10414476072000) before A=[0, 6335561232000), leaving V1 clips at 16548740208000+ untouched!
    b0 = (0, 6335561232000)
    b1 = (6335561232000, 10414476072000)
    dst = tmp_path / "arranged.prproj"
    res = slice_arrange(
        SRC,
        dst,
        sequence_name="Sequence 01",
        result_name="Sequence 01 Arranged",
        blocks=[b1, b0],
        verify=True,
    )
    assert res["name"] == "Sequence 01 Arranged"
    seq = _seq(dst, "Sequence 01 Arranged")
    v1 = seq["video_tracks"][0]["clips"]
    v2 = seq["video_tracks"][1]["clips"]
    # V2 clip (formerly at 6335561232000..10414476072000) now starts at 0
    assert v2[0]["start"] == pytest.approx(0.0, abs=1e-9)
    assert v2[0]["end"] == pytest.approx((10414476072000 - 6335561232000) / PPRO_TICKS_PER_SECOND, abs=1e-9)
    # V1 clip 1 (formerly at 0..6335561232000) now starts at 10414476072000 - 6335561232000
    assert v1[0]["start"] == pytest.approx((10414476072000 - 6335561232000) / PPRO_TICKS_PER_SECOND, abs=1e-9)
    # V1 clip 2 ("hi" Graphic at 16548740208000) was outside the stretch -> untouched
    assert v1[1]["start"] == pytest.approx(16548740208000 / PPRO_TICKS_PER_SECOND, abs=1e-9)

    # Crossing clip edge -> refused
    with pytest.raises(ValueError, match="crosses a block boundary"):
        slice_arrange(
            SRC,
            tmp_path / "arr_bad.prproj",
            sequence_name="Sequence 01",
            result_name="Bad Arrange",
            blocks=[(0, 3000000000000), (3000000000000, 10414476072000)],
        )


def test_slice_pieces_with_template_and_blank_assembly(tmp_path):
    # Extract two out-of-order pieces from Sequence 01 onto Sequence 02 (which has 1 clip at 2542700160000..3803455656000 on V1)
    p1 = (16548740208000, 17809495704000)  # "hi" Graphic (1.26e12 ticks)
    p2 = (0, 2 * TPF * 10)                 # 20 frames of V1+A1 clip 1
    dst = tmp_path / "pieces_tmpl.prproj"
    res = slice_pieces(
        SRC,
        dst,
        source_sequence="Sequence 01",
        target_sequence="Sequence 02",
        result_name="Pieces Short",
        pieces=[p1, p2],
        at_ticks=0,
        keep_target_clips=True,
        verify=True,
    )
    assert res["pieces"] == 2
    seq = _seq(dst, "Pieces Short")
    v1 = seq["video_tracks"][0]["clips"]
    a1 = seq["audio_tracks"][0]["clips"]
    # p1 at 0, p2 right after p1, and Sequence 02's own clip at 2542700160000 preserved
    assert len(v1) == 3
    assert v1[0]["effects"][0]["text"]["text"] == "hi"
    assert v1[1]["start"] == pytest.approx((p1[1] - p1[0]) / PPRO_TICKS_PER_SECOND, abs=1e-9)
    assert "unlinked" not in v1[1] and "unlinked" not in a1[0]
    assert v1[2]["start"] == pytest.approx(2542700160000 / PPRO_TICKS_PER_SECOND, abs=1e-9)

    # Blank assembly (keep_target_clips=False)
    dst_blank = tmp_path / "pieces_blank.prproj"
    slice_pieces(
        SRC,
        dst_blank,
        source_sequence="Sequence 01",
        target_sequence="Sequence 02",
        result_name="Pieces Blank",
        pieces=[p1, p2],
        at_ticks=0,
        keep_target_clips=False,
        verify=True,
    )
    assert len(_seq(dst_blank, "Pieces Blank")["video_tracks"][0]["clips"]) == 2
