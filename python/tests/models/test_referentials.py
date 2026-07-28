from dataclasses import fields, is_dataclass
from inspect import isabstract, signature
from typing import get_type_hints

import pytest

from saga import (
    Currency,
    MIC,
    RecordType,
    SecurityType,
    Side,
)
from saga.models.base import Message, Record
from saga.models.referentials import (
    Account,
    Instrument,
    Maturity,
    Referential,
    Security,
    User,
)
from tests.resources import persisted_fix_log


def _fields(value: int = 1) -> dict[str, int]:
    return {
        "hash": value,
        "xhash": value,
        "unix": value,
        "runix": value,
    }


def test_referentials_are_concrete_record_dataclasses() -> None:
    referential = Referential(**_fields())
    account = Account(**_fields())
    security = Security(
        **_fields(),
        sectype="EQTY",  # type: ignore[arg-type]
    )
    user = User(**_fields())
    instrument = Instrument(**_fields())
    maturity = Maturity(start_unix=10, end_unix=20, tz="UTC")

    assert issubclass(Referential, Record)
    assert Referential.__bases__ == (Record,)
    assert all(
        is_dataclass(model)
        for model in (
            Referential,
            Account,
            User,
            Security,
            Instrument,
        )
    )
    assert not any(
        isabstract(model)
        for model in (
            Referential,
            Account,
            User,
            Security,
            Instrument,
        )
    )
    assert referential.record_type() is RecordType.UNKNOWN
    assert account.record_type() is RecordType.ACCOUNT
    assert user.record_type() is RecordType.USER
    assert security.record_type() is RecordType.SECURITY
    assert not isinstance(maturity, Record)
    assert not issubclass(Maturity, Record)
    assert instrument.record_type() is RecordType.INSTRUMENT
    assert [field.name for field in fields(Referential)] == [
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
    assert fields(Account) == fields(Referential)
    assert fields(User) == fields(Referential)
    assert [field.name for field in fields(Security)][-3:] == [
        "sectype",
        "issuer",
        "description",
    ]
    assert security.sectype is SecurityType.EQUITY
    assert get_type_hints(Security)["sectype"] is SecurityType
    assert [field.name for field in fields(Maturity)][-3:] == [
        "start_unix",
        "end_unix",
        "tz",
    ]
    assert [field.name for field in fields(Instrument)][-7:] == [
        "security",
        "maturity",
        "side",
        "strike",
        "ccy",
        "multiplier",
        "legs",
    ]


def test_instrument_exposes_typed_composition() -> None:
    security = Security(
        **_fields(3),
    )
    leg = Instrument(
        **_fields(1),
        security=security,
        side=Side.BUY,
    )
    instrument = Instrument(
        **_fields(2),
        ccy="USD",  # type: ignore[arg-type]
        side=int(Side.SELL),  # type: ignore[arg-type]
        legs=[leg],
    )

    assert instrument.legs == [leg]
    assert instrument.ccy is Currency.USD
    assert instrument.side is Side.SELL
    assert leg.security is security
    assert leg.side is Side.BUY
    assert get_type_hints(Instrument)["security"] == Security | None
    assert get_type_hints(Instrument)["maturity"] == Maturity | None
    assert get_type_hints(Instrument)["side"] == Side | None
    assert get_type_hints(Instrument)["legs"] == list[Instrument]
    updated = instrument.replace(legs=[])
    assert isinstance(updated, Instrument)
    assert updated.legs == []
    assert instrument.legs == [leg]


def test_referentials_do_not_store_generic_metadata() -> None:
    account = Account(**_fields())

    assert not hasattr(account, "metadata")
    assert not hasattr(account, "account_id")
    assert not hasattr(account, "account_symbol")
    assert account.replace(metadata={}, default=None) is None


def test_maturity_validates_its_interval_and_timezone() -> None:
    maturity = Maturity(
        start_unix=10,
        end_unix=20,
        tz="Europe/Paris",
    )

    assert maturity.start_unix == 10
    assert maturity.end_unix == 20
    assert maturity.tz == "Europe/Paris"

    with pytest.raises(ValueError):
        Maturity(
            start_unix=20,
            end_unix=10,
            tz="UTC",
        )
    with pytest.raises(ValueError):
        Maturity(
            start_unix=10,
            end_unix=20,
            tz="",
        )


def test_referentials_are_populated_from_persisted_fix_logs() -> None:
    fix_log_path = persisted_fix_log()
    fix_lines = fix_log_path.read_text(encoding="utf-8").splitlines()

    assert len(fix_lines) == 3_000
    fix_line = fix_lines[0]
    record = Message.from_fix_log_line(fix_line)
    assert isinstance(record, Record)
    account = Account.from_record(record)
    assert isinstance(account, Account)
    user = User.from_record(record)
    security = Security.from_record(record)
    assert isinstance(security, Security)
    instrument = Instrument.from_record(
        record,
        security=security,
    )

    assert account.hash == record.hash
    assert account.xhash != account.hash
    assert account.unix == record.unix
    assert account.runix == record.runix
    assert account.mic is MIC.XCME
    assert account.symbol == "BTCUSD"
    assert isinstance(user, User)
    assert user.symbol == "BTCUSD"
    assert security.mic is MIC.XCME
    assert security.symbol == "BTCUSD"
    assert security.sectype is SecurityType.CRYPTO
    assert security.issuer is None
    assert security.description is None
    assert isinstance(instrument, Instrument)
    assert instrument.security is security
    assert instrument.mic is MIC.XCME
    assert instrument.symbol == "BTCUSD"
    assert instrument.ccy is Currency.USD
    assert instrument.maturity is None
    assert instrument.strike is None
    assert instrument.multiplier is None
    assert instrument.side is Side.SELL
    assert instrument.xhash != instrument.hash
    assert not hasattr(account, "fix_tags")
    assert not hasattr(security, "fix_tags")
    assert not hasattr(instrument, "fix_tags")
    assert record.fix_tags[55] == ["BTCUSD"]

    forex_line = next(
        line
        for line in fix_lines
        if "|55=EURUSD|" in line and "|100=FOREX|" in line
    )
    forex_record = Message.from_fix_log_line(forex_line)
    assert isinstance(forex_record, Record)
    forex_security = Security.from_record(forex_record)
    forex_instrument = Instrument.from_record(forex_record)
    assert isinstance(forex_security, Security)
    assert forex_security.sectype is SecurityType.CURRENCY
    assert isinstance(forex_instrument, Instrument)
    assert forex_instrument.mic is MIC.XXXX

    nasdaq_line = next(
        line
        for line in fix_lines
        if "|55=AAPL|" in line and "|100=XNAS|" in line
    )
    nasdaq_record = Message.from_fix_log_line(nasdaq_line)
    assert isinstance(nasdaq_record, Record)
    equity = Security.from_record(nasdaq_record)
    listed_instrument = Instrument.from_record(nasdaq_record)
    assert isinstance(equity, Security)
    assert equity.sectype is SecurityType.EQUITY
    assert isinstance(listed_instrument, Instrument)
    assert listed_instrument.mic is MIC.XNAS
    records = [Message.from_fix_log_line(line) for line in fix_lines]
    assert all(isinstance(record, Record) for record in records)
    assert all(
        isinstance(model.from_record(record), model)
        for record in records
        if isinstance(record, Record)
        for model in (Account, User, Security, Instrument)
    )
    assert Referential.from_record(
        object(),  # type: ignore[arg-type]
        default=None,
    ) is None

    dated_record = Message.from_fix_line(
        "8=FIX.4.4|35=D|541=20270319|",
        unix=1,
        runix=2,
    )
    assert isinstance(dated_record, Record)
    dated_instrument = Instrument.from_record(dated_record)
    assert isinstance(dated_instrument, Instrument)
    assert dated_instrument.maturity is not None
    assert dated_instrument.maturity.start_unix == (
        dated_instrument.maturity.end_unix
    )
    assert dated_instrument.maturity.tz == "UTC"


def test_referential_xhash_uses_each_domain_identity() -> None:
    first = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|49=SENDER|56=TARGET|1=ACCOUNT-1|"
            "448=USER-1|48=SECURITY-1|22=8|55=SYMBOL|"
            "207=XNAS|541=20270319|44=10|"
        ),
        unix=1,
        runix=2,
    )
    update = Message.from_fix_line(
        (
            "8=FIX.4.4|35=G|49=SENDER|56=TARGET|1=ACCOUNT-1|"
            "448=USER-1|48=SECURITY-1|22=8|55=SYMBOL|"
            "207=XNAS|541=20270319|44=11|"
        ),
        unix=3,
        runix=4,
    )
    changed = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|49=SENDER|56=TARGET|1=ACCOUNT-2|"
            "448=USER-2|48=SECURITY-2|22=8|55=SYMBOL|"
            "207=XNAS|541=20270319|44=10|"
        ),
        unix=5,
        runix=6,
    )
    assert isinstance(first, Record)
    assert isinstance(update, Record)
    assert isinstance(changed, Record)

    models = (Account, User, Security, Instrument)
    first_models = [model.from_record(first) for model in models]
    updated_models = [model.from_record(update) for model in models]
    changed_models = [model.from_record(changed) for model in models]

    assert all(
        isinstance(value, model)
        for model, value in zip(models, first_models, strict=True)
    )
    assert [value.xhash for value in first_models] == [
        value.xhash for value in updated_models
    ]
    assert all(
        current.xhash != other.xhash
        for current, other in zip(
            first_models,
            changed_models,
            strict=True,
        )
    )
    assert len({value.xhash for value in first_models}) == len(models)


def test_referential_xhash_override_is_preserved() -> None:
    record = Message.from_fix_line(
        "8=FIX.4.4|35=D|1=ACCOUNT-1|",
        unix=1,
        runix=2,
    )

    assert isinstance(record, Record)
    account = Account.from_record(record, xhash=42)
    assert isinstance(account, Account)
    assert account.xhash == 42


def test_referential_collects_failed_fix_field_parses() -> None:
    record = Message.from_fix_line(
        (
            "8=FIX.4.4|35=D|55=UNKNOWN|167=INVALID|"
            "15=INVALID|541=INVALID|202=INVALID|231=INVALID|"
            "54=INVALID|"
        ),
        unix=1,
        runix=2,
    )

    assert isinstance(record, Record)
    security = Security.from_record(record)
    instrument = Instrument.from_record(record)
    assert isinstance(security, Security)
    assert security.sectype is SecurityType.UNKNOWN
    assert not hasattr(security, "fix_errors")
    assert isinstance(instrument, Instrument)
    assert instrument.ccy is None
    assert instrument.maturity is None
    assert instrument.strike is None
    assert instrument.multiplier is None
    assert instrument.side is None
    assert not hasattr(instrument, "fix_errors")
    assert record.fix_errors is not None
    assert set(record.fix_errors) == {15, 54, 167, 202, 231, 541}


def test_referential_transformations_use_default_ellipsis() -> None:
    assert all(
        signature(method).parameters["default"].default is ...
        for method in (
            Instrument.to_bytes,
            Instrument.to_sort_by,
            Instrument.replace,
            Instrument.inplace,
            Instrument.from_record,
        )
    )
