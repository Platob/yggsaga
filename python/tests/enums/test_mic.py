import pytest

from saga import MIC


def test_mic_is_an_int_enum_encoded_from_four_utf8_bytes() -> None:
    assert MIC.XNAS == int.from_bytes(b"XNAS", byteorder="big")
    assert MIC.XNAS.value == 0x584E4153
    assert str(MIC.XNAS) == "XNAS"


def test_mic_can_be_parsed_from_its_code() -> None:
    assert MIC.from_code("XLON") is MIC.XLON
    assert MIC(int.from_bytes(b"XLON", byteorder="big")) is MIC.XLON


def test_mic_can_be_parsed_from_its_integer_value() -> None:
    assert MIC.from_int(0x584E4153) is MIC.XNAS


def test_unknown_is_the_application_default_mic() -> None:
    assert MIC.UNKNOWN.value == 0x554E4B4E
    assert MIC.UNKNOWN.code == "UNKN"
    assert MIC.UNKNOWN.to_bytes() == b"UNKN"
    assert MIC.from_code("UNKN") is MIC.UNKNOWN
    assert MIC.from_int(0x554E4B4E) is MIC.UNKNOWN


def test_mic_contains_otc_fx_and_binance_codes() -> None:
    assert MIC.XXXX.value == int.from_bytes(b"XXXX", byteorder="big")
    assert MIC.BNCX.value == int.from_bytes(b"BNCX", byteorder="big")
    assert MIC.from_code("XXXX") is MIC.XXXX
    assert MIC.from_code("BNCX") is MIC.BNCX


def test_mic_from_int_rejects_invalid_values() -> None:
    with pytest.raises(TypeError):
        MIC.from_int("XNAS")  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        MIC.from_int(0x1_0000_0000)

    with pytest.raises(ValueError):
        MIC.from_int(0)


def test_mic_parsers_return_an_explicit_default_on_failure() -> None:
    fallback = object()

    assert MIC.from_code("NOPE", default=fallback) is fallback
    assert MIC.from_int(0, default=fallback) is fallback
    assert MIC.from_(None, default=fallback) is fallback


def test_mic_from_dispatches_known_input_types() -> None:
    assert MIC.from_(MIC.XNAS) is MIC.XNAS
    assert MIC.from_("XNAS") is MIC.XNAS
    assert MIC.from_(0x584E4153) is MIC.XNAS

    with pytest.raises(TypeError):
        MIC.from_(b"XNAS")

    with pytest.raises(ValueError):
        MIC.from_("NOPE")


def test_mic_merge_prefers_known_values_without_ordering_venues() -> None:
    assert MIC.UNKNOWN.merge_with(MIC.XNAS) is MIC.XNAS
    assert MIC.XNAS.merge_with(MIC.UNKNOWN) is MIC.XNAS
    assert MIC.XNAS.merge_with("XNYS") is MIC.XNAS
    assert MIC.UNKNOWN.merge_with("UNKN") is MIC.UNKNOWN

    fallback = object()
    assert MIC.XNAS.merge_with(None, default=fallback) is fallback
    with pytest.raises(TypeError):
        MIC.XNAS.merge_with(None)


def test_mic_values_are_unique_four_character_codes() -> None:
    values = [mic.value for mic in MIC]

    assert len(values) == len(set(values))
    assert all(0 <= value <= 0xFFFFFFFF for value in values)
    assert all(
        len(mic.to_bytes()) == 4
        and mic.code.isascii()
        and mic.code.isalnum()
        for mic in MIC
    )


def test_mic_supports_python_value_protocols() -> None:
    assert bytes(MIC.XNAS) == b"XNAS"
    assert int(MIC.XNAS) == 0x584E4153
    assert MIC.XNAS.__index__() == 0x584E4153
    assert hash(MIC.XNAS) == hash(0x584E4153)
    assert repr(MIC.XNAS) == "MIC.XNAS"
    assert f"{MIC.XNAS}" == "XNAS"
    assert f"{MIC.XNAS:08X}" == "584E4153"


def test_mic_can_be_used_as_a_hashed_key() -> None:
    venues = {MIC.XNAS: "Nasdaq"}

    assert venues[MIC.from_code("XNAS")] == "Nasdaq"
    assert MIC.XNAS in {MIC.XNAS, MIC.XNYS}
