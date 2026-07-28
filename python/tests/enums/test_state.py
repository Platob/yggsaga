import pytest

from saga import State


def test_state_keeps_only_useful_lifecycle_categories() -> None:
    assert list(State) == [
        State.UNKNOWN,
        State.CREATED,
        State.PENDING,
        State.ACTIVE,
        State.SUSPENDED,
        State.PARTIALLY_FILLED,
        State.FILLED,
        State.SETTLED,
        State.CANCELLED,
        State.EXPIRED,
        State.REJECTED,
        State.FAILED,
        State.CLOSED,
        State.DELETED,
    ]


def test_state_values_are_unique_sortable_four_byte_integers() -> None:
    values = [state.value for state in State]

    assert len(values) == len(set(values))
    assert all(0 <= value <= 0xFFFFFFFF for value in values)
    assert all(len(bytes(state)) == 4 for state in State)
    assert values == list(range(14))
    assert State.CREATED < State.ACTIVE < State.CLOSED < State.DELETED
    assert State.CREATED < State.PARTIALLY_FILLED < State.FILLED
    assert State.FILLED < State.CANCELLED < State.EXPIRED
    assert State.DELETED is max(State)


def test_state_parsers_round_trip_known_representations() -> None:
    assert State.from_name("FILLED") is State.FILLED
    assert State.from_int(4) is State.SUSPENDED
    assert State.from_("SETTLED") is State.SETTLED
    assert State.from_(State.ACTIVE) is State.ACTIVE


def test_state_parsers_follow_the_default_pattern() -> None:
    fallback = object()

    assert State.from_name("NOPE", default=fallback) is fallback
    assert State.from_int(99, default=fallback) is fallback
    assert State.from_(None, default=fallback) is fallback

    with pytest.raises(ValueError):
        State.from_name("NOPE")

    with pytest.raises(TypeError):
        State.from_(None)


def test_state_merge_prefers_known_and_later_lifecycle_values() -> None:
    assert State.UNKNOWN.merge_with(State.ACTIVE) is State.ACTIVE
    assert State.ACTIVE.merge_with(State.UNKNOWN) is State.ACTIVE
    assert State.CREATED.merge_with(State.FILLED) is State.FILLED
    assert State.CLOSED.merge_with("ACTIVE") is State.CLOSED

    fallback = object()
    assert State.ACTIVE.merge_with(None, default=fallback) is fallback
    with pytest.raises(TypeError):
        State.ACTIVE.merge_with(None)


def test_state_identifies_terminal_lifecycle_outcomes() -> None:
    assert State.FILLED.is_end()
    assert State.SETTLED.is_end()
    assert State.CANCELLED.is_end()
    assert State.REJECTED.is_end()
    assert State.DELETED.is_end()

    assert not State.PENDING.is_end()
    assert not State.ACTIVE.is_end()
    assert not State.SUSPENDED.is_end()
    assert not State.CREATED.is_end()
