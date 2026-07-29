"""Time-windowed Message reader for book reconstruction."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote

import pyarrow as pa
import pyarrow.dataset as ds

from saga.enums import RecordType, Side
from saga.models import (
    Book,
    BookSide,
    Execution,
    Message,
    Order,
    OrderLimit,
    Trade,
)

from .message import MessageRecorder

DEFAULT_SNAPSHOT_FREQUENCY = 60 * 60 * 1_000_000_000

_LIMIT_TYPE = pa.struct(
    (
        pa.field("hash", pa.int64(), nullable=False),
        pa.field("xhash", pa.int64(), nullable=False),
        pa.field("unix", pa.int64(), nullable=False),
        pa.field("px", pa.decimal128(38, 18)),
        pa.field("qty", pa.decimal128(38, 18)),
        pa.field("indicative", pa.bool_(), nullable=False),
    )
)
_ORDER_TYPE = pa.struct(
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
        pa.field("sender_session_code", pa.string()),
        pa.field("target_session_code", pa.string()),
        pa.field("instrument_symbol", pa.string()),
        pa.field("account_symbol", pa.string()),
        pa.field("user_symbol", pa.string()),
        pa.field("side", pa.int64()),
        pa.field("tif", pa.int64()),
        pa.field("px", pa.decimal128(38, 18)),
        pa.field("ccy", pa.int64()),
        pa.field("qty", pa.decimal128(38, 18)),
        pa.field("unit", pa.string()),
        pa.field("order_id", pa.string()),
        pa.field("client_id", pa.string()),
        pa.field("venue_id", pa.string()),
        pa.field("reject_reason", pa.string()),
        pa.field("indicative", pa.bool_(), nullable=False),
        pa.field("hqty", pa.decimal128(38, 18)),
        pa.field(
            "execs",
            pa.list_(pa.int64()),
            nullable=False,
        ),
    )
)
_EXECUTION_TYPE = pa.struct(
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
        pa.field("sender_session_code", pa.string()),
        pa.field("target_session_code", pa.string()),
        pa.field("instrument_symbol", pa.string()),
        pa.field("account_symbol", pa.string()),
        pa.field("user_symbol", pa.string()),
        pa.field("side", pa.int64()),
        pa.field("tif", pa.int64()),
        pa.field("px", pa.decimal128(38, 18)),
        pa.field("ccy", pa.int64()),
        pa.field("qty", pa.decimal128(38, 18)),
        pa.field("unit", pa.string()),
        pa.field(
            "orders",
            pa.list_(pa.int64()),
            nullable=False,
        ),
    )
)
_BOOK_SCHEMA = pa.schema(
    (
        pa.field("hash", pa.int64(), nullable=False),
        pa.field("xhash", pa.int64(), nullable=False),
        pa.field("unix", pa.int64(), nullable=False),
        pa.field("sunix", pa.int64()),
        pa.field("instrument_symbol", pa.string(), nullable=False),
        pa.field("ccy", pa.int64()),
        pa.field("unit", pa.string()),
        pa.field("vwap", pa.decimal128(38, 18)),
        pa.field("last_exec_px", pa.decimal128(38, 18)),
        pa.field("bid_count", pa.int64(), nullable=False),
        pa.field("bid_ccy", pa.int64()),
        pa.field("bid_unit", pa.string()),
        pa.field("bid_px", pa.decimal128(38, 18)),
        pa.field("bid_qty", pa.decimal128(38, 18)),
        pa.field("bid_vwap", pa.decimal128(38, 18)),
        pa.field("bid_last_best_px", pa.decimal128(38, 18)),
        pa.field("bid_last_px", pa.decimal128(38, 18)),
        pa.field("bid_last_ccy", pa.int64()),
        pa.field("bid_last_unit", pa.string()),
        pa.field("ask_count", pa.int64(), nullable=False),
        pa.field("ask_ccy", pa.int64()),
        pa.field("ask_unit", pa.string()),
        pa.field("ask_px", pa.decimal128(38, 18)),
        pa.field("ask_qty", pa.decimal128(38, 18)),
        pa.field("ask_vwap", pa.decimal128(38, 18)),
        pa.field("ask_last_best_px", pa.decimal128(38, 18)),
        pa.field("ask_last_px", pa.decimal128(38, 18)),
        pa.field("ask_last_ccy", pa.int64()),
        pa.field("ask_last_unit", pa.string()),
        pa.field("spread", pa.decimal128(38, 18)),
        pa.field("mid_px", pa.decimal128(38, 18)),
        pa.field("imbalance", pa.decimal128(38, 18)),
        pa.field("bid_limits", pa.list_(_LIMIT_TYPE), nullable=False),
        pa.field("ask_limits", pa.list_(_LIMIT_TYPE), nullable=False),
        pa.field(
            "bid_live_orders",
            pa.list_(_ORDER_TYPE),
            nullable=False,
        ),
        pa.field(
            "ask_live_orders",
            pa.list_(_ORDER_TYPE),
            nullable=False,
        ),
        pa.field(
            "bid_order_events",
            pa.list_(_ORDER_TYPE),
            nullable=False,
        ),
        pa.field(
            "ask_order_events",
            pa.list_(_ORDER_TYPE),
            nullable=False,
        ),
        pa.field("bid_execution_count", pa.int64(), nullable=False),
        pa.field("ask_execution_count", pa.int64(), nullable=False),
        pa.field(
            "bid_executions",
            pa.list_(_EXECUTION_TYPE),
            nullable=False,
        ),
        pa.field(
            "ask_executions",
            pa.list_(_EXECUTION_TYPE),
            nullable=False,
        ),
    )
)
_BOOK_PARTITION_SCHEMA = pa.schema(
    (
        pa.field("instrument", pa.string(), nullable=False),
        pa.field("unix_date", pa.string(), nullable=False),
    )
)
_BOOK_DATASET_SCHEMA = pa.schema(
    (*_BOOK_SCHEMA, *_BOOK_PARTITION_SCHEMA)
)
_DISCOVERY_BOOK_FIELDS = (
    pa.field("book_hash", pa.int64(), nullable=False),
    pa.field("book_xhash", pa.int64(), nullable=False),
    pa.field("book_unix", pa.int64(), nullable=False),
    pa.field("book_sunix", pa.int64()),
    pa.field("book_instrument_symbol", pa.string(), nullable=False),
    pa.field("book_side", pa.int64(), nullable=False),
)
_ORDER_DISCOVERY_SCHEMA = pa.schema(
    (*_DISCOVERY_BOOK_FIELDS, *_ORDER_TYPE)
)
_EXECUTION_DISCOVERY_SCHEMA = pa.schema(
    (*_DISCOVERY_BOOK_FIELDS, *_EXECUTION_TYPE)
)
_ORDER_DISCOVERY_DATASET_SCHEMA = pa.schema(
    (*_ORDER_DISCOVERY_SCHEMA, *_BOOK_PARTITION_SCHEMA)
)
_EXECUTION_DISCOVERY_DATASET_SCHEMA = pa.schema(
    (*_EXECUTION_DISCOVERY_SCHEMA, *_BOOK_PARTITION_SCHEMA)
)
_TRADE_DISCOVERY_SCHEMA = pa.schema(
    (
        pa.field("book_hash", pa.int64(), nullable=False),
        pa.field("book_xhash", pa.int64(), nullable=False),
        pa.field("book_unix", pa.int64(), nullable=False),
        pa.field("book_sunix", pa.int64()),
        pa.field(
            "book_instrument_symbol",
            pa.string(),
            nullable=False,
        ),
        pa.field("hash", pa.int64(), nullable=False),
        pa.field("xhash", pa.int64(), nullable=False),
        pa.field("unix", pa.int64(), nullable=False),
        pa.field("cunix", pa.int64()),
        pa.field("runix", pa.int64(), nullable=False),
        pa.field("state", pa.int64(), nullable=False),
        pa.field("mic", pa.int64(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("instrument_symbol", pa.string()),
        pa.field("side", pa.int64()),
        pa.field("px", pa.decimal128(38, 18)),
        pa.field("ccy", pa.int64()),
        pa.field("qty", pa.decimal128(38, 18)),
        pa.field("unit", pa.string()),
        pa.field("buy_qty", pa.decimal128(38, 18)),
        pa.field("sell_qty", pa.decimal128(38, 18)),
        pa.field("net_qty", pa.decimal128(38, 18)),
        pa.field("buy_count", pa.int64(), nullable=False),
        pa.field("sell_count", pa.int64(), nullable=False),
        pa.field(
            "buy_executions",
            pa.list_(_EXECUTION_TYPE),
            nullable=False,
        ),
        pa.field(
            "sell_executions",
            pa.list_(_EXECUTION_TYPE),
            nullable=False,
        ),
    )
)
_TRADE_DISCOVERY_DATASET_SCHEMA = pa.schema(
    (*_TRADE_DISCOVERY_SCHEMA, *_BOOK_PARTITION_SCHEMA)
)


class BookRecorder:
    """Read grouped market partitions in a half-open Unix interval."""

    __slots__ = (
        "target_path",
        "start_unix",
        "end_unix",
        "snapshot_frequency",
    )

    target_path: Path
    start_unix: int
    end_unix: int
    snapshot_frequency: int

    def __init__(
        self,
        target_path: str | Path,
        *,
        start_unix: int,
        end_unix: int,
        snapshot_frequency: int = DEFAULT_SNAPSHOT_FREQUENCY,
    ) -> None:
        if type(start_unix) is not int:
            raise TypeError("start_unix must be an int")
        if type(end_unix) is not int:
            raise TypeError("end_unix must be an int")
        if end_unix < start_unix:
            raise ValueError("end_unix must not precede start_unix")
        _validate_snapshot_frequency(snapshot_frequency)
        self.target_path = Path(target_path)
        self.start_unix = start_unix
        self.end_unix = end_unix
        self.snapshot_frequency = snapshot_frequency

    def instrument_symbols(self) -> tuple[str, ...]:
        """Return instrument partitions in lexical order."""
        return tuple(
            symbol for symbol, _ in self._instrument_paths()
        )

    def _instrument_paths(self) -> tuple[tuple[str, Path], ...]:
        market_path = self.target_path / "cat=market"
        if not market_path.is_dir():
            if not self.target_path.exists():
                raise FileNotFoundError(self.target_path)
            return ()
        return tuple(
            (
                unquote(path.name.removeprefix("instrument=")),
                path,
            )
            for path in sorted(market_path.glob("instrument=*"))
            if path.is_dir()
        )

    def read_messages(
        self,
        instrument_symbol: str | None = None,
    ) -> Iterator[Message]:
        """Yield grouped messages, sorting every UTC-date partition."""
        symbols = (
            self.instrument_symbols()
            if instrument_symbol is None
            else (instrument_symbol,)
        )
        for symbol in symbols:
            yield from self.read_instrument_messages(symbol)

    def read_instrument_messages(
        self,
        instrument_symbol: str,
    ) -> Iterator[Message]:
        """Read one instrument directly from sorted date paths."""
        if not isinstance(instrument_symbol, str):
            raise TypeError("instrument_symbol must be a str")
        if not instrument_symbol:
            raise ValueError("instrument_symbol must not be empty")
        instrument_path = next(
            (
                path
                for symbol, path in self._instrument_paths()
                if symbol == instrument_symbol
            ),
            None,
        )
        if instrument_path is None:
            return
        unix_filter = (
            (ds.field("unix") >= self.start_unix)
            & (ds.field("unix") < self.end_unix)
        )
        seen_hashes: set[tuple[RecordType, int]] = set()
        for date_path in sorted(instrument_path.glob("unix_date=*")):
            if not date_path.is_dir():
                continue
            dataset = ds.dataset(date_path, format="parquet")
            scanner = dataset.scanner(
                columns=MessageRecorder.message_schema().names,
                filter=unix_filter,
            )
            messages = sorted(
                (
                    _message_from_row(row)
                    for batch in scanner.to_batches()
                    for row in batch.to_pylist()
                ),
                key=Message.to_sort_by,
            )
            for message in messages:
                identity = (message.rtype, message.hash)
                if identity in seen_hashes:
                    continue
                seen_hashes.add(identity)
                yield message

    def write_books_to_path(
        self,
        path: str | Path,
        *,
        row_size: int = 1_000,
    ) -> Path:
        """Replace matching partitions with generated instrument books."""
        output_path = Path(path)
        output_path.mkdir(parents=True, exist_ok=True)
        for instrument_symbol in self.instrument_symbols():
            InstrumentBookRecorder(
                instrument_symbol,
                self.read_instrument_messages(instrument_symbol),
                snapshot_frequency=self.snapshot_frequency,
                end_unix=self.end_unix,
            ).write_to_path(output_path, row_size=row_size)
        return output_path

    def __iter__(self) -> Iterator[Message]:
        return self.read_messages()


class InstrumentBookRecorder:
    """Build timestamped books from sorted messages for one instrument."""

    __slots__ = (
        "instrument_symbol",
        "messages",
        "snapshot_frequency",
        "end_unix",
    )

    instrument_symbol: str
    messages: Iterable[Message]
    snapshot_frequency: int
    end_unix: int | None

    def __init__(
        self,
        instrument_symbol: str,
        messages: Iterable[Message],
        *,
        snapshot_frequency: int = DEFAULT_SNAPSHOT_FREQUENCY,
        end_unix: int | None = None,
    ) -> None:
        if not isinstance(instrument_symbol, str):
            raise TypeError("instrument_symbol must be a str")
        if not instrument_symbol:
            raise ValueError("instrument_symbol must not be empty")
        _validate_snapshot_frequency(snapshot_frequency)
        if end_unix is not None and type(end_unix) is not int:
            raise TypeError("end_unix must be an int or None")
        self.instrument_symbol = instrument_symbol
        self.messages = messages
        self.snapshot_frequency = snapshot_frequency
        self.end_unix = end_unix

    def read_books(self) -> Iterator[Book]:
        """Yield timestamp-local events with cumulative live-order state."""
        book: Book | None = None
        current_unix: int | None = None
        previous_unix: int | None = None
        changed = False
        for message in self.messages:
            if not isinstance(message, Message):
                raise TypeError("messages must contain only Messages")
            if previous_unix is not None and message.unix < previous_unix:
                raise ValueError("messages must be sorted by unix")
            previous_unix = message.unix
            if message.instrument_symbol != self.instrument_symbol:
                continue
            if book is None:
                book = _new_book(message)
                current_unix = message.unix
            elif message.unix != current_unix:
                if changed:
                    yield deepcopy(book)
                yield from self._frequency_snapshots(
                    book,
                    current_unix,
                    message.unix,
                )
                changed = False
                current_unix = message.unix
                book = _book_for_unix(book, message.unix)
            added = book.add_messages([message])
            if not isinstance(added, int):
                raise TypeError("book addition did not return an int")
            if added:
                book.unix = message.unix
                changed = True
        if book is not None and changed:
            yield deepcopy(book)
        if (
            book is not None
            and current_unix is not None
            and self.end_unix is not None
        ):
            yield from self._frequency_snapshots(
                book,
                current_unix,
                self.end_unix,
            )

    def _frequency_snapshots(
        self,
        book: Book,
        start_unix: int,
        end_unix: int,
    ) -> Iterator[Book]:
        if not book.bid.alive and not book.ask.alive:
            return
        boundary = (
            (start_unix // self.snapshot_frequency) + 1
        ) * self.snapshot_frequency
        while boundary < end_unix:
            yield _book_for_unix(
                book,
                boundary,
                source_unix=book.unix,
            )
            boundary += self.snapshot_frequency

    @classmethod
    def book_schema(cls) -> pa.Schema:
        """Return the persisted Arrow schema for book snapshots."""
        return _BOOK_SCHEMA

    def to_arrow_batches(
        self,
        *,
        row_size: int = 1_000,
    ) -> Iterator[pa.RecordBatch]:
        """Yield compact book snapshots in bounded Arrow batches."""
        if type(row_size) is not int:
            raise TypeError("row_size must be an int")
        if row_size <= 0:
            raise ValueError("row_size must be positive")
        rows = []
        for book in self.read_books():
            rows.append(_book_row(book))
            if len(rows) >= row_size:
                yield pa.RecordBatch.from_pylist(
                    rows,
                    schema=self.book_schema(),
                )
                rows.clear()
        if rows:
            yield pa.RecordBatch.from_pylist(
                rows,
                schema=self.book_schema(),
            )

    def write_to_path(
        self,
        path: str | Path,
        *,
        row_size: int = 1_000,
    ) -> Path:
        """Replace matching instrument/date book partitions."""
        output_path = Path(path)
        output_path.mkdir(parents=True, exist_ok=True)
        batches = self._dataset_batches(row_size=row_size)
        reader = pa.RecordBatchReader.from_batches(
            _BOOK_DATASET_SCHEMA,
            batches,
        )
        ds.write_dataset(
            reader,
            base_dir=output_path,
            format="parquet",
            partitioning=ds.partitioning(
                _BOOK_PARTITION_SCHEMA,
                flavor="hive",
            ),
            existing_data_behavior="delete_matching",
        )
        return output_path

    def _dataset_batches(
        self,
        *,
        row_size: int,
    ) -> Iterator[pa.RecordBatch]:
        for batch in self.to_arrow_batches(row_size=row_size):
            rows = []
            for row in batch.to_pylist():
                unix = row["unix"]
                row["instrument"] = self.instrument_symbol
                row["unix_date"] = _unix_date(unix)
                rows.append(row)
            yield pa.RecordBatch.from_pylist(
                rows,
                schema=_BOOK_DATASET_SCHEMA,
            )

    def __iter__(self) -> Iterator[Book]:
        return self.read_books()


class BookDiscoveryRecorder:
    """Explode persisted Book events into flat analytical datasets."""

    __slots__ = ("book_path",)

    book_path: Path

    def __init__(self, book_path: str | Path) -> None:
        self.book_path = Path(book_path)

    @classmethod
    def order_schema(cls) -> pa.Schema:
        """Return the flattened order-event Arrow schema."""
        return _ORDER_DISCOVERY_SCHEMA

    @classmethod
    def execution_schema(cls) -> pa.Schema:
        """Return the flattened execution-event Arrow schema."""
        return _EXECUTION_DISCOVERY_SCHEMA

    @classmethod
    def trade_schema(cls) -> pa.Schema:
        """Return the transaction-time Trade Arrow schema."""
        return _TRADE_DISCOVERY_SCHEMA

    def to_order_batches(
        self,
        *,
        row_size: int = 1_000,
    ) -> Iterator[pa.RecordBatch]:
        """Read back Books and yield flattened order-event batches."""
        yield from self._to_batches("order", row_size=row_size)

    def to_execution_batches(
        self,
        *,
        row_size: int = 1_000,
    ) -> Iterator[pa.RecordBatch]:
        """Read back Books and yield flattened execution batches."""
        yield from self._to_batches("execution", row_size=row_size)

    def to_trade_batches(
        self,
        *,
        row_size: int = 1_000,
    ) -> Iterator[pa.RecordBatch]:
        """Group same-instrument, same-Unix executions into Trades."""
        if type(row_size) is not int:
            raise TypeError("row_size must be an int")
        if row_size <= 0:
            raise ValueError("row_size must be positive")
        rows: list[dict[str, object]] = []
        for book_row in self._book_rows():
            execution_rows = [
                *book_row["bid_executions"],
                *book_row["ask_executions"],
            ]
            if not execution_rows:
                continue
            executions = [
                _execution_from_row(event)
                for event in execution_rows
            ]
            trade = Trade.from_executions(executions)
            if not isinstance(trade, Trade):
                raise TypeError(
                    "execution aggregation did not return a Trade"
                )
            rows.append(_trade_row(book_row, trade))
            if len(rows) >= row_size:
                yield pa.RecordBatch.from_pylist(
                    rows,
                    schema=self.trade_schema(),
                )
                rows.clear()
        if rows:
            yield pa.RecordBatch.from_pylist(
                rows,
                schema=self.trade_schema(),
            )

    def write_to_paths(
        self,
        order_path: str | Path,
        execution_path: str | Path,
        trade_path: str | Path | None = None,
        *,
        row_size: int = 1_000,
    ) -> tuple[Path, ...]:
        """Replace discovered market datasets in parallel after replay."""
        order_output = Path(order_path)
        execution_output = Path(execution_path)
        trade_output = (
            None if trade_path is None else Path(trade_path)
        )
        output_paths = [
            order_output.resolve(),
            execution_output.resolve(),
        ]
        if trade_output is not None:
            output_paths.append(trade_output.resolve())
        if len(output_paths) != len(set(output_paths)):
            raise ValueError(
                "discovery output paths must be different"
            )
        with ThreadPoolExecutor(
            max_workers=3 if trade_output is not None else 2,
            thread_name_prefix="book-discovery",
        ) as executor:
            order_write = executor.submit(
                self._write_dataset,
                order_output,
                self.to_order_batches(row_size=row_size),
                _ORDER_DISCOVERY_DATASET_SCHEMA,
            )
            execution_write = executor.submit(
                self._write_dataset,
                execution_output,
                self.to_execution_batches(row_size=row_size),
                _EXECUTION_DISCOVERY_DATASET_SCHEMA,
            )
            trade_write = (
                None
                if trade_output is None
                else executor.submit(
                    self._write_dataset,
                    trade_output,
                    self.to_trade_batches(row_size=row_size),
                    _TRADE_DISCOVERY_DATASET_SCHEMA,
                )
            )
            order_write.result()
            execution_write.result()
            if trade_write is not None:
                trade_write.result()
        return tuple(
            path
            for path in (
                order_output,
                execution_output,
                trade_output,
            )
            if path is not None
        )

    def _to_batches(
        self,
        kind: str,
        *,
        row_size: int,
    ) -> Iterator[pa.RecordBatch]:
        if type(row_size) is not int:
            raise TypeError("row_size must be an int")
        if row_size <= 0:
            raise ValueError("row_size must be positive")
        if kind not in {"order", "execution"}:
            raise ValueError("kind must be order or execution")
        schema = (
            self.order_schema()
            if kind == "order"
            else self.execution_schema()
        )
        rows: list[dict[str, object]] = []
        for book_row in self._book_rows():
            side_fields = (
                (
                    Side.BUY,
                    "bid_order_events"
                    if kind == "order"
                    else "bid_executions",
                ),
                (
                    Side.SELL,
                    "ask_order_events"
                    if kind == "order"
                    else "ask_executions",
                ),
            )
            for side, field_name in side_fields:
                for event in book_row[field_name]:
                    rows.append(
                        _discovery_row(book_row, event, side)
                    )
                    if len(rows) >= row_size:
                        yield pa.RecordBatch.from_pylist(
                            rows,
                            schema=schema,
                        )
                        rows.clear()
        if rows:
            yield pa.RecordBatch.from_pylist(rows, schema=schema)

    def _book_rows(self) -> Iterator[dict[str, object]]:
        if not self.book_path.is_dir():
            raise FileNotFoundError(self.book_path)
        columns = [
            "hash",
            "xhash",
            "unix",
            "sunix",
            "instrument_symbol",
            "bid_order_events",
            "ask_order_events",
            "bid_executions",
            "ask_executions",
        ]
        for instrument_path in sorted(
            self.book_path.glob("instrument=*")
        ):
            if not instrument_path.is_dir():
                continue
            for date_path in sorted(
                instrument_path.glob("unix_date=*")
            ):
                if not date_path.is_dir():
                    continue
                dataset = ds.dataset(date_path, format="parquet")
                rows = (
                    row
                    for batch in dataset.scanner(
                        columns=columns
                    ).to_batches()
                    for row in batch.to_pylist()
                )
                yield from sorted(
                    rows,
                    key=lambda row: (
                        row["unix"],
                        row["hash"],
                    ),
                )

    @staticmethod
    def _write_dataset(
        output_path: Path,
        batches: Iterable[pa.RecordBatch],
        dataset_schema: pa.Schema,
    ) -> None:
        output_path.mkdir(parents=True, exist_ok=True)

        def partitioned_batches() -> Iterator[pa.RecordBatch]:
            for batch in batches:
                rows = []
                for row in batch.to_pylist():
                    row["instrument"] = row[
                        "book_instrument_symbol"
                    ]
                    row["unix_date"] = _unix_date(
                        row["book_unix"]
                    )
                    rows.append(row)
                yield pa.RecordBatch.from_pylist(
                    rows,
                    schema=dataset_schema,
                )

        reader = pa.RecordBatchReader.from_batches(
            dataset_schema,
            partitioned_batches(),
        )
        ds.write_dataset(
            reader,
            base_dir=output_path,
            format="parquet",
            partitioning=ds.partitioning(
                _BOOK_PARTITION_SCHEMA,
                flavor="hive",
            ),
            existing_data_behavior="delete_matching",
        )


def _discovery_row(
    book_row: dict[str, object],
    event: object,
    side: Side,
) -> dict[str, object]:
    if not isinstance(event, dict):
        raise TypeError("persisted book event must be a dict")
    return {
        "book_hash": book_row["hash"],
        "book_xhash": book_row["xhash"],
        "book_unix": book_row["unix"],
        "book_sunix": book_row["sunix"],
        "book_instrument_symbol": book_row["instrument_symbol"],
        "book_side": int(side),
        **event,
    }


def _execution_from_row(event: object) -> Execution:
    if not isinstance(event, dict):
        raise TypeError("persisted execution event must be a dict")
    values = dict(event)
    values["orders"] = set(values.get("orders") or ())
    return Execution(**values)


def _trade_row(
    book_row: dict[str, object],
    trade: Trade,
) -> dict[str, object]:
    buys = trade.buy_executions()
    sells = trade.sell_executions()
    buy_qty = sum(
        (
            execution.qty
            for execution in buys
            if execution.qty is not None
        ),
        Decimal(0),
    )
    sell_qty = sum(
        (
            execution.qty
            for execution in sells
            if execution.qty is not None
        ),
        Decimal(0),
    )
    return {
        "book_hash": book_row["hash"],
        "book_xhash": book_row["xhash"],
        "book_unix": book_row["unix"],
        "book_sunix": book_row["sunix"],
        "book_instrument_symbol": book_row["instrument_symbol"],
        "hash": trade.hash,
        "xhash": trade.xhash,
        "unix": trade.unix,
        "cunix": trade.cunix,
        "runix": trade.runix,
        "state": int(trade.state),
        "mic": int(trade.mic),
        "symbol": trade.symbol,
        "instrument_symbol": trade.instrument_symbol,
        "side": None if trade.side is None else int(trade.side),
        "px": _metric_decimal(trade.px),
        "ccy": None if trade.ccy is None else int(trade.ccy),
        "qty": trade.qty,
        "unit": trade.unit,
        "buy_qty": buy_qty,
        "sell_qty": sell_qty,
        "net_qty": buy_qty - sell_qty,
        "buy_count": len(buys),
        "sell_count": len(sells),
        "buy_executions": [
            _execution_row(execution) for execution in buys
        ],
        "sell_executions": [
            _execution_row(execution) for execution in sells
        ],
    }


def _message_from_row(row: dict[str, object]) -> Message:
    values = dict(row)
    fix_errors = values.get("fix_errors")
    fix_tags = values.get("fix_tags")
    values["fix_errors"] = (
        None if fix_errors is None else dict(fix_errors)
    )
    values["fix_tags"] = dict(fix_tags or [])
    message = Message(**values)
    for name in (
        "sunix",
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
        if values.get(name) is None:
            setattr(message, name, None)
    return message


def _new_book(message: Message) -> Book:
    bid = BookSide.from_record(
        message,
        side=Side.BUY,
    )
    ask = BookSide.from_record(
        message,
        side=Side.SELL,
    )
    if not isinstance(bid, BookSide) or not isinstance(ask, BookSide):
        raise TypeError("book-side conversion failed")
    book = Book.from_record(
        message,
        side=Side.BUY_SELL,
        bid=bid,
        ask=ask,
    )
    if not isinstance(book, Book):
        raise TypeError("book conversion failed")
    book.sunix = None
    return book


def _book_for_unix(
    previous: Book,
    unix: int,
    *,
    source_unix: int | None = None,
) -> Book:
    """Carry live state into a book with empty timestamp-local events."""
    book = deepcopy(previous)
    book.unix = unix
    book.sunix = source_unix
    for side in (book.bid, book.ask):
        live_orders = tuple(side.alive.values())
        side.orders.clear()
        side.executions.clear()
        side.__dict__["_latest_orders_by_xhash"] = {
            order.xhash: order for order in live_orders
        }
        side.__dict__["_order_xhash_by_hash"] = {
            order.hash: order.xhash for order in live_orders
        }
        side.__dict__["_previous_orders_by_xhash"] = {}
        side.__dict__["_execution_hashes"] = set()
        side.__dict__["_explicit_quantity_hashes"] = set()
    return book


def _book_row(book: Book) -> dict[str, object]:
    bid_px = book.bid.best_px()
    ask_px = book.ask.best_px()
    bid_qty = book.bid.total_qty()
    ask_qty = book.ask.total_qty()
    spread = book.spread()
    mid_px = book.reference_px()
    total_quantity = (bid_qty or Decimal(0)) + (
        ask_qty or Decimal(0)
    )
    imbalance = (
        None
        if not total_quantity
        else (
            (bid_qty or Decimal(0))
            - (ask_qty or Decimal(0))
        )
        / total_quantity
    )
    book_ccy = (
        book.bid.last_ccy
        or book.ask.last_ccy
        or book.bid.ccy
        or book.ask.ccy
        or book.ccy
    )
    book_unit = (
        book.bid.last_unit
        or book.ask.last_unit
        or book.bid.unit
        or book.ask.unit
        or book.unit
    )
    return {
        "hash": book.hash,
        "xhash": book.xhash,
        "unix": book.unix,
        "sunix": book.sunix,
        "instrument_symbol": book.instrument_symbol or book.symbol,
        "ccy": None if book_ccy is None else int(book_ccy),
        "unit": book_unit,
        "vwap": _metric_decimal(book.vwap()),
        "last_exec_px": _metric_decimal(book.last_exec_px()),
        "bid_count": book.bid.order_count(),
        "bid_ccy": (
            None if book.bid.ccy is None else int(book.bid.ccy)
        ),
        "bid_unit": book.bid.unit,
        "bid_px": bid_px,
        "bid_qty": bid_qty,
        "bid_vwap": _metric_decimal(book.bid.vwap()),
        "bid_last_best_px": book.bid.last_best_px,
        "bid_last_px": book.bid.last_px,
        "bid_last_ccy": (
            None
            if book.bid.last_ccy is None
            else int(book.bid.last_ccy)
        ),
        "bid_last_unit": book.bid.last_unit,
        "ask_count": book.ask.order_count(),
        "ask_ccy": (
            None if book.ask.ccy is None else int(book.ask.ccy)
        ),
        "ask_unit": book.ask.unit,
        "ask_px": ask_px,
        "ask_qty": ask_qty,
        "ask_vwap": _metric_decimal(book.ask.vwap()),
        "ask_last_best_px": book.ask.last_best_px,
        "ask_last_px": book.ask.last_px,
        "ask_last_ccy": (
            None
            if book.ask.last_ccy is None
            else int(book.ask.last_ccy)
        ),
        "ask_last_unit": book.ask.last_unit,
        "spread": spread,
        "mid_px": mid_px,
        "imbalance": _metric_decimal(imbalance),
        "bid_limits": [
            _limit_row(limit) for limit in book.bid.to_limits()
        ],
        "ask_limits": [
            _limit_row(limit) for limit in book.ask.to_limits()
        ],
        "bid_live_orders": [
            _order_row(order) for order in book.bid.alive.values()
        ],
        "ask_live_orders": [
            _order_row(order) for order in book.ask.alive.values()
        ],
        "bid_order_events": [
            _order_row(order) for order in book.bid.orders
        ],
        "ask_order_events": [
            _order_row(order) for order in book.ask.orders
        ],
        "bid_execution_count": book.bid.execution_count(),
        "ask_execution_count": book.ask.execution_count(),
        "bid_executions": [
            _execution_row(execution)
            for execution in book.bid.executions
        ],
        "ask_executions": [
            _execution_row(execution)
            for execution in book.ask.executions
        ],
    }


def _limit_row(limit: OrderLimit) -> dict[str, object]:
    return {
        "hash": limit.hash,
        "xhash": limit.xhash,
        "unix": limit.unix,
        "px": limit.px,
        "qty": limit.qty,
        "indicative": limit.indicative,
    }


def _order_row(order: Order) -> dict[str, object]:
    """Return every persisted field of a typed Order."""
    return {
        "hash": order.hash,
        "xhash": order.xhash,
        "unix": order.unix,
        "cunix": order.cunix,
        "punix": order.punix,
        "eunix": order.eunix,
        "sunix": order.sunix,
        "runix": order.runix,
        "version": order.version,
        "state": int(order.state),
        "mic": int(order.mic),
        "symbol": order.symbol,
        "sender_session_code": order.sender_session_code,
        "target_session_code": order.target_session_code,
        "instrument_symbol": order.instrument_symbol,
        "account_symbol": order.account_symbol,
        "user_symbol": order.user_symbol,
        "side": None if order.side is None else int(order.side),
        "tif": None if order.tif is None else int(order.tif),
        "px": order.px,
        "ccy": None if order.ccy is None else int(order.ccy),
        "qty": order.qty,
        "unit": order.unit,
        "order_id": order.order_id,
        "client_id": order.client_id,
        "venue_id": order.venue_id,
        "reject_reason": order.reject_reason,
        "indicative": order.indicative,
        "hqty": order.hqty,
        "execs": sorted(order.execs),
    }


def _execution_row(execution: Execution) -> dict[str, object]:
    """Return every persisted field of a typed Execution."""
    if not isinstance(execution, Execution):
        raise TypeError("execution must be an Execution")
    return {
        "hash": execution.hash,
        "xhash": execution.xhash,
        "unix": execution.unix,
        "cunix": execution.cunix,
        "punix": execution.punix,
        "eunix": execution.eunix,
        "sunix": execution.sunix,
        "runix": execution.runix,
        "version": execution.version,
        "state": int(execution.state),
        "mic": int(execution.mic),
        "symbol": execution.symbol,
        "sender_session_code": execution.sender_session_code,
        "target_session_code": execution.target_session_code,
        "instrument_symbol": execution.instrument_symbol,
        "account_symbol": execution.account_symbol,
        "user_symbol": execution.user_symbol,
        "side": (
            None if execution.side is None else int(execution.side)
        ),
        "tif": None if execution.tif is None else int(execution.tif),
        "px": execution.px,
        "ccy": None if execution.ccy is None else int(execution.ccy),
        "qty": execution.qty,
        "unit": execution.unit,
        "orders": sorted(execution.orders),
    }


def _metric_decimal(value: Decimal | None) -> Decimal | None:
    """Fit a derived KPI into the persisted decimal scale."""
    if value is None:
        return None
    return value.quantize(Decimal("0.000000000000000001"))


def _unix_date(unix: object) -> str:
    if type(unix) is not int:
        raise TypeError("unix must be an int")
    seconds = unix // 1_000_000_000
    return datetime.fromtimestamp(seconds, UTC).date().isoformat()


def _validate_snapshot_frequency(value: int) -> None:
    if type(value) is not int:
        raise TypeError("snapshot_frequency must be an int")
    if value <= 0:
        raise ValueError("snapshot_frequency must be positive")


__all__ = [
    "BookDiscoveryRecorder",
    "BookRecorder",
    "DEFAULT_SNAPSHOT_FREQUENCY",
    "InstrumentBookRecorder",
]
