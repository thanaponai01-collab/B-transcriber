from transcribe.eval.errors import analyse


def _cue(text, s, e):
    return {"text": text, "start_ms": s, "end_ms": e, "script": "thai"}


def test_analyse_labels_each_deletion_by_what_the_output_has_there():
    ref = [_cue("สวัสดีครับ", 0, 1000), _cue("ยี่สิบ", 2000, 2500), _cue("ไปกินข้าว", 4000, 5000)]
    hyp = [_cue("สวัสดี", 0, 1000), _cue("20", 2000, 2500)]
    a = analyse(ref, hyp, {})
    assert a["ref_chars"] == len("สวัสดีครับยี่สิบไปกินข้าว")
    assert a["del"] == {"inside": 4, "digits": 6, "dropped": 9}
    assert a["sub"] == 0 and a["ins"] == {}


def test_analyse_counts_extra_output_where_the_reference_has_nothing():
    ref = [_cue("ครับ", 0, 500)]
    hyp = [_cue("ครับ", 0, 500), _cue("อืม", 3000, 3300)]
    a = analyse(ref, hyp, {})
    assert a["ins"] == {"extra": 3}
