import pytest


@pytest.fixture
def m(load):
    return load("budget")


def words(messages):
    """Fake token counter: one token per word."""
    return sum(len(msg["content"].split()) for msg in messages)


def msg(role, n):
    return {"role": role, "content": " ".join(["w"] * n)}


def test_cost_usd(m):
    # 1M input + 1M output on Opus 5.5 = $4 + $20
    assert m.cost_usd("claude-opus-5-5", 1_000_000, 1_000_000) == pytest.approx(24.0)
    assert m.cost_usd("claude-haiku-5-5", 2000, 500) == pytest.approx(0.00045)


def test_cost_usd_unknown_model(m):
    with pytest.raises(KeyError):
        m.cost_usd("gpt-imaginary", 1, 1)


def test_monthly_cost(m):
    # 10k requests/day, 2k in, 300 out on Sonnet 5.5 for 30 days
    assert m.monthly_cost("claude-sonnet-5-5", 10_000, 2_000, 300) == pytest.approx(2100.0)


def test_conversation_input_tokens_grows_quadratically(m):
    # user 10, assistant 20, user 10, assistant 20
    # request 1 sends 10; request 2 sends 10+20+10 = 40
    assert m.conversation_input_tokens([10, 20, 10, 20]) == 50
    long_chat = m.conversation_input_tokens([100] * 40)
    short_chat = m.conversation_input_tokens([100] * 20)
    assert long_chat > 3 * short_chat


def test_trim_history_keeps_recent_and_starts_with_user(m):
    history = [msg("user", 50), msg("assistant", 50), msg("user", 10), msg("assistant", 10), msg("user", 5)]
    trimmed = m.trim_history(history, 30, words)
    assert trimmed == history[2:]
    assert len(history) == 5, "must not mutate the input list"


def test_trim_history_drops_leading_assistant(m):
    history = [msg("user", 50), msg("assistant", 5), msg("user", 5)]
    assert m.trim_history(history, 12, words) == history[2:]


def test_trim_history_fits_already(m):
    history = [msg("user", 1), msg("assistant", 1)]
    assert m.trim_history(history, 100, words) == history


def test_trim_history_raises_when_last_message_too_big(m):
    with pytest.raises(ValueError):
        m.trim_history([msg("user", 500)], 100, words)
