"""Batched VAD lanes (`ingest._vad_probs_batched`) return the straight pass's per-window values, in order."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")
from transcribe.pipeline import ingest as ing  # noqa: E402


class WindowMean:
    """A stateless stand-in for Silero: one value per 512-sample window, any batch size."""

    def reset_states(self):
        pass

    def __call__(self, x, sr):
        return x.float().mean(dim=-1, keepdim=True)


@pytest.mark.parametrize("n", [ing._VAD_WIN * 3 + 17, ing._VAD_LANE_UNIT * 40 + 5, ing._VAD_LANE_UNIT * 7])
def test_batched_lanes_match_window_order(n):
    audio = np.random.default_rng(n).standard_normal(n).astype(np.float32)
    padded = np.zeros(-(-n // ing._VAD_WIN) * ing._VAD_WIN, dtype=np.float32)
    padded[:n] = audio
    straight = padded.reshape(-1, ing._VAD_WIN).mean(axis=1)
    got = ing._vad_probs_batched(WindowMean(), audio, 16000, lanes=32)
    np.testing.assert_allclose(got, straight, rtol=1e-5, atol=1e-6)


def test_replay_feeds_get_speech_timestamps_in_order():
    r = ing._ReplayProbs(np.array([0.1, 0.9, 0.2]))
    assert [r(None, 16000).item() for _ in range(3)] == pytest.approx([0.1, 0.9, 0.2])
    r.reset_states()
    assert r(None, 16000).item() == pytest.approx(0.1)
