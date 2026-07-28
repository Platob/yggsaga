"""Four-byte integer security-type codes."""

from enum import IntEnum


def _int32(code: str) -> int:
    encoded = code.encode("utf-8")
    if len(encoded) != 4:
        raise ValueError(
            "a security type code must encode to exactly four bytes"
        )
    return int.from_bytes(encoded, byteorder="big", signed=False)


class SecurityType(IntEnum):
    """Common security categories packed as unsigned 32-bit integers."""

    UNKNOWN = _int32("UNKN")
    CASH = _int32("CASH")
    EQUITY = _int32("EQTY")
    DEBT = _int32("DEBT")
    FUND = _int32("FUND")
    ETF = _int32("ETFS")
    INDEX = _int32("INDX")
    CURRENCY = _int32("CURR")
    COMMODITY = _int32("CMDT")
    FUTURE = _int32("FUTR")
    OPTION = _int32("OPTN")
    FORWARD = _int32("FWRD")
    SWAP = _int32("SWAP")
    WARRANT = _int32("WRNT")
    RIGHT = _int32("RGHT")
    REPO = _int32("REPO")
    LOAN = _int32("LOAN")
    STRUCTURED = _int32("STRC")
    CRYPTO = _int32("CRYP")

    @property
    def code(self) -> str:
        """Return the fixed-width four-character security type code."""
        return self.to_bytes().decode("utf-8")

    def to_bytes(self) -> bytes:
        """Return the four-byte big-endian representation."""
        return int(self).to_bytes(4, byteorder="big", signed=False)

    @classmethod
    def from_code(
        cls,
        code: str,
        default: object = ...,
    ) -> "SecurityType | object":
        try:
            if not isinstance(code, str):
                raise TypeError("a security type code must be a str")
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
    ) -> "SecurityType | object":
        try:
            if type(value) is not int:
                raise TypeError("a security type ID must be an int")
            if not 0 <= value <= 0xFFFFFFFF:
                raise ValueError(
                    "a security type ID must fit in 32 bits"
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
    ) -> "SecurityType | object":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls.from_code(value, default=default)
        if type(value) is int:
            return cls.from_int(value, default=default)
        if default is ...:
            raise TypeError(
                f"cannot parse SecurityType from "
                f"{type(value).__name__}; expected SecurityType, str, or int"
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


__all__ = ["SecurityType"]
