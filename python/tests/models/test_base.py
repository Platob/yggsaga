from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from decimal import Decimal
from inspect import isabstract, signature
from typing import get_type_hints

import pytest
from typing_extensions import Self

from saga import Currency, MIC, RecordType, Side, State, TimeInForce
from saga.models.base import (
    Message,
    Record,
    Serializable,
    Sortable,
    int_hash64,
)
from tests.resources import persisted_fix_log


def test_serializable_bridges_to_the_bytes_protocol() -> None:
    class Payload(Serializable):
        def to_bytes(self, default: object = ...) -> bytes:
            return b"message"

    assert bytes(Payload()) == b"message"


def test_serializable_does_not_define_hashing_policies() -> None:
    assert "sha" not in vars(Serializable)
    assert "xxhash" not in vars(Serializable)


def test_int_hash64_returns_signed_64_bit_integers() -> None:
    assert int_hash64(b"message") == 800701444045231354
    assert -(2**63) <= int_hash64(b"negative-example") < 2**63

    with pytest.raises(TypeError):
        int_hash64("message")  # type: ignore[arg-type]


def test_record_requires_common_identity_and_time_fields() -> None:
    with pytest.raises(TypeError):
        Record()
    with pytest.raises(TypeError):
        Record(hash=1, xhash=2, unix=3)


def test_record_validates_common_fields() -> None:
    first = Record(
        hash=1,
        xhash=2,
        mic=MIC.XNAS,
        unix=5,
        runix=6,
    )
    second = Record(
        hash=1,
        xhash=2,
        mic=MIC.XNAS,
        unix=5,
        runix=6,
    )
    assert first.to_bytes() == second.to_bytes()
    with pytest.raises(ValueError):
        Record(
            hash=1,
            xhash=2,
            mic=0,  # type: ignore[arg-type]
            unix=5,
            runix=6,
        )
    with pytest.raises(ValueError):
        Record(
            hash=1,
            xhash=2,
            unix=5,
            runix=6,
            state=99,  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError):
        Record(
            hash=1,
            xhash=2,
            unix=5,
            sunix="snapshot",  # type: ignore[arg-type]
            runix=6,
        )
    with pytest.raises(TypeError):
        Record(
            hash=1,
            xhash=2,
            unix=5,
            runix=6,
            symbol=1,  # type: ignore[arg-type]
        )


def test_serializable_record_hierarchy() -> None:
    assert issubclass(Record, Serializable)
    assert issubclass(Record, Sortable)


def test_record_is_the_concrete_common_dataclass() -> None:
    record = Record(
        hash=1,
        xhash=2,
        unix=3,
        runix=4,
    )

    assert is_dataclass(Record)
    assert not isabstract(Record)
    assert [field.name for field in fields(Record)] == [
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
    ]
    assert record.hash == 1
    assert record.xhash == 2
    assert record.unix == 3
    assert record.runix == 4
    assert record.record_type() is RecordType.UNKNOWN
    assert "record_type_id" not in record.__dataclass_fields__
    assert "rtype_id" not in record.__dataclass_fields__
    assert not hasattr(record, "metadata")
    assert record.mic is MIC.UNKNOWN
    assert get_type_hints(Record)["mic"] is MIC
    assert record.symbol == ""
    assert get_type_hints(Record)["symbol"] is str
    assert not hasattr(record, "fix_errors")
    assert not hasattr(record, "fix_tags")
    assert record.state is State.UNKNOWN


def test_message_is_the_raw_fix_record_dataclass() -> None:
    message = Message(
        hash=1,
        xhash=2,
        unix=3,
        runix=4,
    )

    assert issubclass(Message, Record)
    assert [field.name for field in fields(Message)][-2:] == [
        "fix_errors",
        "fix_tags",
    ]
    assert get_type_hints(Message)["fix_errors"] == dict[int, str] | None
    assert get_type_hints(Message)["fix_tags"] == dict[int, list[str]]
    assert get_type_hints(Message)["byte_size"] is int
    assert get_type_hints(Message)["instrument_symbol"] == str | None
    assert get_type_hints(Message)["account_symbol"] == str | None
    assert get_type_hints(Message)["user_symbol"] == str | None
    assert get_type_hints(Message)["tif"] == TimeInForce | None
    assert message.fix_errors is None
    assert message.fix_tags == {}
    assert message.byte_size == 0


def test_record_normalizes_enum_representations() -> None:
    record = Record(
        hash=1,
        xhash=2,
        mic="XNAS",  # type: ignore[arg-type]
        unix=3,
        runix=4,
        state=int(State.ACTIVE),  # type: ignore[arg-type]
    )

    assert record.mic is MIC.XNAS
    assert record.state is State.ACTIVE


def test_base_converters_use_the_default_ellipsis_pattern() -> None:
    for method in (
        Serializable.to_bytes,
        Sortable.to_sort_by,
        Record.replace,
        Record.inplace,
        Record.merge_with,
        Record.with_previous,
        Record.to_snapshot,
        Record.to_bytes,
        Record.to_sort_by,
    ):
        assert signature(method).parameters["default"].default is ...
    assert "other" not in signature(Record.replace).parameters
    assert "other" not in signature(Record.inplace).parameters
    assert get_type_hints(Record.merge_with)["other"] is Self
    assert signature(Record.merge_with).parameters["inplace"].default is False
    assert get_type_hints(Record.with_previous)["previous"] is Self
    assert (
        signature(Record.with_previous).parameters["inplace"].default
        is False
    )


def test_to_snapshot_preserves_the_snapshotted_instant() -> None:
    record = Record(
        hash=1,
        xhash=2,
        unix=100,
        runix=101,
        version=3,
    )

    assert record.to_snapshot(100) is None

    snapshot = record.to_snapshot(200)

    assert isinstance(snapshot, Record)
    assert snapshot is not record
    assert snapshot.unix == 200
    assert snapshot.sunix == record.unix == 100
    assert snapshot.version == record.version
    assert record.unix == 100
    assert record.sunix is None

    later_snapshot = snapshot.to_snapshot(300)
    assert isinstance(later_snapshot, Record)
    assert later_snapshot.unix == 300
    assert later_snapshot.sunix == snapshot.unix == 200

    with pytest.raises(TypeError):
        record.to_snapshot("200")  # type: ignore[arg-type]
    assert (
        record.to_snapshot(  # type: ignore[arg-type]
            "200",
            default=None,
        )
        is None
    )


def test_record_does_not_define_field_accessors() -> None:
    accessors = {
        "to_hash",
        "to_xhash",
        "to_cunix",
        "to_punix",
        "to_eunix",
        "to_sunix",
        "to_version",
        "to_unix",
        "to_record_type",
        "to_state",
        "to_official_update_unix",
        "to_phash",
        "to_persistent_hash",
        "to_mic",
        "is_buy",
        "is_sell",
    }

    assert not accessors.intersection(vars(Record))
    assert {
        name for name in dir(Record) if name.startswith("with_")
    } == {"with_previous"}


def test_records_use_common_sorting() -> None:
    later = Record(
        hash=2,
        xhash=1,
        unix=2,
        runix=2,
    )
    earlier = Record(
        hash=1,
        xhash=1,
        unix=1,
        runix=1,
    )
    assert earlier.to_sort_by() == (
        1,
        RecordType.UNKNOWN,
        State.UNKNOWN,
    )
    assert sorted([later, earlier]) == [earlier, later]


def test_merge_with_completes_null_fields_from_other() -> None:
    record = Record(
        hash=1,
        xhash=2,
        unix=3,
        cunix=None,
        eunix=8,
        sunix=7,
        runix=4,
    )
    other = Record(
        hash=5,
        xhash=6,
        unix=7,
        cunix=1,
        eunix=9,
        sunix=6,
        runix=8,
        state=State.ACTIVE,
        mic=MIC.XNAS,
    )

    completed = record.merge_with(other)

    assert isinstance(completed, Record)
    assert completed.cunix == 1
    assert completed.eunix == 8
    assert completed.sunix == 7
    assert completed.unix == 3
    assert completed.state is State.ACTIVE
    assert completed.mic is MIC.XNAS
    assert completed.hash == 1
    assert completed.version == record.version

    mutable = record.replace(cunix=2)
    assert isinstance(mutable, Record)
    same_record = mutable.merge_with(other, inplace=True)
    assert same_record is mutable
    assert mutable.cunix == 2
    assert mutable.eunix == 8
    assert mutable.sunix == 7
    assert mutable.state is State.ACTIVE
    assert mutable.mic is MIC.XNAS
    assert mutable.version == record.version
    assert record.replace(version=2, default=None) is None
    assert completed.merge_with(other) is None
    assert record.merge_with(object(), default=None) is None
    assert record.merge_with(
        other,
        inplace=1,  # type: ignore[arg-type]
        default=None,
    ) is None

    later = Record(
        hash=9,
        xhash=10,
        unix=20,
        runix=21,
    )
    earlier = Record(
        hash=11,
        xhash=12,
        unix=10,
        runix=11,
    )
    merged = later.merge_with(earlier)
    assert isinstance(merged, Record)
    assert merged.unix == 10
    assert later.unix == 20


def test_with_previous_links_record_versions() -> None:
    previous = Record(
        hash=10,
        xhash=20,
        unix=100,
        cunix=90,
        runix=101,
        version=4,
        state=State.ACTIVE,
    )
    current = Record(
        hash=11,
        xhash=21,
        unix=200,
        runix=201,
        state=State.CLOSED,
    )

    linked = current.with_previous(previous)

    assert isinstance(linked, Record)
    assert linked is not current
    assert linked.hash == current.hash
    assert linked.xhash == previous.xhash
    assert linked.cunix == previous.cunix
    assert linked.punix == previous.unix
    assert linked.version == previous.version + 1
    assert linked.state is current.state
    assert current.xhash == 21
    assert current.punix is None
    assert current.version == 0
    assert linked.with_previous(previous) is None

    same_record = current.with_previous(previous, inplace=True)
    assert same_record is current
    assert current.xhash == previous.xhash
    assert current.punix == previous.unix
    assert current.version == previous.version + 1
    assert current.with_previous(previous, inplace=True) is None
    assert previous.with_previous(previous) is None
    assert current.with_previous(object(), default=None) is None
    assert current.with_previous(
        previous,
        inplace=1,  # type: ignore[arg-type]
        default=None,
    ) is None


def test_record_parses_structured_fix_fields() -> None:
    payload = (
        b"8=FIX.4.2|35=D|39=0|55=AAPL|100=XNAS|"
    )
    record = Message.from_bytes(
        payload,
        unix=123,
        runix=124,
    )

    assert isinstance(record, Record)
    assert record.hash == int_hash64(payload)
    assert record.xhash == record.hash
    assert record.unix == 123
    assert record.cunix == 123
    assert record.runix == 124
    assert record.record_type() is RecordType.ORDER
    assert record.rtype is RecordType.ORDER
    assert record.fix_version == "FIX.4.2"
    assert record.state is State.CREATED
    assert record.mic is MIC.XNAS
    assert record.fix_tags == {
        8: ["FIX.4.2"],
        35: ["D"],
        39: ["0"],
        55: ["AAPL"],
        100: ["XNAS"],
    }


def test_message_parses_generic_operation_fields_and_references() -> None:
    fix_line = (
        "8=FIX.4.4|35=D|49=BUYER|56=VENUE|1=ACCOUNT-1|"
        "448=USER-1|55=AAPL|54=1|59=3|15=USD|"
        "38=10|44=123.45|996=SHARE|"
    )
    message = Message.from_fix_line(
        fix_line,
        unix=1,
        runix=2,
        byte_size=1,
    )

    assert isinstance(message, Message)
    assert message.symbol == "AAPL"
    assert message.sender_session_code == "BUYER"
    assert message.target_session_code == "VENUE"
    assert message.instrument_symbol == "AAPL"
    assert message.account_symbol == "ACCOUNT-1"
    assert message.user_symbol == "USER-1"
    assert message.side is Side.BUY
    assert message.tif is TimeInForce.IMMEDIATE_OR_CANCEL
    assert message.px == Decimal("123.45")
    assert message.ccy is Currency.USD
    assert message.qty == Decimal("10")
    assert message.unit == "SHARE"
    assert message.byte_size == len(fix_line.encode("utf-8"))

    with pytest.raises(TypeError):
        Message(
            hash=1,
            xhash=2,
            unix=3,
            runix=4,
            byte_size=1.5,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        Message(
            hash=1,
            xhash=2,
            unix=3,
            runix=4,
            byte_size=-1,
        )


def test_message_infers_clear_quantity_units_when_fix_omits_one() -> None:
    equity = Message.from_fix_line(
        "8=FIX.4.4|35=D|55=MSFT|15=USD|44=100|38=2|",
        unix=1,
        runix=1,
    )
    forex = Message.from_fix_line(
        "8=FIX.4.4|35=D|55=EURUSD|15=USD|44=1.08|38=2|",
        unix=2,
        runix=2,
    )
    future = Message.from_fix_line(
        "8=FIX.4.4|35=D|55=ESM6|167=FUT|44=5000|38=2|",
        unix=3,
        runix=3,
    )

    assert isinstance(equity, Message)
    assert isinstance(forex, Message)
    assert isinstance(future, Message)
    assert equity.unit == "SHARE"
    assert forex.unit == "EUR"
    assert future.unit == "CONTRACT"


def test_record_xhash_tracks_stable_fix_lifecycles() -> None:
    order_before = Message.from_fix_line(
        "8=FIX.4.4|35=D|49=BUYER|56=VENUE|37=ORDER-1|44=10|",
        unix=1,
        runix=2,
    )
    order_after = Message.from_fix_line(
        "8=FIX.4.4|35=G|49=BUYER|56=VENUE|37=ORDER-1|44=11|",
        unix=3,
        runix=4,
    )
    other_order = Message.from_fix_line(
        "8=FIX.4.4|35=F|49=BUYER|56=VENUE|37=ORDER-2|",
        unix=5,
        runix=6,
    )
    execution_before = Message.from_fix_line(
        "8=FIX.4.4|35=8|49=BUYER|56=VENUE|17=EXEC-1|32=2|",
        unix=7,
        runix=8,
    )
    execution_after = Message.from_fix_line(
        "8=FIX.4.4|35=AE|49=BUYER|56=VENUE|17=EXEC-1|32=3|",
        unix=9,
        runix=10,
    )
    session_logon = Message.from_fix_line(
        "8=FIX.4.4|35=A|49=BUYER|56=VENUE|34=1|",
        unix=11,
        runix=12,
    )
    session_heartbeat = Message.from_fix_line(
        "8=FIX.4.4|35=0|49=BUYER|56=VENUE|34=2|",
        unix=13,
        runix=14,
    )

    records = (
        order_before,
        order_after,
        other_order,
        execution_before,
        execution_after,
        session_logon,
        session_heartbeat,
    )
    assert all(isinstance(record, Record) for record in records)
    assert order_before.hash != order_after.hash
    assert order_before.xhash == order_after.xhash
    assert order_before.xhash != other_order.xhash
    assert execution_before.hash != execution_after.hash
    assert execution_before.xhash == execution_after.xhash
    assert order_before.xhash != execution_before.xhash
    assert session_logon.xhash == session_heartbeat.xhash


def test_execution_reports_are_classified_by_exec_type() -> None:
    new_order = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|49=BUYER|56=VENUE|"
            "11=CLIENT-1|55=AAPL|54=1|38=10|44=100|"
        ),
        unix=1,
        runix=1,
    )
    acknowledgement = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=VENUE|56=BUYER|"
            "11=CLIENT-1|37=ORDER-1|150=0|39=0|55=AAPL|54=1|"
        ),
        unix=2,
        runix=2,
    )
    cancellation = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=VENUE|56=BUYER|"
            "11=CLIENT-1|37=ORDER-1|150=4|39=4|55=AAPL|54=1|"
        ),
        unix=3,
        runix=3,
    )
    fill = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|49=VENUE|56=BUYER|"
            "11=CLIENT-1|37=ORDER-1|17=EXEC-1|"
            "150=F|39=2|55=AAPL|54=1|"
        ),
        unix=4,
        runix=4,
    )

    assert isinstance(new_order, Message)
    assert isinstance(acknowledgement, Message)
    assert isinstance(cancellation, Message)
    assert isinstance(fill, Message)
    assert acknowledgement.record_type() is RecordType.ORDER
    assert cancellation.record_type() is RecordType.ORDER
    assert fill.record_type() is RecordType.EXECUTION
    assert acknowledgement.xhash == new_order.xhash
    assert cancellation.xhash == new_order.xhash


def test_record_xhash_uses_raw_hash_without_a_lifecycle_identity() -> None:
    unknown = Message.from_fix_line(
        "8=FIX.4.4|35=Z|58=unmapped|",
        unix=1,
        runix=2,
    )
    order_without_identifier = Message.from_fix_line(
        "8=FIX.4.4|35=D|44=10|",
        unix=1,
        runix=2,
    )

    assert isinstance(unknown, Record)
    assert unknown.xhash == unknown.hash
    assert isinstance(order_without_identifier, Record)
    assert order_without_identifier.xhash == order_without_identifier.hash


def test_record_parses_captured_fix_log_lines() -> None:
    fix_line = (
        persisted_fix_log()
        .read_text(encoding="utf-8")
        .splitlines()[0]
    )
    record = Message.from_fix_log_line(fix_line)
    expected_unix = (
        int(
            datetime(
                2023,
                3,
                9,
                9,
                30,
                4,
                tzinfo=UTC,
            ).timestamp()
        )
        * 1_000_000_000
        + 721_000_000
    )

    assert isinstance(record, Record)
    assert record.hash == int_hash64(fix_line.encode("utf-8"))
    assert record.unix == expected_unix
    assert record.runix == expected_unix
    assert record.mic is MIC.XCME
    assert record.fix_tags[1] == ["ACC002"]
    assert record.fix_tags[55] == ["BTCUSD"]
    assert record.record_type() is RecordType.ORDER


def test_tt_timestamps_use_transact_time_and_sending_time() -> None:
    line = (
        "2026-07-28 10:00:00.000 [TT] (INFO) : "
        "8=FIX.4.4|35=8|150=0|39=0|"
        "52=20260728-09:59:59.100|"
        "60=20260728-09:59:59.900|"
    )

    record = Message.from_fix_log_line(line)

    assert isinstance(record, Message)
    transact_time = datetime(
            2026,
            7,
            28,
            9,
            59,
            59,
            900_000,
            tzinfo=UTC,
    )
    sending_time = datetime(
            2026,
            7,
            28,
            9,
            59,
            59,
            100_000,
            tzinfo=UTC,
    )
    recorder_time = datetime(
            2026,
            7,
            28,
            10,
            0,
            tzinfo=UTC,
    )
    assert record.unix == (
        int(transact_time.timestamp()) * 1_000_000_000
        + transact_time.microsecond * 1_000
    )
    assert record.cunix == (
        int(sending_time.timestamp()) * 1_000_000_000
        + sending_time.microsecond * 1_000
    )
    assert record.runix == (
        int(recorder_time.timestamp()) * 1_000_000_000
        + recorder_time.microsecond * 1_000
    )

    without_transact_time = Message.from_fix_log_line(
        (
            "2026-07-28 10:00:00.000 [TT] (INFO) : "
            "8=FIX.4.4|35=8|150=0|39=0|"
            "52=20260728-09:59:59.100|"
        )
    )
    assert isinstance(without_transact_time, Message)
    assert without_transact_time.unix == record.runix
    assert without_transact_time.cunix == record.cunix


def test_tt_price_and_quantity_precedence_and_fill_groups() -> None:
    order_report = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|150=0|39=0|"
            "44=200|99=190|151=7|1138=5|38=10|"
        ),
        unix=1,
        runix=2,
    )
    grouped_fill = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|150=F|39=1|"
            "31=INVALID|1364=100|1365=2|"
            "1364=101|1365=3|6=99|"
        ),
        unix=3,
        runix=4,
    )
    leg_fill = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|150=F|39=2|"
            "637=50|687=1|637=52|687=1|"
        ),
        unix=5,
        runix=6,
    )
    market_data = Message.from_fix_line(
        "8=FIX.4.4|35=W|270=123.5|271=12|",
        unix=7,
        runix=8,
    )
    derived_remaining = Message.from_fix_line(
        "8=FIX.4.4|35=8|150=0|39=1|38=10|14=3|",
        unix=9,
        runix=10,
    )
    disclosed_quantity = Message.from_fix_line(
        (
            "8=FIX.4.4|35=8|150=0|39=1|"
            "38=10|14=3|1138=2|"
        ),
        unix=11,
        runix=12,
    )

    assert isinstance(order_report, Message)
    assert order_report.record_type() is RecordType.ORDER
    assert order_report.px == Decimal("200")
    assert order_report.qty == Decimal("7")

    assert isinstance(grouped_fill, Message)
    assert grouped_fill.record_type() is RecordType.EXECUTION
    assert grouped_fill.px == Decimal("100.6")
    assert grouped_fill.qty == Decimal("5")
    assert grouped_fill.fix_errors is not None
    assert 31 in grouped_fill.fix_errors

    assert isinstance(leg_fill, Message)
    assert leg_fill.px == Decimal("51")
    assert leg_fill.qty == Decimal("2")

    assert isinstance(market_data, Message)
    assert market_data.px == Decimal("123.5")
    assert market_data.qty == Decimal("12")

    assert isinstance(derived_remaining, Message)
    assert derived_remaining.qty == Decimal("7")
    assert isinstance(disclosed_quantity, Message)
    assert disclosed_quantity.qty == Decimal("2")


def test_priced_orders_and_executions_default_missing_quantity() -> None:
    active_order = Message.from_fix_line(
        "8=FIX.4.4|35=D|39=0|44=100|",
        unix=1,
        runix=1,
    )
    terminal_order = Message.from_fix_line(
        "8=FIX.4.4|35=8|150=4|39=4|44=101|",
        unix=2,
        runix=2,
    )
    active_execution = Message.from_fix_line(
        "8=FIX.4.4|35=8|150=F|39=1|31=102|",
        unix=3,
        runix=3,
    )
    terminal_execution = Message.from_fix_line(
        "8=FIX.4.4|35=8|150=F|39=2|31=103|",
        unix=4,
        runix=4,
    )
    unpriced_order = Message.from_fix_line(
        "8=FIX.4.4|35=D|39=0|",
        unix=5,
        runix=5,
    )
    unpriced_terminal_order = Message.from_fix_line(
        "8=FIX.4.4|35=8|150=4|39=4|",
        unix=6,
        runix=6,
    )

    assert isinstance(active_order, Message)
    assert isinstance(terminal_order, Message)
    assert isinstance(active_execution, Message)
    assert isinstance(terminal_execution, Message)
    assert isinstance(unpriced_order, Message)
    assert isinstance(unpriced_terminal_order, Message)
    assert active_order.qty == Decimal(1)
    assert terminal_order.qty == Decimal(0)
    assert active_execution.qty == Decimal(1)
    assert terminal_execution.qty == Decimal(1)
    assert unpriced_order.qty is None
    assert unpriced_terminal_order.qty == Decimal(0)


def test_execution_report_classification_is_fix_version_aware() -> None:
    fix42_fill = Message.from_fix_line(
        "8=FIX.4.2|35=8|150=2|39=2|31=100|32=1|",
        unix=1,
        runix=1,
    )
    fix42_trade_extension = Message.from_fix_line(
        "8=FIX.4.2|35=8|150=F|39=2|31=100|32=1|",
        unix=2,
        runix=2,
    )
    fix44_trade = Message.from_fix_line(
        "8=FIX.4.4|35=8|150=F|39=2|31=100|32=1|",
        unix=3,
        runix=3,
    )
    fix44_legacy_fill = Message.from_fix_line(
        "8=FIX.4.4|35=8|150=2|39=2|31=100|32=1|",
        unix=4,
        runix=4,
    )

    assert isinstance(fix42_fill, Message)
    assert isinstance(fix42_trade_extension, Message)
    assert isinstance(fix44_trade, Message)
    assert isinstance(fix44_legacy_fill, Message)
    assert fix42_fill.rtype is RecordType.EXECUTION
    assert fix42_trade_extension.rtype is RecordType.ORDER
    assert fix44_trade.rtype is RecordType.EXECUTION
    assert fix44_legacy_fill.rtype is RecordType.ORDER
    assert fix42_fill.fix_version == "FIX.4.2"
    assert fix44_trade.fix_version == "FIX.4.4"


def test_message_retains_unsupported_fix_version_with_parse_error() -> None:
    message = Message.from_fix_line(
        "8=FIX.4.3|35=D|11=ORDER-1|",
        unix=1,
        runix=1,
    )

    assert isinstance(message, Message)
    assert message.fix_version == "FIX.4.3"
    assert message.fix_errors is not None
    assert 8 in message.fix_errors


def test_message_flags_reserved_demo_sender_session_placeholder() -> None:
    message = Message.from_fix_line(
        "8=FIX.4.4|35=D|49=ABC|56=VENUE|11=ORDER-1|",
        unix=1,
        runix=1,
    )

    assert isinstance(message, Message)
    assert message.sender_session_code == "ABC"
    assert message.fix_tags[49] == ["ABC"]
    assert message.fix_errors is not None
    assert message.fix_errors[49] == (
        "ValueError: reserved demo SenderCompID placeholder: 'ABC'"
    )


def test_record_retains_every_repeated_fix_tag_in_source_order() -> None:
    record = Message.from_fix_line(
        "8=FIX.4.4|35=8|39=2|448=TRADER|448=DESK|",
        unix=1,
        runix=2,
    )

    assert isinstance(record, Record)
    assert record.fix_tags[448] == ["TRADER", "DESK"]
    assert record.state is State.FILLED


def test_record_collects_tag_keyed_fix_parse_errors() -> None:
    record = Message.from_fix_line(
        (
            "8=FIX.4.4|35=W|39=INVALID|100=NOT-A-MIC|"
            "52=not-a-timestamp|"
        ),
        unix=1,
        runix=2,
    )

    assert isinstance(record, Record)
    assert record.state is State.UNKNOWN
    assert record.mic is MIC.UNKNOWN
    assert record.sunix is None
    assert record.fix_errors is not None
    assert set(record.fix_errors) == {39, 52, 100}
    assert all(
        error.startswith("ValueError:")
        for error in record.fix_errors.values()
    )
    assert record.fix_tags[39] == ["INVALID"]
    assert record.fix_tags[52] == ["not-a-timestamp"]
    assert record.fix_tags[100] == ["NOT-A-MIC"]


@pytest.mark.parametrize(
    ("fix_fields", "expected"),
    (
        ("55=EURUSD|100=FOREX|", MIC.XXXX),
        ("55=GBPJPY|167=FOR|", MIC.XXXX),
        ("55=EUR/USD|", MIC.XXXX),
        ("55=BTCUSD|100=BINANCE|", MIC.BNCX),
    ),
)
def test_record_defaults_currency_and_binance_mics(
    fix_fields: str,
    expected: MIC,
) -> None:
    record = Message.from_fix_line(
        f"8=FIX.4.4|35=D|{fix_fields}",
        unix=1,
        runix=2,
    )

    assert isinstance(record, Message)
    assert record.mic is expected
    assert record.fix_errors is None


def test_record_validates_fix_error_and_tag_mappings() -> None:
    with pytest.raises(TypeError):
        Message(
            hash=1,
            xhash=1,
            unix=1,
            runix=1,
            fix_errors={"44": "invalid"},  # type: ignore[dict-item]
        )
    with pytest.raises(TypeError):
        Message(
            hash=1,
            xhash=1,
            unix=1,
            runix=1,
            fix_tags={44: "10"},  # type: ignore[dict-item]
        )


def test_record_structures_snapshot_fields_from_fix_tags() -> None:
    record = Message.from_fix_line(
        (
            "8=FIX.4.4|35=W|52=20260727-12:30:15.123|"
            "100=XNAS|"
        ),
        unix=1,
        runix=2,
    )

    assert isinstance(record, Record)
    assert record.record_type() is RecordType.BOOK
    assert record.mic is MIC.XNAS
    assert record.sunix == 1_785_155_415_123_000_000


def test_record_fix_parsers_follow_the_default_pattern() -> None:
    assert all(
        signature(method).parameters["default"].default is ...
        for method in (
            Message.from_bytes,
            Message.from_fix_line,
            Message.from_fix_log_line,
            Message.from_,
        )
    )
    assert Message.from_(b"raw", default=None) is None
    assert Message.from_(object(), default=None) is None
    assert Message.from_fix_line(
        "not-fix",
        unix=1,
        runix=2,
        default=None,
    ) is None

    with pytest.raises(TypeError):
        Message.from_(object())
    with pytest.raises(TypeError):
        Message(
            hash=1,
            xhash=1,
            unix=1,
            runix=1,
            fix_tags={1: ["valid"], 2: [3]},  # type: ignore[list-item]
        )
