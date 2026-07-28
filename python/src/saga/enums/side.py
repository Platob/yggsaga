"""Trading-side enumeration."""

from enum import IntEnum


def _int32(code: str) -> int:
    encoded = code.encode("utf-8")
    if len(encoded) != 4:
        raise ValueError("a side code must encode to exactly four bytes")
    return int.from_bytes(encoded, byteorder="big", signed=False)


class Side(IntEnum):
    """Market-operation sides packed as unsigned four-byte integers."""

    BUY = _int32("BUY ")
    SELL = _int32("SELL")
    BUY_SELL = _int32("BOTH")
    UNKNOWN = _int32("UNKN")

    @property
    def code(self) -> str:
        """Return the fixed-width four-character side code."""
        return self.to_bytes().decode("utf-8")

    def to_bytes(self) -> bytes:
        """Return the four-byte big-endian side representation."""
        return int(self).to_bytes(4, byteorder="big", signed=False)

    def is_buy(self) -> bool | None:
        """Return buy direction, or ``None`` when this side is non-directional."""
        if self is Side.UNKNOWN:
            return None
        return self in {Side.BUY, Side.BUY_SELL}

    def is_sell(self) -> bool | None:
        """Return sell direction, or ``None`` when this side is non-directional."""
        if self is Side.UNKNOWN:
            return None
        return self in {Side.SELL, Side.BUY_SELL}

    @classmethod
    def from_code(
        cls,
        code: str,
        default: object = ...,
    ) -> "Side | object":
        """Resolve a side from its fixed-width four-character code."""
        try:
            if not isinstance(code, str):
                raise TypeError("a side code must be a str")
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
    ) -> "Side | object":
        """Resolve a side from its packed 32-bit integer value."""
        try:
            if type(value) is not int:
                raise TypeError("a side ID must be an int")
            if not 0 <= value <= 0xFFFFFFFF:
                raise ValueError("a side ID must fit in 32 bits")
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
    ) -> "Side | object":
        """Resolve a side by dispatching its known representations."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls.from_code(value, default=default)
        if type(value) is int:
            return cls.from_int(value, default=default)
        if default is ...:
            raise TypeError(
                f"cannot parse Side from {type(value).__name__}; "
                "expected Side, str, or int"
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


__all__ = ["Side"]
