"""Three-byte integer currency codes."""

from enum import IntEnum


def _int24(code: str) -> int:
    encoded = code.encode("utf-8")
    if len(encoded) != 3:
        raise ValueError("a currency code must encode to exactly three bytes")
    return int.from_bytes(encoded, byteorder="big", signed=False)


class Currency(IntEnum):
    """Curated ISO 4217-style currency codes packed as unsigned integers."""

    XXX = _int24("XXX")
    USD = _int24("USD")
    EUR = _int24("EUR")
    GBP = _int24("GBP")
    JPY = _int24("JPY")
    CHF = _int24("CHF")
    CAD = _int24("CAD")
    AUD = _int24("AUD")
    NZD = _int24("NZD")
    CNY = _int24("CNY")
    HKD = _int24("HKD")
    SGD = _int24("SGD")
    KRW = _int24("KRW")
    INR = _int24("INR")
    BRL = _int24("BRL")
    MXN = _int24("MXN")
    ZAR = _int24("ZAR")
    SEK = _int24("SEK")
    NOK = _int24("NOK")
    DKK = _int24("DKK")

    @property
    def code(self) -> str:
        return self.to_bytes().decode("utf-8")

    def to_bytes(self) -> bytes:
        return int(self).to_bytes(3, byteorder="big", signed=False)

    @classmethod
    def from_code(
        cls,
        code: str,
        default: object = ...,
    ) -> "Currency | object":
        try:
            if not isinstance(code, str):
                raise TypeError("a currency code must be a str")
            return cls(_int24(code))
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def from_int(
        cls,
        value: int,
        default: object = ...,
    ) -> "Currency | object":
        try:
            if type(value) is not int:
                raise TypeError("a currency ID must be an int")
            if not 0 <= value <= 0xFFFFFF:
                raise ValueError("a currency ID must fit in 24 bits")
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
    ) -> "Currency | object":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls.from_code(value, default=default)
        if type(value) is int:
            return cls.from_int(value, default=default)
        if default is ...:
            raise TypeError(
                f"cannot parse Currency from {type(value).__name__}; "
                "expected Currency, str, or int"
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


__all__ = ["Currency"]
