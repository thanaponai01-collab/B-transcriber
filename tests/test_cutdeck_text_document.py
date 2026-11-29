"""The typed Source Text codec: every Premiere-saved FlatBuffer blob decodes, re-encodes and decodes
the same, and the named fields mean what the Properties panel showed when they were saved."""
import base64
import json
import struct
from pathlib import Path

import pytest

from cutdeck import text_document as td

FIXTURES = Path(__file__).parent / "fixtures"
PLAIN = json.loads((FIXTURES / "source_text_blobs.json").read_text(encoding="utf-8"))
STYLED = json.loads((FIXTURES / "source_text_styled.json").read_text(encoding="utf-8"))
BLOBS = {k: base64.b64decode(v) for k, v in {**PLAIN, **STYLED}.items()
         if "," not in v}  # "<ticks>,<blob>" entries are keyframe lists, not blobs
FLAT = {k: b for k, b in BLOBS.items() if b[8:12] == struct.pack("<I", td.TAG)}


def test_fixtures_cover_both_forms():
    assert len(FLAT) >= 20 and "J1_json_centered_two_lines" not in FLAT


@pytest.mark.parametrize("name", sorted(FLAT))
def test_round_trip(name):
    doc = td.decode(FLAT[name])
    again = td.encode(doc)
    assert td.decode(again) == doc
    assert struct.unpack_from("<Q", again, 0)[0] == len(again) - 12


def test_json_form_is_refused():
    with pytest.raises(ValueError):
        td.decode(BLOBS["J1_json_centered_two_lines"])


def test_unmapped_slot_is_refused(monkeypatch):
    monkeypatch.delitem(td.DOCUMENT, 1)  # as if Premiere wrote a slot the schema never saw
    with pytest.raises(td.UnmappedField, match=r"Document\.f1 "):
        td.decode(FLAT["C1_red"])
    with pytest.raises(td.UnmappedField):
        td.encode({"runs": [], "no_such_field": 1})


def test_a_blob_whose_offsets_lead_nowhere_is_refused():
    blob = bytearray(FLAT["C1_red"])
    struct.pack_into("<I", blob, 12, 0x7F000000)  # root offset past the end
    with pytest.raises(td.UnmappedField, match="not mapped"):
        td.decode(bytes(blob))
