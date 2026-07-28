"""Concrete referential records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, DecimalException
from typing import cast

from saga.enums import (
    Currency,
    RecordType,
    SecurityType,
    Side,
)
from typing_extensions import Self

from .base import (
    Message,
    Record,
    _fix_value,
    _lifecycle_xhash,
    _set_fix_error,
)


@dataclass(kw_only=True)
class Referential(Record):
    """Generic normalized reference-data record."""

    @classmethod
    def from_record(
        cls,
        record: Message,
        *,
        default: object = ...,
        **fields: object,
    ) -> Self | object:
        """Build a referential from one raw protocol message."""
        try:
            if not isinstance(record, Message):
                raise TypeError("record must be a Message")
            fix_tags = {
                tag: list(values)
                for tag, values in record.fix_tags.items()
            }
            fix_errors = dict(record.fix_errors or {})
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
            }
            parsed_values = cls._fix_values(fix_tags, fix_errors)
            record.fix_errors = fix_errors or None
            overrides = {
                name: value
                for name, value in fields.items()
                if value is not ...
            }
            values.update(parsed_values)
            values.update(overrides)
            result = cls(**values)
            if "xhash" not in overrides:
                result.xhash = _lifecycle_xhash(
                    result.record_type(),
                    record.fix_tags,
                    fallback_hash=record.hash,
                )
            return result
        except (
            DecimalException,
            OverflowError,
            TypeError,
            ValueError,
        ):
            if default is ...:
                raise
            return default

    @classmethod
    def _fix_values(
        cls,
        fix_tags: dict[int, list[str]],
        fix_errors: dict[int, str],
    ) -> dict[str, object]:
        return {}


@dataclass(kw_only=True)
class Account(Referential):
    """Trading-account record."""

    @classmethod
    def _fix_values(
        cls,
        fix_tags: dict[int, list[str]],
        fix_errors: dict[int, str],
    ) -> dict[str, object]:
        return {}

    def record_type(self) -> RecordType:
        return RecordType.ACCOUNT


@dataclass(kw_only=True)
class User(Referential):
    """Trading-user record."""

    @classmethod
    def _fix_values(
        cls,
        fix_tags: dict[int, list[str]],
        fix_errors: dict[int, str],
    ) -> dict[str, object]:
        return {}

    def record_type(self) -> RecordType:
        return RecordType.USER


@dataclass(kw_only=True)
class Security(Referential):
    """Economic-security record."""

    sectype: SecurityType = SecurityType.UNKNOWN
    issuer: str | None = None
    description: str | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        self.sectype = cast(
            SecurityType,
            SecurityType.from_(self.sectype),
        )
        for name in ("issuer", "description"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a str or None")

    @classmethod
    def _fix_values(
        cls,
        fix_tags: dict[int, list[str]],
        fix_errors: dict[int, str],
    ) -> dict[str, object]:
        symbol = _pop_fix_value(fix_tags, 55)
        destination = (
            _fix_value(fix_tags, 207)
            or _fix_value(fix_tags, 100)
        )
        return {
            "sectype": _sectype_from_fix_fields(
                _pop_fix_value(fix_tags, 167),
                symbol,
                destination,
                fix_errors,
            ),
            "issuer": _pop_fix_value(fix_tags, 106),
            "description": _pop_fix_value(fix_tags, 107),
        }

    def record_type(self) -> RecordType:
        return RecordType.SECURITY


@dataclass(kw_only=True)
class Maturity:
    """Nested effective interval for a time-bounded contract."""

    start_unix: int
    end_unix: int
    tz: str

    def __post_init__(self) -> None:
        for name in ("start_unix", "end_unix"):
            if type(getattr(self, name)) is not int:
                raise TypeError(f"{name} must be an int")
        if self.end_unix < self.start_unix:
            raise ValueError("end_unix must not precede start_unix")
        if not isinstance(self.tz, str):
            raise TypeError("tz must be a str")
        if not self.tz:
            raise ValueError("tz must not be empty")

@dataclass(kw_only=True)
class Instrument(Referential):
    """Tradable instrument, optionally composed from other instruments."""

    security: Security | None = None
    maturity: Maturity | None = None
    side: Side | None = None
    strike: Decimal | None = None
    ccy: Currency | None = None
    multiplier: Decimal | None = None
    legs: list[Instrument] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.security is not None and not isinstance(
            self.security,
            Security,
        ):
            raise TypeError("security must be a Security or None")
        if self.ccy is not None:
            self.ccy = cast(Currency, Currency.from_(self.ccy))
        if self.maturity is not None and not isinstance(
            self.maturity,
            Maturity,
        ):
            raise TypeError("maturity must be a Maturity or None")
        for name in ("strike", "multiplier"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, Decimal):
                raise TypeError(f"{name} must be a Decimal or None")
        if self.side is not None:
            self.side = cast(Side, Side.from_(self.side))
        if not isinstance(self.legs, list) or not all(
            isinstance(leg, Instrument) for leg in self.legs
        ):
            raise TypeError("legs must be a list of Instrument records")

    @classmethod
    def _fix_values(
        cls,
        fix_tags: dict[int, list[str]],
        fix_errors: dict[int, str],
    ) -> dict[str, object]:
        side_tag = 624 if 624 in fix_tags else 54
        side_code = _pop_fix_value(fix_tags, side_tag)
        if side_code is None:
            side_tag = 54
            side_code = _pop_fix_value(fix_tags, 54)
        return {
            "ccy": _currency_from_fix(
                _pop_fix_value(fix_tags, 15),
                fix_errors,
            ),
            "maturity": _maturity_from_fix(
                _pop_fix_value(fix_tags, 541),
                fix_errors,
            ),
            "strike": _pop_fix_decimal(
                fix_tags,
                202,
                fix_errors,
            ),
            "multiplier": _pop_fix_decimal(
                fix_tags,
                231,
                fix_errors,
            ),
            "side": _side_from_fix(
                side_code,
                side_tag,
                fix_errors,
            ),
        }

    def record_type(self) -> RecordType:
        return RecordType.INSTRUMENT


def _pop_fix_value(
    fix_tags: dict[int, list[str]],
    tag: int,
) -> str | None:
    values = fix_tags.pop(tag, None)
    return values[-1] if values else None


def _sectype_from_fix(value: str | None) -> SecurityType:
    if value is None:
        return SecurityType.UNKNOWN
    sectype = {
        "CASH": SecurityType.CASH,
        "CS": SecurityType.EQUITY,
        "ETF": SecurityType.ETF,
        "FOR": SecurityType.FORWARD,
        "FUT": SecurityType.FUTURE,
        "FXFWD": SecurityType.FORWARD,
        "MLEG": SecurityType.STRUCTURED,
        "OPT": SecurityType.OPTION,
        "REPO": SecurityType.REPO,
        "SWAP": SecurityType.SWAP,
    }.get(value)
    if sectype is not None:
        return sectype
    if value in {
        "AN",
        "BA",
        "BN",
        "BOX",
        "CD",
        "CL",
        "CORP",
        "CP",
        "CPP",
        "GOVT",
        "LQN",
        "MBS",
        "MUNI",
        "ONITE",
        "PN",
        "PZFJ",
        "RVRP",
        "SLQN",
        "TD",
        "TERM",
        "UST",
        "USTB",
        "VRDN",
        "YANK",
    }:
        return SecurityType.DEBT
    return SecurityType.UNKNOWN


def _sectype_from_fix_fields(
    value: str | None,
    symbol: str | None,
    destination: str | None,
    fix_errors: dict[int, str],
) -> SecurityType:
    sectype = _sectype_from_fix(value)
    if sectype is not SecurityType.UNKNOWN:
        return sectype
    if value is not None:
        _set_fix_error(
            fix_errors,
            167,
            ValueError(f"unsupported SecurityType: {value!r}"),
        )
    if symbol is None:
        return SecurityType.UNKNOWN
    if symbol in {"BTCUSD", "ETHUSD"} or destination == "BINANCE":
        return SecurityType.CRYPTO
    if symbol in {"EURUSD", "GBPUSD"} or destination == "FOREX":
        return SecurityType.CURRENCY
    if symbol in {"AAPL", "GOOG", "MSFT"}:
        return SecurityType.EQUITY
    return SecurityType.UNKNOWN


def _pop_fix_decimal(
    fix_tags: dict[int, list[str]],
    tag: int,
    fix_errors: dict[int, str],
) -> Decimal | None:
    value = _pop_fix_value(fix_tags, tag)
    if value is None:
        return None
    try:
        return Decimal(value)
    except DecimalException as error:
        _set_fix_error(fix_errors, tag, error)
        return None


def _maturity_from_fix(
    value: str | None,
    fix_errors: dict[int, str],
) -> Maturity | None:
    if value is None:
        return None
    try:
        instant = datetime.strptime(value, "%Y%m%d").replace(
            tzinfo=UTC
        )
    except ValueError as error:
        _set_fix_error(fix_errors, 541, error)
        return None
    unix = int(instant.timestamp()) * 1_000_000_000
    return Maturity(start_unix=unix, end_unix=unix, tz="UTC")


def _side_from_fix(
    value: str | None,
    tag: int,
    fix_errors: dict[int, str],
) -> Side | None:
    if value is None:
        return None
    side = {
        "1": Side.BUY,
        "2": Side.SELL,
        "5": Side.SELL,
        "6": Side.SELL,
        "7": Side.UNKNOWN,
        "8": Side.BUY_SELL,
    }.get(value)
    if side is None:
        _set_fix_error(
            fix_errors,
            tag,
            ValueError(f"unsupported Side: {value!r}"),
        )
    return side


def _currency_from_fix(
    value: str | None,
    fix_errors: dict[int, str],
) -> Currency | None:
    if value is None:
        return None
    currency = Currency.from_(value, default=None)
    if currency is None:
        _set_fix_error(
            fix_errors,
            15,
            ValueError(f"unsupported Currency: {value!r}"),
        )
    return cast(Currency | None, currency)


__all__ = [
    "Account",
    "Instrument",
    "Maturity",
    "Referential",
    "Security",
    "User",
]
