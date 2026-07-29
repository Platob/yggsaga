from io import BytesIO
from pathlib import Path
from decimal import Decimal
from typing import get_type_hints
from unittest.mock import patch
from zipfile import ZipFile

import pyarrow.dataset as ds
import pytest

from saga import (
    BookDiscoveryRecorder,
    DEFAULT_SNAPSHOT_FREQUENCY,
    BookRecorder,
    InstrumentBookRecorder,
    Message,
    MessageRecorder,
    Currency,
    State,
)


def _zip_content(line_count: int) -> bytes:
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        archive.writestr(
            "messages.txt",
            b"\n".join(
                str(index).encode("ascii")
                for index in range(line_count)
            ),
        )
    return content.getvalue()


def _message(unix: int) -> Message:
    return Message(
        hash=unix,
        xhash=unix,
        unix=unix,
        runix=unix,
        fix_tags={
            35: ["D"],
            55: ["AAPL"],
        },
    )


def test_book_recorder_reads_messages_in_a_half_open_window(
    tmp_path: Path,
) -> None:
    target_path = tmp_path / "messages"
    messages = [_message(unix) for unix in (9, 10, 20, 30)]
    message_recorder = MessageRecorder(
        [_zip_content(len(messages))],
        target_path=target_path,
    )
    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        side_effect=messages,
    ):
        message_recorder.write_to_path(row_size=1)

    recorder = BookRecorder(
        target_path,
        start_unix=10,
        end_unix=30,
    )
    selected = list(recorder)

    assert [message.unix for message in selected] == [10, 20]
    assert all(isinstance(message, Message) for message in selected)
    assert all(message.symbol == "AAPL" for message in selected)
    assert all(
        message.fix_tags == {35: ["D"], 55: ["AAPL"]}
        for message in selected
    )
    assert recorder.target_path == target_path
    assert recorder.start_unix == 10
    assert recorder.end_unix == 30
    assert (
        recorder.snapshot_frequency
        == DEFAULT_SNAPSHOT_FREQUENCY
    )
    hints = get_type_hints(BookRecorder)
    assert hints["target_path"] is Path
    assert hints["start_unix"] is int
    assert hints["end_unix"] is int
    assert hints["snapshot_frequency"] is int


def test_book_recorder_allows_an_empty_interval(
    tmp_path: Path,
) -> None:
    target_path = tmp_path / "messages"
    message = _message(10)
    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        return_value=message,
    ):
        MessageRecorder(
            [_zip_content(1)],
            target_path=target_path,
        ).write_to_path()

    recorder = BookRecorder(
        target_path,
        start_unix=10,
        end_unix=10,
    )

    assert list(recorder.read_messages()) == []


def test_book_recorder_reads_grouped_instruments_and_sorted_dates(
    tmp_path: Path,
) -> None:
    day = 86_400_000_000_000
    messages = [
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=LATE|55=MSFT|54=1|44=20|38=1|",
            unix=day + 20,
            runix=day + 20,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=EARLY|55=MSFT|54=1|44=10|38=1|",
            unix=10,
            runix=10,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=AAPL|55=AAPL|54=1|44=15|38=1|",
            unix=15,
            runix=15,
        ),
    ]
    assert all(isinstance(message, Message) for message in messages)
    target_path = tmp_path / "messages"
    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        side_effect=messages,
    ):
        MessageRecorder(
            [_zip_content(3)],
            target_path=target_path,
        ).write_to_path(row_size=1)

    recorder = BookRecorder(
        target_path,
        start_unix=0,
        end_unix=2 * day,
    )

    assert recorder.instrument_symbols() == ("AAPL", "MSFT")
    assert [
        message.unix
        for message in recorder.read_instrument_messages("MSFT")
    ] == [10, day + 20]
    assert [
        message.instrument_symbol
        for message in recorder.read_messages()
    ] == ["AAPL", "MSFT", "MSFT"]


def test_book_recorder_validates_its_window_and_path(
    tmp_path: Path,
) -> None:
    with pytest.raises(TypeError, match="start_unix"):
        BookRecorder(
            tmp_path,
            start_unix=1.5,  # type: ignore[arg-type]
            end_unix=2,
        )
    with pytest.raises(TypeError, match="end_unix"):
        BookRecorder(
            tmp_path,
            start_unix=1,
            end_unix="2",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="end_unix"):
        BookRecorder(
            tmp_path,
            start_unix=2,
            end_unix=1,
        )
    with pytest.raises(TypeError, match="snapshot_frequency"):
        BookRecorder(
            tmp_path,
            start_unix=1,
            end_unix=2,
            snapshot_frequency=1.5,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="snapshot_frequency"):
        BookRecorder(
            tmp_path,
            start_unix=1,
            end_unix=2,
            snapshot_frequency=0,
        )

    missing = BookRecorder(
        tmp_path / "missing",
        start_unix=1,
        end_unix=2,
    )
    with pytest.raises(FileNotFoundError):
        next(missing.read_messages())


def test_instrument_book_recorder_yields_changed_unique_times(
    tmp_path: Path,
) -> None:
    messages = [
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=B1|55=AAPL|54=1|15=USD|44=10|38=2|",
            unix=10,
            runix=10,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=A1|55=AAPL|54=2|15=USD|44=11|38=3|",
            unix=10,
            runix=10,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=8|17=E1|55=AAPL|54=1|15=USD|31=10|32=1|",
            unix=20,
            runix=20,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=OTHER|55=MSFT|54=1|44=9|38=1|",
            unix=30,
            runix=30,
        ),
    ]
    assert all(isinstance(message, Message) for message in messages)

    recorder = InstrumentBookRecorder("AAPL", messages)  # type: ignore[arg-type]
    books = list(recorder)

    assert [book.unix for book in books] == [10, 20]
    assert [len(book.bid.orders) for book in books] == [1, 0]
    assert [len(book.ask.orders) for book in books] == [1, 0]
    assert [len(book.bid.executions) for book in books] == [0, 1]
    assert [book.bid.order_count() for book in books] == [1, 1]
    assert [book.ask.order_count() for book in books] == [1, 1]
    assert books[0] is not books[1]
    assert recorder.instrument_symbol == "AAPL"

    batches = list(recorder.to_arrow_batches(row_size=1))
    assert [batch.num_rows for batch in batches] == [1, 1]
    assert batches[0].column("bid_px")[0].as_py() == 10
    assert batches[0].column("bid_count")[0].as_py() == 1
    assert batches[0].column("ask_count")[0].as_py() == 1
    assert batches[0].column("bid_qty")[0].as_py() == 2
    assert batches[0].column("ask_qty")[0].as_py() == 3
    assert (
        batches[0].column("bid_last_best_px")[0].as_py()
        == Decimal("10")
    )
    assert (
        batches[0].column("ask_last_best_px")[0].as_py()
        == Decimal("11")
    )
    assert batches[0].column("vwap")[0].as_py() == Decimal("10.6")
    assert batches[0].column("ccy")[0].as_py() == int(Currency.USD)
    assert batches[0].column("unit")[0].as_py() == "SHARE"
    assert batches[1].column("bid_ccy")[0].as_py() == int(Currency.USD)
    assert batches[1].column("bid_unit")[0].as_py() == "SHARE"
    assert batches[0].column("last_exec_px")[0].as_py() is None
    assert batches[1].column("last_exec_px")[0].as_py() == 10
    assert batches[0].column("bid_last_px")[0].as_py() is None
    assert batches[1].column("bid_last_px")[0].as_py() == 10
    assert (
        batches[1].column("bid_last_ccy")[0].as_py()
        == int(Currency.USD)
    )
    assert batches[1].column("bid_last_unit")[0].as_py() == "SHARE"
    assert batches[1].column("ask_last_px")[0].as_py() is None
    assert batches[0].column("spread")[0].as_py() == 1
    assert batches[0].column("mid_px")[0].as_py() == Decimal("10.5")
    assert batches[0].column("bid_limits")[0].as_py()[0]["px"] == 10
    assert (
        batches[0]
        .column("bid_limits")[0]
        .as_py()[0]["indicative"]
        is False
    )
    bid_live_order = batches[0].column("bid_live_orders")[0].as_py()[0]
    assert bid_live_order["symbol"] == "AAPL"
    assert bid_live_order["side"] is not None
    assert bid_live_order["px"] == 10
    assert bid_live_order["qty"] == 2
    assert bid_live_order["order_id"] is None
    assert bid_live_order["client_id"] == "B1"
    assert bid_live_order["reject_reason"] is None
    assert bid_live_order["indicative"] is False
    assert batches[0].column("bid_order_events")[0].as_py() == [
        bid_live_order
    ]
    assert batches[1].column("bid_order_events")[0].as_py() == []
    bid_execution = (
        batches[1].column("bid_executions")[0].as_py()[0]
    )
    assert bid_execution["hash"] == messages[2].hash
    assert bid_execution["side"] is not None
    assert bid_execution["px"] == 10
    assert bid_execution["qty"] == 1
    assert bid_execution["orders"] == []
    output_path = recorder.write_to_path(tmp_path / "books")
    partition_path = (
        output_path
        / "instrument=AAPL"
        / "unix_date=1970-01-01"
    )
    assert list(partition_path.glob("*.parquet"))
    table = ds.dataset(
        output_path,
        format="parquet",
        partitioning="hive",
    ).to_table()
    assert table.num_rows == 2
    assert table.column("unix").to_pylist() == [10, 20]
    assert table.column("instrument").to_pylist() == ["AAPL", "AAPL"]


def test_instrument_book_recorder_replaces_matching_partitions(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "books"
    first_messages = [
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=FIRST|55=AAPL|54=1|44=10|38=2|",
            unix=10,
            runix=10,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=G|11=FIRST|55=AAPL|54=1|44=11|38=2|",
            unix=20,
            runix=20,
        ),
    ]
    replacement = Message.from_fix_line(
        "8=FIX.4.4|35=D|11=ONLY|55=AAPL|54=1|44=12|38=4|",
        unix=30,
        runix=30,
    )
    assert all(isinstance(message, Message) for message in first_messages)
    assert isinstance(replacement, Message)

    InstrumentBookRecorder(
        "AAPL",
        first_messages,  # type: ignore[arg-type]
    ).write_to_path(output_path, row_size=1)
    InstrumentBookRecorder(
        "AAPL",
        [replacement],
    ).write_to_path(output_path, row_size=1)

    table = ds.dataset(
        output_path,
        format="parquet",
        partitioning="hive",
    ).to_table()
    assert table.num_rows == 1
    assert table.column("unix").to_pylist() == [30]
    assert table.column("bid_count").to_pylist() == [1]


def test_book_discovery_recorder_explodes_persisted_event_tables(
    tmp_path: Path,
) -> None:
    messages = [
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=B1|55=AAPL|54=1|44=10|38=2|",
            unix=10,
            runix=10,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=8|17=E1|55=AAPL|54=1|31=10|32=1|",
            unix=20,
            runix=20,
        ),
    ]
    assert all(isinstance(message, Message) for message in messages)
    book_path = InstrumentBookRecorder(
        "AAPL",
        messages,  # type: ignore[arg-type]
    ).write_to_path(tmp_path / "book")
    recorder = BookDiscoveryRecorder(book_path)

    order_batches = list(recorder.to_order_batches(row_size=1))
    execution_batches = list(
        recorder.to_execution_batches(row_size=1)
    )
    trade_batches = list(recorder.to_trade_batches(row_size=1))

    assert sum(batch.num_rows for batch in order_batches) == 1
    assert sum(batch.num_rows for batch in execution_batches) == 1
    assert sum(batch.num_rows for batch in trade_batches) == 1
    assert recorder.order_schema().field("order_id") is not None
    assert recorder.execution_schema().field("orders") is not None
    assert recorder.trade_schema().field("buy_executions") is not None
    order_path, execution_path, trade_path = recorder.write_to_paths(
        tmp_path / "order",
        tmp_path / "execution",
        tmp_path / "trade",
        row_size=1,
    )
    orders = ds.dataset(
        order_path,
        format="parquet",
        partitioning="hive",
    ).to_table()
    executions = ds.dataset(
        execution_path,
        format="parquet",
        partitioning="hive",
    ).to_table()
    trades = ds.dataset(
        trade_path,
        format="parquet",
        partitioning="hive",
    ).to_table()

    assert orders.num_rows == 1
    assert orders.column("book_unix").to_pylist() == [10]
    assert orders.column("instrument").to_pylist() == ["AAPL"]
    assert orders.column("unix_date").to_pylist() == ["1970-01-01"]
    assert orders.column("qty").to_pylist() == [Decimal("2")]
    assert executions.num_rows == 1
    assert executions.column("book_unix").to_pylist() == [20]
    assert executions.column("instrument").to_pylist() == ["AAPL"]
    assert executions.column("qty").to_pylist() == [Decimal("1")]
    assert trades.num_rows == 1
    assert trades.column("buy_count").to_pylist() == [1]
    assert trades.column("sell_count").to_pylist() == [0]
    assert trades.column("buy_qty").to_pylist() == [Decimal("1")]
    assert trades.column("net_qty").to_pylist() == [Decimal("1")]
    assert len(trades.column("buy_executions")[0].as_py()) == 1


def test_book_discovery_recorder_validates_paths_and_batches(
    tmp_path: Path,
) -> None:
    missing = BookDiscoveryRecorder(tmp_path / "missing")
    with pytest.raises(FileNotFoundError):
        next(missing.to_order_batches())
    with pytest.raises(TypeError, match="row_size"):
        next(missing.to_execution_batches(row_size=1.5))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="row_size"):
        next(missing.to_execution_batches(row_size=0))
    with pytest.raises(TypeError, match="row_size"):
        next(missing.to_trade_batches(row_size=1.5))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="row_size"):
        next(missing.to_trade_batches(row_size=0))
    with pytest.raises(ValueError, match="must be different"):
        missing.write_to_paths(tmp_path / "same", tmp_path / "same")


def test_instrument_book_recorder_replays_fix_order_lifecycles() -> None:
    new_order = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|49=BUYER|56=VENUE|"
            "11=CLIENT-1|55=AAPL|54=1|44=100|38=5|"
        ),
        unix=10,
        runix=10,
    )
    acknowledgement = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=VENUE|56=BUYER|"
            "11=CLIENT-1|37=ORDER-1|150=0|39=0|55=AAPL|54=1|"
        ),
        unix=20,
        runix=20,
    )
    cancellation = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=VENUE|56=BUYER|"
            "11=CLIENT-1|37=ORDER-1|150=4|39=4|55=AAPL|54=1|"
        ),
        unix=30,
        runix=30,
    )
    assert isinstance(new_order, Message)
    assert isinstance(acknowledgement, Message)
    assert isinstance(cancellation, Message)

    books = list(
        InstrumentBookRecorder(
            "AAPL",
            [new_order, acknowledgement, cancellation],
        )
    )

    assert [book.unix for book in books] == [10, 20, 30]
    assert [len(book.bid.orders) for book in books] == [1, 1, 1]
    assert [len(book.bid.executions) for book in books] == [0, 0, 0]
    assert [book.bid.order_count() for book in books] == [1, 1, 0]
    assert books[1].bid.orders[0].px == Decimal("100")
    assert books[1].bid.orders[0].qty == Decimal("5")
    assert books[1].bid.orders[0].version == 1
    assert books[2].bid.orders[0].state is State.CANCELLED
    assert books[2].bid.orders[0].version == 2


def test_instrument_book_recorder_carries_side_last_trade_price() -> None:
    trade = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|150=F|39=1|17=EXEC-1|"
            "55=EURUSD|54=1|31=1.0825|32=1|"
        ),
        unix=10,
        runix=10,
    )
    unpriced_order = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|11=ORDER-1|"
            "55=EURUSD|54=1|38=4|"
        ),
        unix=20,
        runix=20,
    )
    assert isinstance(trade, Message)
    assert isinstance(unpriced_order, Message)

    books = list(
        InstrumentBookRecorder(
            "EURUSD",
            [trade, unpriced_order],
        ).read_books()
    )

    assert len(books) == 2
    assert books[0].bid.last_px == Decimal("1.0825")
    assert books[1].bid.last_px == Decimal("1.0825")
    assert books[1].bid.orders[0].px == Decimal("1.0825")
    assert books[1].bid.best_px() == Decimal("1.0825")
    assert books[1].ask.last_px is None


def test_msft_fill_lifecycle_is_complete_in_flattened_tables(
    tmp_path: Path,
) -> None:
    lines = (
        "2023-03-09 09:44:16.207 [SystemC] (INFO) : "
        "8=FIX.4.4|35=D|34=181|49=SystemC|"
        "52=20230309-09:44:16.207|56=DEST|11=c0114d7a|"
        "1=ACC003|55=MSFT|54=2|15=USD|"
        "60=20230309-09:44:16.207|44=433.70|59=1|102=Y|",
        "2023-03-09 09:44:16.360 [SystemC] (INFO) : "
        "8=FIX.4.4|35=8|34=182|49=DEST|"
        "52=20230309-09:44:16.207|56=SystemC|"
        "17=6ac6c2ff|11=c0114d7a|37=bdab2118|"
        "150=0|39=0|1=ACC003|55=MSFT|54=2|15=USD|"
        "60=2023-03-09-09:44:16.360|",
        "2023-03-09 09:44:42.317 [SystemC] (INFO) : "
        "8=FIX.4.4|35=8|34=183|49=DEST|"
        "52=20230309-09:44:16.207|56=SystemC|"
        "17=edc88fc5|11=c0114d7a|37=bdab2118|"
        "150=F|39=2|1=ACC003|55=MSFT|54=2|15=USD|"
        "60=2023-03-09-09:44:42.317|31=435.00|32=1|",
    )
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        archive.writestr("msft.txt", "\n".join(lines))

    message_path = MessageRecorder(
        [content.getvalue()],
        target_path=tmp_path / "message",
    ).write_to_path()
    book_path = BookRecorder(
        message_path,
        start_unix=0,
        end_unix=2**63 - 1,
    ).write_books_to_path(tmp_path / "book")
    discovery = BookDiscoveryRecorder(book_path)
    order_path, execution_path = discovery.write_to_paths(
        tmp_path / "order",
        tmp_path / "execution",
    )

    books = ds.dataset(
        book_path,
        format="parquet",
        partitioning="hive",
    ).to_table().sort_by("unix")
    orders = ds.dataset(
        order_path,
        format="parquet",
        partitioning="hive",
    ).to_table().sort_by("book_unix")
    executions = ds.dataset(
        execution_path,
        format="parquet",
        partitioning="hive",
    ).to_table()

    assert books.num_rows == 3
    assert books.column("ask_count").to_pylist() == [1, 1, 0]
    assert books.column("ask_px").to_pylist() == [
        Decimal("433.70"),
        Decimal("433.70"),
        None,
    ]
    assert books.column("ask_last_best_px").to_pylist() == [
        Decimal("433.70"),
        Decimal("433.70"),
        Decimal("433.70"),
    ]
    assert books.column("mid_px").to_pylist() == [
        Decimal("433.70"),
        Decimal("433.70"),
        Decimal("433.70"),
    ]
    assert books.column("ask_last_px").to_pylist() == [
        None,
        None,
        Decimal("433.70"),
    ]
    assert orders.num_rows == 3
    assert orders.column("client_id").to_pylist() == ["c0114d7a"] * 3
    assert orders.column("px").to_pylist() == [Decimal("433.70")] * 3
    assert orders.column("qty").to_pylist() == [
        Decimal(1),
        Decimal(1),
        Decimal(0),
    ]
    assert orders.column("state").to_pylist() == [
        int(State.CREATED),
        int(State.ACTIVE),
        int(State.FILLED),
    ]
    assert executions.num_rows == 1
    assert executions.column("px").to_pylist() == [Decimal("433.70")]
    assert executions.column("qty").to_pylist() == [Decimal(1)]
    assert executions.column("state").to_pylist() == [int(State.FILLED)]
    assert executions.column("orders")[0].as_py()


def test_filled_execution_closes_linked_order_without_last_quantity() -> None:
    new_order = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|49=BUYER|56=VENUE|"
            "11=CLIENT-1|55=AAPL|54=1|44=100|"
        ),
        unix=10,
        runix=10,
    )
    fill = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=VENUE|56=BUYER|"
            "11=CLIENT-1|37=ORDER-1|17=EXEC-1|"
            "150=F|39=2|55=AAPL|54=1|31=101|32=1|"
        ),
        unix=20,
        runix=20,
    )
    assert isinstance(new_order, Message)
    assert isinstance(fill, Message)

    books = list(
        InstrumentBookRecorder("AAPL", [new_order, fill])
    )

    assert [book.unix for book in books] == [10, 20]
    assert [book.bid.order_count() for book in books] == [1, 0]
    assert len(books[1].bid.executions) == 1
    assert len(books[1].bid.orders) == 1
    assert books[1].bid.orders[0].state is State.FILLED
    assert books[1].bid.orders[0].qty == Decimal(0)
    assert books[1].bid.executions[0].version == 0
    assert books[1].bid.executions[0].punix is None
    assert books[1].bid.executions[0].px == Decimal("100")


def test_instrument_book_recorder_requires_sorted_messages() -> None:
    messages = [
        _message(20),
        _message(10),
    ]

    with pytest.raises(ValueError, match="sorted"):
        list(InstrumentBookRecorder("AAPL", messages))
    with pytest.raises(TypeError, match="Messages"):
        list(InstrumentBookRecorder("AAPL", [object()]))  # type: ignore[list-item]
    with pytest.raises(ValueError, match="instrument_symbol"):
        InstrumentBookRecorder("", [])
    with pytest.raises(TypeError, match="snapshot_frequency"):
        InstrumentBookRecorder(
            "AAPL",
            [],
            snapshot_frequency=1.5,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="snapshot_frequency"):
        InstrumentBookRecorder(
            "AAPL",
            [],
            snapshot_frequency=0,
        )


def test_instrument_book_recorder_forces_exact_frequency_snapshots(
    tmp_path: Path,
) -> None:
    hour = DEFAULT_SNAPSHOT_FREQUENCY
    minute = 60 * 1_000_000_000
    first_unix = 10 * minute
    second_unix = 2 * hour + 10 * minute
    messages = [
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=B1|55=AAPL|54=1|44=10|38=2|",
            unix=first_unix,
            runix=first_unix,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=G|11=B1|55=AAPL|54=1|44=11|38=2|",
            unix=second_unix,
            runix=second_unix,
        ),
    ]
    assert all(isinstance(message, Message) for message in messages)

    books = list(
        InstrumentBookRecorder(
            "AAPL",
            messages,  # type: ignore[arg-type]
            end_unix=4 * hour,
        )
    )

    assert [book.unix for book in books] == [
        first_unix,
        hour,
        2 * hour,
        second_unix,
        3 * hour,
    ]
    assert [book.sunix for book in books] == [
        None,
        first_unix,
        first_unix,
        None,
        second_unix,
    ]
    assert [book.bid.order_count() for book in books] == [1] * 5
    assert [book.bid.best_px() for book in books] == [
        Decimal("10"),
        Decimal("10"),
        Decimal("10"),
        Decimal("11"),
        Decimal("11"),
    ]
    assert [len(book.bid.orders) for book in books] == [
        1,
        0,
        0,
        1,
        0,
    ]
    assert all(not book.bid.executions for book in books)
    assert books[3].bid.orders[0].version == 1
    assert books[3].bid.orders[0].punix == first_unix
    table = ds.dataset(
        InstrumentBookRecorder(
            "AAPL",
            messages,  # type: ignore[arg-type]
            end_unix=4 * hour,
        ).write_to_path(
            tmp_path / "frequency-books"
        ),
        format="parquet",
        partitioning="hive",
    ).to_table()
    assert table.column("sunix").to_pylist() == [
        None,
        first_unix,
        first_unix,
        None,
        second_unix,
    ]


def test_frequency_snapshot_skips_exact_events_and_empty_books() -> None:
    hour = DEFAULT_SNAPSHOT_FREQUENCY
    minute = 60 * 1_000_000_000
    live_messages = [
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=B1|55=AAPL|54=1|44=10|38=2|",
            unix=10 * minute,
            runix=10 * minute,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=G|11=B1|55=AAPL|54=1|44=11|38=2|",
            unix=hour,
            runix=hour,
        ),
    ]
    empty_messages = [
        Message.from_fix_line(
            "8=FIX.4.4|35=D|11=B2|55=AAPL|54=1|44=10|38=0|",
            unix=10 * minute,
            runix=10 * minute,
        ),
        Message.from_fix_line(
            "8=FIX.4.4|35=0|55=AAPL|",
            unix=2 * hour,
            runix=2 * hour,
        ),
    ]

    live_books = list(
        InstrumentBookRecorder(
            "AAPL",
            live_messages,  # type: ignore[arg-type]
        )
    )
    empty_books = list(
        InstrumentBookRecorder(
            "AAPL",
            empty_messages,  # type: ignore[arg-type]
        )
    )

    assert [book.unix for book in live_books] == [
        10 * minute,
        hour,
    ]
    assert [book.unix for book in empty_books] == [10 * minute]
    assert empty_books[0].bid.order_count() == 0
