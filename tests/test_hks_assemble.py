"""The draft as a build request (cutdeck/hks_assemble.py): the offline check catches a broken body."""

from cutdeck import hks_assemble as asm
from cutdeck.hks_build import ticks


def _item(at, a, b, v=0):
    return {"at_ticks": ticks(at), "in_ticks": ticks(a), "out_ticks": ticks(b), "v": v, "a": 0 if v == 0 else None}


def test_a_gap_in_the_body_or_a_bare_cut_is_reported():
    bed = {**_item(0, 0, 20), "v": None, "a": 4}
    good = {"show_end": 20.0, "covers": [(10.0, "same_moment")],
            "items": [_item(0, 100, 110), _item(10, 200, 210), _item(9, 50, 52, v=1), bed]}
    assert asm.check(good) == []
    gap = {**good, "items": [_item(0, 100, 110), _item(11, 200, 209), _item(9, 50, 52, v=1), bed]}
    assert any("gap" in p for p in asm.check(gap))
    bare = {**good, "items": [_item(0, 100, 110), _item(10, 200, 210), bed]}
    assert any("no cover" in p for p in asm.check(bare))


def test_a_request_in_the_assemble_shape_compiles_with_its_bed_level(tmp_path):
    # Same item shape as request() (ids, string ticks, a linked body, a V2 cover, a levelled bed),
    # compiled on the volume golden, whose seed has 4 audio tracks (a real day uses A5 / A6).
    from pathlib import Path
    from cutdeck import hks_finish
    from cutdeck.prproj_compile import compile_sequence
    src = Path(__file__).resolve().parent.parent / "docs/research/premiere-goldens/pairs/keys-increase-clip-volume/after.prproj"
    clip = "verify-clip-1080x1920-30fps.mp4"
    req = {"command": "compile_sequence", "seed_sequence": "fixture layered", "name": "CutDeck draft T YT", "save": True,
           "items": [{"id": "V1@0.00", "media": clip, **_item(0, 1, 3)},
                     {"id": "V1@2.00", "media": clip, **_item(2, 4, 5)},
                     {"id": "V2@1.50", "media": clip, **_item(1.5, 0, 1, v=1)},
                     {"id": "BGM0@0.00", "media": clip, **_item(0, 0, 3), "v": None, "a": 3,
                      "level": hks_finish.level(-33)}]}
    res = compile_sequence(src, tmp_path / "draft.prproj", {k: req[k] for k in asm.COMMAND_ARGS}, verify=True)
    assert (res["video_clips"], res["audio_clips"], res["links"]) == (3, 3, 2)
