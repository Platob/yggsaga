"""Base models and traits for time-oriented records."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import (
    dataclass,
    field,
    fields as dataclass_fields,
    replace as dataclass_replace,
)
from datetime import UTC, datetime
from decimal import Decimal, DecimalException
from typing import Any, cast

import xxhash
from typing_extensions import Self

from saga.enums import (
    Currency,
    MIC,
    RecordType,
    Side,
    State,
    TimeInForce,
)

__all__ = [
    "Message",
    "Record",
    "Serializable",
    "Sortable",
    "int_hash64",
]


def int_hash64(value: bytes) -> int:
    """Return a signed XXH3 64-bit integer hash."""
    if not isinstance(value, bytes):
        raise TypeError("a hash value must be bytes")
    return int.from_bytes(
        xxhash.xxh3_64_digest(value),
        byteorder="big",
        signed=True,
    )


class Serializable(ABC):
    """Trait for values that have a deterministic byte representation."""

    __slots__ = ()

    @abstractmethod
    def to_bytes(self, default: object = ...) -> bytes:
        """Serialize this value to bytes."""
        raise NotImplementedError

    def __bytes__(self) -> bytes:
        return self.to_bytes()


class Sortable(ABC):
    """Trait for values that expose a deterministic sorting key."""

    __slots__ = ()

    @abstractmethod
    def to_sort_by(self, default: object = ...) -> Any:
        """Return the value used to order instances."""
        raise NotImplementedError

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Sortable):
            return NotImplemented
        return self.to_sort_by() < other.to_sort_by()


@dataclass(kw_only=True)
class Record(Serializable, Sortable):
    """Common validated dataclass for every recorded fact."""

    hash: int
    xhash: int
    unix: int
    cunix: int | None = None
    punix: int | None = None
    eunix: int | None = None
    sunix: int | None = None
    runix: int
    version: int = 0
    state: State = State.UNKNOWN
    mic: MIC = MIC.UNKNOWN
    symbol: str = ""

    def __post_init__(self) -> None:
        for name in ("hash", "xhash"):
            value = getattr(self, name)
            if type(value) is not int:
                raise TypeError(f"{name} must be an int")
            if not -(2**63) <= value < 2**63:
                raise ValueError(f"{name} must fit in a signed 64-bit integer")
        for name in ("unix", "runix"):
            if type(getattr(self, name)) is not int:
                raise TypeError(f"{name} must be an int")
        for name in ("cunix", "punix", "eunix", "sunix"):
            value = getattr(self, name)
            if value is not None and type(value) is not int:
                raise TypeError(f"{name} must be an int or None")
        if type(self.version) is not int:
            raise TypeError("version must be an int")
        if self.version < 0:
            raise ValueError("version must not be negative")
        self.state = cast(State, State.from_(self.state))
        self.mic = cast(MIC, MIC.from_(self.mic))
        if not isinstance(self.symbol, str):
            raise TypeError("symbol must be a str")

    @classmethod
    def from_bytes(
        cls,
        value: bytes,
        *,
        unix: int,
        runix: int,
        xhash: int | None = None,
        default: object = ...,
        **fields: object,
    ) -> Self | object:
        """Parse a raw FIX message from bytes."""
        try:
            if not isinstance(value, bytes):
                raise TypeError("value must be bytes")
            raw = value.rstrip(b"\r\n")
            return cls._from_fix_text(
                raw.decode("utf-8"),
                raw=raw,
                unix=unix,
                runix=runix,
                xhash=xhash,
                fields=fields,
            )
        except (TypeError, UnicodeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def from_fix_line(
        cls,
        line: str | bytes,
        *,
        unix: int,
        runix: int,
        xhash: int | None = None,
        default: object = ...,
        **fields: object,
    ) -> Self | object:
        """Parse a raw FIX message without a capture-log prefix."""
        try:
            raw, text = _line_bytes_and_text(line)
            return cls._from_fix_text(
                text,
                raw=raw,
                unix=unix,
                runix=runix,
                xhash=xhash,
                fields=fields,
            )
        except (TypeError, UnicodeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def from_fix_log_line(
        cls,
        line: str | bytes,
        *,
        unix: int | None = None,
        runix: int | None = None,
        xhash: int | None = None,
        default: object = ...,
        **fields: object,
    ) -> Self | object:
        """Parse one captured FIX log message."""
        try:
            raw, text = _line_bytes_and_text(line)
            payload, logged_unix = _parse_fix_log_envelope(text)
            fix_tags = _parse_fix_tags(payload)
            fix_errors: dict[int, str] = {}
            official_unix = _fix_timestamp_from_tags(
                fix_tags,
                fix_errors,
                60,
            )
            return cls._from_parsed_tags(
                fix_tags,
                raw=raw,
                unix=(
                    logged_unix
                    if unix is None and official_unix is None
                    else official_unix if unix is None else unix
                ),
                runix=logged_unix if runix is None else runix,
                xhash=xhash,
                fix_errors=fix_errors,
                fields=fields,
            )
        except (
            OverflowError,
            TypeError,
            UnicodeError,
            ValueError,
        ):
            if default is ...:
                raise
            return default

    @classmethod
    def _from_fix_text(
        cls,
        text: str,
        *,
        raw: bytes,
        unix: int,
        runix: int,
        xhash: int | None,
        fields: dict[str, object],
    ) -> Self:
        return cls._from_parsed_tags(
            _parse_fix_tags(text),
            raw=raw,
            unix=unix,
            runix=runix,
            xhash=xhash,
            fix_errors=None,
            fields=fields,
        )

    @classmethod
    def _from_parsed_tags(
        cls,
        fix_tags: dict[int, list[str]],
        *,
        raw: bytes,
        unix: int,
        runix: int,
        xhash: int | None,
        fix_errors: dict[int, str] | None,
        fields: dict[str, object],
    ) -> Self:
        hash_value = int_hash64(raw)
        parsed_errors = dict(fix_errors or {})
        values = _structured_fix_values(
            fix_tags,
            parsed_errors,
        )
        overrides = {
            name: value
            for name, value in fields.items()
            if value is not ...
        }
        override_errors = overrides.pop("fix_errors", None)
        if override_errors is not None:
            _validate_fix_errors(override_errors)
            parsed_errors.update(cast(dict[int, str], override_errors))
        values.update(overrides)
        values.setdefault("cunix", unix)
        values["byte_size"] = len(raw)
        values["fix_errors"] = parsed_errors or None
        record_type = _record_type_from_fix_msg_type(
            _fix_value(fix_tags, 35),
            fix_tags,
        )
        return cls(
            hash=hash_value,
            xhash=(
                _lifecycle_xhash(
                    record_type,
                    fix_tags,
                    fallback_hash=hash_value,
                )
                if xhash is None
                else xhash
            ),
            unix=unix,
            runix=runix,
            fix_tags=fix_tags,
            **values,
        )

    @classmethod
    def from_(
        cls,
        value: object,
        *,
        unix: int = ...,  # type: ignore[assignment]
        runix: int = ...,  # type: ignore[assignment]
        default: object = ...,
        **fields: object,
    ) -> Self | object:
        """Dispatch supported raw message representations."""
        if isinstance(value, cls):
            return value
        if isinstance(value, bytes):
            if unix is ... or runix is ...:
                if default is ...:
                    raise TypeError(
                        "unix and runix must be supplied for raw bytes"
                    )
                return default
            return cls.from_bytes(
                value,
                unix=unix,
                runix=runix,
                default=default,
                **fields,
            )
        if default is ...:
            raise TypeError(
                f"cannot parse {cls.__name__} from "
                f"{type(value).__name__}; "
                f"expected {cls.__name__} or bytes"
            )
        return default

    def replace(
        self,
        default: object = ...,
        **changes: object,
    ) -> Self | object:
        """Return a validated copy for explicit field changes."""
        try:
            replacements = {
                name: value
                for name, value in changes.items()
                if value is not ...
            }
            if not replacements:
                return self
            if "version" in replacements:
                raise ValueError("version is managed incrementally")
            return dataclass_replace(self, **replacements)
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    def inplace(
        self,
        default: object = ...,
        **changes: object,
    ) -> Self | object:
        """Apply validated non-ellipsis changes to this instance."""
        try:
            replacement = self.replace(**changes)
            if replacement is self:
                return self
            if not isinstance(replacement, type(self)):
                raise TypeError("replacement changed the record type")
            for model_field in dataclass_fields(self):
                setattr(
                    self,
                    model_field.name,
                    getattr(replacement, model_field.name),
                )
            return self
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def merge_with(
        self,
        other: Self,
        inplace: bool = False,
        default: object = ...,
    ) -> Self | object:
        """Complete null fields, returning None when nothing changes."""
        try:
            if type(other) is not type(self):
                raise TypeError(
                    "other must have the same record type as self"
                )
            if type(inplace) is not bool:
                raise TypeError("inplace must be a bool")
            completions: dict[str, object] = {}
            for model_field in dataclass_fields(self):
                current_value = getattr(self, model_field.name)
                other_value = getattr(other, model_field.name)
                if model_field.name == "unix":
                    merged_unix = min(self.unix, other.unix)
                    if merged_unix != self.unix:
                        completions["unix"] = merged_unix
                    continue
                if model_field.name == "state":
                    merged_state = self.state.merge_with(other.state)
                    if merged_state is not self.state:
                        completions["state"] = merged_state
                    continue
                if model_field.name == "mic":
                    merged_mic = self.mic.merge_with(other.mic)
                    if merged_mic is not self.mic:
                        completions["mic"] = merged_mic
                    continue
                if current_value is None and other_value is not None:
                    completions[model_field.name] = (
                        other_value.copy()
                        if isinstance(other_value, (dict, list, set))
                        else other_value
                    )
            if not completions:
                return None
            if inplace:
                return self.inplace(**completions)
            return self.replace(**completions)
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def with_previous(
        self,
        previous: Self,
        inplace: bool = False,
        default: object = ...,
    ) -> Self | object:
        """Link a previous version, returning None when already linked."""
        try:
            if type(previous) is not type(self):
                raise TypeError(
                    "previous must have the same record type as self"
                )
            if type(inplace) is not bool:
                raise TypeError("inplace must be a bool")
            changes = self._previous_changes(previous)
            if not changes:
                return None
            replacement = dataclass_replace(self, **changes)
            if not inplace:
                return replacement
            for model_field in dataclass_fields(self):
                setattr(
                    self,
                    model_field.name,
                    getattr(replacement, model_field.name),
                )
            return self
        except (AttributeError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def to_snapshot(
        self,
        unix: int,
        default: object = ...,
    ) -> Self | object:
        """Return this record observed at a distinct snapshot time."""
        try:
            if type(unix) is not int:
                raise TypeError("snapshot unix must be an int")
            if unix == self.unix:
                return None
            return dataclass_replace(
                self,
                unix=unix,
                sunix=self.unix,
            )
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    def _previous_changes(self, previous: Self) -> dict[str, object]:
        if self.hash == previous.hash:
            return {}
        candidates: dict[str, object] = {
            "xhash": previous.xhash,
            "punix": previous.unix,
            "version": previous.version + 1,
        }
        if self.cunix is None:
            candidates["cunix"] = (
                previous.cunix
                if previous.cunix is not None
                else previous.unix
            )
        return {
            name: value
            for name, value in candidates.items()
            if getattr(self, name) != value
        }

    def to_bytes(self, default: object = ...) -> bytes:
        return _serialize_record_fields(self)

    def record_type(self) -> RecordType:
        """Return this record's normalized type."""
        return RecordType.UNKNOWN

    def to_sort_by(self, default: object = ...) -> tuple[object, ...]:
        """Sort by time, type, state, price, and quantity."""
        try:
            key: tuple[object, ...] = (
                self.unix,
                self.record_type(),
                self.state,
            )
            price = getattr(self, "px", None)
            quantity = getattr(self, "qty", None)
            if price is not None:
                side = getattr(self, "side", None)
                price = -price if side is Side.BUY else price
                key += (price,)
            if quantity is not None:
                key += (-quantity,)
            return key
        except (ArithmeticError, TypeError, ValueError):
            if default is ...:
                raise
            return default  # type: ignore[return-value]


@dataclass(kw_only=True)
class Message(Record):
    """Raw protocol message retaining source fields and parse errors."""

    rtype: RecordType = RecordType.UNKNOWN
    fix_version: str | None = None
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
    byte_size: int = 0
    fix_errors: dict[int, str] | None = None
    fix_tags: dict[int, list[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__post_init__()
        self.rtype = cast(RecordType, RecordType.from_(self.rtype))
        _validate_fix_errors(self.fix_errors)
        _validate_fix_tags(self.fix_tags)
        fix_errors = dict(self.fix_errors or {})
        structured_values = _structured_fix_values(
            self.fix_tags,
            fix_errors,
        )
        self.fix_errors = fix_errors or None
        if self.rtype is RecordType.UNKNOWN:
            self.rtype = cast(RecordType, structured_values["rtype"])
        if self.fix_version is None:
            self.fix_version = cast(
                str | None,
                structured_values["fix_version"],
            )
        if self.state is State.UNKNOWN:
            self.state = cast(State, structured_values["state"])
        if self.mic is MIC.UNKNOWN:
            self.mic = cast(MIC, structured_values["mic"])
        if not self.symbol:
            self.symbol = cast(str, structured_values["symbol"])
        if self.sunix is None and "sunix" in structured_values:
            self.sunix = cast(int, structured_values["sunix"])
        for name in (
            "fix_version",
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
        ):
            if getattr(self, name) is None and name in structured_values:
                setattr(self, name, structured_values[name])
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
        if type(self.byte_size) is not int:
            raise TypeError("byte_size must be an int")
        if self.byte_size < 0:
            raise ValueError("byte_size must not be negative")

    def record_type(self) -> RecordType:
        """Return the persisted normalized record type."""
        return self.rtype

    def to_sort_by(
        self,
        default: object = ...,
    ) -> tuple[object, ...]:
        """Sort by time, record role, side-aware price, and quantity."""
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
            return self.unix, self.rtype, price, quantity
        except (ArithmeticError, TypeError, ValueError):
            if default is ...:
                raise
            return default  # type: ignore[return-value]


def _serialize_record_fields(record: Record) -> bytes:
    values: list[object] = []
    for model_field in dataclass_fields(record):
        if model_field.name in {"hash", "xhash"}:
            continue
        value = getattr(record, model_field.name)
        if model_field.name == "fix_errors" and value is not None:
            value = tuple(sorted(value.items()))
        if model_field.name == "fix_tags":
            value = tuple(
                (tag, tuple(tag_values))
                for tag, tag_values in sorted(value.items())
            )
        values.append(value)
    return repr(tuple(values)).encode("utf-8")


def _line_bytes_and_text(line: str | bytes) -> tuple[bytes, str]:
    if isinstance(line, bytes):
        raw = line.rstrip(b"\r\n")
        return raw, raw.decode("utf-8")
    if isinstance(line, str):
        text = line.rstrip("\r\n")
        return text.encode("utf-8"), text
    raise TypeError("a FIX line must be str or bytes")


def _parse_fix_log_envelope(line: str) -> tuple[str, int]:
    if not line:
        raise ValueError("a FIX log line must not be empty")
    prefix, separator, payload = line.partition(" : ")
    if not separator:
        raise ValueError("a FIX log line must contain a ' : ' separator")
    timestamp_code, separator, source = prefix.partition(" [")
    if not separator:
        raise ValueError("a FIX log line must contain a source section")
    _, separator, _ = source.partition("]")
    if not separator:
        raise ValueError("a FIX log source section must end with ']'")
    return (
        payload,
        _timestamp_unix(timestamp_code, ("%Y-%m-%d %H:%M:%S.%f",)),
    )


def _parse_fix_tags(payload: str) -> dict[int, list[str]]:
    if not payload:
        raise ValueError("a FIX payload must not be empty")
    fix_tags: dict[int, list[str]] = {}
    for item in payload.split("|"):
        if not item:
            continue
        tag_code, separator, value = item.partition("=")
        if not separator:
            raise ValueError(f"invalid FIX field: {item!r}")
        try:
            tag = int(tag_code)
        except ValueError as error:
            raise ValueError(f"invalid FIX tag: {tag_code!r}") from error
        fix_tags.setdefault(tag, []).append(value)
    _validate_fix_tags(fix_tags)
    return fix_tags


def _validate_fix_tags(fix_tags: dict[int, list[str]]) -> None:
    if not isinstance(fix_tags, dict):
        raise TypeError("fix_tags must be a dict")
    if not all(
        type(tag) is int
        and isinstance(values, list)
        and all(isinstance(value, str) for value in values)
        for tag, values in fix_tags.items()
    ):
        raise TypeError(
            "fix_tags must map integer tags to lists of strings"
        )


def _validate_fix_errors(
    fix_errors: dict[int, str] | None,
) -> None:
    if fix_errors is None:
        return
    if not isinstance(fix_errors, dict):
        raise TypeError("fix_errors must be a dict or None")
    if not all(
        type(tag) is int and isinstance(error, str)
        for tag, error in fix_errors.items()
    ):
        raise TypeError(
            "fix_errors must map integer tags to strings"
        )


def _fix_timestamp_unix(value: str | None) -> int | None:
    if value is None:
        return None
    return _timestamp_unix(
        value,
        (
            "%Y%m%d-%H:%M:%S.%f",
            "%Y-%m-%d-%H:%M:%S.%f",
            "%Y%m%d-%H:%M:%S",
            "%Y-%m-%d-%H:%M:%S",
        ),
    )


def _timestamp_unix(
    value: str,
    formats: tuple[str, ...],
) -> int:
    for format_code in formats:
        try:
            instant = datetime.strptime(value, format_code).replace(
                tzinfo=UTC
            )
            return (
                int(instant.timestamp()) * 1_000_000_000
                + instant.microsecond * 1_000
            )
        except ValueError:
            continue
    raise ValueError(f"unsupported FIX timestamp: {value!r}")


def _mic_from_fix(
    value: str | None,
    fix_errors: dict[int, str],
    tag: int,
    fix_tags: dict[int, list[str]],
) -> MIC:
    if value is None and _is_currency_related_fix(fix_tags):
        return MIC.XXXX
    if value is None:
        return MIC.UNKNOWN
    normalized_value = value.strip().upper()
    normalized_code = {
        "CME": "XCME",
        "NASDAQ": "XNAS",
        "NYSE": "XNYS",
        "BINANCE": "BNCX",
        "FOREX": "XXXX",
        "FX": "XXXX",
        "OTC": "XXXX",
        "OTCFX": "XXXX",
        "OTC-FX": "XXXX",
        "SPOTFX": "XXXX",
        "SPOT-FX": "XXXX",
        "CURRENCY": "XXXX",
    }.get(normalized_value, normalized_value)
    mic = cast(
        MIC,
        MIC.from_(normalized_code, default=MIC.UNKNOWN),
    )
    if mic is MIC.UNKNOWN and normalized_code != "UNKN":
        _set_fix_error(
            fix_errors,
            tag,
            ValueError(f"unsupported MIC: {value!r}"),
        )
    return mic


def _is_currency_related_fix(
    fix_tags: dict[int, list[str]],
) -> bool:
    """Return whether generic FIX venue data describes a currency market."""
    destination = (
        _first_fix_value(fix_tags, 207, 100) or ""
    ).strip().upper()
    if destination in {
        "FOREX",
        "FX",
        "OTC",
        "OTCFX",
        "OTC-FX",
        "SPOTFX",
        "SPOT-FX",
        "CURRENCY",
        "XXXX",
    }:
        return True
    security_type = (_fix_value(fix_tags, 167) or "").strip().upper()
    if security_type in {
        "FOR",
        "FXFWD",
        "FXSPOT",
        "FXSWAP",
        "FXNDF",
    }:
        return True
    symbol = (_fix_value(fix_tags, 55) or "").upper()
    compact_symbol = "".join(
        character
        for character in symbol
        if character.isascii() and character.isalpha()
    )
    if len(compact_symbol) != 6:
        return False
    base = Currency.from_(compact_symbol[:3], default=None)
    quote = Currency.from_(compact_symbol[3:], default=None)
    return isinstance(base, Currency) and isinstance(quote, Currency)


def _structured_fix_values(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
) -> dict[str, object]:
    msg_type = _fix_value(fix_tags, 35)
    sender_session_code = _fix_value(fix_tags, 49)
    if sender_session_code == "ABC":
        _set_fix_error(
            fix_errors,
            49,
            ValueError(
                "reserved demo SenderCompID placeholder: 'ABC'"
            ),
        )
    mic_tag = 207 if _fix_value(fix_tags, 207) is not None else 100
    record_type = _record_type_from_fix_msg_type(
        msg_type,
        fix_tags,
    )
    if msg_type is not None and record_type is RecordType.UNKNOWN:
        _set_fix_error(
            fix_errors,
            35,
            ValueError(f"unsupported FIX MsgType: {msg_type!r}"),
        )
    state = _state_from_fix(
        _fix_value(fix_tags, 39),
        fix_errors,
    )
    values: dict[str, object] = {
        "rtype": record_type,
        "fix_version": _fix_version_from_tags(
            fix_tags,
            fix_errors,
        ),
        "sender_session_code": sender_session_code,
        "target_session_code": _fix_value(fix_tags, 56),
        "symbol": _first_fix_value(fix_tags, 55) or "",
        "state": state,
        "mic": _mic_from_fix(
            _fix_value(fix_tags, 207)
            or _fix_value(fix_tags, 100),
            fix_errors,
            mic_tag,
            fix_tags,
        ),
    }
    creation_unix = _fix_timestamp_from_tags(
        fix_tags,
        fix_errors,
        52,
    )
    if creation_unix is not None:
        values["cunix"] = creation_unix
    if msg_type == "W":
        snapshot_unix = _fix_timestamp_from_tags(
            fix_tags,
            fix_errors,
            60,
            52,
        )
        if snapshot_unix is not None:
            values["sunix"] = snapshot_unix
    operation_values = _operation_fix_values(
        fix_tags,
        fix_errors,
    )
    operation_values["qty"] = _quantity_with_price_default(
        record_type=record_type,
        state=state,
        px=cast(Decimal | None, operation_values["px"]),
        qty=cast(Decimal | None, operation_values["qty"]),
    )
    values.update(operation_values)
    return values


def _operation_fix_values(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
) -> dict[str, object]:
    record_type = _record_type_from_fix_msg_type(
        _fix_value(fix_tags, 35),
        fix_tags,
    )
    side = _side_from_fix(fix_tags, fix_errors)
    px, qty = _price_and_quantity_from_fix(
        fix_tags,
        fix_errors,
        record_type=record_type,
        side=side,
    )
    values: dict[str, object] = {
        "instrument_symbol": _first_fix_value(fix_tags, 48, 55),
        "account_symbol": _first_fix_value(fix_tags, 1, 109, 115),
        "user_symbol": _first_fix_value(fix_tags, 448, 553, 50, 57),
        "side": side,
        "tif": _time_in_force_from_fix(fix_tags, fix_errors),
        "px": px,
        "ccy": _currency_from_fix(fix_tags, fix_errors),
        "qty": qty,
        "unit": _quantity_unit_from_fix(fix_tags),
    }
    return values


def _quantity_unit_from_fix(
    fix_tags: dict[int, list[str]],
) -> str | None:
    """Return explicit or instrument-coherent quantity units."""
    explicit = _fix_value(fix_tags, 996)
    if explicit:
        return explicit
    symbol = (_fix_value(fix_tags, 55) or "").strip().upper()
    letters = "".join(
        character
        for character in symbol
        if character.isascii() and character.isalpha()
    )
    if len(letters) == 6:
        quote = Currency.from_(letters[3:], default=None)
        if isinstance(quote, Currency):
            return letters[:3]
    security_type = (_fix_value(fix_tags, 167) or "").strip().upper()
    if security_type in {"FUT", "FUTURE", "OPT", "OOF"}:
        return "CONTRACT"
    if security_type in {"CS", "EQTY", "EQUITY"}:
        return "SHARE"
    if symbol and _fix_value(fix_tags, 15):
        return "SHARE"
    return None


def _price_and_quantity_from_fix(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
    *,
    record_type: RecordType,
    side: Side | None,
) -> tuple[Decimal | None, Decimal | None]:
    """Return semantically ordered TT FIX price and quantity values."""
    fill_px, fill_qty = _weighted_fix_group(
        fix_tags,
        fix_errors,
        price_tag=1364,
        quantity_tag=1365,
    )
    leg_px, leg_qty = _weighted_fix_group(
        fix_tags,
        fix_errors,
        price_tag=637,
        quantity_tag=687,
    )
    if record_type is RecordType.EXECUTION:
        px = _decimal_from_fix_tags(fix_tags, fix_errors, 31)
        if px is None:
            px = fill_px
        if px is None:
            px = leg_px
        if px is None:
            px = _decimal_from_fix_tags(
                fix_tags,
                fix_errors,
                669,
                16568,
            )
        if px is None:
            px = _positive_decimal_from_fix_tags(
                fix_tags,
                fix_errors,
                6,
            )
        if px is None:
            px = _decimal_from_fix_tags(
                fix_tags,
                fix_errors,
                44,
                99,
            )

        qty = _decimal_from_fix_tags(fix_tags, fix_errors, 32)
        if qty is None:
            qty = fill_qty
        if qty is None:
            qty = leg_qty
        return px, qty

    if record_type is RecordType.BOOK:
        return (
            _decimal_from_fix_tags(
                fix_tags,
                fix_errors,
                270,
                44,
                31,
            ),
            _decimal_from_fix_tags(
                fix_tags,
                fix_errors,
                271,
                151,
                38,
            ),
        )

    quote_price_tags: tuple[int, ...] = ()
    quote_quantity_tags: tuple[int, ...] = ()
    if side is Side.BUY:
        quote_price_tags = (132,)
        quote_quantity_tags = (134,)
    elif side is Side.SELL:
        quote_price_tags = (133,)
        quote_quantity_tags = (135,)

    px = _decimal_from_fix_tags(
        fix_tags,
        fix_errors,
        44,
        *quote_price_tags,
        99,
    )
    if px is None:
        px = _positive_decimal_from_fix_tags(
            fix_tags,
            fix_errors,
            6,
        )
    qty = _decimal_from_fix_tags(
        fix_tags,
        fix_errors,
        151,
    )
    if qty is None:
        qty = _decimal_from_fix_tags(
            fix_tags,
            fix_errors,
            *quote_quantity_tags,
            1138,
            1088,
        )
    if qty is None:
        qty = _remaining_quantity_from_fix(
            fix_tags,
            fix_errors,
        )
    if qty is None:
        qty = _decimal_from_fix_tags(
            fix_tags,
            fix_errors,
            38,
        )
    return px, qty


def _quantity_with_price_default(
    *,
    record_type: RecordType,
    state: State,
    px: Decimal | None,
    qty: Decimal | None,
) -> Decimal | None:
    """Normalize sparse priced order and execution quantities."""
    if qty is not None:
        return qty
    if record_type is RecordType.ORDER and state.is_end():
        return Decimal(0)
    if px is None:
        return qty
    if record_type is RecordType.EXECUTION:
        return Decimal(1)
    if record_type is RecordType.ORDER:
        return Decimal(1)
    return qty


def _remaining_quantity_from_fix(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
) -> Decimal | None:
    """Return explicit or safely derived remaining working quantity."""
    leaves_qty = _decimal_from_fix_tags(
        fix_tags,
        fix_errors,
        151,
    )
    if leaves_qty is not None:
        return leaves_qty
    if (
        _fix_value(fix_tags, 38) is None
        or _fix_value(fix_tags, 14) is None
    ):
        return None
    order_qty = _decimal_from_fix_tags(
        fix_tags,
        fix_errors,
        38,
    )
    cumulative_qty = _decimal_from_fix_tags(
        fix_tags,
        fix_errors,
        14,
    )
    if order_qty is None or cumulative_qty is None:
        return None
    return max(Decimal(0), order_qty - cumulative_qty)


def _first_fix_value(
    fix_tags: dict[int, list[str]],
    *tags: int,
) -> str | None:
    for tag in tags:
        value = _fix_value(fix_tags, tag)
        if value:
            return value
    return None


def _side_from_fix(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
) -> Side | None:
    tag = 624 if _fix_value(fix_tags, 624) is not None else 54
    value = _fix_value(fix_tags, tag)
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


def _time_in_force_from_fix(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
) -> TimeInForce | None:
    value = _fix_value(fix_tags, 59)
    if value is None:
        return None
    tif = {
        "0": TimeInForce.DAY,
        "1": TimeInForce.GOOD_TILL_CANCEL,
        "2": TimeInForce.AT_OPENING,
        "3": TimeInForce.IMMEDIATE_OR_CANCEL,
        "4": TimeInForce.FILL_OR_KILL,
        "5": TimeInForce.GOOD_TILL_CROSSING,
        "6": TimeInForce.GOOD_TILL_DATE,
        "7": TimeInForce.AT_CLOSE,
    }.get(value)
    if tif is None:
        _set_fix_error(
            fix_errors,
            59,
            ValueError(f"unsupported TimeInForce: {value!r}"),
        )
    return tif


def _decimal_from_fix_tags(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
    *tags: int,
) -> Decimal | None:
    for tag in tags:
        value = _fix_value(fix_tags, tag)
        if value is None:
            continue
        try:
            return Decimal(value)
        except DecimalException as error:
            _set_fix_error(fix_errors, tag, error)
            continue
    return None


def _positive_decimal_from_fix_tags(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
    *tags: int,
) -> Decimal | None:
    value = _decimal_from_fix_tags(
        fix_tags,
        fix_errors,
        *tags,
    )
    return value if value is not None and value > 0 else None


def _weighted_fix_group(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
    *,
    price_tag: int,
    quantity_tag: int,
) -> tuple[Decimal | None, Decimal | None]:
    """Aggregate aligned repeated TT FIX price/quantity group values."""
    price_values = fix_tags.get(price_tag)
    quantity_values = fix_tags.get(quantity_tag)
    if not price_values and not quantity_values:
        return None, None
    if (
        not price_values
        or not quantity_values
        or len(price_values) != len(quantity_values)
    ):
        error = ValueError(
            f"FIX group tags {price_tag}/{quantity_tag} "
            "must contain the same number of values"
        )
        _set_fix_error(fix_errors, price_tag, error)
        _set_fix_error(fix_errors, quantity_tag, error)
        return None, None
    prices: list[Decimal] = []
    quantities: list[Decimal] = []
    for price_code, quantity_code in zip(
        price_values,
        quantity_values,
        strict=True,
    ):
        try:
            prices.append(Decimal(price_code))
        except DecimalException as error:
            _set_fix_error(fix_errors, price_tag, error)
        try:
            quantities.append(Decimal(quantity_code))
        except DecimalException as error:
            _set_fix_error(fix_errors, quantity_tag, error)
    if (
        len(prices) != len(price_values)
        or len(quantities) != len(quantity_values)
    ):
        return None, None
    total_quantity = sum(quantities, Decimal(0))
    if total_quantity <= 0:
        return None, total_quantity
    weighted_price = sum(
        (
            price * quantity
            for price, quantity in zip(
                prices,
                quantities,
                strict=True,
            )
        ),
        Decimal(0),
    ) / total_quantity
    return weighted_price, total_quantity


def _currency_from_fix(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
) -> Currency | None:
    value = _fix_value(fix_tags, 15)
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


def _record_type_from_fix_msg_type(
    value: str | None,
    fix_tags: dict[int, list[str]] | None = None,
) -> RecordType:
    if value in {"A", "5", "0", "1", "2", "3", "4"}:
        return RecordType.SESSION
    if value in {"D", "F", "G", "9", "H", "q", "r", "S", "R"}:
        return RecordType.ORDER
    if value == "8":
        tags = fix_tags or {}
        exec_type = _fix_value(tags, 150)
        fix_version = _fix_value(tags, 8)
        execution_types = (
            {"1", "2"}
            if fix_version == "FIX.4.2"
            else {"F", "G", "H"}
            if fix_version == "FIX.4.4"
            else {"1", "2", "F", "G", "H"}
        )
        if exec_type in execution_types:
            return RecordType.EXECUTION
        if exec_type is not None:
            return RecordType.ORDER
        if (
            _fix_value(tags, 39) in {"1", "2"}
            or _fix_value(tags, 31) is not None
            or _fix_value(tags, 32) is not None
        ):
            return RecordType.EXECUTION
        return RecordType.ORDER
    if value in {"AE", "AD"}:
        return RecordType.EXECUTION
    if value in {"V", "W", "X", "Y"}:
        return RecordType.BOOK
    return RecordType.UNKNOWN


def _fix_version_from_tags(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
) -> str | None:
    """Return the session FIX version supported by this parser."""
    value = _fix_value(fix_tags, 8)
    if value is None:
        return None
    if value not in {"FIX.4.2", "FIX.4.4"}:
        _set_fix_error(
            fix_errors,
            8,
            ValueError(f"unsupported FIX BeginString: {value!r}"),
        )
    return value


def _lifecycle_xhash(
    record_type: RecordType,
    fix_tags: dict[int, list[str]],
    *,
    fallback_hash: int,
) -> int:
    """Hash the stable FIX identity selected for one record domain."""
    identity = _lifecycle_identity(record_type, fix_tags)
    if not identity:
        return fallback_hash
    return int_hash64(
        repr((int(record_type), identity)).encode("utf-8")
    )


def _lifecycle_identity(
    record_type: RecordType,
    fix_tags: dict[int, list[str]],
) -> tuple[tuple[int, str], ...]:
    if record_type is RecordType.SESSION:
        scope = (
            *_fix_identity(fix_tags, 8),
            *_session_identity(fix_tags),
        )
        return scope if any(tag in fix_tags for tag in (49, 56)) else ()

    if record_type is RecordType.ACCOUNT:
        identifier = _first_fix_identity(fix_tags, 1, 109, 115)
        return _scoped_identity(fix_tags, identifier)

    if record_type is RecordType.USER:
        identifier = _first_fix_identity(fix_tags, 448, 553, 50, 57)
        return _scoped_identity(fix_tags, identifier)

    if record_type is RecordType.SECURITY:
        identifier = _first_fix_identity(fix_tags, 48, 55)
        if identifier is None:
            return ()
        source = _fix_identity(fix_tags, 22) if identifier[0] == 48 else ()
        return (identifier, *source)

    if record_type in {
        RecordType.INSTRUMENT,
        RecordType.BOOK,
        RecordType.BOOK_SIDE,
    }:
        identity = _instrument_identity(fix_tags)
        if not identity:
            return ()
        if record_type is RecordType.BOOK_SIDE:
            side = _first_fix_identity(fix_tags, 54, 269)
            if side is None:
                return ()
            return (*identity, side)
        return identity

    if record_type is RecordType.ORDER:
        identifier = _first_fix_identity(fix_tags, 11, 41, 37)
        return _scoped_identity(fix_tags, identifier)

    if record_type is RecordType.EXECUTION:
        identifier = _first_fix_identity(fix_tags, 17, 571, 37)
        return _scoped_identity(fix_tags, identifier)

    return ()


def _instrument_identity(
    fix_tags: dict[int, list[str]],
) -> tuple[tuple[int, str], ...]:
    identifier = _first_fix_identity(fix_tags, 48, 55)
    if identifier is None:
        return ()
    tags = [identifier]
    source = _fix_value(fix_tags, 22)
    if identifier[0] == 48 and source:
        tags.append((22, source))
    tags.extend(
        _fix_identity(
            fix_tags,
            65,
            207,
            100,
            541,
            200,
            202,
            15,
            167,
        )
    )
    return tuple(tags)


def _scoped_identity(
    fix_tags: dict[int, list[str]],
    identifier: tuple[int, str] | None,
) -> tuple[tuple[int, str], ...]:
    if identifier is None:
        return ()
    return (*_session_identity(fix_tags), identifier)


def _session_identity(
    fix_tags: dict[int, list[str]],
) -> tuple[tuple[int, str], ...]:
    sender = _fix_value(fix_tags, 49)
    target = _fix_value(fix_tags, 56)
    if sender is not None and target is not None:
        first, second = sorted((sender, target))
        return (49, first), (56, second)
    return _fix_identity(fix_tags, 49, 56)


def _first_fix_identity(
    fix_tags: dict[int, list[str]],
    *tags: int,
) -> tuple[int, str] | None:
    for tag in tags:
        value = _fix_value(fix_tags, tag)
        if value:
            return tag, value
    return None


def _fix_identity(
    fix_tags: dict[int, list[str]],
    *tags: int,
) -> tuple[tuple[int, str], ...]:
    return tuple(
        (tag, value)
        for tag in tags
        if (value := _fix_value(fix_tags, tag))
    )


def _fix_value(
    fix_tags: dict[int, list[str]],
    tag: int,
) -> str | None:
    values = fix_tags.get(tag)
    return values[-1] if values else None


def _fix_timestamp_from_tags(
    fix_tags: dict[int, list[str]],
    fix_errors: dict[int, str],
    *tags: int,
) -> int | None:
    for tag in tags:
        value = _fix_value(fix_tags, tag)
        if value is None:
            continue
        try:
            return _fix_timestamp_unix(value)
        except (OverflowError, ValueError) as error:
            _set_fix_error(fix_errors, tag, error)
            return None
    return None


def _set_fix_error(
    fix_errors: dict[int, str],
    tag: int,
    error: Exception,
) -> None:
    fix_errors[tag] = f"{type(error).__name__}: {error}"


def _state_from_fix(
    value: str | None,
    fix_errors: dict[int, str],
) -> State:
    if value is None:
        return State.UNKNOWN
    state = {
        "0": State.CREATED,
        "1": State.PARTIALLY_FILLED,
        "2": State.FILLED,
        "3": State.CLOSED,
        "4": State.CANCELLED,
        "5": State.ACTIVE,
        "6": State.PENDING,
        "7": State.SUSPENDED,
        "8": State.REJECTED,
        "9": State.SUSPENDED,
        "A": State.PENDING,
        "B": State.PENDING,
        "C": State.EXPIRED,
        "E": State.PENDING,
    }.get(value)
    if state is None:
        _set_fix_error(
            fix_errors,
            39,
            ValueError(f"unsupported OrdStatus: {value!r}"),
        )
        return State.UNKNOWN
    return state
