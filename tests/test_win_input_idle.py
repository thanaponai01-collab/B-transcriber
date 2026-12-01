"""cutdeck.win_input.user_idle_s tells the user's input from the agent's own SendInput, which Windows
counts as input too (PREMIERE_FACTS "GetLastInputInfo ... after the agent's own keybd_event")."""
import pytest

from cutdeck import win_input


@pytest.fixture
def clock(tmp_path, monkeypatch):
    state = {"now": 0, "last": 0}
    monkeypatch.setattr(win_input, "AGENT_SENDS", tmp_path / "agent.json")
    monkeypatch.setattr(win_input, "USER_INPUT", tmp_path / "user.json")
    monkeypatch.setattr(win_input, "_tick", lambda: state["now"])
    monkeypatch.setattr(win_input, "_last_input_tick", lambda: state["last"])

    def send(at):  # the agent sends input at tick `at` (as send_input records it)
        state["now"] = state["last"] = at
        win_input._write(win_input.AGENT_SENDS, {"start": at, "end": at + 20})
    state["send"] = send
    return state


def test_user_input_counts(clock):
    clock["last"], clock["now"] = 1_000, 301_000
    assert win_input.user_idle_s() == 300.0


def test_agent_send_does_not_reset_the_users_idle(clock):
    clock["last"], clock["now"] = 1_000, 301_000
    win_input.user_idle_s()                  # the gate's check before the step sees the user's input
    clock["send"](301_000)                   # the step sends a key
    clock["now"] = 302_000
    assert win_input.user_idle_s() == 301.0  # still idle since tick 1000


def test_user_input_after_an_agent_send_counts(clock):
    clock["last"], clock["now"] = 1_000, 301_000
    win_input.user_idle_s()
    clock["send"](301_000)
    clock["last"], clock["now"] = 305_000, 306_000  # the user touches the mouse
    assert win_input.user_idle_s() == 1.0


def test_agent_input_with_no_earlier_check_means_the_user_may_be_there(clock):
    clock["send"](5_000)
    clock["now"] = 400_000
    assert win_input.user_idle_s() == 0.0
