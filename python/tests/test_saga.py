import saga


def test_package_version() -> None:
    assert saga.__version__ == "0.1.0"


def test_package_exports_concrete_record_models() -> None:
    assert {
        "Account",
        "Book",
        "BookRecorder",
        "BookSide",
        "Execution",
        "Instrument",
        "InstrumentBookRecorder",
        "Maturity",
        "Message",
        "Operation",
        "Order",
        "Record",
        "MessageRecorder",
        "Referential",
        "Security",
        "SecurityType",
        "SparkRecorder",
        "TimeInForce",
        "User",
    } <= set(saga.__all__)
