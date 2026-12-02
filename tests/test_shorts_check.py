"""shorts_check flags a 9:16 timeline that breaks the measurable Shorts rules (issue 128)."""

import pytest

from cutdeck.shorts_check import check_sequence

FEED = "Las Vegas GP 2026 Race.mp4"


def clip(start, end, name="cam.mp4", frame=(1920, 1080), **extra):
    c = {"name": name, "start": start, "end": end, "source_in": 0.0, "source_out": end - start,
         "disabled": False, "media_path": "E:\\x\\" + name, "source_frame": list(frame), "effects": []}
    c.update(extra)
    return c


def motion(pos, scale, anchor=(0.5, 0.5), crop=(0, 0, 0, 0)):
    params = {"position": {"value": list(pos)}, "scale": {"value": scale}, "rotation": {"value": 0.0},
              "anchor": {"value": list(anchor)}}
    for side, v in zip(("crop_left", "crop_top", "crop_right", "crop_bottom"), crop):
        params[side] = {"value": v}
    return {"name": "Motion", "match_name": "AE.ADBE Motion", "bypass": False, "params": params}


def text(start, end, words):
    return clip(start, end, name="Graphic", frame=(1080, 1920),
                effects=[{"name": "Text", "text": {"text": words}, "params": {}}])


def hold(start, end, **extra):
    return clip(start, end, name="CutDeck_Hold_1.png", frame=(1080, 1920), **extra)


def seq(*tracks, muted=()):
    return {"name": "TT test", "frame": [1080, 1920],
            "video_tracks": [{"index": i, "muted": i in muted, "locked": False, "clips": list(t)}
                             for i, t in enumerate(tracks)]}


def rules(sequence, **kw):
    return [f["rule"] for f in check_sequence(sequence, **kw)]


# Radio box from Russell wall v5: 190% at (475, 1091), lands at x 100-850, y 744-1438.
RADIO = motion((475 / 1080, 1091 / 1920), 190, anchor=(727.5 / 1080, 1282.5 / 1920),
               crop=(530 / 10.8, 1100 / 19.2, (1080 - 925) / 10.8, (1920 - 1465) / 19.2))


ASSETS_RENDER = "E:\\Me\\2.Tasks\\ep\\6. ASSETS\\russell_wall\\crash_6755_i.mp4"


@pytest.mark.parametrize("sequence,expected", [
    pytest.param(seq([clip(0, 10)], [clip(0, 4, FEED)], [hold(1, 4)]), [], id="hold_above_feed_hides_it"),
    pytest.param(seq([clip(0, 10)], [clip(0, 4, FEED)],
                     [hold(0, 4, effects=[motion((0.5, 0.5), 100, crop=(40, 40, 40, 40))])]), ["moving_video"],
                 id="cropped_box_above_feed_does_not_hide_it"),
    pytest.param(seq([clip(0, 10)], [clip(0, 4, "crash_6755_i.mp4", media_path=ASSETS_RENDER)]), ["moving_video"],
                 id="clip_rendered_into_assets_is_race_video"),
    pytest.param(seq([clip(0, 10)], [hold(0, 10, effects=[RADIO])]), [], id="box_inside_safe_zone"),
])
def test_flagged_rules(sequence, expected):
    assert rules(sequence) == expected


def test_box_to_y_1561_passes_and_past_it_is_flagged():
    def box_to(bottom):
        # 1080x1920 source at 100%, centred on x; cropped to x 100-850, y 1000-bottom.
        return hold(0, 10, effects=[motion((0.5, 0.5), 100, crop=(100 / 10.8, 1000 / 19.2, 230 / 10.8,
                                                                    (1920 - bottom) / 19.2))])
    assert rules(seq([clip(0, 10)], [box_to(1561)])) == []
    flags = check_sequence(seq([clip(0, 10)], [box_to(1600)]))
    assert [f["rule"] for f in flags] == ["safe_zone"]
    assert flags[0]["box"] == [100, 1000, 850, 1600]


def test_title_that_ends_off_a_cut_is_flagged():
    flags = check_sequence(seq([clip(0, 3), clip(3, 10)], [text(0, 3.5, "RUS ชนกำแพง")]))
    assert [f["rule"] for f in flags] == ["title_on_cut"]
    assert flags[0]["text"] == "RUS ชนกำแพง"

