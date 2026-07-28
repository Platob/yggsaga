from dataclasses import fields
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import get_type_hints
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
import pytest

from saga import Message, MessageRecorder, RecordType, Side
from tests.resources import FIX_LOG_ARCHIVE, persisted_fix_log


def _zip_content(*lines: bytes) -> bytes:
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        archive.writestr("folder/", b"")
        archive.writestr("folder/messages.txt", b"\n".join(lines))
    return content.getvalue()


def _first_log_line() -> bytes:
    with persisted_fix_log().open("rb") as lines:
        return next(lines).rstrip(b"\r\n")


def test_recorder_exposes_the_message_arrow_schema() -> None:
    schema = MessageRecorder.message_schema()

    assert schema.names == [field.name for field in fields(Message)]
    assert schema.field("hash") == pa.field(
        "hash",
        pa.int64(),
        nullable=False,
    )
    assert schema.field("rtype") == pa.field(
        "rtype",
        pa.int64(),
        nullable=False,
    )
    assert schema.field("fix_version") == pa.field(
        "fix_version",
        pa.string(),
    )
    assert schema.field("sender_session_code") == pa.field(
        "sender_session_code",
        pa.string(),
    )
    assert schema.field("target_session_code") == pa.field(
        "target_session_code",
        pa.string(),
    )
    assert schema.field("px").type == pa.decimal128(38, 18)
    assert schema.field("fix_errors").type == pa.map_(
        pa.int32(),
        pa.string(),
    )
    assert schema.field("fix_tags") == pa.field(
        "fix_tags",
        pa.map_(pa.int32(), pa.list_(pa.string())),
        nullable=False,
    )


def test_recorder_reads_zip_paths_as_bounded_arrow_batches() -> None:
    recorder = MessageRecorder([FIX_LOG_ARCHIVE])

    batches = list(recorder.to_arrow_batches(row_size=1024))

    assert [batch.num_rows for batch in batches] == [
        1024,
        1024,
        1024,
        406,
    ]
    assert all(
        batch.schema == MessageRecorder.message_schema()
        for batch in batches
    )
    assert batches[0].column("symbol")[0].as_py() == "BTCUSD"
    assert (
        batches[0].column("instrument_symbol")[0].as_py()
        == "BTCUSD"
    )
    assert batches[0].column("fix_version")[0].as_py() == "FIX.4.2"
    assert batches[0].column("fix_tags")[0].as_py()[0] == (
        8,
        ["FIX.4.2"],
    )


def test_recorder_accepts_paths_and_in_memory_zip_contents() -> None:
    recorder = MessageRecorder(
        target_path="demo/messages",
        start_unix=0,
        end_unix=2**63,
    )

    result = recorder.add_zips(
        [FIX_LOG_ARCHIVE, FIX_LOG_ARCHIVE.read_bytes()]
    )
    batches = recorder.to_arrow_batches(row_size=3000)

    assert result is recorder
    assert recorder.target_path == Path("demo/messages")
    assert recorder.start_unix == 0
    assert recorder.end_unix == 2**63
    hints = get_type_hints(MessageRecorder)
    assert hints["target_path"] == Path | None
    assert hints["start_unix"] == int | None
    assert hints["end_unix"] == int | None
    assert recorder.zip_sources == (
        FIX_LOG_ARCHIVE,
        FIX_LOG_ARCHIVE.read_bytes(),
    )
    assert [batch.num_rows for batch in batches] == [3000, 478]


def test_recorder_detects_plain_text_paths_and_contents(
    tmp_path: Path,
) -> None:
    line = (
        b"2023-03-09 09:44:16.207 [SystemC] (INFO) : "
        b"8=FIX.4.4|35=D|11=TEXT-1|55=MSFT|54=2|"
        b"60=20230309-09:44:16.207|44=433.70|38=2|"
    )
    text_path = tmp_path / "capture.log"
    text_path.write_bytes(line + b"\n")
    recorder = MessageRecorder(
        [text_path, line.decode("utf-8")]
    )

    table = pa.Table.from_batches(recorder.to_arrow_batches())

    assert table.num_rows == 1
    assert recorder.sources == (
        text_path,
        line,
    )
    assert table.column("instrument_symbol").to_pylist() == ["MSFT"]


def test_recorder_combines_custom_and_randomized_messages(
    tmp_path: Path,
) -> None:
    custom = Message.from_fix_line(
        "8=FIX.4.4|35=D|11=CUSTOM-1|55=AAPL|54=1|44=150|38=5|",
        unix=100,
        runix=100,
    )
    assert isinstance(custom, Message)
    recorder = MessageRecorder()

    assert recorder.add_messages([custom]) is recorder
    randomized = recorder.randomize_messages(
        3,
        seed=17,
        start_unix=200,
        instrument_symbols=("MSFT",),
    )
    assert isinstance(randomized, list)
    assert len(randomized) == 3
    assert recorder.messages == (custom, *randomized)

    table = pa.Table.from_batches(recorder.to_arrow_batches())

    assert table.num_rows == 4
    assert table.column("unix").to_pylist() == [
        100,
        200,
        1_000_200,
        2_000_200,
    ]
    assert table.column("instrument_symbol").to_pylist() == [
        "AAPL",
        "MSFT",
        "MSFT",
        "MSFT",
    ]
    dataset = ds.dataset(
        recorder.write_to_path(tmp_path / "custom-message"),
        format="parquet",
        partitioning="hive",
    ).to_table()
    assert dataset.num_rows == 4
    assert set(dataset.column("instrument").to_pylist()) == {
        "AAPL",
        "MSFT",
    }


def test_recorder_normalizes_linked_new_acknowledged_and_filled_order() -> None:
    capture = _zip_content(
        (
            b"2023-03-09 09:44:16.207 [SystemC] (INFO) : "
            b"8=FIX.4.4|35=D|34=181|49=SystemC|"
            b"52=20230309-09:44:16.207|56=DEST|11=c0114d7a|"
            b"1=ACC003|55=MSFT|54=2|15=USD|"
            b"60=20230309-09:44:16.207|44=433.70|59=1|102=Y|"
        ),
        (
            b"2023-03-09 09:44:16.360 [SystemC] (INFO) : "
            b"8=FIX.4.4|35=8|34=182|49=DEST|"
            b"52=20230309-09:44:16.207|56=SystemC|"
            b"17=6ac6c2ff|11=c0114d7a|37=bdab2118|"
            b"150=0|39=0|1=ACC003|55=MSFT|54=2|15=USD|"
            b"60=2023-03-09-09:44:16.360|"
        ),
        (
            b"2023-03-09 09:44:42.317 [SystemC] (INFO) : "
            b"8=FIX.4.4|35=8|34=183|49=DEST|"
            b"52=20230309-09:44:16.207|56=SystemC|"
            b"17=edc88fc5|11=c0114d7a|37=bdab2118|"
            b"150=F|39=2|1=ACC003|55=MSFT|54=2|15=USD|"
            b"60=2023-03-09-09:44:42.317|"
        ),
    )

    rows = pa.Table.from_batches(
        MessageRecorder([capture]).to_arrow_batches()
    ).to_pylist()

    assert len(rows) == 4
    orders = [
        row for row in rows if row["rtype"] == int(RecordType.ORDER)
    ]
    executions = [
        row
        for row in rows
        if row["rtype"] == int(RecordType.EXECUTION)
    ]
    assert len(orders) == 3
    assert len(executions) == 1
    assert {row["xhash"] for row in orders} == {orders[0]["xhash"]}
    assert orders[0]["px"] == Decimal("433.70")
    assert orders[0]["qty"] == Decimal(1)
    assert orders[1]["px"] is None
    assert orders[1]["qty"] is None
    assert orders[2]["qty"] == Decimal(0)
    assert executions[0]["px"] is None
    assert executions[0]["qty"] is None


def test_message_recorder_filters_a_half_open_unix_interval() -> None:
    messages = [
        Message(
            hash=unix,
            xhash=unix,
            unix=unix,
            runix=unix,
        )
        for unix in (9, 10, 20, 30)
    ]
    recorder = MessageRecorder(
        [_zip_content(b"9", b"10", b"20", b"30")],
        start_unix=10,
        end_unix=30,
    )

    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        side_effect=messages,
    ):
        table = pa.Table.from_batches(
            recorder.to_arrow_batches()
        )

    assert table.column("unix").to_pylist() == [10, 20]


def test_recorder_flushes_sorted_and_deduplicated_messages() -> None:
    first_line = _first_log_line()
    with persisted_fix_log().open("rb") as lines:
        next(lines)
        second_line = next(lines).rstrip(b"\r\n")
    later = Message.from_fix_log_line(first_line, unix=20)
    earlier = Message.from_fix_log_line(second_line, unix=10)
    assert isinstance(later, Message)
    assert isinstance(earlier, Message)
    recorder = MessageRecorder(
        [_zip_content(b"later", b"earlier", b"duplicate")]
    )

    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        side_effect=(later, earlier, earlier),
    ):
        table = pa.Table.from_batches(recorder.to_arrow_batches())

    assert table.num_rows == 2
    assert table.column("hash").to_pylist() == [
        earlier.hash,
        later.hash,
    ]


def test_recorder_deduplicates_hashes_within_each_record_type() -> None:
    order = Message(
        hash=10,
        xhash=10,
        unix=10,
        runix=10,
        rtype=RecordType.ORDER,
    )
    session = Message(
        hash=10,
        xhash=20,
        unix=10,
        runix=10,
        rtype=RecordType.SESSION,
    )
    recorder = MessageRecorder([_zip_content(b"order", b"execution")])

    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        side_effect=(order, session),
    ):
        table = pa.Table.from_batches(recorder.to_arrow_batches())

    assert table.num_rows == 2
    assert table.column("hash").to_pylist() == [10, 10]
    assert table.column("rtype").to_pylist() == [
        int(RecordType.SESSION),
        int(RecordType.ORDER),
    ]


def test_recorder_splits_two_sided_execution_messages() -> None:
    execution = Message.from_fix_line(
        "8=FIX.4.4|35=8|17=EXEC-1|55=AAPL|54=8|31=10|32=2|",
        unix=10,
        runix=11,
    )
    assert isinstance(execution, Message)
    recorder = MessageRecorder([_zip_content(b"execution")])

    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        return_value=execution,
    ):
        table = pa.Table.from_batches(recorder.to_arrow_batches())

    assert table.num_rows == 4
    assert table.column("rtype").to_pylist() == [
        int(RecordType.ORDER),
        int(RecordType.ORDER),
        int(RecordType.EXECUTION),
        int(RecordType.EXECUTION),
    ]
    assert table.column("side").to_pylist() == [
        int(Side.BUY),
        int(Side.SELL),
        int(Side.BUY),
        int(Side.SELL),
    ]
    assert len(set(table.column("hash").to_pylist())) == 4
    assert len(set(table.column("xhash").to_pylist())) == 4
    assert len(set(map(repr, table.column("fix_tags").to_pylist()))) == 1


def test_recorder_emits_order_and_execution_with_session_routing() -> None:
    execution = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=BUYER|56=VENUE|"
            "17=EXEC-1|11=ORDER-1|55=AAPL|54=1|"
            "39=1|44=10|151=7|31=10|32=3|"
        ),
        unix=10,
        runix=11,
    )
    assert isinstance(execution, Message)
    recorder = MessageRecorder([_zip_content(b"execution")])

    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        return_value=execution,
    ):
        table = pa.Table.from_batches(recorder.to_arrow_batches())

    assert table.column("rtype").to_pylist() == [
        int(RecordType.ORDER),
        int(RecordType.EXECUTION),
    ]
    assert table.column("sender_session_code").to_pylist() == [
        "BUYER",
        "BUYER",
    ]
    assert table.column("target_session_code").to_pylist() == [
        "VENUE",
        "VENUE",
    ]
    assert table.column("qty").to_pylist() == [
        Decimal("7"),
        Decimal("3"),
    ]
    assert len(set(table.column("hash").to_pylist())) == 2


def test_terminal_priced_execution_emits_zero_order_and_unit_execution() -> None:
    execution = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|17=EXEC-1|11=ORDER-1|"
            "55=AAPL|54=1|150=F|39=2|44=10|31=10|"
        ),
        unix=10,
        runix=11,
    )
    assert isinstance(execution, Message)
    recorder = MessageRecorder([_zip_content(b"execution")])

    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        return_value=execution,
    ):
        table = pa.Table.from_batches(recorder.to_arrow_batches())

    assert table.column("rtype").to_pylist() == [
        int(RecordType.ORDER),
        int(RecordType.EXECUTION),
    ]
    assert table.column("qty").to_pylist() == [
        Decimal(0),
        Decimal(1),
    ]


def test_recorder_batches_by_accumulated_source_bytes() -> None:
    first_line = _first_log_line()
    with persisted_fix_log().open("rb") as lines:
        next(lines)
        second_line = next(lines).rstrip(b"\r\n")
    recorder = MessageRecorder(
        [_zip_content(first_line, second_line)]
    )

    batches = list(
        recorder.to_arrow_batches(
            row_size=100,
            byte_size=len(first_line),
        )
    )

    assert [batch.num_rows for batch in batches] == [1, 1]
    assert batches[0].column("byte_size")[0].as_py() == len(first_line)
    assert batches[1].column("byte_size")[0].as_py() == len(second_line)


def test_recorder_validates_sources_and_batch_limits(
    tmp_path: Path,
) -> None:
    recorder = MessageRecorder()

    with pytest.raises(TypeError, match="iterable"):
        recorder.add_zips(FIX_LOG_ARCHIVE)
    with pytest.raises(TypeError, match="source"):
        recorder.add_zips([object()])
    assert recorder.add_zips([object()], default=None) is None
    with pytest.raises(TypeError, match="row_size"):
        recorder.to_arrow_batches(row_size=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="row_size"):
        recorder.to_arrow_batches(row_size=0)
    with pytest.raises(TypeError, match="byte_size"):
        recorder.to_arrow_batches(byte_size=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="byte_size"):
        recorder.to_arrow_batches(byte_size=0)
    with pytest.raises(TypeError, match="start_unix"):
        MessageRecorder(start_unix=1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="end_unix"):
        MessageRecorder(end_unix="3")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="end_unix"):
        MessageRecorder(start_unix=3, end_unix=2)
    with pytest.raises(ValueError, match="target_path"):
        recorder.write_to_path()

    missing = MessageRecorder([tmp_path / "missing.zip"])
    with pytest.raises(FileNotFoundError):
        next(missing.to_arrow_batches())

    invalid = MessageRecorder([b"not a zip"])
    with pytest.raises(ValueError, match="FIX log line"):
        next(invalid.to_arrow_batches())


def test_recorder_propagates_invalid_fix_lines() -> None:
    recorder = MessageRecorder(
        [_zip_content(b"not a captured FIX log line")]
    )

    with pytest.raises(ValueError, match="separator"):
        next(recorder.to_arrow_batches())


def test_message_recorder_writes_hive_partitioned_parquet(
    tmp_path: Path,
) -> None:
    market = Message.from_fix_log_line(_first_log_line())
    account = market.replace(
        hash=market.hash + 1,
        rtype=RecordType.ACCOUNT,
    )
    instrument = market.replace(
        hash=market.hash + 2,
        rtype=RecordType.INSTRUMENT,
    )
    security = market.replace(
        hash=market.hash + 3,
        rtype=RecordType.SECURITY,
    )
    unknown = market.replace(
        hash=market.hash + 4,
        rtype=RecordType.UNKNOWN,
        fix_tags={**market.fix_tags, 35: ["Z"]},
    )
    assert isinstance(market, Message)
    assert isinstance(account, Message)
    assert isinstance(instrument, Message)
    assert isinstance(security, Message)
    assert isinstance(unknown, Message)
    output_path = tmp_path / "messages"
    recorder = MessageRecorder(
        [
            _zip_content(
                b"market",
                b"account",
                b"instrument",
                b"security",
                b"unknown",
            )
        ],
        target_path=output_path,
    )

    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        side_effect=(
            market,
            account,
            instrument,
            security,
            unknown,
        ),
    ):
        result = recorder.write_to_path(
            row_size=1,
            byte_size=1024,
        )

    assert result == output_path
    market_path = (
        output_path
        / "cat=market"
        / "instrument=BTCUSD"
        / "unix_date=2023-03-09"
    )
    account_path = (
        output_path
        / "cat=account"
        / "instrument=BTCUSD"
        / "unix_date=2023-03-09"
    )
    instrument_path = (
        output_path
        / "cat=instrument"
        / "instrument=BTCUSD"
        / "unix_date=2023-03-09"
    )
    security_path = (
        output_path
        / "cat=security"
        / "instrument=BTCUSD"
        / "unix_date=2023-03-09"
    )
    unknown_path = (
        output_path
        / "cat=unknown"
        / "instrument=BTCUSD"
        / "unix_date=2023-03-09"
    )
    market_files = list(market_path.glob("*.parquet"))
    account_files = list(account_path.glob("*.parquet"))
    instrument_files = list(instrument_path.glob("*.parquet"))
    security_files = list(security_path.glob("*.parquet"))
    unknown_files = list(unknown_path.glob("*.parquet"))
    assert market_files
    assert account_files
    assert instrument_files
    assert security_files
    assert unknown_files
    assert "cat" not in pq.read_schema(market_files[0]).names
    assert "instrument" not in pq.read_schema(market_files[0]).names
    assert "unix_date" not in pq.read_schema(market_files[0]).names
    table = ds.dataset(
        output_path,
        format="parquet",
        partitioning="hive",
    ).to_table()
    assert table.num_rows == 5
    assert set(table.column("cat").to_pylist()) == {
        "account",
        "instrument",
        "market",
        "security",
        "unknown",
    }
    assert table.column("unix_date").to_pylist() == [
        "2023-03-09",
        "2023-03-09",
        "2023-03-09",
        "2023-03-09",
        "2023-03-09",
    ]
    assert set(table.column("rtype").to_pylist()) == {
        int(RecordType.ORDER),
        int(RecordType.ACCOUNT),
        int(RecordType.SECURITY),
        int(RecordType.INSTRUMENT),
        int(RecordType.UNKNOWN),
    }


def test_message_recorder_replaces_matching_partitions(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "messages"
    first = Message.from_fix_line(
        "8=FIX.4.4|35=D|11=FIRST|55=AAPL|54=1|44=10|38=2|",
        unix=1,
        runix=1,
    )
    second = Message.from_fix_line(
        "8=FIX.4.4|35=D|11=SECOND|55=AAPL|54=1|44=11|38=3|",
        unix=2,
        runix=2,
    )
    replacement = Message.from_fix_line(
        "8=FIX.4.4|35=D|11=ONLY|55=AAPL|54=1|44=12|38=4|",
        unix=3,
        runix=3,
    )
    assert isinstance(first, Message)
    assert isinstance(second, Message)
    assert isinstance(replacement, Message)

    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        side_effect=[first, second],
    ):
        MessageRecorder(
            [_zip_content(b"first", b"second")],
            target_path=output_path,
        ).write_to_path(row_size=1)
    with patch(
        "saga.recorder.message.Message.from_fix_log_line",
        return_value=replacement,
    ):
        MessageRecorder(
            [_zip_content(b"replacement")],
            target_path=output_path,
        ).write_to_path(row_size=1)

    table = ds.dataset(
        output_path,
        format="parquet",
        partitioning="hive",
    ).to_table()
    assert table.num_rows == 1
    assert table.column("hash").to_pylist() == [replacement.hash]
    assert table.column("unix").to_pylist() == [replacement.unix]


def test_recorder_delegates_distributed_spark_ingestion() -> None:
    spark = Mock()
    dataframe = Mock()
    recorder = MessageRecorder([_zip_content(_first_log_line())])

    with patch(
        "saga.recorder.spark.SparkRecorder"
    ) as spark_recorder:
        spark_recorder.return_value.to_dataframe.return_value = dataframe
        result = recorder.to_spark(
            spark,
            row_size=1,
            byte_size=1024,
            partitions=2,
        )

    assert result is dataframe
    spark_recorder.assert_called_once_with(
        recorder=recorder,
        spark=spark,
    )
    spark_recorder.return_value.to_dataframe.assert_called_once_with(
        row_size=1,
        byte_size=1024,
        partitions=2,
    )
