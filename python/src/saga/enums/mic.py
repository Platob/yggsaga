"""ISO 10383 Market Identifier Code enumeration."""

from enum import IntEnum


def _int32(code: str) -> int:
    """Encode a four-character MIC as an unsigned big-endian 32-bit integer."""
    encoded = code.encode("utf-8")
    if len(encoded) != 4:
        raise ValueError("a MIC must encode to exactly four bytes")
    return int.from_bytes(encoded, byteorder="big", signed=False)


class MIC(IntEnum):
    """ISO 10383 Market Identifier Codes.

    Values are the big-endian ``int32`` representation of each MIC's four
    UTF-8 bytes. For example, ``XNAS`` is ``0x584E4153``.

    This is a curated initial set of active operating MICs for major global
    venues, rather than a bundled copy of the complete, frequently updated ISO
    registry. ``UNKNOWN`` is a Saga sentinel and is not an ISO-registered MIC.
    """

    # Application sentinel for unknown, default, or generated venue data
    UNKNOWN = _int32("UNKN")

    # Generic and over-the-counter markets
    XXXX = _int32("XXXX")  # No MIC: OTC spot FX / unlisted currencies

    # Digital assets
    BNCX = _int32("BNCX")  # Binance

    # Americas
    XNAS = _int32("XNAS")  # Nasdaq - All Markets
    XNYS = _int32("XNYS")  # New York Stock Exchange
    XASE = _int32("XASE")  # NYSE American
    ARCX = _int32("ARCX")  # NYSE Arca
    BATS = _int32("BATS")  # Cboe BZX U.S. Equities Exchange
    XCHI = _int32("XCHI")  # NYSE Texas
    XPHL = _int32("XPHL")  # Nasdaq PHLX

    # Derivatives
    XCME = _int32("XCME")  # Chicago Mercantile Exchange
    XCBT = _int32("XCBT")  # Chicago Board of Trade
    XNYM = _int32("XNYM")  # New York Mercantile Exchange
    XCEC = _int32("XCEC")  # Commodities Exchange Center

    # Europe
    XLON = _int32("XLON")  # London Stock Exchange
    XPAR = _int32("XPAR")  # Euronext Paris
    XAMS = _int32("XAMS")  # Euronext Amsterdam
    XBRU = _int32("XBRU")  # Euronext Brussels
    XLIS = _int32("XLIS")  # Euronext Lisbon
    XETR = _int32("XETR")  # Xetra
    XFRA = _int32("XFRA")  # Deutsche Boerse
    XSWX = _int32("XSWX")  # SIX Swiss Exchange
    XMIL = _int32("XMIL")  # Borsa Italiana
    XMAD = _int32("XMAD")  # Bolsa de Madrid

    # Asia-Pacific
    XTKS = _int32("XTKS")  # Tokyo Stock Exchange
    XHKG = _int32("XHKG")  # Hong Kong Exchanges and Clearing
    XSHG = _int32("XSHG")  # Shanghai Stock Exchange
    XSHE = _int32("XSHE")  # Shenzhen Stock Exchange
    XASX = _int32("XASX")  # Australian Securities Exchange
    XSES = _int32("XSES")  # Singapore Exchange
    XKRX = _int32("XKRX")  # Korea Exchange
    XBOM = _int32("XBOM")  # BSE
    XNSE = _int32("XNSE")  # National Stock Exchange of India

    @property
    def code(self) -> str:
        """Return the four-character ISO 10383 code."""
        return self.to_bytes().decode("utf-8")

    def to_bytes(self) -> bytes:
        """Return the MIC as its four-byte big-endian representation."""
        return int(self).to_bytes(4, byteorder="big", signed=False)

    @classmethod
    def from_code(cls, code: str, default: object = ...) -> "MIC | object":
        """Resolve a member from a four-character MIC code."""
        try:
            if not isinstance(code, str):
                raise TypeError("a MIC code must be a str")
            return cls(_int32(code))
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def from_int(cls, value: int, default: object = ...) -> "MIC | object":
        """Resolve a member from its packed 32-bit integer value."""
        try:
            if type(value) is not int:
                raise TypeError("a MIC integer value must be an int")
            if not 0 <= value <= 0xFFFFFFFF:
                raise ValueError("a MIC integer value must fit in 32 bits")
            return cls(value)
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def from_(cls, value: object, default: object = ...) -> "MIC | object":
        """Resolve a MIC by dispatching a supported representation."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls.from_code(value, default=default)
        if type(value) is int:
            return cls.from_int(value, default=default)

        if default is ...:
            raise TypeError(
                f"cannot parse MIC from {type(value).__name__}; "
                "expected MIC, str, or int"
            )
        return default

    def merge_with(
        self,
        other: object,
        default: object = ...,
    ) -> "MIC | object":
        """Prefer a known MIC while preserving a known receiver."""
        try:
            parsed = MIC.from_(other)
            if not isinstance(parsed, MIC):
                raise TypeError("other did not resolve to a MIC")
            if self is MIC.UNKNOWN:
                return parsed
            return self
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    def __bytes__(self) -> bytes:
        return self.to_bytes()

    def __int__(self) -> int:
        return self.value

    def __index__(self) -> int:
        return self.value

    def __hash__(self) -> int:
        return hash(self.value)

    def __repr__(self) -> str:
        return f"{type(self).__name__}.{self.name}"

    def __str__(self) -> str:
        return self.code

    def __format__(self, format_spec: str) -> str:
        if not format_spec:
            return self.code
        return format(self.value, format_spec)
