import json

from transcribe.eval import term_recall as tr

TS = {"thai_ok": ["brake"], "latin_variants": {"kerb": ["curb"]},
      "aliases": {"hairpin": ["แฮร์พิน"], "brake": ["เบรก"], "chicane": ["ชิเคน"]}}


def test_latin_hit_ignores_case_space_and_hyphen():
    r = tr.score_item("เห็น RedBull ที่", "เห็น red-bull ที่", TS)
    assert r["terms"] == ["redbull"] and r["latin"] == [True] and r["any"] == [True]


def test_thai_alias_counts_only_for_any_script():
    r = tr.score_item("ใน Hairpin ก็", "ในแฮร์พินก็", TS)
    assert r["latin"] == [False] and r["any"] == [True]


def test_dropped_or_misheard_term_misses_both():
    assert tr.score_item("โดน Undercut ไหม", "โดนอันเดอร์คลาสไหม", TS)["any"] == [False]


def test_thai_ok_term_counts_in_thai_for_latin():
    assert tr.score_item("เพราะว่าเรา brake", "เพราะว่าเราเบรก", TS)["latin"] == [True]


def test_longer_term_matched_first_and_each_occurrence_once():
    r = tr.score_item("Nouvelle Chicane เป็น Chicane", "Nouvelle Chicane เป็น", TS)
    assert dict(zip(r["terms"], r["latin"])) == {"nouvellechicane": True, "chicane": False}


def test_latin_variant_and_spurious_count():
    r = tr.score_item("ปีน Kerb", "ปีน curb DRS", TS)
    assert r["latin"] == [True] and r["spurious"] == 1


def test_windows_take_overlapping_spans_and_merge_within_margin():
    items = [{"start_ms": 10_000, "end_ms": 12_000}, {"start_ms": 31_000, "end_ms": 32_000},
             {"start_ms": 90_000, "end_ms": 91_000}]
    spans = [(0, 5_000), (9_000, 30_000), (30_500, 40_000), (60_000, 70_000), (89_000, 95_000)]
    assert tr.windows(items, spans) == [(8_000, 41_000, [(9_000, 30_000), (30_500, 40_000)]),
                                        (88_000, 96_000, [(89_000, 95_000)])]


def test_committed_termset_is_consistent():
    ts = json.loads(tr.TERMSET.read_text(encoding="utf-8"))
    terms = {t for it in ts["items"] for t in tr.terms_of(it["ref"])}
    assert len(ts["items"]) == len({it["id"] for it in ts["items"]})
    assert set(ts["thai_ok"]) <= terms
    assert terms <= set(ts["aliases"]), sorted(terms - set(ts["aliases"]))
