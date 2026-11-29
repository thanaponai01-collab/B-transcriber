from __future__ import annotations

import logging

from transcribe.contracts import RecognizedToken
from transcribe.pipeline.align_hyp import AlignSlot

logger = logging.getLogger(__name__)


class ReconcilerViolation(RuntimeError):
    """The reconciler emitted text no engine proposed — a select-only breach."""


def _candidates_text(slot: AlignSlot) -> set[str]:
    return {t.text for t in slot.candidates_a + slot.candidates_b}


def _pick(slot: AlignSlot) -> tuple[RecognizedToken, str]:
    a_tokens = slot.candidates_a
    b_tokens = slot.candidates_b

    if a_tokens and not b_tokens:
        chosen = a_tokens[0]
        source = "a"

    elif b_tokens and not a_tokens:
        chosen = b_tokens[0]
        source = "b"

    else:
        ta, tb = a_tokens[0], b_tokens[0]
        if ta.text == tb.text:
            if ta.confidence is not None and tb.confidence is not None:
                conf = (ta.confidence + tb.confidence) / 2
            else:
                conf = ta.confidence or tb.confidence
            chosen = RecognizedToken(
                text=ta.text,
                start_ms=min(ta.start_ms, tb.start_ms),
                end_ms=max(ta.end_ms, tb.end_ms),
                confidence=conf,
                script=ta.script,
            )
            source = "both"
        else:
            chosen, source = _script_fallback(ta, tb)

    allowed = _candidates_text(slot)
    if chosen.text not in allowed:
        raise ReconcilerViolation(
            f"Reconciler produced text {chosen.text!r} not in candidate set {allowed!r}. "
            "This violates the select-only rule."
        )

    return chosen, source


def _script_fallback(
    ta: RecognizedToken, tb: RecognizedToken
) -> tuple[RecognizedToken, str]:
    if ta.confidence is not None and tb.confidence is not None and ta.confidence != tb.confidence:
        return (ta, "a") if ta.confidence > tb.confidence else (tb, "b")
    script = ta.script
    if script == "thai":
        return ta, "a"
    if script == "latin":
        return tb, "b"
    ca = ta.confidence or 0.0
    cb = tb.confidence or 0.0
    if ca >= cb:
        return ta, "a"
    return tb, "b"


def reconcile(slots: list[AlignSlot]) -> list[tuple[RecognizedToken, str]]:
    """
    Reconcile all slots.

    Args:
        slots: output of align_hyp.align()
    Returns:
        list of (RecognizedToken, source_engine) in slot order
    """
    results = []
    disagreements = 0

    for slot in slots:
        if not slot.candidates_a and not slot.candidates_b:
            continue
        token, source = _pick(slot)
        results.append((token, source))
        if source in ("a", "b") and slot.candidates_a and slot.candidates_b:
            disagreements += 1

    logger.debug(
        "Reconciled %d slots; %d disagreements routed to fallback", len(slots), disagreements
    )
    return results
