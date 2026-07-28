import pytest

from saga import SecurityType


def test_security_types_are_packed_four_byte_codes() -> None:
    assert bytes(SecurityType.UNKNOWN) == b"UNKN"
    assert bytes(SecurityType.EQUITY) == b"EQTY"
    assert bytes(SecurityType.FUTURE) == b"FUTR"
    assert SecurityType.OPTION.code == "OPTN"
    assert all(
        0 <= int(security_type) <= 0xFFFFFFFF
        and len(bytes(security_type)) == 4
        for security_type in SecurityType
    )


def test_security_type_parsers_dispatch_known_representations() -> None:
    assert SecurityType.from_code("DEBT") is SecurityType.DEBT
    assert SecurityType.from_int(int(SecurityType.FUND)) is SecurityType.FUND
    assert SecurityType.from_("SWAP") is SecurityType.SWAP
    assert SecurityType.from_(SecurityType.CRYPTO) is SecurityType.CRYPTO


def test_security_type_parsers_follow_the_default_pattern() -> None:
    fallback = object()

    assert SecurityType.from_code("BAD", default=fallback) is fallback
    assert SecurityType.from_int(0, default=fallback) is fallback
    assert SecurityType.from_(None, default=fallback) is fallback

    with pytest.raises(ValueError):
        SecurityType.from_code("BAD")

    with pytest.raises(TypeError):
        SecurityType.from_(None)
