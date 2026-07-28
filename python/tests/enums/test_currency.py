import pytest

from saga import Currency


def test_currency_is_packed_from_three_bytes() -> None:
    assert Currency.USD == int.from_bytes(b"USD", byteorder="big")
    assert Currency.USD.to_bytes() == b"USD"
    assert bytes(Currency.EUR) == b"EUR"
    assert Currency.USD.code == "USD"
    assert str(Currency.USD) == "USD"


def test_currency_parsers_accept_known_representations() -> None:
    assert Currency.from_code("GBP") is Currency.GBP
    assert Currency.from_int(int.from_bytes(b"JPY", "big")) is Currency.JPY
    assert Currency.from_("CHF") is Currency.CHF
    assert Currency.from_(Currency.CAD) is Currency.CAD


def test_currency_parsers_follow_the_default_pattern() -> None:
    fallback = object()

    assert Currency.from_code("BAD", default=fallback) is fallback
    assert Currency.from_int(0, default=fallback) is fallback
    assert Currency.from_(None, default=fallback) is fallback

    with pytest.raises(ValueError):
        Currency.from_code("US")

    with pytest.raises(TypeError):
        Currency.from_(None)


def test_currency_values_are_unique_three_byte_codes() -> None:
    values = [int(currency) for currency in Currency]

    assert len(values) == len(set(values))
    assert all(0 <= value <= 0xFFFFFF for value in values)
    assert all(len(bytes(currency)) == 3 for currency in Currency)
