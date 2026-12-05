"""Tests for the Rust cutdeck_core PyO3 extension and its Python fallbacks."""
from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

import cutdeck_core
from cutdeck import ocr
from cutdeck.prproj_reader import read_project, subclips

PROBE_PRPROJ = Path(__file__).resolve().parent.parent / "test_projects" / "probe.prproj"


def test_cutdeck_core_exports():
    assert hasattr(cutdeck_core, "PrprojDoc")
    assert hasattr(cutdeck_core, "read_gzip_str")
    assert hasattr(cutdeck_core, "write_gzip")
    assert hasattr(cutdeck_core, "ocr_rgba")


def test_gzip_round_trip(tmp_path):
    target = tmp_path / "sample.prproj"
    payload = '<?xml version="1.0" encoding="UTF-8"?><PremiereData Version="3"><Sequence ObjectUID="u1"><Name>สวัสดี</Name></Sequence></PremiereData>'
    cutdeck_core.write_gzip(str(target), payload.encode("utf-8"), 1)
    assert target.read_bytes()[:2] == b"\x1f\x8b"
    assert cutdeck_core.read_gzip_str(str(target)) == payload


def test_prproj_doc_metadata_and_errors():
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<PremiereData Version="3">\n'
        '  <Clip ObjectID="10"><ID>42</ID><Ref ObjectRef="999"/></Clip>\n'
        '  <Clip ObjectID="10"><ID>5000000000</ID></Clip>\n'
        '  <Param ObjectID="20"><StartKeyframeValue BinaryHash="abc">AQID</StartKeyframeValue></Param>\n'
        '  <Sequence ObjectUID="uid-1"><Name>S1</Name></Sequence>\n'
        '</PremiereData>'
    )
    doc = cutdeck_core.PrprojDoc.from_xml(xml)
    assert doc.max_oid == 20
    assert doc.max_node_id == 42  # 5000000000 >= 4e9 is excluded
    assert doc.duplicate_oid_count == 1
    assert doc.dangling_refs() == ["999"]
    assert doc.blobs() == {"abc": "AQID"}
    assert doc.has_id("20")
    assert doc.has_id("uid-1")
    assert not doc.has_id("999")
    assert doc.object_text("Sequence", "uid-1", True) == '<Sequence ObjectUID="uid-1"><Name>S1</Name></Sequence>'

    with pytest.raises(ValueError, match="found >1"):
        doc.object_span("Clip", "10", False)
    with pytest.raises(ValueError, match="found 0"):
        doc.object_span("Clip", "missing", False)


@pytest.mark.skipif(not PROBE_PRPROJ.exists(), reason="test_projects/probe.prproj not present")
def test_read_project_and_subclips_parity_with_python(monkeypatch):
    monkeypatch.delenv("CUTDECK_NO_RUST", raising=False)
    rust_proj = read_project(PROBE_PRPROJ)
    rust_subs = subclips(PROBE_PRPROJ)

    monkeypatch.setenv("CUTDECK_NO_RUST", "1")
    py_proj = read_project(PROBE_PRPROJ)
    py_subs = subclips(PROBE_PRPROJ)

    assert rust_proj == py_proj
    assert rust_subs == py_subs


def test_ocr_read_via_rust(monkeypatch):
    monkeypatch.delenv("CUTDECK_NO_RUST", raising=False)
    img = Image.new("RGB", (480, 120), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 36)
    except OSError:
        font = ImageFont.load_default()
    draw.text((24, 30), "CUTDECK TEST 2026", fill="black", font=font)

    lines = ocr.read(img, offset=(10, 20))
    assert lines, "Expected WinRT OCR to recognize rendered text"
    joined = " ".join(line["text"] for line in lines).upper()
    assert "CUTDECK" in joined or "TEST" in joined
    for line in lines:
        x0, y0, x1, y1 = line["box"]
        assert 10 <= x0 < x1 <= 10 + 480
        assert 20 <= y0 < y1 <= 20 + 120


def test_ocr_rgba_validation():
    with pytest.raises(ValueError):
        cutdeck_core.ocr_rgba(b"", 0, 10)
    with pytest.raises(ValueError):
        cutdeck_core.ocr_rgba(b"\x00" * 12, 2, 2)


def test_scan_stream_parity_with_numpy(tmp_path, monkeypatch):
    import io
    import numpy as np
    from cutdeck import camera_cuts

    rng = np.random.default_rng(7)
    n_frames = 300  # crosses SCAN_BATCH (256) boundary
    frames = np.zeros((n_frames, camera_cuts.SCAN_H, camera_cuts.SCAN_W, 3), dtype=np.uint8)
    frames[:100] = 30
    frames[100:260] = 210  # hard cut at 100
    frames[260:] = rng.integers(0, 256, size=(40, camera_cuts.SCAN_H, camera_cuts.SCAN_W, 3), dtype=np.uint8)
    raw = frames.tobytes()

    monkeypatch.delenv("CUTDECK_NO_RUST", raising=False)
    r_diffs, r_pair_at = camera_cuts._scan_stream(io.BytesIO(raw), tmp_path / "r.thumbs", tmp_path / "r.pairs")

    monkeypatch.setenv("CUTDECK_NO_RUST", "1")
    p_diffs, p_pair_at = camera_cuts._scan_stream(io.BytesIO(raw), tmp_path / "p.thumbs", tmp_path / "p.pairs")

    assert r_pair_at == p_pair_at
    assert np.allclose(r_diffs, p_diffs, atol=1e-9)
    assert (tmp_path / "r.thumbs").read_bytes() == (tmp_path / "p.thumbs").read_bytes()
    assert (tmp_path / "r.pairs").read_bytes() == (tmp_path / "p.pairs").read_bytes()

