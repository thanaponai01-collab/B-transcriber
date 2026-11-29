"""premiere_ui.set_transition_setting's pixel and label reading, offline. The OCR lines are the ones
Windows OCR read from Effect Controls with a Cross Dissolve selected (live 2026-11-29)."""
from pathlib import Path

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


DROPDOWN = LINES + [_line("Type", (272, 622, 297, 634)), _line("Cross Dis...", (355, 622, 406, 634))]


def test_dropdown_row_reads_the_text_beside_its_label():
    row = ui.dropdown_row(DROPDOWN, "Type")
    assert row["value"] == "Cross Dis..." and row["value_box"] == (355, 622, 406, 634)


def test_a_cut_short_dropdown_shows_only_options_that_start_with_it():
    assert ui.shows("Cross Dis...", "Cross Dissolve")
    assert not ui.shows("Cross Dis...", "Dip to Black")
    assert ui.shows("Normal", "normal") and not ui.shows("Normal", "Normal Plus")
    assert not ui.shows("...", "Anything")


def _checkbox_image(ticked: bool) -> Image.Image:
    """The Invert Focus box as the round 5 screenshot draws it: a 12x12 light outline at x 346-357."""
    a = np.full((720, 420, 3), 35, dtype=np.uint8)
    a[684:696, 346] = a[684:696, 357] = a[684, 346:358] = a[695, 346:358] = 200
    if ticked:
        a[686:694, 348:356] = 190
    return Image.fromarray(a)


def test_checkbox_is_found_right_of_its_label_and_read_from_inside():
    label = (272, 686, 332, 694)
    centre = ui.checkbox_at(_checkbox_image(False), label)
    assert centre == (352, 690)
    assert not ui.box_ticked(_checkbox_image(False), centre)
    assert ui.box_ticked(_checkbox_image(True), centre)


def test_no_checkbox_beside_a_label_refuses():
    with pytest.raises(RuntimeError, match="no checkbox"):
        ui.checkbox_at(_image(lambda a: None).resize((420, 720)), (272, 686, 332, 694))


def test_ocr_glyphs_after_a_label_or_option_are_ignored():
    """What Windows OCR read live on 2026-11-29 (round 7): the box as "O", "..." as "—", the chevron as "v"."""
    words = [{"text": "Invert", "box": (272, 684, 302, 696)}, {"text": "Focus", "box": (305, 684, 332, 696)},
             {"text": "O", "box": (346, 684, 358, 696)}]
    lines = [{"text": "Invert Focus O", "box": (272, 684, 358, 696), "words": words}, _line("Type", (272, 622, 296, 634)),
             _line("Cross Dis— v", (355, 624, 429, 632))]
    assert ui._label_line(lines, "Invert Focus")["box"] == (272, 684, 332, 696)
    assert ui.dropdown_row(lines, "Type")["value"] == "Cross Dis— v"
    assert ui.shows("Cross Dis— v", "Cross Dissolve") and not ui.shows("Cross Dis— v", "Film Dissolve")
    assert ui.shows("Natural Di. v", "Natural Dissolve")  # OCR read "..." as "."


# A Constant Power's rows as Windows OCR read them (live 2026-11-30): the timecode after Duration is
# never read, Alignment comes with or without its colon on the value's line.
AUDIO = [_line("Duration", (462, 188, 504, 196)), _line("Alignment: Center at— v", (451, 208, 590, 220)),
         _line("Fade Shape", (318, 258, 375, 270)), _line("Cosine", (554, 256, 587, 266)),
         _line("Fade Value", (318, 280, 373, 290)), _line("19", (546, 280, 557, 288))]


def test_a_label_joined_with_its_value_reads_the_rest_of_the_line():
    for alignment in AUDIO[1], _line("Alignment Center at— v", (450, 208, 590, 220)):
        row = ui.dropdown_row([alignment], "Alignment")
        assert ui.shows(row["value"], "Center at Cut") and not ui.shows(row["value"], "Start at Cut")
    assert ui.dropdown_row(AUDIO, "Fade Shape")["value"] == "Cosine"
    assert ui.setting_row(AUDIO, "Fade Value")["value"] == 19.0
    with pytest.raises(RuntimeError, match="no number right of 'Duration'"):
        ui.setting_row(AUDIO, "Duration")


def test_a_dropdown_reading_ignores_where_ocr_put_spaces():
    assert ui.shows("Centerat Cut v", "Center at Cut") and not ui.shows("Centerat Cut v", "Start at Cut")


STRIPS = Path(__file__).parent / "data" / "effect-controls"


@pytest.mark.parametrize("name, shown", [("005", "00:00:00:05"), ("031", "00:00:01:01"), ("089", "00:00:02:29")])
def test_duration_timecode_is_read_from_premieres_glyphs(name, shown):
    """Strips right of Duration as Effect Controls drew them (live 2026-11-30, held out of the templates)."""
    assert ui.read_timecode(Image.open(STRIPS / f"{name}.png")) == shown


def test_a_strip_without_timecode_digits_is_refused():
    with pytest.raises(RuntimeError, match="no timecode"):
        ui.read_timecode(Image.new("RGB", (72, 18), (30, 30, 30)))
    noise = Image.fromarray(np.random.default_rng(0).integers(0, 255, (18, 72, 3), dtype=np.uint8))
    with pytest.raises(RuntimeError, match="timecode"):
        ui.read_timecode(noise)


def _words(text, box):
    """An OCR line whose words split its box evenly (enough for the twirl test)."""
    parts, (x0, y0, x1, y1) = text.split(), box
    w = (x1 - x0) / len(parts)
    return {"text": text, "box": box, "words": [{"text": t, "box": (round(x0 + i * w), y0, round(x0 + (i + 1) * w), y1)}
                                                for i, t in enumerate(parts)]}


def test_closed_groups_are_the_twirled_lines_below_alignment():
    """Cross Dissolve's Effect Controls as Windows OCR read it (live 2026-11-30)."""
    lines = [_words("Alignment: End at Cut", (309, 222, 426, 234)), _words("v fx Cross Dissolve", (224, 320, 327, 332)),
             _words("> Transition Timing", (238, 342, 358, 354)), _words("v VÉual Curve Editor", (238, 383, 364, 392)),
             _words("> t) Ease In", (252, 578, 320, 592)), _words("> Voicem...", (20, 342, 90, 354))]
    assert [l["text"] for l in ui.collapsed_groups(lines)] == ["> Transition Timing"]


def test_a_percent_value_is_read_from_its_strip(monkeypatch):
    """Start 0.0 % and End 100.0 % (whole-window OCR missed one and garbled the other, live 2026-11-30)."""
    canvas = Image.new("RGB", (800, 600), (30, 30, 30))
    canvas.paste(Image.open(STRIPS / "start-end-280-355.png"), (280, 355))
    monkeypatch.setattr(ui, "window_image", lambda: canvas)
    assert ui.number_row((286, 364, 309, 372))["value"] == 0.0
    assert ui.number_row((286, 384, 305, 394))["value"] == 100.0


def test_an_audio_transitions_number_far_right_of_its_label_is_read(monkeypatch):
    """Fade Value 50, ~175 px right of its label (round 8: whole-window OCR missed it)."""
    canvas = Image.new("RGB", (800, 600), (30, 30, 30))
    canvas.paste(Image.open(STRIPS / "fade-value-300-270.png"), (300, 270))
    monkeypatch.setattr(ui, "window_image", lambda: canvas)
    assert ui.number_row((318, 280, 372, 290))["value"] == 50.0


def test_a_click_covered_by_another_window_is_refused(monkeypatch):
    """A UDT-loaded CutDeck panel floated over Effect Controls; clicks landed on it (live 2026-11-30)."""
    clicks = []

    class User32:
        def __init__(self, root):
            self.root = root

        def WindowFromPoint(self, point):
            return 7

        def GetAncestor(self, hwnd, flag):
            return self.root

    monkeypatch.setattr(ui.screenshot, "premiere_window", lambda: 100)
    monkeypatch.setattr(ui, "click", lambda x, y: clicks.append((x, y)))
    monkeypatch.setattr(ui, "_user32", lambda: User32(200))
    with pytest.raises(RuntimeError, match="covers"):
        ui._click_main(5, 6)
    monkeypatch.setattr(ui, "_user32", lambda: User32(100))
    ui._click_main(5, 6)
    assert clicks == [(5, 6)]
