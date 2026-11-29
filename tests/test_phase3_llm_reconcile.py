"""Reconciler _script_fallback: the tiebreak on A/B disagreements.

Run: python -m pytest tests/test_phase3_llm_reconcile.py -v
"""


# ── _script_fallback: confidence-first fix (script alone can't break a Thai-vs-Thai tie) ─

def test_script_fallback_prefers_confidence_over_script():
    from transcribe.contracts import RecognizedToken
    from transcribe.pipeline.reconcile import _script_fallback

    # Both Thai script, but B is far more confident — confidence should win,
    # not A's self-reported script (the old circular behavior always picked A).
    ta = RecognizedToken("ครับ", 0, 500, 0.3, "thai")
    tb = RecognizedToken("ค่ะ", 0, 500, 0.95, "thai")
    chosen, source = _script_fallback(ta, tb)
    assert source == "b"
    assert chosen.text == "ค่ะ"


def test_script_fallback_uses_script_when_confidence_absent():
    from transcribe.contracts import RecognizedToken
    from transcribe.pipeline.reconcile import _script_fallback

    ta = RecognizedToken("ครับ", 0, 500, None, "thai")
    tb = RecognizedToken("cup", 0, 500, None, "latin")
    chosen, source = _script_fallback(ta, tb)
    assert source == "a"
    assert chosen.text == "ครับ"
