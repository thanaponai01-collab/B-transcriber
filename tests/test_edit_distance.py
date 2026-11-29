"""The primary outcome (cutdeck/edit_distance.py): edits the user made to a build, per body minute."""

from cutdeck.edit_distance import Body, Piece, body_of, distance


def body(*pieces, covers=()):
    """Pieces as (media, source_in, source_out), laid end to end from 0."""
    keeps, t = [], 0.0
    for m, a, b in pieces:
        keeps.append(Piece(m, a, b, t, t + b - a))
        t += b - a
    return Body(keeps, [Piece(m, a, b, s, s + b - a) for m, a, b, s in covers], t / 60)


FINAL = body(("A", 0, 20), ("A", 30, 50), ("A", 60, 80))  # 60 s body = 1 minute


def test_identical_is_zero():
    d = distance(FINAL, FINAL)
    assert (d.edits, d.per_min, d.body_min) == (0, 0.0, 1.0)


def test_a_razor_cut_that_changes_nothing_is_free():
    razor = body(("A", 0, 10), ("A", 10, 20), ("A", 30, 50), ("A", 60, 80))
    assert distance(razor, FINAL).edits == 0


def test_edge_within_one_frame_matches():
    assert distance(body(("A", 0, 20.04), ("A", 30, 50), ("A", 60, 80)), FINAL).edits == 0


def test_a_trim_costs_two():
    d = distance(body(("A", 0, 22), ("A", 30, 50), ("A", 60, 80)), FINAL)
    assert (d.dialogue_edges, d.moves, d.edits) == (2, 0, 2)


def test_a_dropped_or_added_piece_costs_its_two_edges():
    extra = body(("A", 0, 20), ("A", 22, 25), ("A", 30, 50), ("A", 60, 80))
    assert distance(extra, FINAL).edits == 2
    assert distance(FINAL, extra).edits == 2


def test_a_moved_piece_costs_one():
    d = distance(body(("A", 60, 80), ("A", 0, 20), ("A", 30, 50)), FINAL)
    assert (d.dialogue_edges, d.moves) == (0, 1)


def test_media_are_matched_apart():
    assert distance(body(("B", 0, 20), ("A", 30, 50), ("A", 60, 80)), FINAL).dialogue_edges == 4


def test_cover_edges_count():
    d = distance(body(("A", 0, 20), ("A", 30, 50), ("A", 60, 80), covers=[("R", 5, 9, 18)]), FINAL)
    assert (d.cover_edges, d.edits) == (2, 2)


def test_distance_rises_with_fault_dose():
    pieces = [("A", 10 * i, 10 * i + 8) for i in range(30)]
    final, last = body(*pieces), -1
    for dose in range(0, 30, 5):
        faulty = body(*[(m, a, b + (1 if i < dose else 0)) for i, (m, a, b) in enumerate(pieces)])
        e = distance(faulty, final).edits
        assert e == 2 * dose and e > last
        last = e


def clip(media, start, end, src, **kw):
    return {"media_path": f"G:\\f\\{media}", "start": start, "end": end, "source_in": src,
            "source_out": src + end - start, "disabled": False, **kw}


def test_body_of_reads_keeps_and_out_of_sync_covers():
    seq = {"audio_tracks": [{"index": 0, "clips": [clip("a.mp4", 0, 5, 100), clip("a.mp4", 5, 10, 200),
                                                   clip("sfx.wav", 4, 6, 0)]}],
           "video_tracks": [{"index": 0, "clips": [clip("a.mp4", 0, 10, 100)]},
                            {"index": 1, "clips": [clip("a.mp4", 5, 10, 200),   # in sync: the main shot
                                                   clip("a.mp4", 4, 6, 300)]}]}  # a cutaway
    b = body_of(seq, 0.0)
    assert [(k.media, k.source_in) for k in b.keeps] == [("a.mp4", 100), ("a.mp4", 200)]
    assert [(c.media, c.source_in) for c in b.covers] == [("a.mp4", 300)]
    assert b.minutes == 10 / 60
