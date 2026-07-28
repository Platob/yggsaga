"""Four-byte integer time-in-force codes."""

from enum import IntEnum


def _int32(code: str) -> int:
    encoded = code.encode("utf-8")
    if len(encoded) != 4:
        raise ValueError(
            "a time-in-force code must encode to exactly four bytes"
        )
    return int.from_bytes(encoded, byteorder="big", signed=False)


class TimeInForce(IntEnum):
    """Order validity policies packed as unsigned 32-bit integers."""

    UNKNOWN = _int32("UNKN")
    DAY = _int32("DAY ")
    GOOD_TILL_CANCEL = _int32("GTC ")
    AT_OPENING = _int32("OPEN")
    IMMEDIATE_OR_CANCEL = _int32("IOC ")
    FILL_OR_KILL = _int32("FOK ")
    GOOD_TILL_CROSSING = _int32("GTX ")
    GOOD_TILL_DATE = _int32("GTD ")
    AT_CLOSE = _int32("CLOS")

    @property
    def code(self) -> str:
        """Return the fixed-width four-character code."""
        return self.to_bytes().decode("utf-8")

    def to_bytes(self) -> bytes:
        """Return the four-byte big-endian representation."""
        return int(self).to_bytes(4, byteorder="big", signed=False)

    @classmethod
    def from_code(
        cls,
        code: str,
        default: object = ...,
    ) -> "TimeInForce | object":
        try:
            if not isinstance(code, str):
                raise TypeError("a time-in-force code must be a str")
            return cls(_int32(code))
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def from_int(
        cls,
        value: int,
        default: object = ...,
    ) -> "TimeInForce | object":
        try:
            if type(value) is not int:
                raise TypeError("a time-in-force ID must be an int")
            if not 0 <= value <= 0xFFFFFFFF:
                raise ValueError(
                    "a time-in-force ID must fit in 32 bits"
                )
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
    ) -> "TimeInForce | object":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls.from_code(value, default=default)
        if type(value) is int:
            return cls.from_int(value, default=default)
        if default is ...:
            raise TypeError(
                "cannot parse TimeInForce from "
                f"{type(value).__name__}; expected TimeInForce, str, or int"
            )
        return default

    def __bytes__(self) -> bytes:
        return self.to_bytes()

    def __str__(self) -> str:
        return self.code

    def __format__(self, format_spec: str) -> str:
        if not format_spec:
            return self.code
        return format(self.value, format_spec)


__all__ = ["TimeInForce"]
