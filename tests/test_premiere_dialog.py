"""premiere_dialog's template check and label lookup, offline. OCR lines are what Windows OCR read
from Premiere's Add Tracks dialog (live 2026-11-30)."""
from pathlib import Path

import pytest
from PIL import Image

from cutdeck.commands import dialog


def _line(text, box):
    parts, (x0, y0, x1, y1) = text.split(), box
    w = (x1 - x0) / len(parts)
    return {"text": text, "box": box, "words": [{"text": t, "box": (round(x0 + i * w), y0, round(x0 + (i + 1) * w), y1)}
                                                for i, t in enumerate(parts)]}


ADD_TRACKS = [_line("Add Tracks", (16, 10, 74, 20)), _line("Add video tracks", (40, 55, 120, 64)), _line("Amount", (50, 86, 90, 94)),
              _line("Placement", (39, 122, 90, 132)), _line("Add audio tracks", (40, 165, 121, 174)), _line("Amount", (50, 196, 90, 204)),
              _line("Add audio submix tracks", (40, 311, 159, 320)), _line("Amount O", (50, 342, 106, 352))]


def test_every_dialog_template_has_a_title_and_controls():
    t = dialog.templates()
    assert len(t) >= 100 and "Add Tracks" in t
    assert [c["label"] for c in t["Add Tracks"]["controls"]].count("Amount") == 3


def test_a_repeated_label_is_named_with_its_group_and_found_under_it():
    t = dialog.templates()["Add Tracks"]
    with pytest.raises(ValueError, match="3 controls"):
        dialog.control_for(t, "Amount")
    for group, y in (("Add video tracks", 86), ("Add audio tracks", 196), ("Add audio submix tracks", 342)):
        c = dialog.control_for(t, f"{group} > Amount")
        assert dialog.find_label(ADD_TRACKS, t, c)[1] == y


def test_fields_are_checked_against_the_template_before_anything_is_typed():
    t = dialog.templates()["Add Tracks"]
    assert dialog.check(t, {"Add video tracks > Amount": 2})[0][1]["identifier"] == "videoTracksCountHotTextNumber"
    with pytest.raises(ValueError, match="0.0-100.0"):
        dialog.check(t, {"Add video tracks > Amount": 101})
    with pytest.raises(ValueError, match="number field"):
        dialog.check(t, {"Add video tracks > Amount": "two"})
    with pytest.raises(ValueError, match="0 controls"):
        dialog.check(t, {"Add titles > Amount": 1})


def test_an_unfocused_number_is_clicked_on_its_blue_digits():
    """Live 2026-11-30: a click 20 px right of "Amount" missed the audio field; its digit is at x 101-106."""
    image = Image.open(Path(__file__).parent / "data" / "dialogs" / "add-tracks.png")
    assert 101 <= dialog.hot_text_x(image, (50, 196, 90, 204)) <= 106
    assert 100 <= dialog.hot_text_x(image, (50, 342, 90, 352)) <= 106


DATA = Path(__file__).parent / "data" / "dialogs"


def test_a_checkbox_label_is_found_once_though_ocr_reads_its_box_as_a_letter():
    """Clip > Speed/Duration grabbed live 2026-11-30: x1 OCR reads "O Reverse speed", x2 "Reverse speed"."""
    lines = [{"text": "O Reverse speed", "box": (306, 84, 398, 98),
              "words": [{"text": "O", "box": (306, 84, 318, 98)}, {"text": "Reverse", "box": (328, 86, 370, 98)},
                        {"text": "speed", "box": (373, 86, 398, 98)}]},
             {"text": "Reverse speed", "box": (328, 86, 398, 98),
              "words": [{"text": "Reverse", "box": (328, 86, 370, 98)}, {"text": "speed", "box": (373, 86, 398, 98)}]}]
    t = dialog.templates()["Clip speed / duration"]
    label = dialog.find_label(lines, t, dialog.control_for(t, "Reverse speed"))
    assert label[0] == 328 and label[0] - 15 == 313  # the box premiere_ui.REVERSE_BOX measured


def test_ocr_of_popup_items_matches_the_wanted_item():
    assert dialog.same_text("After Video I", "After Video 1")
    assert dialog.same_text("s/ After Video 3", "After Video 3")
    assert not dialog.same_text("After Video 3", "After Video 1")
    assert not dialog.same_text("Before First Track", "First Track")


def test_value_right_of_a_label_is_the_shown_item():
    lines = [{"text": "Placement", "box": (39, 122, 90, 132)}, {"text": "After Video 3", "box": (107, 122, 170, 132)},
             {"text": "Amount", "box": (50, 196, 90, 204)}]
    assert dialog.value_right_of(lines, (39, 122, 90, 132))["text"] == "After Video 3"
