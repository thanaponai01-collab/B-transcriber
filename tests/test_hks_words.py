"""Step 2.1 coverage check: a kept stretch of speech must have words under it."""
from cutdeck.hks_words import LONG_KEEP, MIN_COVERED, coverage

A = "a.mp4"


def test_every_long_keep_with_a_word_passes():
    words = {A: [[10.0, 10.4, "x"], [30.0, 30.5, "y"]]}
    r = coverage([(A, 9.0, 12.0), (A, 29.0, 31.0)], words)
    assert (r["keeps"], r["holes"], r["covered"], r["pass"]) == (2, [], 1.0, True)


def test_one_long_hole_fails_even_above_the_bar():
    keeps = [(A, i * 10.0, i * 10.0 + 3) for i in range(100)] + [(A, 2000.0, 2000.0 + LONG_KEEP)]
    words = {A: [[i * 10.0 + 1, i * 10.0 + 1.2, "w"] for i in range(100)]}
    r = coverage(keeps, words)
    assert r["covered"] > MIN_COVERED and r["pass"] is False
