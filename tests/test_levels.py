import numpy as np

from transcribe.audio import levels as lv

HYST = lv.Rule(18.0, 10.0, 3)


def _envelope():
    # floor -60 dB; a word at -30 (100 ms), room tone at -52 (> floor + 6, < floor + 10),
    # a soft tail at -48 (> floor + 10, no seed), then digital silence
    lev = np.full(200, -60.0, dtype=np.float32)
    lev[20:30] = -30.0
    lev[30:33] = -48.0      # the word's tail: grows from the word's seed
    lev[60:70] = -52.0      # room tone
    lev[100:105] = -48.0    # an isolated soft blip: above the grow line, no seed
    lev[180:200] = -150.0   # digital silence: 10 % of the windows, so it sets the 5th percentile
    return lev


def test_hysteresis_keeps_tails_and_drops_unseeded_blips():
    snd = lv.sound(_envelope(), HYST)
    assert snd[20:33].all()             # word plus its tail
    assert not snd[60:70].any()         # room tone is quiet
    assert not snd[100:105].any()       # above the grow line but no seed: quiet
    over = lv.over(_envelope(), HYST)
    assert (over[snd] >= 0).all() and (over[~snd] < 0).all()


def test_quiet_runs():
    assert lv.quiet_runs(_envelope(), 300, HYST) == [(0.33, 2.0)]
    assert lv.quiet_runs(_envelope(), 200, HYST) == [(0.0, 0.2), (0.33, 2.0)]

