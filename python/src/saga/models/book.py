"""Concrete composed-book records."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Generic, TypeVar, cast

from saga.enums import Currency, RecordType, Side, State
from sortedcontainers import SortedDict

from .base import Message, _decimal_from_fix_tags, int_hash64
from .market import Execution, Operation, Order

O = TypeVar("O", bound=Order)
E = TypeVar("E", bound=Execution)
OrderKey = tuple[Decimal, Decimal, int, int]


@dataclass(frozen=True, slots=True)
class OrderLimit:
    """Compact immutable order projection for book persistence."""

    hash: int
    xhash: int
    unix: int
    px: Decimal | None
    qty: Decimal | None
    indicative: bool

    def __post_init__(self) -> None:
        for name in ("hash", "xhash", "unix"):
            if type(getattr(self, name)) is not int:
                raise TypeError(f"{name} must be an int")
        if self.px is not None and not isinstance(self.px, Decimal):
            raise TypeError("px must be a Decimal or None")
        if self.qty is not None and not isinstance(self.qty, Decimal):
            raise TypeError("qty must be a Decimal or None")
        if type(self.indicative) is not bool:
            raise TypeError("indicative must be a bool")

    @classmethod
    def from_order(
        cls,
        order: Order,
        default: object = ...,
    ) -> OrderLimit | object:
        """Project a full order into its book-display values."""
        try:
            if not isinstance(order, Order):
                raise TypeError("order must be an Order")
            return cls(
                hash=order.hash,
                xhash=order.xhash,
                unix=order.unix,
                px=order.px,
                qty=order.qty,
                indicative=order.indicative,
            )
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default


@dataclass(kw_only=True)
class BookSide(Operation, Generic[O, E]):
    """One typed side of a composed order book."""

    last_best_px: Decimal | None = None
    last_px: Decimal | None = None
    last_ccy: Currency | None = None
    last_unit: str | None = None
    orders: list[O] = field(default_factory=list)
    alive: SortedDict[OrderKey, O] = field(
        default_factory=SortedDict,
        init=False,
    )
    executions: list[E] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.last_best_px is not None and not isinstance(
            self.last_best_px,
            Decimal,
        ):
            raise TypeError("last_best_px must be a Decimal or None")
        if self.last_px is not None and not isinstance(
            self.last_px,
            Decimal,
        ):
            raise TypeError("last_px must be a Decimal or None")
        if self.last_ccy is not None:
            self.last_ccy = cast(
                Currency,
                Currency.from_(self.last_ccy),
            )
        if self.last_unit is not None and not isinstance(
            self.last_unit,
            str,
        ):
            raise TypeError("last_unit must be a str or None")
        if not isinstance(self.orders, list) or not all(
            isinstance(order, Order) for order in self.orders
        ):
            raise TypeError("orders must be a list of Order events")
        if not isinstance(self.executions, list) or not all(
            isinstance(execution, Execution)
            for execution in self.executions
        ):
            raise TypeError(
                "executions must be a list of Execution records"
            )
        self._rebuild_kpis()

    def record_type(self) -> RecordType:
        return RecordType.BOOK_SIDE

    def to_limits(self) -> tuple[OrderLimit, ...]:
        """Return compact projections of live orders only."""
        return tuple(
            OrderLimit.from_order(order)
            for order in self.alive.values()
        )

    def order_count(self) -> int:
        """Return the number of active order lifecycles."""
        return len(self.alive)

    def execution_count(self) -> int:
        """Return the number of execution events in this book instant."""
        return len(self.executions)

    def best_px(self) -> Decimal | None:
        """Return the incrementally maintained best price."""
        return self.px

    def effective_best_px(self) -> Decimal | None:
        """Return the current best or its latest known value."""
        return self.px if self.px is not None else self.last_best_px

    def total_qty(self) -> Decimal | None:
        """Return the incrementally maintained active quantity."""
        return self.qty

    def vwap(self) -> Decimal | None:
        """Return the cached-notional quantity-weighted price."""
        priced_quantity = self.__dict__["_priced_quantity"]
        if not priced_quantity:
            return None
        return self.__dict__["_notional"] / priced_quantity

    def add_many(
        self,
        records: Iterable[Message | Order | Execution],
        default: object = ...,
    ) -> int | object:
        """Add supported records and return the number applied."""
        try:
            values = list(records)
            if not all(
                isinstance(value, (Message, Order, Execution))
                for value in values
            ):
                raise TypeError(
                    "records must contain Messages, Orders, or Executions"
                )
            count = 0
            for value in values:
                if isinstance(value, Message):
                    count += self.add_messages([value])
                elif isinstance(value, Order):
                    count += self.add_orders([value])
                else:
                    count += self.add_executions([value])
            return count
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def add_messages(
        self,
        messages: Iterable[Message],
        default: object = ...,
    ) -> int | object:
        """Convert and add supported market Messages."""
        try:
            values = list(messages)
            if not all(isinstance(value, Message) for value in values):
                raise TypeError("messages must contain only Messages")
            count = 0
            for message in values:
                if message.record_type() is RecordType.ORDER:
                    fields: dict[str, object] = {}
                    if message.px is None:
                        fix_errors = dict(message.fix_errors or {})
                        price = _decimal_from_fix_tags(
                            message.fix_tags,
                            fix_errors,
                            44,
                        )
                        message.fix_errors = fix_errors or None
                        if price is not None:
                            fields["px"] = price
                    order = Order.from_record(message, **fields)
                    if not isinstance(order, Order):
                        raise TypeError(
                            "Order conversion did not return an Order"
                        )
                    count += self.add_orders([order])
                elif message.record_type() is RecordType.EXECUTION:
                    execution = Execution.from_record(message)
                    if not isinstance(execution, Execution):
                        raise TypeError(
                            "Execution conversion did not return an Execution"
                        )
                    count += self.add_executions([execution])
            return count
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def add_orders(
        self,
        orders: Iterable[O],
        default: object = ...,
    ) -> int | object:
        """Add side-compatible orders in best-price priority."""
        try:
            values = list(orders)
            if not all(isinstance(order, Order) for order in values):
                raise TypeError("orders must contain only Orders")
            count = 0
            for order in values:
                if not self._accepts(order):
                    continue
                latest_orders = self.__dict__[
                    "_latest_orders_by_xhash"
                ]
                quantity_was_explicit = order.qty is not None
                previous = latest_orders.get(order.xhash)
                if previous is not None:
                    self.__dict__["_previous_orders_by_xhash"][
                        order.xhash
                    ] = previous
                    updated = order.with_previous(previous)
                    if updated is None:
                        continue
                    if not isinstance(updated, Order):
                        raise TypeError(
                            "order lifecycle update did not return an Order"
                        )
                    order = updated
                if (
                    order.px is None
                    and order.qty is not None
                    and (
                        self.last_px is not None
                        or self.last_best_px is not None
                    )
                ):
                    reference_px = (
                        self.last_px
                        if self.last_px is not None
                        else self.last_best_px
                    )
                    priced = order.replace(
                        px=reference_px,
                        ccy=(
                            order.ccy
                            or self.last_ccy
                            or self.ccy
                        ),
                        unit=(
                            order.unit
                            or self.last_unit
                            or self.unit
                        ),
                    )
                    if not isinstance(priced, Order):
                        raise TypeError(
                            "last-trade price completion did not "
                            "return an Order"
                        )
                    order = priced
                if (
                    order.qty is not None
                    and order.unit is None
                    and (
                        self.last_unit is not None
                        or self.unit is not None
                    )
                ):
                    unit_completed = order.replace(
                        unit=self.last_unit or self.unit,
                    )
                    if not isinstance(unit_completed, Order):
                        raise TypeError(
                            "last-unit completion did not "
                            "return an Order"
                        )
                    order = unit_completed
                if (
                    order.px is None
                    and order.qty is None
                    and order.state is State.UNKNOWN
                ):
                    rejected = order.replace(
                        state=State.REJECTED,
                        reject_reason=(
                            "book replay rejected order: missing "
                            "price, quantity, and lifecycle state "
                            "after lifecycle completion"
                        ),
                    )
                    if not isinstance(rejected, Order):
                        raise TypeError(
                            "order rejection did not return an Order"
                        )
                    order = rejected
                elif (
                    order.state is State.REJECTED
                    and order.reject_reason is None
                ):
                    rejected = order.replace(
                        reject_reason=(
                            "book replay retained a source-rejected "
                            "order without a venue reason"
                        ),
                    )
                    if not isinstance(rejected, Order):
                        raise TypeError(
                            "order rejection message did not "
                            "return an Order"
                        )
                    order = rejected
                if order.ccy is not None:
                    self.ccy = order.ccy
                if order.unit is not None:
                    self.unit = order.unit
                self._remove_alive_order(order.xhash)
                self.orders.append(order)
                latest_orders[order.xhash] = order
                self.__dict__["_order_xhash_by_hash"][
                    order.hash
                ] = order.xhash
                if quantity_was_explicit:
                    self.__dict__["_explicit_quantity_hashes"].add(
                        order.hash
                    )
                if order.alive():
                    key = _order_key(order)
                    self.alive[key] = order
                    self.__dict__["_alive_keys_by_xhash"][
                        order.xhash
                    ] = key
                    self._apply_order_kpis(order, direction=1)
                self._refresh_best_px()
                self.unix = max(self.unix, order.unix)
                count += 1
            return count
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def add_executions(
        self,
        executions: Iterable[E],
        default: object = ...,
    ) -> int | object:
        """Append unique side-compatible execution events."""
        try:
            values = list(executions)
            if not all(
                isinstance(execution, Execution)
                for execution in values
            ):
                raise TypeError(
                    "executions must contain only Executions"
                )
            count = 0
            for execution in values:
                execution = _execution_for_side(execution, self.side)
                if not self._accepts(execution):
                    continue
                execution = self._complete_execution(execution)
                execution_hashes = self.__dict__[
                    "_execution_hashes"
                ]
                if execution.hash in execution_hashes:
                    continue
                self.executions.append(execution)
                execution_hashes.add(execution.hash)
                if execution.ccy is not None:
                    self.ccy = execution.ccy
                if execution.unit is not None:
                    self.unit = execution.unit
                if execution.px is not None:
                    self.last_px = execution.px
                    self.last_ccy = (
                        execution.ccy
                        or self.last_ccy
                        or self.ccy
                    )
                if execution.qty is not None:
                    self.last_unit = (
                        execution.unit
                        or self.last_unit
                        or self.unit
                    )
                self.unix = max(self.unix, execution.unix)
                for synthetic in self._execution_order_events(
                    execution,
                    execution.qty,
                ):
                    self.add_orders([synthetic])
                count += 1
            return count
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def _accepts(self, operation: Operation) -> bool:
        if self.side is Side.BUY:
            return operation.side in {Side.BUY, Side.BUY_SELL}
        if self.side is Side.SELL:
            return operation.side in {Side.SELL, Side.BUY_SELL}
        return True

    def _rebuild_kpis(self) -> None:
        latest_orders: dict[int, O] = {}
        order_xhash_by_hash: dict[int, int] = {}
        for order in self.orders:
            latest_orders[order.xhash] = order
            order_xhash_by_hash[order.hash] = order.xhash
            if order.ccy is not None:
                self.ccy = order.ccy
            if order.unit is not None:
                self.unit = order.unit
        self.__dict__["_latest_orders_by_xhash"] = latest_orders
        self.__dict__["_order_xhash_by_hash"] = order_xhash_by_hash
        self.__dict__["_previous_orders_by_xhash"] = {}
        self.alive = SortedDict(
            (_order_key(order), order)
            for order in latest_orders.values()
            if order.alive()
        )
        self.__dict__["_alive_keys_by_xhash"] = {
            order.xhash: key for key, order in self.alive.items()
        }
        self.qty = None
        self.__dict__["_quantity_count"] = 0
        self.__dict__["_priced_quantity"] = Decimal(0)
        self.__dict__["_notional"] = Decimal(0)
        for order in self.alive.values():
            self._apply_order_kpis(order, direction=1)
        self.__dict__["_execution_hashes"] = {
            execution.hash for execution in self.executions
        }
        for execution in reversed(self.executions):
            if execution.px is not None:
                self.last_px = execution.px
                self.last_ccy = (
                    execution.ccy
                    or self.last_ccy
                    or self.ccy
                )
                break
        for execution in reversed(self.executions):
            if execution.qty is not None and execution.unit is not None:
                self.last_unit = execution.unit
                break
        self.__dict__["_explicit_quantity_hashes"] = {
            order.hash for order in self.orders if order.qty is not None
        }
        self._refresh_best_px()

    def _apply_order_kpis(
        self,
        order: Order,
        *,
        direction: int,
    ) -> None:
        if direction not in {-1, 1}:
            raise ValueError("direction must be -1 or 1")
        if order.qty is not None:
            quantity_count = self.__dict__["_quantity_count"] + direction
            total_quantity = (self.qty or Decimal(0)) + (
                direction * order.qty
            )
            self.__dict__["_quantity_count"] = quantity_count
            self.qty = total_quantity if quantity_count else None
        if (
            order.px is not None
            and order.qty is not None
            and order.qty > 0
        ):
            self.__dict__["_priced_quantity"] += direction * order.qty
            self.__dict__["_notional"] += (
                direction * order.px * order.qty
            )

    def _refresh_best_px(self) -> None:
        best_order = next(iter(self.alive.values()), None)
        self.px = None if best_order is None else best_order.px
        if self.px is not None:
            self.last_best_px = self.px

    def _remove_alive_order(self, xhash: int) -> None:
        alive_keys = self.__dict__["_alive_keys_by_xhash"]
        previous_key = alive_keys.pop(xhash, None)
        if previous_key is None:
            return
        previous = self.alive.pop(previous_key)
        self._apply_order_kpis(previous, direction=-1)

    def _execution_order_events(
        self,
        execution: Execution,
        consumed_qty: Decimal | None,
    ) -> tuple[Order, ...]:
        if consumed_qty is not None and consumed_qty <= 0:
            return ()
        latest_orders = self.__dict__["_latest_orders_by_xhash"]
        order_xhash_by_hash = self.__dict__["_order_xhash_by_hash"]
        linked_xhashes = {
            linked
            if linked in latest_orders
            else order_xhash_by_hash.get(linked)
            for linked in execution.orders
        }
        matches = (
            latest_orders[xhash]
            for xhash in linked_xhashes
            if xhash is not None and xhash in latest_orders
        )
        events = []
        for order in matches:
            if not order.alive():
                continue
            if (
                order.unix == execution.unix
                and order.hash
                in self.__dict__["_explicit_quantity_hashes"]
            ):
                continue
            if execution.state is State.FILLED:
                remaining = Decimal(0)
            elif order.qty is None or consumed_qty is None:
                continue
            else:
                remaining = max(Decimal(0), order.qty - consumed_qty)
            state = (
                State.FILLED
                if remaining == 0
                else State.PARTIALLY_FILLED
            )
            synthetic = order.replace(
                hash=_synthetic_order_hash(order, execution),
                unix=execution.unix,
                runix=execution.runix,
                state=state,
                qty=remaining,
                execs={*order.execs, execution.hash},
            )
            if not isinstance(synthetic, Order):
                raise TypeError(
                    "synthetic execution event did not return an Order"
                )
            events.append(synthetic)
        return tuple(events)

    def _complete_execution(self, execution: E) -> E:
        """Fill sparse executions from their current Order transition."""
        if (
            execution.state is not State.FILLED
            and execution.px is not None
            and execution.qty is not None
            and execution.ccy is not None
            and execution.unit is not None
        ):
            return execution
        latest_orders = self.__dict__["_latest_orders_by_xhash"]
        previous_orders = self.__dict__["_previous_orders_by_xhash"]
        order_xhash_by_hash = self.__dict__["_order_xhash_by_hash"]
        linked_xhashes = {
            linked
            if linked in latest_orders or linked in previous_orders
            else order_xhash_by_hash.get(linked)
            for linked in execution.orders
        }
        price = execution.px
        quantity = execution.qty
        currency = execution.ccy
        unit = execution.unit
        for xhash in sorted(
            value for value in linked_xhashes if value is not None
        ):
            previous = previous_orders.get(xhash)
            current = latest_orders.get(xhash)
            sources = tuple(
                source
                for source in (previous, current)
                if source is not None
            )
            matched_price = next(
                (
                    source.px
                    for source in sources
                    if source.px is not None
                ),
                None,
            )
            if (
                matched_price is not None
                and (
                    price is None
                    or execution.state is State.FILLED
                )
            ):
                price = matched_price
            if currency is None:
                currency = next(
                    (
                        source.ccy
                        for source in sources
                        if source.ccy is not None
                    ),
                    None,
                )
            if unit is None:
                unit = next(
                    (
                        source.unit
                        for source in sources
                        if source.unit is not None
                    ),
                    None,
                )
            if quantity is None and previous is not None:
                if (
                    previous.qty is not None
                    and current is not None
                    and current.qty is not None
                ):
                    consumed = previous.qty - current.qty
                    if consumed > 0:
                        quantity = consumed
                if (
                    quantity is None
                    and execution.state is State.FILLED
                ):
                    quantity = previous.qty
            if (
                price is not None
                and quantity is not None
                and currency is not None
                and unit is not None
            ):
                break
        if price is not None and quantity is None:
            quantity = Decimal(1)
        currency = currency or self.last_ccy or self.ccy
        unit = unit or self.last_unit or self.unit
        if (
            price is execution.px
            and quantity is execution.qty
            and currency is execution.ccy
            and unit == execution.unit
        ):
            return execution
        completed = execution.replace(
            px=price,
            qty=quantity,
            ccy=currency,
            unit=unit,
        )
        if not isinstance(completed, Execution):
            raise TypeError(
                "execution completion did not return an Execution"
            )
        return completed  # type: ignore[return-value]


@dataclass(kw_only=True)
class Book(Operation, Generic[O, E]):
    """Composed book containing bid and ask sides."""

    bid: BookSide[O, E]
    ask: BookSide[O, E]

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.bid, BookSide):
            raise TypeError("bid must be a BookSide")
        if not isinstance(self.ask, BookSide):
            raise TypeError("ask must be a BookSide")

    def record_type(self) -> RecordType:
        return RecordType.BOOK

    def vwap(self) -> Decimal | None:
        """Return quantity-weighted price across both live sides."""
        orders = (
            *self.bid.alive.values(),
            *self.ask.alive.values(),
        )
        priced = [
            order
            for order in orders
            if order.px is not None
            and order.qty is not None
            and order.qty > Decimal(0)
        ]
        quantity = sum(
            (
                order.qty
                for order in priced
                if order.qty is not None
            ),
            Decimal(0),
        )
        if not quantity:
            return None
        return (
            sum(
                (
                    order.px * order.qty
                    for order in priced
                    if order.px is not None
                    and order.qty is not None
                ),
                Decimal(0),
            )
            / quantity
        )

    def last_exec_px(self) -> Decimal | None:
        """Return the mean of defined side-last Execution prices."""
        prices = [
            price
            for price in (self.bid.last_px, self.ask.last_px)
            if price is not None
        ]
        if not prices:
            return None
        return sum(prices, Decimal(0)) / Decimal(len(prices))

    def reference_px(self) -> Decimal | None:
        """Return a two-sided midpoint or the only known side price."""
        prices = [
            price
            for price in (
                self.bid.effective_best_px(),
                self.ask.effective_best_px(),
            )
            if price is not None
        ]
        if not prices:
            return None
        return sum(prices, Decimal(0)) / Decimal(len(prices))

    def spread(self) -> Decimal | None:
        """Return ask minus bid using current or last-known bests."""
        bid_px = self.bid.effective_best_px()
        ask_px = self.ask.effective_best_px()
        if bid_px is None or ask_px is None:
            return None
        return ask_px - bid_px

    def add_many(
        self,
        records: Iterable[Message | Order | Execution],
        default: object = ...,
    ) -> int | object:
        """Add supported records to their matching book sides."""
        try:
            values = list(records)
            if not all(
                isinstance(value, (Message, Order, Execution))
                for value in values
            ):
                raise TypeError(
                    "records must contain Messages, Orders, or Executions"
                )
            count = 0
            for value in values:
                if isinstance(value, Message):
                    count += self.add_messages([value])
                elif isinstance(value, Order):
                    count += self.add_orders([value])
                else:
                    count += self.add_executions([value])
            return count
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def add_messages(
        self,
        messages: Iterable[Message],
        default: object = ...,
    ) -> int | object:
        """Convert and route supported market Messages."""
        try:
            values = list(messages)
            if not all(isinstance(value, Message) for value in values):
                raise TypeError("messages must contain only Messages")
            count = 0
            for message in values:
                if message.record_type() is RecordType.ORDER:
                    order = Order.from_record(message)
                    if not isinstance(order, Order):
                        raise TypeError(
                            "Order conversion did not return an Order"
                        )
                    count += self.add_orders([order])
                elif message.record_type() is RecordType.EXECUTION:
                    execution = Execution.from_record(message)
                    if not isinstance(execution, Execution):
                        raise TypeError(
                            "Execution conversion did not return an Execution"
                        )
                    count += self.add_executions([execution])
            return count
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def add_orders(
        self,
        orders: Iterable[O],
        default: object = ...,
    ) -> int | object:
        """Route orders to bid, ask, or both sides."""
        try:
            values = list(orders)
            if not all(isinstance(order, Order) for order in values):
                raise TypeError("orders must contain only Orders")
            return sum(
                side.add_orders(values)
                for side in (self.bid, self.ask)
            )
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def add_executions(
        self,
        executions: Iterable[E],
        default: object = ...,
    ) -> int | object:
        """Route executions to bid, ask, or both sides."""
        try:
            values = list(executions)
            if not all(
                isinstance(execution, Execution)
                for execution in values
            ):
                raise TypeError(
                    "executions must contain only Executions"
                )
            split_values = [
                split
                for execution in values
                for split in _split_execution_sides(execution)
            ]
            return sum(
                side.add_executions(split_values)
                for side in (self.bid, self.ask)
            )
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default


def _order_key(order: Order) -> OrderKey:
    price = (
        Decimal("Infinity")
        if order.px is None
        else order.px
        if order.side is Side.SELL
        else -order.px
    )
    quantity = (
        Decimal("Infinity")
        if order.qty is None
        else -order.qty
    )
    return price, quantity, order.unix, order.hash


def _split_execution_sides(
    execution: E,
) -> tuple[E, ...]:
    if execution.side is not Side.BUY_SELL:
        return (execution,)
    return tuple(
        _execution_for_side(execution, side)
        for side in (Side.BUY, Side.SELL)
    )


def _execution_for_side(
    execution: E,
    side: Side | None,
) -> E:
    if execution.side is not Side.BUY_SELL or side not in {
        Side.BUY,
        Side.SELL,
    }:
        return execution
    side_hash = _side_hash(execution.hash, side)
    side_xhash = _side_hash(execution.xhash, side)
    split = execution.replace(
        hash=side_hash,
        xhash=side_xhash,
        side=side,
    )
    if not isinstance(split, Execution):
        raise TypeError("execution side split did not return an Execution")
    return split


def _side_hash(value: int, side: Side) -> int:
    return int_hash64(
        repr(("side", value, int(side))).encode("utf-8")
    )


def _synthetic_order_hash(
    order: Order,
    execution: Execution,
) -> int:
    return int_hash64(
        repr(
            (
                "order-execution",
                order.hash,
                execution.hash,
            )
        ).encode("utf-8")
    )


__all__ = [
    "Book",
    "BookSide",
    "E",
    "O",
    "OrderKey",
    "OrderLimit",
]
