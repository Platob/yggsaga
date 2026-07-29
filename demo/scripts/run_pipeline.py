"""Run the visible ZIP → Message → Book demo integration pipeline."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import sys
from zipfile import ZipFile

import polars as pl

ROOT = Path(__file__).parents[1]
REPOSITORY = ROOT.parent
PYTHON_ROOT = REPOSITORY / "python"
sys.path.insert(0, str(PYTHON_ROOT / "src"))

from saga import (  # noqa: E402
    BookDiscoveryRecorder,
    BookRecorder,
    MessageRecorder,
    RecordType,
    State,
)

ARCHIVE_PATH = ROOT / "public" / "fix_logs.txt.zip"
DATA_PATH = ROOT / "data"
MESSAGE_PATH = DATA_PATH / "message"
BOOK_PATH = DATA_PATH / "book"
ORDER_PATH = DATA_PATH / "order"
EXECUTION_PATH = DATA_PATH / "execution"
TRADE_PATH = DATA_PATH / "trade"


def archive_rows() -> int:
    with ZipFile(ARCHIVE_PATH) as archive:
        return sum(
            sum(bool(line.strip()) for line in archive.read(name).splitlines())
            for name in archive.namelist()
            if not name.endswith("/")
        )


def validate_messages(messages: pl.DataFrame) -> dict[str, int]:
    """Verify the bundled FIX lifecycle normalization."""
    if (
        messages.select(
            pl.struct(["rtype", "hash"]).n_unique()
        ).item()
        != messages.height
    ):
        raise ValueError(
            "message record-type/hash keys are not unique"
        )
    if messages.select(
        pl.any_horizontal(
            pl.col("sender_session_code").is_null(),
            pl.col("target_session_code").is_null(),
        ).any()
    ).item():
        raise ValueError("fixture messages lost FIX session routing")
    priced_without_quantity = messages.filter(
        pl.col("rtype").is_in(
            [
                int(RecordType.ORDER),
                int(RecordType.EXECUTION),
            ]
        )
        & pl.col("px").is_not_null()
        & pl.col("qty").is_null()
    )
    if not priced_without_quantity.is_empty():
        raise ValueError(
            "priced orders or executions retained a null quantity"
        )
    counts = {
        "orders": messages.filter(
            pl.col("rtype") == int(RecordType.ORDER)
        ).height,
        "executions": messages.filter(
            pl.col("rtype") == int(RecordType.EXECUTION)
        ).height,
        "cancelled": messages.filter(
            pl.col("state") == int(State.CANCELLED)
        ).height,
        "filled": messages.filter(
            pl.col("state") == int(State.FILLED)
        ).height,
    }
    expected = {
        "orders": 3_000,
        "executions": 478,
        "cancelled": 522,
        "filled": 956,
    }
    if counts != expected:
        raise ValueError(
            f"unexpected normalized lifecycle counts: {counts}"
        )
    return counts


def validate_live_books(books: pl.DataFrame) -> int:
    """Verify timestamp-local events and carried live lifecycle state."""
    unique_books = books.select(
        pl.struct(["instrument", "unix"]).n_unique()
    ).item()
    if unique_books != books.height:
        raise ValueError("books contain duplicate instrument/unix rows")
    repeated_scheduled_events = books.filter(
        pl.col("sunix").is_not_null()
        & (
            (pl.col("bid_execution_count") != 0)
            | (pl.col("ask_execution_count") != 0)
        )
    )
    if not repeated_scheduled_events.is_empty():
        raise ValueError("scheduled books repeat execution events")
    maximum_live = 0
    for row in books.select(
        "bid_count",
        "ask_count",
        "bid_execution_count",
        "ask_execution_count",
        "bid_executions",
        "ask_executions",
        "bid_limits",
        "ask_limits",
        "bid_live_orders",
        "ask_live_orders",
        "bid_order_events",
        "ask_order_events",
        "vwap",
        "last_exec_px",
        "ccy",
        "unit",
        "bid_ccy",
        "ask_ccy",
        "bid_unit",
        "ask_unit",
        "bid_px",
        "ask_px",
        "bid_last_best_px",
        "ask_last_best_px",
        "bid_last_px",
        "bid_last_ccy",
        "bid_last_unit",
        "ask_last_px",
        "ask_last_ccy",
        "ask_last_unit",
        "spread",
        "mid_px",
    ).iter_rows(named=True):
        if row["bid_execution_count"] != len(row["bid_executions"]):
            raise ValueError("bid execution count does not match events")
        if row["ask_execution_count"] != len(row["ask_executions"]):
            raise ValueError("ask execution count does not match events")
        live_count = 0
        for side in ("bid", "ask"):
            limits = row[f"{side}_limits"]
            live_orders = row[f"{side}_live_orders"]
            order_events = row[f"{side}_order_events"]
            executions = row[f"{side}_executions"]
            expected = row[f"{side}_count"]
            xhashes = {limit["xhash"] for limit in limits}
            order_xhashes = {
                order["xhash"] for order in live_orders
            }
            if (
                len(limits) != expected
                or len(xhashes) != expected
                or len(live_orders) != expected
                or order_xhashes != xhashes
            ):
                raise ValueError(
                    f"{side} orders contain duplicate or stale lifecycles"
                )
            if any(
                limit["qty"] is not None and limit["qty"] <= 0
                for limit in limits
            ):
                raise ValueError(
                    f"{side} limits contain non-positive live quantity"
                )
            order_prices = {
                order["xhash"]: order["px"]
                for order in order_events
                if order["px"] is not None
            }
            for execution in executions:
                if (
                    execution["state"] != int(State.FILLED)
                ):
                    continue
                linked_prices = {
                    order_prices[linked]
                    for linked in execution["orders"]
                    if linked in order_prices
                }
                if linked_prices and execution["px"] not in linked_prices:
                    raise ValueError(
                        f"{side} filled Execution price does not "
                        "match its Order"
                    )
            live_count += expected
        priced_orders = [
            order
            for side in ("bid", "ask")
            for order in row[f"{side}_live_orders"]
            if order["px"] is not None
            and order["qty"] is not None
            and order["qty"] > 0
        ]
        priced_quantity = sum(
            (order["qty"] for order in priced_orders),
            Decimal(0),
        )
        expected_vwap = (
            None
            if not priced_quantity
            else (
                sum(
                    (
                        order["px"] * order["qty"]
                        for order in priced_orders
                    ),
                    Decimal(0),
                )
                / priced_quantity
            ).quantize(Decimal("0.000000000000000001"))
        )
        if row["vwap"] != expected_vwap:
            raise ValueError("Book VWAP does not match live sides")
        last_prices = [
            value
            for value in (
                row["bid_last_px"],
                row["ask_last_px"],
            )
            if value is not None
        ]
        expected_last_exec = (
            None
            if not last_prices
            else (
                sum(last_prices, Decimal(0))
                / Decimal(len(last_prices))
            ).quantize(Decimal("0.000000000000000001"))
        )
        if row["last_exec_px"] != expected_last_exec:
            raise ValueError(
                "Book last Execution mean does not match side prices"
            )
        for side in ("bid", "ask"):
            executions = row[f"{side}_executions"]
            current_best = row[f"{side}_px"]
            last_best = row[f"{side}_last_best_px"]
            if current_best is not None and last_best != current_best:
                raise ValueError(
                    f"{side} last best does not match current best"
                )
            if (
                row[f"{side}_last_px"] is not None
                and row[f"{side}_last_ccy"] is None
            ):
                raise ValueError(
                    f"{side} last Execution price has no currency"
                )
            if (
                row[f"{side}_last_ccy"] is not None
                and row[f"{side}_ccy"] is None
            ):
                raise ValueError(
                    f"{side} carried currency is missing from Book"
                )
            if (
                row[f"{side}_last_unit"] is not None
                and row[f"{side}_unit"] is None
            ):
                raise ValueError(
                    f"{side} carried quantity unit is missing from Book"
                )
            explicit_execution_units = {
                execution["unit"]
                for execution in executions
                if execution["qty"] is not None
                and execution["unit"] is not None
            }
            if (
                explicit_execution_units
                and row[f"{side}_last_unit"]
                not in explicit_execution_units
            ):
                raise ValueError(
                    f"{side} last quantity unit "
                    f"{row[f'{side}_last_unit']!r} does not match "
                    f"current execution units "
                    f"{sorted(explicit_execution_units)!r}"
                )
        effective_bests = [
            (
                row[f"{side}_px"]
                if row[f"{side}_px"] is not None
                else row[f"{side}_last_best_px"]
            )
            for side in ("bid", "ask")
        ]
        defined_bests = [
            price for price in effective_bests if price is not None
        ]
        expected_mid = (
            None
            if not defined_bests
            else (
                sum(defined_bests, Decimal(0))
                / Decimal(len(defined_bests))
            ).quantize(Decimal("0.000000000000000001"))
        )
        if row["mid_px"] != expected_mid:
            raise ValueError(
                "Book reference price does not match known side bests"
            )
        expected_spread = (
            None
            if any(price is None for price in effective_bests)
            else (
                effective_bests[1] - effective_bests[0]
            ).quantize(Decimal("0.000000000000000001"))
        )
        if row["spread"] != expected_spread:
            raise ValueError(
                "Book spread does not match known side bests"
            )
        maximum_live = max(maximum_live, live_count)
    final_books = (
        books.sort(["instrument", "unix"])
        .group_by("instrument", maintain_order=True)
        .tail(1)
    )
    if not final_books.filter(
        (pl.col("bid_count") != 0) | (pl.col("ask_count") != 0)
    ).is_empty():
        raise ValueError("final books retain stale live orders")
    return maximum_live


def validate_discovery_tables(
    books: pl.DataFrame,
    orders: pl.DataFrame,
    executions: pl.DataFrame,
    trades: pl.DataFrame,
) -> None:
    """Verify flat tables reproduce timestamp-local Book events."""
    expected_orders = books.select(
        (
            pl.col("bid_order_events").list.len()
            + pl.col("ask_order_events").list.len()
        ).sum()
    ).item()
    expected_executions = books.select(
        (
            pl.col("bid_executions").list.len()
            + pl.col("ask_executions").list.len()
        ).sum()
    ).item()
    if orders.height != expected_orders:
        raise ValueError("flattened order rows do not match Book events")
    if executions.height != expected_executions:
        raise ValueError(
            "flattened execution rows do not match Book events"
        )
    trade_execution_count = trades.select(
        (
            pl.col("buy_executions").list.len()
            + pl.col("sell_executions").list.len()
        ).sum()
    ).item()
    if trade_execution_count != executions.height:
        raise ValueError(
            "Trade compositions do not match flattened Executions"
        )
    if trades.select(
        pl.struct(["instrument", "unix", "hash"]).n_unique()
    ).item() != trades.height:
        raise ValueError("Trade table contains duplicate transactions")
    for name, values in (
        ("order", orders),
        ("execution", executions),
    ):
        unique_events = values.select(
            pl.struct(
                ["instrument", "book_unix", "book_side", "hash"]
            ).n_unique()
        ).item()
        if unique_events != values.height:
            raise ValueError(
                f"flattened {name} table contains duplicate events"
            )


def validate_focus_lifecycle(
    orders: pl.DataFrame,
    executions: pl.DataFrame,
) -> None:
    """Verify the documented MSFT new/ack/fill lifecycle."""
    lifecycle = orders.filter(
        pl.col("client_id") == "c0114d7a"
    ).sort("book_unix")
    if lifecycle.height != 3:
        raise ValueError("MSFT audit lifecycle must contain 3 Orders")
    if lifecycle["state"].to_list() != [
        int(State.CREATED),
        int(State.ACTIVE),
        int(State.FILLED),
    ]:
        raise ValueError("MSFT audit lifecycle states are inconsistent")
    if lifecycle["px"].to_list() != [Decimal("433.70")] * 3:
        raise ValueError("MSFT audit lifecycle lost its Order price")
    if lifecycle["qty"].to_list() != [
        Decimal(1),
        Decimal(1),
        Decimal(0),
    ]:
        raise ValueError("MSFT audit lifecycle quantities are inconsistent")
    order_xhash = lifecycle["xhash"][0]
    fills = executions.filter(
        pl.col("orders").list.contains(order_xhash)
    )
    if (
        fills.height != 1
        or fills["state"][0] != int(State.FILLED)
        or fills["px"][0] != Decimal("433.70")
        or fills["qty"][0] != Decimal(1)
    ):
        raise ValueError("MSFT linked Execution is incomplete")


def main() -> None:
    print("[1/5] Preparing replacement-safe Parquet datasets")
    MESSAGE_PATH.mkdir(parents=True, exist_ok=True)
    BOOK_PATH.mkdir(parents=True, exist_ok=True)
    ORDER_PATH.mkdir(parents=True, exist_ok=True)
    EXECUTION_PATH.mkdir(parents=True, exist_ok=True)
    TRADE_PATH.mkdir(parents=True, exist_ok=True)

    print("[2/5] Parsing, sorting, deduplicating, and partitioning messages")
    MessageRecorder(
        [ARCHIVE_PATH],
        target_path=MESSAGE_PATH,
    ).write_to_path()
    messages = pl.read_parquet(
        MESSAGE_PATH / "**" / "*.parquet",
        hive_partitioning=True,
    )
    start_unix = int(messages["unix"].min())
    end_unix = int(messages["unix"].max()) + 1
    state_counts = validate_messages(messages)
    print(
        f"      {messages.height:,} unique messages from "
        f"{archive_rows():,} input rows across "
        f"{messages['instrument'].n_unique()} instruments; "
        f"{state_counts['cancelled']:,} cancelled and "
        f"{state_counts['filled']:,} filled"
    )

    print("[3/5] Reading instrument/date paths and generating book KPIs")
    book_recorder = BookRecorder(
        MESSAGE_PATH,
        start_unix=start_unix,
        end_unix=end_unix,
    )
    book_recorder.write_books_to_path(BOOK_PATH)
    books = pl.read_parquet(
        BOOK_PATH / "**" / "*.parquet",
        hive_partitioning=True,
    )
    maximum_live = validate_live_books(books)
    print(
        f"      {books.height:,} snapshots for "
        f"{len(book_recorder.instrument_symbols())} instruments; "
        f"live lifecycle index validated (max {maximum_live:,})"
    )

    print(
        "[4/5] Materializing Order, Execution, and Trade tables "
        "in parallel after Book replay"
    )
    discovery = BookDiscoveryRecorder(BOOK_PATH)
    discovery.write_to_paths(
        ORDER_PATH,
        EXECUTION_PATH,
        TRADE_PATH,
    )
    orders = pl.read_parquet(
        ORDER_PATH / "**" / "*.parquet",
        hive_partitioning=True,
    )
    executions = pl.read_parquet(
        EXECUTION_PATH / "**" / "*.parquet",
        hive_partitioning=True,
    )
    trades = pl.read_parquet(
        TRADE_PATH / "**" / "*.parquet",
        hive_partitioning=True,
    )
    validate_discovery_tables(books, orders, executions, trades)
    validate_focus_lifecycle(orders, executions)
    print(
        f"      {orders.height:,} flat orders and "
        f"{executions.height:,} flat executions grouped into "
        f"{trades.height:,} transaction-time trades; "
        "Book event parity and MSFT lifecycle validated"
    )

    print("[5/5] Publishing refreshable, page-split browser resources")
    from build_demo_data import main as build_demo_data

    build_demo_data()
    print("      Open demo/ with `npm run dev` to inspect the pipeline")


if __name__ == "__main__":
    main()
