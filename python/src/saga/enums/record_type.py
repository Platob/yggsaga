"""Sortable integer categories for raw records."""

from enum import IntEnum

RECORD_TYPE_RANGE_SIZE = 1_000


class RecordType(IntEnum):
    """Record categories anchoring reserved, event-ordered ID ranges."""

    UNKNOWN = 0
    SESSION = 1 * RECORD_TYPE_RANGE_SIZE
    ACCOUNT = 2 * RECORD_TYPE_RANGE_SIZE
    USER = 3 * RECORD_TYPE_RANGE_SIZE
    SECURITY = 4 * RECORD_TYPE_RANGE_SIZE
    INSTRUMENT = 5 * RECORD_TYPE_RANGE_SIZE
    ORDER = 6 * RECORD_TYPE_RANGE_SIZE
    EXECUTION = 7 * RECORD_TYPE_RANGE_SIZE
    BOOK_SIDE = 8 * RECORD_TYPE_RANGE_SIZE
    BOOK = 9 * RECORD_TYPE_RANGE_SIZE
    TRADE = 10 * RECORD_TYPE_RANGE_SIZE

    @classmethod
    def from_int(
        cls,
        value: int,
        default: object = ...,
    ) -> "RecordType | object":
        try:
            if type(value) is not int:
                raise TypeError("a record type ID must be an int")
            return cls(value)
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def from_(
        cls,
        value: object,
        default: object = ...,
    ) -> "RecordType | object":
        if isinstance(value, cls):
            return value
        if type(value) is int:
            return cls.from_int(value, default=default)
        if default is ...:
            raise TypeError(
                f"cannot parse RecordType from {type(value).__name__}; "
                "expected RecordType or int"
            )
        return default


__all__ = ["RECORD_TYPE_RANGE_SIZE", "RecordType"]
