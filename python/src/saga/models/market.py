"""Concrete market-operation records."""

from __future__ import annotations

from dataclasses import dataclass, field, fields as dataclass_fields
from decimal import Decimal
from typing import cast

from saga.enums import (
    Currency,
    RecordType,
    Side,
    State,
    TimeInForce,
)
from typing_extensions import Self

from .base import (
    Message,
    Record,
    _fix_value,
    _lifecycle_xhash,
    int_hash64,
)


@dataclass(kw_only=True)
class Operation(Record):
    """Generic priced and quantified market operation."""

    sender_session_code: str | None = None
    target_session_code: str | None = None
    instrument_symbol: str | None = None
    account_symbol: str | None = None
    user_symbol: str | None = None
    side: Side | None = None
    tif: TimeInForce | None = None
    px: Decimal | None = None
    ccy: Currency | None = None
    qty: Decimal | None = None
    unit: str | None = None

    @classmethod
    def from_record(
        cls,
        record: Message,
        *,
        default: object = ...,
        **fields: object,
    ) -> Self | object:
        """Build an operation from one raw protocol message."""
        try:
            if not isinstance(record, Message):
                raise TypeError("record must be a Message")
            values: dict[str, object] = {
                "hash": record.hash,
                "xhash": record.xhash,
                "unix": record.unix,
                "cunix": record.cunix,
                "punix": record.punix,
                "eunix": record.eunix,
                "sunix": record.sunix,
                "runix": record.runix,
                "version": record.version,
                "state": record.state,
                "mic": record.mic,
                "symbol": record.symbol,
                "sender_session_code": record.sender_session_code,
                "target_session_code": record.target_session_code,
                "instrument_symbol": record.instrument_symbol,
                "account_symbol": record.account_symbol,
                "user_symbol": record.user_symbol,
                "side": record.side,
                "tif": record.tif,
                "px": record.px,
                "ccy": record.ccy,
                "qty": record.qty,
                "unit": record.unit,
            }
            values.update(cls._message_values(record))
            overrides = {
                name: value
                for name, value in fields.items()
                if value is not ...
            }
            values.update(overrides)
            result = cls(**values)
            if "xhash" not in overrides:
                result.xhash = _lifecycle_xhash(
                    result.record_type(),
                    record.fix_tags,
                    fallback_hash=record.hash,
                )
            return result
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def _message_values(
        cls,
        record: Message,
    ) -> dict[str, object]:
        return {}

    def __post_init__(self) -> None:
        super().__post_init__()
        for name in (
            "sender_session_code",
            "target_session_code",
            "instrument_symbol",
            "account_symbol",
            "user_symbol",
        ):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a str or None")
        if self.side is not None:
            self.side = cast(Side, Side.from_(self.side))
        if self.tif is not None:
            self.tif = cast(TimeInForce, TimeInForce.from_(self.tif))
        if self.px is not None and not isinstance(self.px, Decimal):
            raise TypeError("px must be a Decimal or None")
        if self.ccy is not None:
            self.ccy = cast(Currency, Currency.from_(self.ccy))
        if self.qty is not None and not isinstance(self.qty, Decimal):
            raise TypeError("qty must be a Decimal or None")
        if self.unit is not None and not isinstance(self.unit, str):
            raise TypeError("unit must be a str or None")

    def to_sort_by(
        self,
        default: object = ...,
    ) -> tuple[object, ...]:
        """Sort chronologically, then by side-aware price and quantity."""
        try:
            price = (
                Decimal("Infinity")
                if self.px is None
                else self.px
                if self.side is Side.SELL
                else -self.px
            )
            quantity = (
                Decimal("Infinity")
                if self.qty is None
                else -self.qty
            )
            return self.unix, price, quantity
        except (ArithmeticError, TypeError, ValueError):
            if default is ...:
                raise
            return default  # type: ignore[return-value]


@dataclass(kw_only=True)
class Order(Operation):
    """Order or quote record, including hidden displayed liquidity."""

    order_id: str | None = None
    client_id: str | None = None
    venue_id: str | None = None
    reject_reason: str | None = None
    indicative: bool = False
    hqty: Decimal | None = None
    execs: set[int] = field(default_factory=set)

    @classmethod
    def _message_values(
        cls,
        record: Message,
    ) -> dict[str, object]:
        values = super()._message_values(record)
        values["order_id"] = _fix_value(record.fix_tags, 37)
        values["client_id"] = (
            _fix_value(record.fix_tags, 11)
            or _fix_value(record.fix_tags, 526)
            or _fix_value(record.fix_tags, 41)
        )
        values["venue_id"] = (
            _fix_value(record.fix_tags, 198)
            or _fix_value(record.fix_tags, 37)
        )
        values["indicative"] = _fix_value(
            record.fix_tags,
            35,
        ) in {"R", "S"}
        return values

    def __post_init__(self) -> None:
        super().__post_init__()
        for name in (
            "order_id",
            "client_id",
            "venue_id",
            "reject_reason",
        ):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a str or None")
        if type(self.indicative) is not bool:
            raise TypeError("indicative must be a bool")
        if self.hqty is not None and not isinstance(self.hqty, Decimal):
            raise TypeError("hqty must be a Decimal or None")
        _validate_hash_set("execs", self.execs)
        if self.qty is None and self.state.is_end():
            self.qty = Decimal(0)
        if self.state is State.UNKNOWN and self.qty is not None:
            self.state = (
                State.CANCELLED
                if self.qty == Decimal(0)
                else State.CREATED
            )
        elif self.qty == Decimal(0) and not self.state.is_end():
            self.state = State.CANCELLED

    def record_type(self) -> RecordType:
        return RecordType.ORDER

    def alive(self) -> bool:
        """Return whether this order belongs in live market depth."""
        return not self.state.is_end()

    def _previous_changes(self, previous: Self) -> dict[str, object]:
        if self.hash == previous.hash:
            return {}
        changes = super()._previous_changes(previous)
        for name in (
            "sender_session_code",
            "target_session_code",
            "instrument_symbol",
            "account_symbol",
            "user_symbol",
            "order_id",
            "client_id",
            "venue_id",
            "tif",
            "px",
            "ccy",
            "qty",
            "unit",
        ):
            if (
                getattr(self, name) is None
                and getattr(previous, name) is not None
            ):
                changes[name] = getattr(previous, name)
        current_state = self.state
        effective_qty = (
            self.qty if self.qty is not None else previous.qty
        )
        if current_state is State.UNKNOWN and effective_qty is not None:
            current_state = (
                State.CANCELLED
                if effective_qty == Decimal(0)
                else State.CREATED
            )
        if (
            previous.state is State.CREATED
            and current_state is State.CREATED
        ):
            changes["state"] = State.ACTIVE
        elif current_state is not self.state:
            changes["state"] = current_state
        if previous.indicative and not self.indicative:
            changes["indicative"] = True
        if self.hqty is not None or previous.hqty is None:
            return changes
        hqty = previous.hqty
        if self.qty is not None and previous.qty is not None:
            qty_delta = self.qty - previous.qty
            hqty -= qty_delta
        changes["hqty"] = hqty
        return changes

    def to_execution(
        self,
        default: object = ...,
        **fields: object,
    ) -> Execution | object:
        """Create a linked execution with optional field overrides."""
        try:
            values: dict[str, object] = {}
            for execution_field in dataclass_fields(Execution):
                name = execution_field.name
                if hasattr(self, name):
                    value = getattr(self, name)
                    values[name] = (
                        value.copy()
                        if isinstance(value, (dict, list, set))
                        else value
                    )
            values.update(
                name_value
                for name_value in fields.items()
                if name_value[1] is not ...
            )
            order_hashes = values.get("orders", set())
            if not isinstance(order_hashes, set):
                raise TypeError("orders must be a set of ints")
            linked_orders = set(order_hashes)
            linked_orders.add(self.hash)
            values["orders"] = linked_orders
            return Execution(**values)
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default


@dataclass(kw_only=True)
class Execution(Operation):
    """Execution record."""

    orders: set[int] = field(default_factory=set)

    @classmethod
    def _message_values(
        cls,
        record: Message,
    ) -> dict[str, object]:
        values = super()._message_values(record)
        if any(
            _fix_value(record.fix_tags, tag) is not None
            for tag in (37, 41, 11)
        ):
            values["orders"] = {
                _lifecycle_xhash(
                    RecordType.ORDER,
                    record.fix_tags,
                    fallback_hash=record.hash,
                )
            }
        return values

    def __post_init__(self) -> None:
        super().__post_init__()
        _validate_hash_set("orders", self.orders)

    def record_type(self) -> RecordType:
        return RecordType.EXECUTION


@dataclass(kw_only=True)
class Trade(Operation):
    """Transaction-time group of executions for one instrument."""

    executions: list[Execution] = field(default_factory=list)

    @classmethod
    def from_executions(
        cls,
        executions: list[Execution],
        *,
        default: object = ...,
        **fields: object,
    ) -> Self | object:
        """Aggregate executions sharing an instrument and event Unix."""
        try:
            if not isinstance(executions, list) or not executions:
                raise ValueError("executions must be a non-empty list")
            if not all(
                isinstance(execution, Execution)
                for execution in executions
            ):
                raise TypeError("every execution must be an Execution")
            unix_values = {execution.unix for execution in executions}
            instruments = {
                execution.instrument_symbol
                for execution in executions
            }
            if len(unix_values) != 1:
                raise ValueError("trade executions must share unix")
            if len(instruments) != 1:
                raise ValueError(
                    "trade executions must share instrument_symbol"
                )
            unix = next(iter(unix_values))
            instrument = next(iter(instruments))
            ordered = sorted(executions, key=Execution.to_sort_by)
            hash_value = int_hash64(
                repr(
                    (
                        "trade",
                        instrument,
                        unix,
                        tuple(
                            sorted(execution.hash for execution in ordered)
                        ),
                    )
                ).encode("utf-8")
            )
            priced = [
                execution
                for execution in ordered
                if execution.px is not None
            ]
            weighted = [
                execution
                for execution in priced
                if execution.qty is not None
                and execution.qty > Decimal(0)
            ]
            if weighted:
                weight = sum(
                    (
                        execution.qty
                        for execution in weighted
                        if execution.qty is not None
                    ),
                    Decimal(0),
                )
                px = (
                    sum(
                        (
                            execution.px * execution.qty
                            for execution in weighted
                            if execution.px is not None
                            and execution.qty is not None
                        ),
                        Decimal(0),
                    )
                    / weight
                )
            elif priced:
                px = sum(
                    (
                        execution.px
                        for execution in priced
                        if execution.px is not None
                    ),
                    Decimal(0),
                ) / Decimal(len(priced))
            else:
                px = None
            qty_values = [
                execution.qty
                for execution in ordered
                if execution.qty is not None
            ]
            qty = (
                sum(qty_values, Decimal(0))
                if qty_values
                else None
            )
            sides = {
                execution.side
                for execution in ordered
                if execution.side in {Side.BUY, Side.SELL}
            }
            side = (
                next(iter(sides))
                if len(sides) == 1
                else Side.BUY_SELL
            )
            first = ordered[0]
            values: dict[str, object] = {
                "hash": hash_value,
                "xhash": hash_value,
                "unix": unix,
                "cunix": min(
                    (
                        execution.cunix
                        if execution.cunix is not None
                        else execution.unix
                        for execution in ordered
                    )
                ),
                "runix": max(
                    execution.runix for execution in ordered
                ),
                "state": State.FILLED,
                "mic": first.mic,
                "symbol": instrument or first.symbol,
                "sender_session_code": _coherent_value(
                    ordered,
                    "sender_session_code",
                ),
                "target_session_code": _coherent_value(
                    ordered,
                    "target_session_code",
                ),
                "instrument_symbol": instrument,
                "account_symbol": _coherent_value(
                    ordered,
                    "account_symbol",
                ),
                "user_symbol": _coherent_value(
                    ordered,
                    "user_symbol",
                ),
                "side": side,
                "px": px,
                "ccy": _coherent_value(ordered, "ccy"),
                "qty": qty,
                "unit": _coherent_value(ordered, "unit"),
                "executions": ordered,
            }
            values.update(
                (name, value)
                for name, value in fields.items()
                if value is not ...
            )
            return cls(**values)
        except (ArithmeticError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.executions, list):
            raise TypeError("executions must be a list")
        if not all(
            isinstance(execution, Execution)
            for execution in self.executions
        ):
            raise TypeError("every trade execution must be an Execution")

    def record_type(self) -> RecordType:
        return RecordType.TRADE

    def buy_executions(self) -> list[Execution]:
        return [
            execution
            for execution in self.executions
            if execution.side is Side.BUY
        ]

    def sell_executions(self) -> list[Execution]:
        return [
            execution
            for execution in self.executions
            if execution.side is Side.SELL
        ]


def _coherent_value(
    executions: list[Execution],
    name: str,
) -> object | None:
    values = {
        getattr(execution, name)
        for execution in executions
        if getattr(execution, name) is not None
    }
    return next(iter(values)) if len(values) == 1 else None


def _validate_hash_set(name: str, values: set[int]) -> None:
    if not isinstance(values, set):
        raise TypeError(f"{name} must be a set of ints")
    for value in values:
        if type(value) is not int:
            raise TypeError(f"every {name} value must be an int")
        if not -(2**63) <= value < 2**63:
            raise ValueError(
                f"every {name} value must fit in a signed 64-bit integer"
            )


__all__ = ["Execution", "Operation", "Order", "Trade"]
