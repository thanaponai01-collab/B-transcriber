"""Scorer for HKS proposals against the gold (cutdeck/hks_score.py). Answers computed by hand."""

import pytest

from cutdeck.hks_gold import Cut, DayGold, OutputCut, SourceRange
from cutdeck.hks_score import Gold, Proposal, gold_of, gold_proposal, keep_all, parse_proposal, score


def ms(*ranges):
    return [(round(a * 1000), round(b * 1000)) for a, b in ranges]


def gold(span, **keeps):
    return Gold({m: (round(span[0] * 1000), round(span[1] * 1000)) for m in keeps},
                {m: ms(*rs) for m, rs in keeps.items()})


def proposal(covered=None, **keeps):
    return Proposal({m: ms(*rs) for m, rs in keeps.items()},
                    {m: ms(*rs) for m, rs in (covered or {}).items()})


def by_class(s):
    return {c.name: (c.proposed, c.hits, c.precision, c.gold, c.found, c.recall) for c in s.classes}


# Gold A: keeps 0-10, 12-20, 30-40 over the span 0-40; drops 10-12 (2 s) and 20-30 (10 s).
G = gold((0, 40), A=[(0, 10), (12, 20), (30, 40)])
# Proposal: keeps 0-10.4 and 12-25; drops 10.4-12 (1.6 s, between keeps) and 25-40 (15 s, tail).
P = proposal(A=[(0, 10.4), (12, 25)])


def test_an_edge_matches_at_most_once():
    g = gold((0, 30), A=[(0, 10), (20, 30)])  # one gold start at 10, one gold end at 20
    s = score(g, proposal(A=[(0, 9.8), (9.9, 10.1), (10.2, 30)]))  # starts 9.8, 10.1; ends 9.9, 10.2
    assert (s.proposed_edges, s.gold_edges, s.edge_hits) == (4, 2, 1)  # both starts near 10; one counts


def test_classes_precision_by_proposed_length_recall_over_gold():
    c = by_class(score(G, P))
    assert c["0.6-3s"] == (1, 1, 1.0, 1, 1, 1.0)  # 10.4-12 lies in 10-12; 10-12 is 80 % dropped
    assert c[">=15s"] == (1, 0, 0.0, 0, 0, None)  # 25-40: only 5 of 15 s in gold drops
    assert c["3-15s"] == (0, 0, None, 1, 1, 1.0)  # 20-30 is exactly 50 % dropped: found
    assert c["<0.6s"] == (0, 0, None, 0, 0, None)


def test_a_drop_of_exactly_0_6_s_is_in_the_0_6_to_3_class():
    g = gold((0, 20), A=[(0, 10), (10.6, 20)])
    c = by_class(score(g, proposal(A=[(0, 10), (10.6, 20)])))
    assert c["0.6-3s"] == (1, 1, 1.0, 1, 1, 1.0) and c["<0.6s"][0] == 0


def test_jump_cuts_skip_covered_drops_and_camera_changes():
    assert score(G, P).jump_cuts == 1  # 10.4-12 only; the tail 25-40 has no keep after it
    assert score(G, proposal(covered={"A": [(10.4, 12)]}, A=[(0, 10.4), (12, 25)])).jump_cuts == 0
    assert score(G, P, camera_changes={"A": [12.12]}).jump_cuts == 0
    assert score(G, P, camera_changes={"A": [12.13]}).jump_cuts == 1


def test_unknown_media_is_an_error():
    with pytest.raises(ValueError, match="not in the scored span"):
        score(G, proposal(Z=[(0, 1)]))


def test_length_in_range():
    assert score(G, P, length_range=(20, 25)).length_in_range
    assert not score(G, P, length_range=(900, 1200)).length_in_range


def day_gold():
    """Hook 0-10 (a keep re-used from 500 s); body keeps 100-110, 115-120, 120.24-125 (same sync,
    a muted censor gap, so no Cut), 140-145. Cuts: 110->115 uncovered, 125->140 covered."""
    k = [SourceRange("A", 500, 505, 0, 5), SourceRange("A", 100, 110, 10, 20),
         SourceRange("A", 115, 120, 20, 25), SourceRange("A", 120.24, 125, 25.24, 30),
         SourceRange("A", 140, 145, 30, 35)]
    yt = OutputCut("1 YOUTUBE", 40, 40, 10, k, [], [Cut(20, 5, False), Cut(30, 15, True)])
    return DayGold("d", "p", ["A", "B"], {"A": 200.0, "B": 50.0}, None, None, yt, None, None, [])


def test_gold_from_a_day_scores_body_keeps_only():
    g = gold_of(day_gold())
    assert g.span == {"A": (100000, 145000)}
    assert g.keeps == {"A": ms((100, 110), (115, 120), (120.24, 125), (140, 145))}


def test_gold_proposal_flags_only_the_uncovered_cut_as_a_jump():
    day = day_gold()
    g = gold_of(day)
    p = gold_proposal(day, g)
    assert p.covered == {"A": ms((120, 120.24), (125, 140))}
    s = score(g, p)
    assert s.jump_cuts == 1 and s.agreement == 1.0 and s.boundary_recall == 1.0


def test_file_span_covers_every_footage_file():
    g = gold_of(day_gold(), "file")
    assert g.span == {"A": (0, 200000), "B": (0, 50000)}
    s = score(g, keep_all(g))
    assert s.span_s == 250 and s.keep_recall == 1.0
    assert s.gold_edges == 8  # A drops 0-100, 110-115, 120-120.24, 125-140, 145-200: 4 starts, 4 ends


def test_parse_proposal_validates_ranges():
    p = parse_proposal({"keeps": {"A": [[5, 10], [0, 5]]}, "covered": {"A": [[10, 12]]}})
    assert p.keeps == {"A": [(0, 10000)]} and p.covered == {"A": [(10000, 12000)]}
    with pytest.raises(ValueError, match="in < out"):
        parse_proposal({"keeps": {"A": [[5, 5]]}})
    with pytest.raises(ValueError, match="'keeps'"):
        parse_proposal({})
