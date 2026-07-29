from dataclasses import fields, is_dataclass
from decimal import Decimal
from inspect import isabstract, signature
from typing import get_type_hints

from saga import Currency, RecordType, Side, State
from saga.models.book import (
    E,
    O,
    Book,
    BookSide,
    OrderKey,
    OrderLimit,
)
from saga.models.base import Message
from saga.models.market import Execution, Operation, Order
from sortedcontainers import SortedDict


def _fields(value: int) -> dict[str, int]:
    return {
        "hash": value,
        "xhash": value,
        "unix": value,
        "runix": value,
    }


def test_book_models_are_concrete_operation_dataclasses() -> None:
    assert issubclass(BookSide, Operation)
    assert issubclass(Book, Operation)
    assert is_dataclass(BookSide)
    assert is_dataclass(Book)
    assert not isabstract(BookSide)
    assert not isabstract(Book)
    assert [field.name for field in fields(BookSide)][-7:] == [
        "last_best_px",
        "last_px",
        "last_ccy",
        "last_unit",
        "orders",
        "alive",
        "executions",
    ]
    assert [field.name for field in fields(Book)][-2:] == ["bid", "ask"]


def test_book_xhash_uses_instrument_and_book_side_identity() -> None:
    buy_record = Message.from_fix_line(
        "8=FIX.4.4|35=W|48=SEC-1|22=8|207=XNAS|54=1|44=10|",
        unix=1,
        runix=2,
    )
    buy_update = Message.from_fix_line(
        "8=FIX.4.4|35=X|48=SEC-1|22=8|207=XNAS|54=1|44=11|",
        unix=3,
        runix=4,
    )
    sell_record = Message.from_fix_line(
        "8=FIX.4.4|35=X|48=SEC-1|22=8|207=XNAS|54=2|44=10|",
        unix=5,
        runix=6,
    )
    assert isinstance(buy_record, Message)
    assert isinstance(buy_update, Message)
    assert isinstance(sell_record, Message)

    buy = BookSide.from_record(buy_record)
    buy_after = BookSide.from_record(buy_update)
    sell = BookSide.from_record(sell_record)
    assert isinstance(buy, BookSide)
    assert isinstance(buy_after, BookSide)
    assert isinstance(sell, BookSide)
    assert buy.xhash == buy_after.xhash
    assert buy.xhash != sell.xhash

    book = Book.from_record(buy_record, bid=buy, ask=sell)
    book_after = Book.from_record(
        buy_update,
        bid=buy_after,
        ask=sell,
    )
    assert isinstance(book, Book)
    assert isinstance(book_after, Book)
    assert book.xhash == book_after.xhash
    assert book.xhash != buy.xhash


def test_book_side_holds_typed_operations() -> None:
    order = Order(**_fields(1))
    execution = Execution(**_fields(2))
    side = BookSide(
        **_fields(3),
        side=Side.BUY,
        orders=[order],
        executions=[execution],
    )

    assert side.record_type() is RecordType.BOOK_SIDE
    assert side.orders == [order]
    assert list(side.alive.values()) == [order]
    assert side.executions == [execution]
    assert get_type_hints(BookSide)["orders"] == list[O]
    assert (
        get_type_hints(BookSide)["alive"]
        == SortedDict[OrderKey, O]
    )
    assert get_type_hints(BookSide)["executions"] == list[E]

    updated = side.replace(orders=[])
    assert isinstance(updated, BookSide)
    assert updated.orders == []
    assert updated.alive == SortedDict()
    assert side.orders == [order]


def test_book_holds_typed_sides() -> None:
    bid = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    ask = BookSide[Order, Execution](
        **_fields(2),
        side=Side.SELL,
    )
    book = Book[Order, Execution](**_fields(3), bid=bid, ask=ask)
    side_type = BookSide[O, E]

    assert book.record_type() is RecordType.BOOK
    assert book.bid is bid
    assert book.ask is ask
    assert get_type_hints(Book)["bid"] == side_type
    assert get_type_hints(Book)["ask"] == side_type


def test_book_exposes_cross_side_vwap_and_last_execution_mean() -> None:
    bid = BookSide(
        **_fields(10),
        side=Side.BUY,
        last_px=Decimal("99"),
    )
    ask = BookSide(
        **_fields(11),
        side=Side.SELL,
    )
    bid.add_orders(
        [
            Order(
                **_fields(1),
                side=Side.BUY,
                px=Decimal("100"),
                qty=Decimal("2"),
            )
        ]
    )
    ask.add_orders(
        [
            Order(
                **_fields(2),
                side=Side.SELL,
                px=Decimal("103"),
                qty=Decimal("1"),
            )
        ]
    )
    book = Book(**_fields(12), bid=bid, ask=ask)

    assert book.vwap() == Decimal("101")
    assert book.last_exec_px() == Decimal("99")

    ask.last_px = Decimal("101")
    assert book.last_exec_px() == Decimal("100")


def test_book_carries_side_bests_and_prices_one_sided_state() -> None:
    bid = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    ask = BookSide[Order, Execution](
        **_fields(2),
        side=Side.SELL,
    )
    book = Book[Order, Execution](**_fields(3), bid=bid, ask=ask)
    bid_order = Order(
        **_fields(10),
        state=State.ACTIVE,
        side=Side.BUY,
        px=Decimal("100"),
        qty=Decimal("2"),
    )
    cancelled = bid_order.replace(
        hash=11,
        unix=11,
        runix=11,
        state=State.CANCELLED,
        qty=Decimal(0),
    )
    assert isinstance(cancelled, Order)

    assert bid.add_orders([bid_order]) == 1
    assert bid.best_px() == Decimal("100")
    assert bid.last_best_px == Decimal("100")
    assert book.reference_px() == Decimal("100")
    assert book.spread() is None

    assert bid.add_orders([cancelled]) == 1
    assert bid.best_px() is None
    assert bid.effective_best_px() == Decimal("100")
    assert bid.last_best_px == Decimal("100")
    assert book.reference_px() == Decimal("100")

    ask_order = Order(
        **_fields(20),
        state=State.ACTIVE,
        side=Side.SELL,
        px=Decimal("104"),
        qty=Decimal("1"),
    )
    assert ask.add_orders([ask_order]) == 1
    assert book.reference_px() == Decimal("102")
    assert book.spread() == Decimal("4")


def test_last_best_prices_an_unpriced_quantified_order() -> None:
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
        last_best_px=Decimal("99.5"),
    )
    order = Order(
        **_fields(2),
        state=State.ACTIVE,
        side=Side.BUY,
        qty=Decimal("3"),
    )

    assert side.add_orders([order]) == 1
    assert side.orders[-1].px == Decimal("99.5")
    assert side.best_px() == Decimal("99.5")


def test_book_sides_add_and_price_sort_operations() -> None:
    bid = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    ask = BookSide[Order, Execution](
        **_fields(2),
        side=Side.SELL,
    )
    book = Book[Order, Execution](**_fields(3), bid=bid, ask=ask)
    bid_low = Order(
        **_fields(4),
        side=Side.BUY,
        px=Decimal("10"),
        qty=Decimal("2"),
    )
    bid_high = Order(
        **_fields(5),
        side=Side.BUY,
        px=Decimal("11"),
        qty=Decimal("1"),
    )
    ask_high = Order(
        **_fields(6),
        side=Side.SELL,
        px=Decimal("13"),
        qty=Decimal("1"),
    )
    ask_low = Order(
        **_fields(7),
        side=Side.SELL,
        px=Decimal("12"),
        qty=Decimal("3"),
    )
    execution = Execution(
        **_fields(8),
        side=Side.BUY,
        px=Decimal("11"),
        qty=Decimal("1"),
    )

    assert book.add_orders(
        [bid_low, ask_high, bid_high, ask_low]
    ) == 4
    assert book.add_executions([execution]) == 1
    assert book.bid.orders == [bid_low, bid_high]
    assert book.ask.orders == [ask_high, ask_low]
    assert list(book.bid.alive.values()) == [bid_high, bid_low]
    assert list(book.ask.alive.values()) == [ask_low, ask_high]
    assert book.bid.executions == [execution]
    assert book.ask.executions == []
    assert book.add_many([bid_high, execution]) == 0
    assert book.add_many([object()], default=None) is None
    assert book.bid.order_count() == 2
    assert book.bid.execution_count() == 1
    assert book.bid.best_px() == Decimal("11")
    assert book.bid.total_qty() == Decimal("3")
    assert book.bid.vwap() == Decimal("31") / Decimal("3")
    assert book.bid.to_limits() == (
        OrderLimit(
            hash=5,
            xhash=5,
            unix=5,
            px=Decimal("11"),
            qty=Decimal("1"),
            indicative=False,
        ),
        OrderLimit(
            hash=4,
            xhash=4,
            unix=4,
            px=Decimal("10"),
            qty=Decimal("2"),
            indicative=False,
        ),
    )


def test_book_side_merges_order_lifecycles_and_updates_kpis() -> None:
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    previous = Order(
        hash=10,
        xhash=100,
        unix=10,
        runix=10,
        side=Side.BUY,
        px=Decimal("10"),
        qty=Decimal("5"),
        hqty=Decimal("2"),
    )
    other = Order(
        hash=20,
        xhash=200,
        unix=12,
        runix=12,
        side=Side.BUY,
        px=Decimal("9"),
        qty=Decimal("3"),
    )
    current = Order(
        hash=11,
        xhash=100,
        unix=20,
        runix=20,
        side=Side.BUY,
        px=Decimal("11"),
        qty=Decimal("4"),
    )

    assert side.add_orders([previous, other]) == 2
    assert side.best_px() == Decimal("10")
    assert side.total_qty() == Decimal("8")
    assert side.vwap() == Decimal("77") / Decimal("8")

    assert side.add_orders([current]) == 1
    stored = next(
        order
        for order in reversed(side.orders)
        if order.xhash == previous.xhash
    )
    assert stored.hash == current.hash
    assert stored.punix == previous.unix
    assert stored.version == 1
    assert stored.hqty == Decimal("3")
    assert side.best_px() == Decimal("11")
    assert side.total_qty() == Decimal("7")
    assert side.vwap() == Decimal("71") / Decimal("7")
    assert side.add_orders([current]) == 0
    assert side.total_qty() == Decimal("7")
    assert len(side.orders) == 3


def test_book_side_inherits_sparse_updates_and_indexes_alive_orders() -> None:
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    active = Order(
        hash=10,
        xhash=100,
        unix=10,
        runix=10,
        state=State.ACTIVE,
        side=Side.BUY,
        px=Decimal("10"),
        qty=Decimal("5"),
    )
    malformed = Order(
        hash=11,
        xhash=100,
        unix=11,
        runix=11,
        side=Side.BUY,
    )

    assert side.add_orders([active]) == 1
    assert side.add_orders([malformed]) == 1
    assert len(side.orders) == 2
    assert side.orders[-1].state is State.CREATED
    assert side.orders[-1].px == Decimal("10")
    assert side.orders[-1].qty == Decimal("5")
    assert len(side.alive) == 1
    assert len(side.to_limits()) == 1
    assert side.best_px() == Decimal("10")
    assert side.total_qty() == Decimal("5")

    cancelled = Order(
        hash=20,
        xhash=200,
        unix=20,
        runix=20,
        state=State.ACTIVE,
        side=Side.BUY,
        px=Decimal("9"),
        qty=Decimal(0),
    )
    assert cancelled.state is State.CANCELLED
    assert cancelled.alive() is False
    assert side.add_orders([cancelled]) == 1
    assert len(side.orders) == 3
    assert len(side.alive) == 1


def test_book_side_rejects_an_unidentified_empty_order() -> None:
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    empty = Order(
        hash=10,
        xhash=100,
        unix=10,
        runix=10,
        side=Side.BUY,
    )

    assert side.add_orders([empty]) == 1
    assert side.orders[-1].state is State.REJECTED
    assert side.orders[-1].reject_reason == (
        "book replay rejected order: missing price, quantity, and "
        "lifecycle state after lifecycle completion"
    )
    assert not side.alive


def test_executions_create_partial_and_filled_order_events() -> None:
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    order = Order(
        hash=10,
        xhash=100,
        unix=10,
        runix=10,
        state=State.ACTIVE,
        side=Side.BUY,
        px=Decimal("10"),
        qty=Decimal("10"),
    )
    partial = Execution(
        hash=20,
        xhash=200,
        unix=20,
        runix=20,
        side=Side.BUY,
        qty=Decimal("4"),
        orders={order.hash},
    )
    complete = Execution(
        hash=21,
        xhash=201,
        unix=30,
        runix=30,
        side=Side.BUY,
        qty=Decimal("6"),
        orders={order.xhash},
    )

    assert side.add_orders([order]) == 1
    assert side.add_executions([partial]) == 1
    partial_order = side.orders[-1]
    assert partial_order.state is State.PARTIALLY_FILLED
    assert partial_order.qty == Decimal("6")
    assert partial_order.execs == {partial.hash}
    assert partial_order.version == 1
    assert side.total_qty() == Decimal("6")

    assert side.add_executions([complete]) == 1
    filled_order = side.orders[-1]
    assert filled_order.state is State.FILLED
    assert filled_order.qty == Decimal(0)
    assert filled_order.execs == {partial.hash, complete.hash}
    assert filled_order.version == 2
    assert len(side.orders) == 3
    assert side.alive == SortedDict()
    assert side.order_count() == 0
    assert side.total_qty() is None


def test_execution_does_not_consume_an_explicit_same_time_order_twice() -> None:
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    original = Order(
        hash=10,
        xhash=100,
        unix=10,
        runix=10,
        state=State.ACTIVE,
        side=Side.BUY,
        px=Decimal("10"),
        qty=Decimal("10"),
    )
    remaining_order = Order(
        hash=20,
        xhash=100,
        unix=20,
        runix=20,
        state=State.PARTIALLY_FILLED,
        side=Side.BUY,
        px=Decimal("10"),
        qty=Decimal("7"),
    )
    execution = Execution(
        hash=30,
        xhash=300,
        unix=20,
        runix=20,
        state=State.PARTIALLY_FILLED,
        side=Side.BUY,
        qty=Decimal("3"),
        orders={original.xhash},
    )

    assert side.add_orders([original, remaining_order]) == 2
    assert side.add_executions([execution]) == 1
    assert len(side.orders) == 2
    assert side.execution_count() == 1
    assert side.total_qty() == Decimal("7")
    assert next(iter(side.alive.values())).qty == Decimal("7")


def test_repeated_updates_do_not_accumulate_live_orders() -> None:
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.SELL,
    )
    events = [
        Order(
            hash=100 + index,
            xhash=500,
            unix=100 + index,
            runix=100 + index,
            state=State.ACTIVE,
            side=Side.SELL,
            px=Decimal(10 + index),
            qty=Decimal(5 - index),
        )
        for index in range(5)
    ]

    assert side.add_orders(events) == 5
    assert len(side.orders) == 5
    assert len(side.alive) == 1
    assert side.order_count() == 1
    assert side.best_px() == Decimal("14")
    assert side.total_qty() == Decimal("1")

    terminal = Order(
        hash=200,
        xhash=500,
        unix=200,
        runix=200,
        state=State.CANCELLED,
        side=Side.SELL,
        px=Decimal("14"),
        qty=Decimal(0),
    )
    assert side.add_orders([terminal]) == 1
    assert len(side.orders) == 6
    assert side.alive == SortedDict()


def test_book_side_forwards_last_trade_to_unpriced_quantified_orders() -> None:
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    execution = Execution(
        hash=10,
        xhash=10,
        unix=10,
        runix=10,
        side=Side.BUY,
        px=Decimal("101.25"),
        ccy=Currency.USD,
        qty=Decimal("1"),
        unit="SHARE",
    )
    order = Order(
        hash=20,
        xhash=20,
        unix=20,
        runix=20,
        state=State.ACTIVE,
        side=Side.BUY,
        qty=Decimal("3"),
    )

    assert side.add_executions([execution]) == 1
    assert side.last_px == Decimal("101.25")
    assert side.last_ccy is Currency.USD
    assert side.last_unit == "SHARE"
    assert side.add_orders([order]) == 1
    assert side.orders[-1].px == Decimal("101.25")
    assert side.orders[-1].ccy is Currency.USD
    assert side.orders[-1].unit == "SHARE"
    assert side.best_px() == Decimal("101.25")

    unpriced_execution = Execution(
        hash=30,
        xhash=30,
        unix=30,
        runix=30,
        side=Side.BUY,
        qty=Decimal("1"),
    )
    assert side.add_executions([unpriced_execution]) == 1
    assert side.last_px == Decimal("101.25")
    assert side.last_ccy is Currency.USD
    assert side.last_unit == "SHARE"


def test_book_splits_two_sided_executions_without_lifecycle_merging() -> None:
    bid = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )
    ask = BookSide[Order, Execution](
        **_fields(2),
        side=Side.SELL,
    )
    book = Book[Order, Execution](**_fields(3), bid=bid, ask=ask)
    execution = Execution(
        hash=10,
        xhash=100,
        unix=10,
        runix=10,
        side=Side.BUY_SELL,
        px=Decimal("10"),
        qty=Decimal("2"),
    )
    update = Execution(
        hash=11,
        xhash=100,
        unix=20,
        runix=20,
        side=Side.BUY_SELL,
        px=Decimal("11"),
        qty=Decimal("1"),
    )

    assert book.add_executions([execution]) == 2
    assert [value.side for value in bid.executions] == [Side.BUY]
    assert [value.side for value in ask.executions] == [Side.SELL]
    assert bid.executions[0].hash != ask.executions[0].hash
    assert bid.executions[0].xhash != ask.executions[0].xhash
    assert book.add_executions([execution]) == 0

    assert book.add_executions([update]) == 2
    assert len(bid.executions) == len(ask.executions) == 2
    assert [value.version for value in bid.executions] == [0, 0]
    assert [value.version for value in ask.executions] == [0, 0]
    assert [value.punix for value in bid.executions] == [None, None]
    assert [value.punix for value in ask.executions] == [None, None]
    assert [value.qty for value in bid.executions] == [
        Decimal("2"),
        Decimal("1"),
    ]
    assert [value.qty for value in ask.executions] == [
        Decimal("2"),
        Decimal("1"),
    ]
    assert bid.last_px == Decimal("11")
    assert ask.last_px == Decimal("11")


def test_order_limit_is_a_validated_compact_projection() -> None:
    order = Order(
        **_fields(1),
        px=Decimal("10"),
        qty=Decimal("2"),
        indicative=True,
    )

    limit = OrderLimit.from_order(order)

    assert limit == OrderLimit(
        hash=1,
        xhash=1,
        unix=1,
        px=Decimal("10"),
        qty=Decimal("2"),
        indicative=True,
    )
    assert OrderLimit.from_order(object(), default=None) is None


def test_book_recovers_tag_44_then_inherits_sparse_order_values() -> None:
    original = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|49=BUYER|56=VENUE|"
            "11=ORDER-1|55=AAPL|54=1|44=10|38=5|"
        ),
        unix=1,
        runix=1,
    )
    sparse = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=VENUE|56=BUYER|"
            "11=ORDER-1|37=VENUE-1|150=0|39=0|55=AAPL|54=1|"
        ),
        unix=2,
        runix=2,
    )
    assert isinstance(original, Message)
    assert isinstance(sparse, Message)
    original.px = None
    side = BookSide[Order, Execution](
        **_fields(1),
        side=Side.BUY,
    )

    assert side.add_messages([original, sparse]) == 2
    assert len(side.orders) == 2
    assert side.orders[0].px == Decimal("10")
    assert side.orders[0].qty == Decimal("5")
    assert side.orders[1].px == Decimal("10")
    assert side.orders[1].qty == Decimal("5")
    assert side.orders[1].punix == original.unix


def test_book_and_side_add_messages() -> None:
    buy_message = Message.from_fix_line(
        "8=FIX.4.4|35=D|11=BUY-1|55=AAPL|54=1|44=10|38=2|",
        unix=1,
        runix=1,
    )
    sell_message = Message.from_fix_line(
        "8=FIX.4.4|35=D|11=SELL-1|55=AAPL|54=2|44=11|38=3|",
        unix=2,
        runix=2,
    )
    assert isinstance(buy_message, Message)
    assert isinstance(sell_message, Message)
    bid = BookSide(**_fields(1), side=Side.BUY)
    ask = BookSide(**_fields(2), side=Side.SELL)
    book = Book(**_fields(3), bid=bid, ask=ask)

    assert book.add_messages([buy_message, sell_message]) == 2
    assert len(book.bid.orders) == 1
    assert len(book.ask.orders) == 1
    assert bid.add_messages([sell_message]) == 0


def test_book_transformations_use_default_ellipsis() -> None:
    assert all(
        signature(method).parameters["default"].default is ...
        for method in (
            BookSide.add_executions,
            BookSide.add_many,
            BookSide.add_messages,
            BookSide.add_orders,
            BookSide.to_bytes,
            BookSide.to_sort_by,
            BookSide.replace,
            BookSide.inplace,
        )
    )
