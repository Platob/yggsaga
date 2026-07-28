from saga import Side


def test_side_values_encode_direction() -> None:
    assert bytes(Side.BUY) == b"BUY "
    assert bytes(Side.SELL) == b"SELL"
    assert bytes(Side.BUY_SELL) == b"BOTH"
    assert bytes(Side.UNKNOWN) == b"UNKN"
    assert all(0 <= int(side) <= 0xFFFFFFFF for side in Side)
    assert list(Side) == [
        Side.BUY,
        Side.SELL,
        Side.BUY_SELL,
        Side.UNKNOWN,
    ]


def test_side_implements_optional_buy_and_sell_direction() -> None:
    assert Side.BUY.is_buy() is True
    assert Side.BUY.is_sell() is False
    assert Side.SELL.is_buy() is False
    assert Side.SELL.is_sell() is True
    assert Side.BUY_SELL.is_buy() is True
    assert Side.BUY_SELL.is_sell() is True
    assert Side.UNKNOWN.is_buy() is None
    assert Side.UNKNOWN.is_sell() is None


def test_side_parses_fixed_width_codes_and_integer_ids() -> None:
    assert Side.from_code("BUY ") is Side.BUY
    assert Side.from_int(int(Side.BUY_SELL)) is Side.BUY_SELL
    assert Side.from_(Side.UNKNOWN) is Side.UNKNOWN
    assert Side.from_("SELL") is Side.SELL
    assert Side.from_(int(Side.UNKNOWN)) is Side.UNKNOWN
    assert Side.from_code("BUY", default=None) is None
    assert Side.from_int(-1, default=None) is None
