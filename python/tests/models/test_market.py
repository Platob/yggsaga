from dataclasses import fields, is_dataclass
from decimal import Decimal
from inspect import isabstract, signature
from typing import get_type_hints

import pytest

from saga import (
    Currency,
    MIC,
    RecordType,
    Side,
    State,
    TimeInForce,
)
from saga.models.base import Message, Record
from saga.models.market import Execution, Operation, Order, Trade


def _fields() -> dict[str, object]:
    return {"hash": 1, "xhash": 2, "unix": 3, "runix": 4}


def test_market_models_are_concrete_record_dataclasses() -> None:
    models = (Operation, Order, Execution, Trade)

    assert issubclass(Operation, Record)
    assert Operation.__bases__ == (Record,)
    assert issubclass(Order, Operation)
    assert issubclass(Execution, Operation)
    assert issubclass(Trade, Operation)
    assert all(is_dataclass(model) for model in models)
    assert not any(isabstract(model) for model in models)
    assert all(isinstance(model(**_fields()), model) for model in models)
    assert [field.name for field in fields(Operation)] == [
        "hash",
        "xhash",
        "unix",
        "cunix",
        "punix",
        "eunix",
        "sunix",
        "runix",
        "version",
        "state",
        "mic",
        "symbol",
        "sender_session_code",
        "target_session_code",
        "instrument_symbol",
        "account_symbol",
        "user_symbol",
        "side",
        "tif",
        "px",
        "ccy",
        "qty",
        "unit",
    ]


def test_specific_operations_have_fixed_record_types() -> None:
    assert Operation(**_fields()).record_type() is RecordType.UNKNOWN
    assert Order(**_fields()).record_type() is RecordType.ORDER
    assert Execution(**_fields()).record_type() is RecordType.EXECUTION

    assert "record_type_id" not in Order.__dataclass_fields__
    assert "rtype_id" not in Order.__dataclass_fields__
    assert [field.name for field in fields(Order)][-7:] == [
        "order_id",
        "client_id",
        "venue_id",
        "reject_reason",
        "indicative",
        "hqty",
        "execs",
    ]
    assert [field.name for field in fields(Execution)][-1:] == ["orders"]
    assert Operation(**_fields()).tif is None


def test_operation_sorting_is_time_price_quantity_priority() -> None:
    bid = Operation(
        **_fields(),
        side=Side.BUY,
        px=Decimal("10"),
        qty=Decimal("2"),
    )
    ask = Operation(
        **_fields(),
        side=Side.SELL,
        px=Decimal("10"),
        qty=Decimal("2"),
    )

    assert bid.to_sort_by() == (
        3,
        Decimal("-10"),
        Decimal("-2"),
    )
    assert ask.to_sort_by() == (
        3,
        Decimal("10"),
        Decimal("-2"),
    )


def test_order_links_hidden_quantity_to_the_previous_version() -> None:
    previous = Order(
        hash=1,
        xhash=10,
        unix=100,
        runix=101,
        order_id="ORDER-1",
        client_id="CLIENT-1",
        venue_id="VENUE-1",
        qty=Decimal("10"),
        hqty=Decimal("5"),
        version=2,
    )
    current = Order(
        hash=2,
        xhash=20,
        unix=200,
        runix=201,
        qty=Decimal("12"),
        indicative=True,
    )

    linked = current.with_previous(previous)

    assert isinstance(linked, Order)
    assert linked.indicative is True
    assert linked.hqty == Decimal("3")
    assert linked.xhash == previous.xhash
    assert linked.punix == previous.unix
    assert linked.version == 3
    assert current.hqty is None

    same_order = current.with_previous(previous, inplace=True)
    assert same_order is current
    assert current.hqty == Decimal("3")
    assert current.version == 3

    explicit = Order(
        hash=3,
        xhash=30,
        unix=300,
        runix=301,
        qty=Decimal("8"),
        hqty=Decimal("7"),
    )
    preserved = explicit.with_previous(previous)
    assert isinstance(preserved, Order)
    assert preserved.hqty == Decimal("7")

    sparse_update = Order(
        hash=4,
        xhash=40,
        unix=400,
        runix=401,
        state=State.CANCELLED,
    )
    completed = sparse_update.with_previous(
        previous.replace(
            px=Decimal("100"),
            ccy=Currency.USD,
            unit="SHARE",
            tif=TimeInForce.DAY,
        )
    )
    assert isinstance(completed, Order)
    assert completed.px == Decimal("100")
    assert completed.ccy is Currency.USD
    assert completed.qty == Decimal(0)
    assert completed.unit == "SHARE"
    assert completed.tif is TimeInForce.DAY
    assert completed.order_id == "ORDER-1"
    assert completed.client_id == "CLIENT-1"
    assert completed.venue_id == "VENUE-1"
    assert completed.state is State.CANCELLED


def test_order_with_previous_preserves_indicative_liquidity() -> None:
    previous = Order(
        hash=1,
        xhash=11,
        unix=100,
        runix=100,
        mic=MIC.XNAS,
        symbol="AAPL",
        side=Side.BUY,
        state=State.ACTIVE,
        px=Decimal("100"),
        qty=Decimal("5"),
        indicative=True,
    )
    current = Order(
        hash=2,
        xhash=11,
        unix=101,
        runix=101,
        mic=MIC.XNAS,
        symbol="AAPL",
        side=Side.BUY,
        state=State.ACTIVE,
    )

    updated = current.with_previous(previous)

    assert isinstance(updated, Order)
    assert updated.indicative is True


def test_order_alive_is_state_driven_and_zero_quantity_cancels() -> None:
    active = Order(
        hash=1,
        xhash=1,
        unix=1,
        runix=1,
        state=State.ACTIVE,
        qty=Decimal("1"),
    )
    filled = active.replace(hash=2, state=State.FILLED)
    zero = active.replace(hash=3, qty=Decimal(0))
    terminal_without_quantity = Order(
        hash=4,
        xhash=4,
        unix=4,
        runix=4,
        state=State.REJECTED,
    )

    assert active.alive() is True
    assert isinstance(filled, Order)
    assert filled.alive() is False
    assert isinstance(zero, Order)
    assert zero.state is State.CANCELLED
    assert zero.alive() is False
    assert terminal_without_quantity.qty == Decimal(0)
    assert terminal_without_quantity.alive() is False


def test_order_infers_state_and_promotes_repeated_creation_to_active() -> None:
    created = Order(
        hash=1,
        xhash=10,
        unix=1,
        runix=1,
        qty=Decimal("2"),
    )
    cancelled = Order(
        hash=2,
        xhash=20,
        unix=2,
        runix=2,
        qty=Decimal(0),
    )
    update = Order(
        hash=3,
        xhash=30,
        unix=3,
        runix=3,
        qty=Decimal("3"),
    )

    linked = update.with_previous(created)

    assert created.state is State.CREATED
    assert cancelled.state is State.CANCELLED
    assert isinstance(linked, Order)
    assert linked.state is State.ACTIVE


def test_order_creates_a_linked_execution_with_optional_fields() -> None:
    order = Order(
        hash=1,
        xhash=2,
        unix=4,
        runix=5,
        qty=Decimal("10"),
        execs={9},
        state=State.ACTIVE,
    )

    execution = order.to_execution(
        hash=20,
        xhash=21,
        unix=6,
        runix=7,
        qty=Decimal("2"),
        orders={8},
    )

    assert isinstance(execution, Execution)
    assert execution.hash == 20
    assert execution.xhash == 21
    assert execution.unix == 6
    assert execution.runix == 7
    assert execution.qty == Decimal("2")
    assert execution.orders == {order.hash, 8}
    assert execution.state is order.state
    assert execution.version == order.version
    assert order.execs == {9}
    assert order.to_execution(orders=[], default=None) is None


def test_operation_fields_and_mutators_are_concrete() -> None:
    operation = Operation(
        **_fields(),
        eunix=9,
        sunix=8,
        symbol="ORDER-1",
        sender_session_code="BUYER",
        target_session_code="VENUE",
        instrument_symbol="AAPL",
        account_symbol="ACCOUNT-1",
        user_symbol="USER-1",
        px=Decimal("5"),
        ccy=int(Currency.EUR),  # type: ignore[arg-type]
        qty=Decimal("6"),
        unit="SHARE",
        side="BUY ",  # type: ignore[arg-type]
        tif="IOC ",  # type: ignore[arg-type]
        state=int(State.ACTIVE),  # type: ignore[arg-type]
    )
    updated = operation.replace(
        px=Decimal("7"),
        state=State.CLOSED,
    )

    assert operation.hash == 1
    assert operation.xhash == 2
    assert operation.unix == 3
    assert operation.runix == 4
    assert operation.eunix == 9
    assert operation.sunix == 8
    assert operation.symbol == "ORDER-1"
    assert operation.sender_session_code == "BUYER"
    assert operation.target_session_code == "VENUE"
    assert operation.instrument_symbol == "AAPL"
    assert operation.account_symbol == "ACCOUNT-1"
    assert operation.user_symbol == "USER-1"
    assert operation.px == Decimal("5")
    assert operation.ccy is Currency.EUR
    assert operation.qty == Decimal("6")
    assert operation.unit == "SHARE"
    assert operation.side is Side.BUY
    assert operation.tif is TimeInForce.IMMEDIATE_OR_CANCEL
    assert get_type_hints(Operation)["instrument_symbol"] == str | None
    assert (
        get_type_hints(Operation)["sender_session_code"]
        == str | None
    )
    assert (
        get_type_hints(Operation)["target_session_code"]
        == str | None
    )
    assert get_type_hints(Operation)["account_symbol"] == str | None
    assert get_type_hints(Operation)["user_symbol"] == str | None
    assert get_type_hints(Operation)["side"] == Side | None
    assert get_type_hints(Operation)["tif"] == TimeInForce | None
    assert get_type_hints(Operation)["ccy"] == Currency | None
    assert get_type_hints(Operation)["unit"] == str | None
    assert operation.state is State.ACTIVE
    assert isinstance(updated, Operation)
    assert updated.px == Decimal("7")
    assert updated.state is State.CLOSED
    assert updated.version == operation.version
    assert operation.version == 0

    same_operation = operation.inplace(qty=Decimal("8"))
    assert same_operation is operation
    assert operation.qty == Decimal("8")
    assert operation.version == 0


def test_operation_validates_optional_reference_symbols() -> None:
    with pytest.raises(TypeError):
        Operation(
            **_fields(),
            instrument_symbol=1,  # type: ignore[arg-type]
        )


def test_market_records_consume_modeled_fix_tags() -> None:
    order_record = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|49=BUYER|56=VENUE|"
            "11=CLIENT-1|37=ORDER-1|"
            "198=VENUE-1|"
            "55=AAPL|54=1|59=3|15=USD|38=10|44=123.45|"
            "39=0|100=XNAS|"
        ),
        unix=10,
        runix=11,
        sunix=9,
    )
    assert isinstance(order_record, Record)
    order = Order.from_record(order_record)

    assert isinstance(order, Order)
    assert order.hash == order_record.hash
    assert order.sunix == order_record.sunix == 9
    assert order.mic is MIC.XNAS
    assert order.symbol == "AAPL"
    assert order.instrument_symbol == "AAPL"
    assert order.sender_session_code == "BUYER"
    assert order.target_session_code == "VENUE"
    assert order.account_symbol is None
    assert order.user_symbol is None
    assert order.order_id == "ORDER-1"
    assert order.client_id == "CLIENT-1"
    assert order.venue_id == "VENUE-1"
    assert order.side is Side.BUY
    assert order.tif is TimeInForce.IMMEDIATE_OR_CANCEL
    assert order.px == Decimal("123.45")
    assert order.ccy is Currency.USD
    assert order.qty == Decimal("10")
    assert order.state is State.CREATED
    assert order.indicative is False
    assert not hasattr(order, "metadata")
    assert not hasattr(order, "fix_tags")
    assert order_record.fix_tags[59] == ["3"]

    execution_record = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=BUYER|56=VENUE|"
            "17=EXEC-1|11=CLIENT-1|37=ORDER-1|"
            "55=AAPL|54=2|15=USD|31=124.00|32=3|"
            "39=2|100=XNAS|"
        ),
        unix=12,
        runix=13,
    )
    assert isinstance(execution_record, Record)
    execution = Execution.from_record(execution_record)

    assert isinstance(execution, Execution)
    assert execution.side is Side.SELL
    assert execution.px == Decimal("124.00")
    assert execution.qty == Decimal("3")
    assert execution.state is State.FILLED
    assert execution.orders == {order.xhash}
    assert not hasattr(execution, "metadata")
    assert not hasattr(execution, "fix_tags")
    assert Operation.from_record(
        object(),  # type: ignore[arg-type]
        default=None,
    ) is None


def test_order_identifier_fallbacks_and_validation() -> None:
    original = Message.from_fix_line(
        (
            "8=FIX.4.4|35=F|41=ORIGINAL-CLIENT|"
            "37=TT-ORDER|55=AAPL|54=1|"
        ),
        unix=1,
        runix=2,
    )
    assert isinstance(original, Message)

    order = Order.from_record(original)

    assert isinstance(order, Order)
    assert order.order_id == "TT-ORDER"
    assert order.client_id == "ORIGINAL-CLIENT"
    assert order.venue_id == "TT-ORDER"

    with pytest.raises(TypeError):
        Order(
            **_fields(),
            client_id=1,  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError):
        Order(
            **_fields(),
            reject_reason=1,  # type: ignore[arg-type]
        )


def test_market_records_collect_failed_fix_field_parses() -> None:
    record = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|55=AAPL|44=INVALID|38=INVALID|"
            "59=INVALID|"
        ),
        unix=1,
        runix=2,
    )

    assert isinstance(record, Record)
    order = Order.from_record(record)
    assert isinstance(order, Order)
    assert order.px is None
    assert order.qty is None
    assert order.tif is None
    assert not hasattr(order, "fix_errors")
    assert record.fix_errors is not None
    assert set(record.fix_errors) == {38, 44, 59}


def test_trade_groups_buy_and_sell_executions_at_same_unix() -> None:
    buy = Execution(
        **{
            **_fields(),
            "hash": 11,
            "xhash": 21,
            "unix": 100,
            "runix": 101,
        },
        instrument_symbol="MSFT",
        side=Side.BUY,
        px=Decimal("100"),
        qty=Decimal("2"),
        ccy=Currency.USD,
        unit="SHARE",
        state=State.FILLED,
    )
    sell = Execution(
        **{
            **_fields(),
            "hash": 12,
            "xhash": 22,
            "unix": 100,
            "runix": 102,
        },
        instrument_symbol="MSFT",
        side=Side.SELL,
        px=Decimal("101"),
        qty=Decimal("1"),
        ccy=Currency.USD,
        unit="SHARE",
        state=State.FILLED,
    )

    trade = Trade.from_executions([sell, buy])

    assert isinstance(trade, Trade)
    assert trade.record_type() is RecordType.TRADE
    assert trade.instrument_symbol == "MSFT"
    assert trade.side is Side.BUY_SELL
    assert trade.px == Decimal("100.3333333333333333333333333")
    assert trade.qty == Decimal("3")
    assert trade.ccy is Currency.USD
    assert trade.unit == "SHARE"
    assert trade.buy_executions() == [buy]
    assert trade.sell_executions() == [sell]
    assert Trade.from_executions([], default=None) is None


def test_market_transformations_use_default_ellipsis() -> None:
    assert all(
        signature(method).parameters["default"].default is ...
        for method in (
            Operation.to_bytes,
            Operation.to_sort_by,
            Operation.replace,
            Operation.inplace,
            Operation.from_record,
            Order.to_execution,
        )
    )
