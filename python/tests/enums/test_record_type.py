import pytest

from saga import RecordType
from saga.enums.record_type import RECORD_TYPE_RANGE_SIZE


def test_record_types_use_ordered_integer_ids() -> None:
    assert list(RecordType) == [
        RecordType.UNKNOWN,
        RecordType.SESSION,
        RecordType.ACCOUNT,
        RecordType.USER,
        RecordType.SECURITY,
        RecordType.INSTRUMENT,
        RecordType.ORDER,
        RecordType.EXECUTION,
        RecordType.BOOK_SIDE,
        RecordType.BOOK,
        RecordType.TRADE,
    ]
    assert [int(record_type) for record_type in RecordType] == [
        0,
        1_000,
        2_000,
        3_000,
        4_000,
        5_000,
        6_000,
        7_000,
        8_000,
        9_000,
        10_000,
    ]
    assert RECORD_TYPE_RANGE_SIZE == 1_000
    assert (
        RecordType.UNKNOWN
        < RecordType.SESSION
        < RecordType.ACCOUNT
        < RecordType.USER
        < RecordType.SECURITY
        < RecordType.INSTRUMENT
        < RecordType.ORDER
        < RecordType.EXECUTION
        < RecordType.BOOK_SIDE
        < RecordType.BOOK
        < RecordType.TRADE
    )


def test_record_type_parsers_accept_only_integer_representations() -> None:
    assert RecordType.from_int(6_000) is RecordType.ORDER
    assert RecordType.from_(7_000) is RecordType.EXECUTION
    assert RecordType.from_(RecordType.ORDER) is RecordType.ORDER


def test_record_type_parsers_follow_the_default_pattern() -> None:
    fallback = object()

    assert RecordType.from_int(99, default=fallback) is fallback
    assert RecordType.from_("ORDER", default=fallback) is fallback
    assert RecordType.from_(None, default=fallback) is fallback

    with pytest.raises(ValueError):
        RecordType.from_int(99)

    with pytest.raises(TypeError):
        RecordType.from_("ORDER")

    with pytest.raises(TypeError):
        RecordType.from_(None)
