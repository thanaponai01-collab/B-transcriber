"""premiere_ui.set_transition_setting's pixel and label reading, offline. The OCR lines are the ones
Windows OCR read from Effect Controls with a Cross Dissolve selected (live 2026-11-29)."""
import numpy as np
import pytest
from PIL import Image

from cutdeck import premiere_ui as ui

BLUE = ui.PLAYHEAD_RGB


def _image(draw) -> Image.Image:
    a = np.full((400, 300, 3), 30, dtype=np.uint8)
    a[:, 5] = BLUE  # a focused panel's border: the same blue, in both images
    draw(a)
    return Image.fromarray(a)


def test_playhead_column_is_the_column_that_gained_blue():
    away = _image(lambda a: a.__setitem__((slice(50, 380), 40), BLUE))
    inside = _image(lambda a: a.__setitem__((slice(50, 380), 200), BLUE))
    assert ui.playhead_column(away, inside) == (200, 50, 379)


def test_playhead_column_refuses_when_nothing_moved():
    same = _image(lambda a: None)
    with pytest.raises(RuntimeError, match="playhead"):
        ui.playhead_column(same, same)


def test_track_band_is_the_rows_that_changed_beside_the_playhead():
    before = _image(lambda a: None)
    selected = _image(lambda a: a.__setitem__((slice(210, 250), slice(100, 260)), 120))
    assert ui.track_band(before, selected, 200, 50, 379) == (210, 249)


def _line(text, box):
    return {"text": text, "box": box, "words": [{"text": t, "box": box} for t in text.split()]}


LINES = [_line("> t) Ease In", (252, 578, 320, 592)), _line("> t) Ease Out", (252, 599, 330, 613)),
         _line("34.0", (346, 582, 366, 590)), _line("34.0", (346, 603, 366, 611)),
         _line("Alignment: End at Cut", (309, 222, 426, 234))]


def test_setting_row_reads_the_number_beside_its_label():
    row = ui.setting_row(LINES, "Ease In")
    assert row["value"] == 34.0 and row["value_box"] == (346, 582, 366, 590)


def test_setting_row_refuses_a_missing_label_or_a_row_without_a_number():
    with pytest.raises(RuntimeError, match="0 rows"):
        ui.setting_row(LINES, "Blur Amount")
    with pytest.raises(RuntimeError, match="no number"):
        ui.setting_row(LINES + [_line("Invert Focus", (272, 686, 332, 694))], "Invert Focus")
