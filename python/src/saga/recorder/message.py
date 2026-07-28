"""FIX message ingestion from archives, text logs, and custom records."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from random import Random
from typing import Any, TypeAlias
from zipfile import BadZipFile, ZipFile, is_zipfile

import pyarrow as pa
import pyarrow.dataset as ds

from saga.enums import RecordType, Side
from saga.models import Message, int_hash64
from saga.models.base import (
    _lifecycle_xhash,
    _price_and_quantity_from_fix,
    _quantity_with_price_default,
    _remaining_quantity_from_fix,
)

ZipContent: TypeAlias = bytes | bytearray | memoryview
ZipPathOrContent: TypeAlias = str | Path | ZipContent
TextContent: TypeAlias = str | bytes | bytearray | memoryview
InputPathOrContent: TypeAlias = str | Path | TextContent

_DEFAULT_ROW_SIZE = 10_000
_DEFAULT_BYTE_SIZE = 64 * 1024 * 1024
_MARKET_OPERATION_RECORD_TYPES = frozenset(
    (
        RecordType.ORDER,
        RecordType.EXECUTION,
        RecordType.BOOK_SIDE,
        RecordType.BOOK,
    )
)
_DECIMAL_TYPE = pa.decimal128(38, 18)
_MESSAGE_SCHEMA = pa.schema(
    (
        pa.field("hash", pa.int64(), nullable=False),
        pa.field("xhash", pa.int64(), nullable=False),
        pa.field("unix", pa.int64(), nullable=False),
        pa.field("cunix", pa.int64()),
        pa.field("punix", pa.int64()),
        pa.field("eunix", pa.int64()),
        pa.field("sunix", pa.int64()),
        pa.field("runix", pa.int64(), nullable=False),
        pa.field("version", pa.int64(), nullable=False),
        pa.field("state", pa.int64(), nullable=False),
        pa.field("mic", pa.int64(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("rtype", pa.int64(), nullable=False),
        pa.field("fix_version", pa.string()),
        pa.field("sender_session_code", pa.string()),
        pa.field("target_session_code", pa.string()),
        pa.field("instrument_symbol", pa.string()),
        pa.field("account_symbol", pa.string()),
        pa.field("user_symbol", pa.string()),
        pa.field("side", pa.int64()),
        pa.field("tif", pa.int64()),
        pa.field("px", _DECIMAL_TYPE),
        pa.field("ccy", pa.int64()),
        pa.field("qty", _DECIMAL_TYPE),
        pa.field("unit", pa.string()),
        pa.field("byte_size", pa.int64(), nullable=False),
        pa.field("fix_errors", pa.map_(pa.int32(), pa.string())),
        pa.field(
            "fix_tags",
            pa.map_(pa.int32(), pa.list_(pa.string())),
            nullable=False,
        ),
    )
)
_PARTITION_SCHEMA = pa.schema(
    (
        pa.field("cat", pa.string(), nullable=False),
        pa.field("instrument", pa.string(), nullable=False),
        pa.field("unix_date", pa.string(), nullable=False),
    )
)
_DATASET_SCHEMA = pa.schema(
    (*_MESSAGE_SCHEMA, *_PARTITION_SCHEMA)
)


class MessageRecorder:
    """Parse FIX logs and combine them with programmatic Messages."""

    target_path: Path | None
    start_unix: int | None
    end_unix: int | None

    __slots__ = (
        "_sources",
        "_messages",
        "target_path",
        "start_unix",
        "end_unix",
    )

    def __init__(
        self,
        paths_or_contents: Iterable[InputPathOrContent] = (),
        *,
        target_path: str | Path | None = None,
        start_unix: int | None = None,
        end_unix: int | None = None,
    ) -> None:
        _validate_unix_bound("start_unix", start_unix)
        _validate_unix_bound("end_unix", end_unix)
        if (
            start_unix is not None
            and end_unix is not None
            and end_unix < start_unix
        ):
            raise ValueError("end_unix must not precede start_unix")
        self.target_path = (
            None if target_path is None else Path(target_path)
        )
        self.start_unix = start_unix
        self.end_unix = end_unix
        self._sources: list[Path | bytes] = []
        self._messages: list[Message] = []
        self.add_sources(paths_or_contents)

    def add_sources(
        self,
        paths_or_contents: Iterable[InputPathOrContent],
        default: object = ...,
    ) -> MessageRecorder | object:
        """Append ZIP/text paths or complete in-memory source contents."""
        try:
            if isinstance(
                paths_or_contents,
                (str, Path, bytes, bytearray, memoryview),
            ):
                raise TypeError(
                    "paths_or_contents must be an iterable of sources"
                )
            sources = [
                _normalize_input_source(source)
                for source in paths_or_contents
            ]
            self._sources.extend(sources)
            return self
        except (OSError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    def add_zips(
        self,
        zip_paths_or_contents: Iterable[ZipPathOrContent],
        default: object = ...,
    ) -> MessageRecorder | object:
        """Compatibility alias for adding archive or text sources."""
        return self.add_sources(
            zip_paths_or_contents,
            default=default,
        )

    def add_messages(
        self,
        messages: Iterable[Message],
        default: object = ...,
    ) -> MessageRecorder | object:
        """Append custom structured Messages to the next recorder flush."""
        try:
            if isinstance(messages, Message):
                raise TypeError("messages must be an iterable of Message")
            values = list(messages)
            if not all(isinstance(message, Message) for message in values):
                raise TypeError("every custom record must be a Message")
            self._messages.extend(values)
            return self
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    def randomize_messages(
        self,
        count: int = 25,
        *,
        seed: int = 0,
        start_unix: int | None = None,
        instrument_symbols: tuple[str, ...] = (
            "AAPL",
            "MSFT",
            "EURUSD",
            "BTCUSD",
        ),
        default: object = ...,
    ) -> list[Message] | object:
        """Generate and stage deterministic FIX Messages for quick testing."""
        try:
            if type(count) is not int or count < 0:
                raise ValueError("count must be a non-negative int")
            if type(seed) is not int:
                raise TypeError("seed must be an int")
            if not instrument_symbols or not all(
                isinstance(symbol, str) and symbol
                for symbol in instrument_symbols
            ):
                raise ValueError(
                    "instrument_symbols must contain non-empty strings"
                )
            base_unix = (
                int(datetime.now(UTC).timestamp() * 1_000_000_000)
                if start_unix is None
                else start_unix
            )
            if type(base_unix) is not int:
                raise TypeError("start_unix must be an int or None")
            random = Random(seed)
            messages: list[Message] = []
            for index in range(count):
                unix = base_unix + index * 1_000_000
                symbol = random.choice(instrument_symbols)
                side = random.choice(("1", "2"))
                price = f"{random.uniform(10, 500):.2f}"
                quantity = str(random.randint(1, 100))
                client_code = f"RND-{seed:04d}-{index:06d}"
                currency = "USD"
                if symbol == "EURUSD":
                    currency = "USD"
                message = Message.from_fix_line(
                    (
                        "8=FIX.4.4|35=D|"
                        f"11={client_code}|55={symbol}|54={side}|"
                        f"15={currency}|44={price}|38={quantity}|"
                    ),
                    unix=unix,
                    runix=unix,
                )
                if not isinstance(message, Message):
                    raise TypeError(
                        "randomized FIX parser did not return a Message"
                    )
                messages.append(message)
            self._messages.extend(messages)
            return messages
        except (OverflowError, TypeError, ValueError):
            if default is ...:
                raise
            return default

    @property
    def zip_sources(self) -> tuple[Path | bytes, ...]:
        """Return source inputs, retained for backwards compatibility."""
        return tuple(self._sources)

    @property
    def sources(self) -> tuple[Path | bytes, ...]:
        """Return normalized archive and text inputs in ingestion order."""
        return tuple(self._sources)

    @property
    def messages(self) -> tuple[Message, ...]:
        """Return custom and randomized Messages staged on the recorder."""
        return tuple(self._messages)

    @classmethod
    def message_schema(cls) -> pa.Schema:
        """Return the canonical Arrow schema for raw ``Message`` records."""
        return _MESSAGE_SCHEMA

    def to_arrow_batches(
        self,
        *,
        row_size: int = _DEFAULT_ROW_SIZE,
        byte_size: int = _DEFAULT_BYTE_SIZE,
    ) -> Iterator[pa.RecordBatch]:
        """Yield batches bounded by both row count and source bytes."""
        _validate_size("row_size", row_size)
        _validate_size("byte_size", byte_size)
        return self._iter_arrow_batches(row_size, byte_size)

    def to_spark(
        self,
        spark: Any = None,
        *,
        row_size: int = _DEFAULT_ROW_SIZE,
        byte_size: int = _DEFAULT_BYTE_SIZE,
        partitions: int | None = None,
    ) -> Any:
        """Parse ZIPs in Spark partitions through ``mapInArrow``."""
        from saga.recorder.spark import SparkRecorder

        return SparkRecorder(
            recorder=self,
            spark=spark,
        ).to_dataframe(
            row_size=row_size,
            byte_size=byte_size,
            partitions=partitions,
        )

    def write_to_path(
        self,
        path: str | Path | None = None,
        *,
        row_size: int = _DEFAULT_ROW_SIZE,
        byte_size: int = _DEFAULT_BYTE_SIZE,
    ) -> Path:
        """Replace every matching Hive partition with parsed messages."""
        _validate_size("row_size", row_size)
        _validate_size("byte_size", byte_size)
        selected_path = self.target_path if path is None else path
        if selected_path is None:
            raise ValueError(
                "path is required when target_path is not configured"
            )
        output_path = Path(selected_path)
        output_path.mkdir(parents=True, exist_ok=True)
        batches = self._iter_dataset_batches(
            row_size,
            byte_size,
        )
        reader = pa.RecordBatchReader.from_batches(
            _DATASET_SCHEMA,
            batches,
        )
        ds.write_dataset(
            reader,
            base_dir=output_path,
            format="parquet",
            partitioning=ds.partitioning(
                _PARTITION_SCHEMA,
                flavor="hive",
            ),
            existing_data_behavior="delete_matching",
        )
        return output_path

    def _iter_arrow_batches(
        self,
        row_size: int,
        byte_size: int,
    ) -> Iterator[pa.RecordBatch]:
        for messages in self._iter_message_batches(
            row_size,
            byte_size,
        ):
            yield pa.RecordBatch.from_pylist(
                [_message_row(message) for message in messages],
                schema=self.message_schema(),
            )

    def _iter_dataset_batches(
        self,
        row_size: int,
        byte_size: int,
    ) -> Iterator[pa.RecordBatch]:
        for messages in self._iter_message_batches(
            row_size,
            byte_size,
        ):
            rows = []
            for message in messages:
                row = _message_row(message)
                row["cat"] = _message_category(message)
                row["instrument"] = _message_instrument(message)
                row["unix_date"] = _unix_date(message.unix)
                rows.append(row)
            yield pa.RecordBatch.from_pylist(
                rows,
                schema=_DATASET_SCHEMA,
            )

    def _iter_message_batches(
        self,
        row_size: int,
        byte_size: int,
    ) -> Iterator[list[Message]]:
        messages: list[Message] = []
        messages_byte_size = 0
        seen_hashes: set[tuple[RecordType, int]] = set()
        for message in self._iter_messages():
            record_key = (message.rtype, message.hash)
            if record_key in seen_hashes:
                continue
            seen_hashes.add(record_key)
            messages.append(message)
            messages_byte_size += message.byte_size
            if (
                len(messages) >= row_size
                or messages_byte_size >= byte_size
            ):
                messages.sort(key=Message.to_sort_by)
                yield messages
                messages = []
                messages_byte_size = 0
        if messages:
            messages.sort(key=Message.to_sort_by)
            yield messages

    def _iter_messages(self) -> Iterator[Message]:
        for message in self._messages:
            for normalized in _normalize_execution_message(message):
                if self._includes_unix(normalized.unix):
                    yield normalized
        for source in self._sources:
            for line in _source_lines(source):
                if not line.strip():
                    continue
                message = Message.from_fix_log_line(line)
                if not isinstance(message, Message):
                    raise TypeError(
                        "FIX parser did not return a Message"
                    )
                for normalized in _normalize_execution_message(message):
                    if self._includes_unix(normalized.unix):
                        yield normalized

    def _includes_unix(self, unix: int) -> bool:
        return (
            (self.start_unix is None or unix >= self.start_unix)
            and (self.end_unix is None or unix < self.end_unix)
        )


def _normalize_input_source(source: InputPathOrContent) -> Path | bytes:
    if isinstance(source, (str, Path)):
        candidate = Path(source)
        if isinstance(source, Path) or candidate.exists():
            return candidate
        return source.encode("utf-8")
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    raise TypeError(
        "a source must be a path or complete ZIP/text contents"
    )


def _source_lines(source: Path | bytes) -> Iterator[bytes]:
    """Yield lines from a ZIP archive or a plain UTF-8 capture log."""
    if _source_is_zip(source):
        archive_source: Path | BytesIO
        archive_source = source if isinstance(source, Path) else BytesIO(source)
        with ZipFile(archive_source) as archive:
            for member in archive.infolist():
                if member.is_dir():
                    continue
                with archive.open(member) as lines:
                    yield from lines
        return
    if isinstance(source, Path):
        with source.open("rb") as lines:
            yield from lines
        return
    yield from source.splitlines()


def _source_is_zip(source: Path | bytes) -> bool:
    if isinstance(source, Path):
        if not source.is_file():
            raise FileNotFoundError(source)
        return source.suffix.casefold() == ".zip" or is_zipfile(source)
    try:
        return is_zipfile(BytesIO(source))
    except (BadZipFile, OSError):
        return False


def _message_row(message: Message) -> dict[str, object]:
    return {
        "hash": message.hash,
        "xhash": message.xhash,
        "unix": message.unix,
        "cunix": message.cunix,
        "punix": message.punix,
        "eunix": message.eunix,
        "sunix": message.sunix,
        "runix": message.runix,
        "version": message.version,
        "state": int(message.state),
        "mic": int(message.mic),
        "symbol": message.symbol,
        "rtype": int(message.rtype),
        "fix_version": message.fix_version,
        "sender_session_code": message.sender_session_code,
        "target_session_code": message.target_session_code,
        "instrument_symbol": message.instrument_symbol,
        "account_symbol": message.account_symbol,
        "user_symbol": message.user_symbol,
        "side": None if message.side is None else int(message.side),
        "tif": None if message.tif is None else int(message.tif),
        "px": message.px,
        "ccy": None if message.ccy is None else int(message.ccy),
        "qty": message.qty,
        "unit": message.unit,
        "byte_size": message.byte_size,
        "fix_errors": message.fix_errors,
        "fix_tags": message.fix_tags,
    }


def _message_category(message: Message) -> str:
    record_type = message.rtype
    if record_type in _MARKET_OPERATION_RECORD_TYPES:
        return "market"
    if record_type is RecordType.INSTRUMENT:
        return "instrument"
    return record_type.name.lower()


def _message_instrument(message: Message) -> str:
    """Return a non-null instrument partition key."""
    return message.instrument_symbol or message.symbol or "UNKNOWN"


def _split_execution_message(
    message: Message,
) -> tuple[Message, ...]:
    """Normalize a two-sided execution into distinct side observations."""
    if (
        message.rtype is not RecordType.EXECUTION
        or message.side is not Side.BUY_SELL
    ):
        return (message,)
    split_messages = []
    for side in (Side.BUY, Side.SELL):
        split = message.replace(
            hash=_side_hash(message.hash, side),
            xhash=_side_hash(message.xhash, side),
            side=side,
        )
        if not isinstance(split, Message):
            raise TypeError(
                "execution side split did not return a Message"
            )
        split_messages.append(split)
    return tuple(split_messages)


def _normalize_execution_message(
    message: Message,
) -> tuple[Message, ...]:
    """Emit an order lifecycle event beside every execution event."""
    normalized: list[Message] = []
    for execution in _split_execution_message(message):
        if execution.rtype is not RecordType.EXECUTION:
            normalized.append(execution)
            continue
        normalized.extend(
            (_order_message_from_execution(execution), execution)
        )
    return tuple(normalized)


def _order_message_from_execution(execution: Message) -> Message:
    """Build the order-side lifecycle observation for one execution."""
    order_hash = int_hash64(
        repr(("execution-order", execution.hash)).encode("utf-8")
    )
    errors = dict(execution.fix_errors or {})
    px, _ = _price_and_quantity_from_fix(
        execution.fix_tags,
        errors,
        record_type=RecordType.ORDER,
        side=execution.side,
    )
    qty = _remaining_quantity_from_fix(
        execution.fix_tags,
        errors,
    )
    qty = _quantity_with_price_default(
        record_type=RecordType.ORDER,
        state=execution.state,
        px=px,
        qty=qty,
    )
    order = execution.replace(
        hash=order_hash,
        xhash=_lifecycle_xhash(
            RecordType.ORDER,
            execution.fix_tags,
            fallback_hash=order_hash,
        ),
        rtype=RecordType.ORDER,
        px=px,
        qty=qty,
        fix_errors=errors or None,
    )
    if not isinstance(order, Message):
        raise TypeError(
            "execution order normalization did not return a Message"
        )
    # Message post-init sees the retained source tag 35 and therefore applies
    # execution field precedence. Restore the explicit order projection.
    order.px = px
    order.qty = qty
    return order


def _side_hash(value: int, side: Side) -> int:
    return int_hash64(
        repr(("side", value, int(side))).encode("utf-8")
    )


def _unix_date(unix: int) -> str:
    if type(unix) is not int:
        raise TypeError("unix must be an int")
    seconds = unix // 1_000_000_000
    return datetime.fromtimestamp(seconds, UTC).date().isoformat()


def _validate_size(name: str, value: int) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an int")
    if value <= 0:
        raise ValueError(f"{name} must be positive")


def _validate_unix_bound(name: str, value: int | None) -> None:
    if value is not None and type(value) is not int:
        raise TypeError(f"{name} must be an int or None")

__all__ = [
    "InputPathOrContent",
    "MessageRecorder",
    "TextContent",
    "ZipContent",
    "ZipPathOrContent",
]
