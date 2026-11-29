"""transcribe/thai/atoms.py — docs/archive/HANDOFF_THAI_BREAK_ATOMS.md Phase 1.

Direct unit tests for the glue-atoms inversion (break-legality knowledge as
data, not veto-at-break-time checks), plus the property test that makes the
inversion real: no cue boundary, at any target_chars setting, on either
splitter algorithm, may ever fall strictly inside an atom's span. That
invariant was impossible to state cleanly against the old scattered vetoes —
it's the whole reason this module exists.

Run: python -m pytest tests/test_thai_atoms.py -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from transcribe.words import timed_tokens, words_from_pieces
from transcribe.cues import CuePolicy, split_cues
from transcribe.thai.atoms import default_lexicon, glue_atoms, snap_boundary_offsets


def _group_words_into_cues(words, **policy_kwargs):
    """Cue splitting through its public interface, with the keyword-override
    shape this file's property tests are written against."""
    return split_cues(words, CuePolicy(**policy_kwargs))


def _char_pieces(text: str, start: int = 0, step: int = 100):
    out, t = [], start
    for ch in text:
        out.append((ch, t, t + step, 0.9))
        t += step
    return out


def _atoms_for(text: str, lexicon=None, start=0, step=100):
    lexicon = lexicon or default_lexicon({})
    _, timed = timed_tokens(_char_pieces(text, start=start, step=step))
    return glue_atoms(timed, lexicon)


# ── default_lexicon ─────────────────────────────────────────────────────────

def test_default_lexicon_seeds_the_ported_and_grown_rules():
    """Phase 1 ported มai_yamok/กัน exactly; Phase 2 (HANDOFF §4) grows
    bind_left with the final-particle batch on top — this test tracks the
    current shipped default, not a frozen Phase-1 snapshot."""
    lex = default_lexicon({})
    assert {"ๆ", "กัน"} <= lex.bind_left
    assert "ครับ" in lex.bind_left and "ค่ะ" in lex.bind_left  # final_particle batch
    assert lex.bind_right_digit is True
    assert ("คน", "นั้น") in lex.pair_bind_left
    assert ("ตัว", "นี้") in lex.pair_bind_left
    assert lex.unsplittable_terms == frozenset()


def test_final_particle_rule_can_be_disabled():
    lex = default_lexicon({"thai_atoms": {"disable": ["final_particle"]}})
    assert "ครับ" not in lex.bind_left
    assert {"ๆ", "กัน"} <= lex.bind_left  # other default rules unaffected


def test_default_lexicon_reads_exception_lexicon_as_unsplittable_terms():
    config = {"normalization": {"exception_lexicon": ["COVID-19", "iPhone"]}}
    lex = default_lexicon(config)
    assert lex.unsplittable_terms == frozenset({"COVID-19", "iPhone"})


def test_default_lexicon_disable_and_extra_bind_left():
    config = {"thai_atoms": {"disable": ["reciprocal_particle", "final_particle"],
                              "extra_bind_left": ["นะ"]}}
    lex = default_lexicon(config)
    assert lex.bind_left == frozenset({"ๆ", "นะ"})  # กัน + final_particle batch dropped, นะ added back


def test_default_lexicon_disable_classifier_demonstrative_and_extra_pairs():
    config = {"thai_atoms": {"disable": ["classifier_demonstrative"],
                              "extra_pairs": [["เรื่อง", "นี้"]]}}
    lex = default_lexicon(config)
    assert lex.pair_bind_left == frozenset({("เรื่อง", "นี้")})


# ── glue_atoms: which pieces glue into one atom ─────────────────────────────

_POS = {"thai_atoms": {"pos_condition_reciprocal": True}}
_COVID_ONLY = {"normalization": {"exception_lexicon": ["COVID-19"]},
               "thai_atoms": {"disable": ["numeral_unit", "final_particle"]}}

# (text, config, the atom that must appear, pieces that must not stand alone)
_GLUED = [
    ("เด็กๆน่ารัก", {}, "เด็กๆ", ["ๆ"]),  # mai yamok, no space
    # Whisper writes ' ๆ' as its own piece and pythainlp can tokenize the space alone; the
    # space lands inside the atom.
    ("เขาชอบเด็ก ๆ มาก", {}, "เด็ก ๆ", ["ๆ"]),
    ("เราทะเลาะกันเมื่อวาน", {}, "ทะเลาะกัน", ["กัน"]),  # reciprocal กัน glues to its verb
    ("เราทะเลาะกันเมื่อวาน", _POS, "ทะเลาะกัน", []),  # POS-conditioned: still glues after a verb
    ("เขากันไม่ให้เข้ามา", {}, "เขากัน", []),  # default (probe off) still over-glues
    ("มีแมว3ตัวที่บ้าน", {}, "3ตัว", []),  # numeral + classifier, no space
    ("เจอผู้หญิงคนนั้นเมื่อวาน", {}, "ผู้หญิงคนนั้น", ["คน", "นั้น"]),  # pair + preceding noun
    ("คนนั้นสวยมาก", {}, "คนนั้น", []),  # the pair glues with nothing before it
    # pythainlp splits 'COVID-19' into 'COVID-' + '19' (STYLE_GUIDE §6); the digit and particle
    # rules are off so only unsplittable_terms can reglue it.
    ("เขาเป็นCOVID-19ครับ", _COVID_ONLY, "COVID-19", []),
    ("ผมใช้iPhoneอยู่", {"normalization": {"exception_lexicon": ["iPhone"]}}, "iPhone", []),
]
# HANDOFF §4 item 1: spoken deictic forms, far commoner in creator speech than นี้/นั้น/โน้น.
_GLUED += [(f"เจอผู้หญิงคน{d}เมื่อวาน", {}, f"ผู้หญิงคน{d}", ["คน", d])
           for d in ["นี่", "นั่น", "โน่น", "นู่น", "นู้น"]]
# HANDOFF §4 item 1: classifier + "one" (คนนึง / คนหนึ่ง).
_GLUED += [(f"เจอผู้หญิงคน{one}เมื่อวาน", {}, f"ผู้หญิงคน{one}", ["คน", one]) for one in ["นึง", "หนึ่ง"]]
# HANDOFF §4 item 2: the grown classifier set (ตัว was already there).
_GLUED += [(f"เจอ{noun}{cl}นั้นเมื่อวาน", {}, f"{noun}{cl}นั้น", [cl]) for noun, cl in [
    ("หนังสือ", "เล่ม"), ("รถ", "คัน"), ("บ้าน", "หลัง"), ("เสื้อ", "ตัว"), ("รองเท้า", "คู่"),
    ("นิทาน", "เรื่อง")]]
# HANDOFF §4 item 3: utterance-final particles never open a Thai sentence.
_GLUED += [(f"ไปกิน{p}", {}, f"กิน{p}", [p]) for p in [
    "นะ", "ครับ", "ค่ะ", "คะ", "สิ", "เลย", "ล่ะ", "แหละ", "หรอก", "เถอะ",
    "จ้ะ", "อ่ะ", "มั้ย", "ไหม", "เหรอ", "หรอ", "ป่ะ"]]


@pytest.mark.parametrize("text,config,atom,not_alone", _GLUED,
                         ids=[f"{i}-{c[2]}".replace(" ", "_") for i, c in enumerate(_GLUED)])
def test_glue_atoms_glues(text, config, atom, not_alone):
    texts = [a[0] for a in _atoms_for(text, lexicon=default_lexicon(config))]
    assert atom in texts, f"not glued: {texts}"
    for piece in not_alone:
        assert not any(t.strip() == piece for t in texts), f"{piece} orphaned: {texts}"


@pytest.mark.parametrize("text,config,atom_part", [
    # ครับ glues onto บาท in turn, so the atom grows to '100 บาทครับ'.
    ("ราคาทั้งหมดอยู่ที่ 100 บาทครับ", {}, "100 บาท"),
    # Both rules OR into glue_prev, so the atom may be bigger than the term (§2.4: over-gluing
    # is the safe direction).
    ("เขาเป็นCOVID-19ครับ", {"normalization": {"exception_lexicon": ["COVID-19"]}}, "COVID-19"),
], ids=["numeral_unit_then_particle", "exception_term_and_digit_glue"])
def test_glue_atoms_glues_into_a_larger_atom(text, config, atom_part):
    texts = [a[0] for a in _atoms_for(text, lexicon=default_lexicon(config))]
    assert any(atom_part in t for t in texts), f"not glued: {texts}"


@pytest.mark.parametrize("text,disable,pieces", [
    ("เด็กๆน่ารัก", ["mai_yamok"], ["เด็ก", "ๆ"]),
    ("มีแมว3ตัวที่บ้าน", ["numeral_unit"], ["3"]),
    ("ไปกินครับ", ["final_particle"], ["กิน", "ครับ"]),
    # no unsplittable_terms configured: left as pythainlp split it
    ("เขาเป็นCOVID-19ครับ", ["numeral_unit", "final_particle"], ["COVID-", "19"]),
], ids=["mai_yamok", "numeral_unit", "final_particle", "no_unsplittable_terms"])
def test_disabled_rule_leaves_pieces_unglued(text, disable, pieces):
    texts = [a[0] for a in _atoms_for(text, lexicon=default_lexicon({"thai_atoms": {"disable": disable}}))]
    assert all(p in texts for p in pieces), f"disabled rule still glued: {texts}"


@pytest.mark.parametrize("config,gan_in_bind_left,pos_conditioned", [
    ({}, True, frozenset()),
    (_POS, False, frozenset({"กัน"})),
], ids=["off_by_default", "on"])
def test_default_lexicon_pos_condition_reciprocal(config, gan_in_bind_left, pos_conditioned):
    lex = default_lexicon(config)
    assert ("กัน" in lex.bind_left) is gan_in_bind_left
    assert lex.pos_conditioned_bind_left == pos_conditioned


def test_pos_conditioned_reciprocal_does_not_glue_after_a_pronoun():
    """กัน is also 'to block' outside the reciprocal sense — bind_left glues
    it unconditionally (accepted over-glue, §2.4); the POS-conditioned probe
    exists specifically to stop this over-glue when nothing verb-like
    precedes it."""
    lexicon = default_lexicon(_POS)
    atoms = _atoms_for("เขากันไม่ให้เข้ามา", lexicon=lexicon)
    texts = [a[0] for a in atoms]
    assert "เขากัน" not in texts, f"pronoun-preceded กัน should not glue: {texts}"
    assert any(t.strip() == "กัน" for t in texts), f"กัน should stand alone: {texts}"


def test_pos_conditioned_reciprocal_strands_gan_after_a_demonstrative_real_corpus_case():
    """Real sentence from Short2.json (gold-set reference, already in the
    corpus): 'ทำแบบนี้กันทั้งนั้น' ("[everyone] does it like this") — กัน
    marks the whole verb phrase ทำแบบนี้ as collective, but immediately
    follows the demonstrative แบบนี้ (POS-tagged DDAC), not the verb ทำ
    itself. This is the confirmed negative result that keeps
    pos_condition_reciprocal at false (see config.yaml/TODO_LEDGER): a
    single-token lookback strands กัน on real, unremarkable creator speech —
    reproducing the exact stranded-particle defect this handoff exists to
    prevent. Default (off) must keep gluing it; do not re-enable the flag
    without this test also passing."""
    default_atoms = _atoms_for("ทำแบบนี้กันทั้งนั้น")
    default_texts = [a[0] for a in default_atoms]
    assert "แบบนี้กัน" in default_texts, f"default should glue: {default_texts}"

    pos_lexicon = default_lexicon(_POS)
    pos_atoms = _atoms_for("ทำแบบนี้กันทั้งนั้น", lexicon=pos_lexicon)
    pos_texts = [a[0] for a in pos_atoms]
    assert any(t.strip() == "กัน" for t in pos_texts), (
        f"documents the known false-negative: pos-conditioning strands กัน "
        f"here instead of gluing it — got {pos_texts}"
    )


# ── merged-atom shape: timing / confidence / char_pos / verbatim text ──────

def test_merged_atom_timing_spans_first_to_last_constituent():
    words = [("ทะเลาะ", 0, 900, 0.9), ("กัน", 900, 1200, 0.5)]
    _, timed = timed_tokens(words)
    atoms = glue_atoms(timed, default_lexicon({}))
    merged = next(a for a in atoms if a[0] == "ทะเลาะกัน")
    assert merged[1] == 0      # start_ms of the first constituent
    assert merged[2] == 1200   # end_ms of the last constituent


def test_merged_atom_confidence_is_mean_of_non_none_constituents():
    words = [("ทะเลาะ", 0, 900, 1.0), ("กัน", 900, 1200, None)]
    _, timed = timed_tokens(words)
    atoms = glue_atoms(timed, default_lexicon({}))
    merged = next(a for a in atoms if a[0] == "ทะเลาะกัน")
    assert merged[3] == 1.0  # only the non-None constituent counts


def test_merged_atom_char_pos_is_first_constituents():
    atoms = _atoms_for("เราทะเลาะกันเมื่อวาน")
    merged = next(a for a in atoms if a[0] == "ทะเลาะกัน")
    assert merged[4] == len("เรา")


def test_atoms_never_change_text_concatenation_is_verbatim():
    """HANDOFF §2.3 item 5: atoms only regroup, never normalize/expand/drop."""
    text = "เจอผู้หญิงคนนั้นเมื่อวานตอน100บาทกับเด็กๆที่ทะเลาะกัน"
    _, timed = timed_tokens(_char_pieces(text))
    atoms = glue_atoms(timed, default_lexicon({}))
    assert "".join(a[0] for a in atoms) == text


# ── §2.3 item 4: CutDeck word-level rules keep seeing words, not atoms ─────

def test_words_from_pieces_stays_word_level_not_atom_level():
    """`words_from_pieces` (transcribe/words.py) must not be rerouted through
    glue_atoms — CutDeck's filler-excision rules operate on real words."""
    words = words_from_pieces(_char_pieces("เราทะเลาะกันเมื่อวาน"))
    texts = [w.text for w in words]
    assert "กัน" in texts, f"CutDeck word path unexpectedly atom-merged: {texts}"


# ── snap_boundary_offsets (§2.3 item 1) ─────────────────────────────────────

def test_snap_boundary_offsets_moves_an_interior_offset_to_the_atoms_start():
    atoms = _atoms_for("เราทะเลาะกันเมื่อวาน")
    merged = next(a for a in atoms if a[0] == "ทะเลาะกัน")
    interior_offset = merged[4] + 2  # strictly inside "ทะเลาะกัน"
    snapped = snap_boundary_offsets([interior_offset], atoms)
    assert snapped == [merged[4]]


def test_snap_boundary_offsets_leaves_a_legal_offset_unchanged():
    atoms = _atoms_for("เราทะเลาะกันเมื่อวาน")
    legal_offset = atoms[0][4] + len(atoms[0][0])  # exactly the 2nd atom's start
    snapped = snap_boundary_offsets([legal_offset], atoms)
    assert snapped == [legal_offset]


def test_snap_boundary_offsets_empty_inputs():
    assert snap_boundary_offsets([], []) == []
    assert snap_boundary_offsets([5], []) == [5]


# ── §2.3 item 2: a gap between an atom's constituents never splits the cue ─

@pytest.mark.parametrize("algorithm", ["greedy", "dp"])
def test_gap_between_atom_constituents_does_not_force_a_cue_break(algorithm):
    """A silence >= gap_ms landing between two constituents of an atom (rare —
    Whisper timestamp jitter) must not split the atom: the gap check runs
    between atoms only, because by the time the splitter sees the stream, the
    atom is already one entry."""
    words = [("100", 0, 300, 0.9), (" ", 300, 350, 0.9), ("บาท", 3000, 3300, 0.9)]
    cues = _group_words_into_cues(words, gap_ms=700, target_ms=100_000,
                                   target_chars=42, algorithm=algorithm)
    assert len(cues) == 1
    assert cues[0][0] == "100 บาท"


@pytest.mark.parametrize("algorithm", ["greedy", "dp", "clause"])
def test_atom_glue_never_bridges_a_pause_longer_than_a_cue(algorithm):
    """Real job 57: "ปะ", 17 s of silence, then "ครับ" glued into one 18 s cue."""
    words = [("ปะ", 0, 400, 0.9), ("ครับ", 17_400, 17_800, 0.9)]
    cues = _group_words_into_cues(words, gap_ms=700, target_ms=4000,
                                   target_chars=42, algorithm=algorithm)
    assert [c[0] for c in cues] == ["ปะ", "ครับ"]


@pytest.mark.parametrize("algorithm", ["greedy", "dp", "clause"])
def test_word_segmentation_never_joins_text_across_a_pause(algorithm):
    """Real job 31: "เทส", 45 s of silence, "รอบสุดท้าย" came out as เท | สร | อบสุดท้าย."""
    words = [("เท", 6440, 7060, 0.9), ("ส", 7060, 7300, 0.9),
             ("ร", 52600, 52760, 0.9), ("อบ", 52760, 52940, 0.9), ("สุดท้าย", 52940, 53300, 0.9)]
    cues = _group_words_into_cues(words, gap_ms=700, target_ms=4000,
                                   target_chars=42, algorithm=algorithm)
    assert [(c[0], c[1], c[2]) for c in cues] == [("เทส", 6440, 7300), ("รอบสุดท้าย", 52600, 53300)]


# ── property test: the inversion made real ──────────────────────────────────

_FIXTURES = [
    "เราทะเลาะกันเมื่อวาน",
    "เจอผู้หญิงคนนั้นเมื่อวาน",
    "เขาชอบเด็กๆมาก",
    "เขาชอบเด็ก ๆ มาก",
    "ราคาทั้งหมดอยู่ที่100บาทครับ",
    "มีแมว3ตัวที่บ้าน",
    "เขาเป็นCOVID-19ครับ",
    "เจอผู้หญิงคนนั้นเมื่อวานตอน100บาทกับเด็กๆที่ทะเลาะกัน",
    "เจอผู้หญิงคนนี่เมื่อวาน",
    "เจอผู้หญิงคนนึงเมื่อวาน",
    "เจอผู้หญิงคนหนึ่งเมื่อวาน",
]


@pytest.mark.parametrize("algorithm", ["greedy", "dp"])
def test_no_cue_boundary_ever_falls_inside_an_atoms_span(algorithm):
    """The property that was impossible to write against scattered vetoes:
    across every fixture sentence and a sweep of target_chars, no cue start
    or end may land strictly inside an atom's [start_ms, end_ms) span."""
    config = {"normalization": {"exception_lexicon": ["COVID-19"]}}
    lexicon = default_lexicon(config)
    for text in _FIXTURES:
        pieces = _char_pieces(text)
        _, raw_timed = timed_tokens(pieces)
        atoms = glue_atoms(raw_timed, lexicon)
        for target_chars in range(5, 61, 5):
            cues = _group_words_into_cues(
                pieces, gap_ms=5000, target_ms=1_000_000,
                target_chars=target_chars, algorithm=algorithm, lexicon=lexicon,
            )
            boundaries = set()
            for c in cues:
                boundaries.add(c[1])
                boundaries.add(c[2])
            for atom_text, a_start, a_end, _conf, _pos in atoms:
                for b in boundaries:
                    assert not (a_start < b < a_end), (
                        f"{text!r} target_chars={target_chars} algorithm={algorithm}: "
                        f"boundary {b} falls inside atom {atom_text!r} [{a_start},{a_end})"
                    )
