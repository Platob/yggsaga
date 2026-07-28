import pytest

from saga import TimeInForce


def test_time_in_force_values_are_packed_four_byte_codes() -> None:
    assert bytes(TimeInForce.UNKNOWN) == b"UNKN"
    assert bytes(TimeInForce.DAY) == b"DAY "
    assert bytes(TimeInForce.IMMEDIATE_OR_CANCEL) == b"IOC "
    assert TimeInForce.GOOD_TILL_CANCEL.code == "GTC "
    assert all(
        0 <= int(tif) <= 0xFFFFFFFF
        and len(bytes(tif)) == 4
        for tif in TimeInForce
    )


def test_time_in_force_parsers_dispatch_known_representations() -> None:
    assert (
        TimeInForce.from_code("FOK ")
        is TimeInForce.FILL_OR_KILL
    )
    assert (
        TimeInForce.from_int(int(TimeInForce.GOOD_TILL_DATE))
        is TimeInForce.GOOD_TILL_DATE
    )
    assert (
        TimeInForce.from_("OPEN")
        is TimeInForce.AT_OPENING
    )
    assert (
        TimeInForce.from_(TimeInForce.AT_CLOSE)
        is TimeInForce.AT_CLOSE
    )


def test_time_in_force_parsers_follow_the_default_pattern() -> None:
    fallback = object()

    assert TimeInForce.from_code("BAD", default=fallback) is fallback
    assert TimeInForce.from_int(0, default=fallback) is fallback
    assert TimeInForce.from_(None, default=fallback) is fallback

    with pytest.raises(ValueError):
        TimeInForce.from_code("BAD")
    with pytest.raises(TypeError):
        TimeInForce.from_(None)


def test_time_in_force_values_are_unique() -> None:
    values = [int(tif) for tif in TimeInForce]

    assert len(values) == len(set(values))

