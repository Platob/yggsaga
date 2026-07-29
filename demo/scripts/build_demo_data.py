"""Build refreshable browser resources from Saga Parquet datasets."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
import json
from pathlib import Path
import shutil
import sys
from urllib.parse import quote
from zipfile import ZipFile

import polars as pl

ROOT = Path(__file__).parents[1]
REPOSITORY = ROOT.parent
sys.path.insert(0, str(REPOSITORY / "python" / "src"))

from saga import (  # noqa: E402
    Currency,
    MIC,
    RecordType,
    Side,
    State,
    TimeInForce,
)

MESSAGE_PATH = ROOT / "data" / "message"
BOOK_PATH = ROOT / "data" / "book"
ORDER_PATH = ROOT / "data" / "order"
EXECUTION_PATH = ROOT / "data" / "execution"
TRADE_PATH = ROOT / "data" / "trade"
ARCHIVE_PATH = ROOT / "public" / "fix_logs.txt.zip"
OUTPUT_PATH = ROOT / "public" / "data"
LEGACY_OUTPUT_PATH = ROOT / "public" / "demo-books.json"
RECORD_PAGE_SIZE = 100
AUDIT_PAGE_SIZE = 100


def number(value: Decimal | int | float | None) -> float | None:
    return None if value is None else float(value)


def unix_iso(unix: int | None) -> str | None:
    if unix is None:
        return None
    return datetime.fromtimestamp(
        unix / 1_000_000_000,
        UTC,
    ).isoformat().replace("+00:00", "Z")


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, separators=(",", ":")),
        encoding="utf-8",
    )


def levels(
    orders: list[dict[str, object]],
    *,
    reverse: bool,
) -> list[dict[str, object]]:
    grouped: dict[float, dict[str, object]] = {}
    for order in orders:
        px_value = order.get("px")
        if px_value is None:
            continue
        px = float(px_value)
        level = grouped.setdefault(
            px,
            {
                "qty": 0.0,
                "quantityOrders": 0,
                "orders": 0,
                "indicativeOrders": 0,
                "orderHashes": [],
            },
        )
        qty_value = order.get("qty")
        if qty_value is not None:
            level["qty"] = float(level["qty"]) + float(qty_value)
            level["quantityOrders"] = int(level["quantityOrders"]) + 1
        level["orders"] = int(level["orders"]) + 1
        if order.get("indicative") is True:
            level["indicativeOrders"] = (
                int(level["indicativeOrders"]) + 1
            )
        hashes = level["orderHashes"]
        if not isinstance(hashes, list):
            raise TypeError("orderHashes must be a list")
        hashes.append(str(order["hash"]))
    return [
        {
            "px": px,
            "qty": (
                grouped[px]["qty"]
                if grouped[px]["quantityOrders"]
                else None
            ),
            "orders": grouped[px]["orders"],
            "indicativeOrders": grouped[px]["indicativeOrders"],
            "indicative": bool(grouped[px]["indicativeOrders"]),
            "orderHashes": grouped[px]["orderHashes"],
        }
        for px in sorted(grouped, reverse=reverse)[:16]
    ]


def book_order(row: dict[str, object]) -> dict[str, object]:
    """Publish every typed Order field for interactive inspection."""
    side = row["side"]
    tif = row["tif"]
    ccy = row["ccy"]
    unix = int(row["unix"])
    return {
        "hash": str(row["hash"]),
        "xhash": str(row["xhash"]),
        "unix": str(unix),
        "time": unix_iso(unix),
        "cunix": (
            None if row["cunix"] is None else str(row["cunix"])
        ),
        "punix": (
            None if row["punix"] is None else str(row["punix"])
        ),
        "eunix": (
            None if row["eunix"] is None else str(row["eunix"])
        ),
        "sunix": (
            None if row["sunix"] is None else str(row["sunix"])
        ),
        "runix": str(row["runix"]),
        "version": row["version"],
        "state": State(row["state"]).name,
        "mic": MIC(row["mic"]).name,
        "symbol": row["symbol"],
        "senderSession": row["sender_session_code"],
        "targetSession": row["target_session_code"],
        "instrument": row["instrument_symbol"],
        "account": row["account_symbol"],
        "user": row["user_symbol"],
        "side": None if side is None else Side(side).name,
        "tif": None if tif is None else TimeInForce(tif).name,
        "px": number(row["px"]),
        "ccy": None if ccy is None else Currency(ccy).name,
        "qty": number(row["qty"]),
        "unit": row["unit"],
        "orderId": row["order_id"],
        "clientId": row["client_id"],
        "venueId": row["venue_id"],
        "rejectReason": row["reject_reason"],
        "indicative": row["indicative"],
        "hiddenQty": number(row["hqty"]),
        "executionHashes": [str(value) for value in row["execs"]],
    }


def book_execution(row: dict[str, object]) -> dict[str, object]:
    """Publish a timestamp-local execution for replay inspection."""
    side = row["side"]
    ccy = row["ccy"]
    unix = int(row["unix"])
    return {
        "hash": str(row["hash"]),
        "xhash": str(row["xhash"]),
        "unix": str(unix),
        "time": unix_iso(unix),
        "state": State(row["state"]).name,
        "mic": MIC(row["mic"]).name,
        "instrument": row["instrument_symbol"],
        "account": row["account_symbol"],
        "user": row["user_symbol"],
        "side": None if side is None else Side(side).name,
        "px": number(row["px"]),
        "ccy": None if ccy is None else Currency(ccy).name,
        "qty": number(row["qty"]),
        "unit": row["unit"],
        "senderSession": row["sender_session_code"],
        "targetSession": row["target_session_code"],
        "orderHashes": [str(value) for value in row["orders"]],
    }


def trade_record(row: dict[str, object]) -> dict[str, object]:
    """Publish one same-instrument, same-Unix execution exchange."""
    ccy = row["ccy"]
    side = row["side"]
    unix = int(row["unix"])
    return {
        "hash": str(row["hash"]),
        "xhash": str(row["xhash"]),
        "unix": str(unix),
        "time": unix_iso(unix),
        "bookHash": str(row["book_hash"]),
        "bookUnix": str(row["book_unix"]),
        "instrument": row["instrument_symbol"],
        "state": State(row["state"]).name,
        "mic": MIC(row["mic"]).name,
        "side": None if side is None else Side(side).name,
        "px": number(row["px"]),
        "ccy": None if ccy is None else Currency(ccy).name,
        "qty": number(row["qty"]),
        "unit": row["unit"],
        "buyQty": number(row["buy_qty"]),
        "sellQty": number(row["sell_qty"]),
        "netQty": number(row["net_qty"]),
        "buyCount": row["buy_count"],
        "sellCount": row["sell_count"],
        "buyExecutions": [
            book_execution(execution)
            for execution in row["buy_executions"]
        ],
        "sellExecutions": [
            book_execution(execution)
            for execution in row["sell_executions"]
        ],
    }


def audit_order(
    row: dict[str, object],
    linked_executions: list[str],
) -> dict[str, object]:
    """Publish one Order row read from flattened final Parquet."""
    return {
        **book_order(row),
        "bookHash": str(row["book_hash"]),
        "bookXhash": str(row["book_xhash"]),
        "bookUnix": str(row["book_unix"]),
        "bookTime": unix_iso(int(row["book_unix"])),
        "bookSunix": (
            None
            if row["book_sunix"] is None
            else str(row["book_sunix"])
        ),
        "bookInstrument": row["book_instrument_symbol"],
        "bookSide": Side(row["book_side"]).name,
        "linkedExecutions": linked_executions,
    }


def audit_execution(
    row: dict[str, object],
) -> dict[str, object]:
    """Publish one Execution row read from flattened final Parquet."""
    return {
        **book_execution(row),
        "bookHash": str(row["book_hash"]),
        "bookXhash": str(row["book_xhash"]),
        "bookUnix": str(row["book_unix"]),
        "bookTime": unix_iso(int(row["book_unix"])),
        "bookSunix": (
            None
            if row["book_sunix"] is None
            else str(row["book_sunix"])
        ),
        "bookInstrument": row["book_instrument_symbol"],
        "bookSide": Side(row["book_side"]).name,
    }


def write_audit_resources(
    orders: pl.DataFrame,
    executions: pl.DataFrame,
) -> dict[str, object]:
    """Write bounded audit pages sourced only from flat final tables."""
    execution_rows = list(
        executions.sort(
            ["book_unix", "hash"],
            descending=[True, False],
        ).iter_rows(named=True)
    )
    execution_links: dict[int, list[str]] = defaultdict(list)
    for row in execution_rows:
        for order_xhash in row["orders"]:
            execution_links[int(order_xhash)].append(str(row["hash"]))
    order_rows = list(
        orders.sort(
            ["book_unix", "version", "hash"],
            descending=[True, True, False],
        ).iter_rows(named=True)
    )
    audit_orders = [
        audit_order(
            row,
            execution_links.get(int(row["xhash"]), []),
        )
        for row in order_rows
    ]
    audit_executions = [
        audit_execution(row) for row in execution_rows
    ]

    def write_pages(
        kind: str,
        records: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        index = []
        for offset, record in enumerate(records):
            page = offset // AUDIT_PAGE_SIZE
            page_index = offset % AUDIT_PAGE_SIZE
            index.append(
                {
                    "kind": kind,
                    "hash": record["hash"],
                    "xhash": record["xhash"],
                    "unix": record["unix"],
                    "time": record["time"],
                    "bookUnix": record["bookUnix"],
                    "bookTime": record["bookTime"],
                    "instrument": record["bookInstrument"],
                    "side": record["side"],
                    "state": record["state"],
                    "px": record["px"],
                    "qty": record["qty"],
                    "account": record["account"],
                    "orderId": record.get("orderId"),
                    "clientId": record.get("clientId"),
                    "venueId": record.get("venueId"),
                    "links": record.get(
                        "linkedExecutions",
                        record.get("orderHashes", []),
                    ),
                    "linkedCount": len(
                        record.get(
                            "linkedExecutions",
                            record.get("orderHashes", []),
                        )
                    ),
                    "page": page,
                    "index": page_index,
                }
            )
        for page, start in enumerate(
            range(0, len(records), AUDIT_PAGE_SIZE)
        ):
            write_json(
                OUTPUT_PATH
                / "audit"
                / kind
                / f"page-{page:04d}.json",
                {
                    "page": page,
                    "records": records[
                        start : start + AUDIT_PAGE_SIZE
                    ],
                },
            )
        return index

    order_index = write_pages("orders", audit_orders)
    execution_index = write_pages(
        "executions",
        audit_executions,
    )
    write_json(
        OUTPUT_PATH / "audit" / "index.json",
        {
            "orders": order_index,
            "executions": execution_index,
        },
    )
    return {
        "auditPageSize": AUDIT_PAGE_SIZE,
        "auditIndexUrl": "/data/audit/index.json",
        "auditOrderPageUrlTemplate": (
            "/data/audit/orders/page-{page}.json"
        ),
        "auditExecutionPageUrlTemplate": (
            "/data/audit/executions/page-{page}.json"
        ),
    }


def source_line_stats() -> tuple[int, int, int]:
    lines: list[bytes] = []
    with ZipFile(ARCHIVE_PATH) as archive:
        for member in archive.namelist():
            if member.endswith("/"):
                continue
            lines.extend(
                line
                for line in archive.read(member).splitlines()
                if line.strip()
            )
    return (
        len(lines),
        len(set(lines)),
        sum(len(line) for line in lines),
    )


def record_preview(row: dict[str, object]) -> dict[str, object]:
    unix = int(row["unix"])
    side = row["side"]
    tif = row["tif"]
    ccy = row["ccy"]
    errors = [
        {
            "tag": int(error["key"]),
            "reason": str(error["value"]),
        }
        for error in (row["fix_errors"] or [])
    ]
    return {
        "hash": str(row["hash"]),
        "xhash": str(row["xhash"]),
        "unix": str(unix),
        "time": unix_iso(unix),
        "recordedTime": unix_iso(row["runix"]),
        "category": row["cat"],
        "instrument": row["instrument"],
        "symbol": row["symbol"] or None,
        "rtype": RecordType(row["rtype"]).name,
        "fixVersion": row["fix_version"],
        "state": State(row["state"]).name,
        "side": None if side is None else Side(side).name,
        "mic": MIC(row["mic"]).name,
        "senderSession": row["sender_session_code"],
        "targetSession": row["target_session_code"],
        "account": row["account_symbol"],
        "user": row["user_symbol"],
        "tif": None if tif is None else TimeInForce(tif).name,
        "px": number(row["px"]),
        "ccy": None if ccy is None else Currency(ccy).name,
        "qty": number(row["qty"]),
        "unit": row["unit"],
        "version": row["version"],
        "byteSize": row["byte_size"],
        "errorCount": len(errors),
        "errors": errors,
        "tagCount": len(row["fix_tags"]),
    }


def snapshot_row(row: dict[str, object]) -> dict[str, object]:
    unix = int(row["unix"])
    bid_live_orders = [
        book_order(order) for order in row["bid_live_orders"]
    ]
    ask_live_orders = [
        book_order(order) for order in row["ask_live_orders"]
    ]
    return {
        "unix": str(unix),
        "sunix": (
            None if row["sunix"] is None else str(row["sunix"])
        ),
        "time": unix_iso(unix),
        "instrument": row["instrument"],
        "ccy": (
            None
            if row["ccy"] is None
            else Currency(row["ccy"]).name
        ),
        "unit": row["unit"],
        "bids": levels(row["bid_live_orders"], reverse=True),
        "asks": levels(row["ask_live_orders"], reverse=False),
        "liveOrders": bid_live_orders + ask_live_orders,
        "orderEvents": [
            book_order(order)
            for order in (
                row["bid_order_events"] + row["ask_order_events"]
            )
        ],
        "bidOrders": row["bid_count"],
        "askOrders": row["ask_count"],
        "bidExecutions": row["bid_execution_count"],
        "askExecutions": row["ask_execution_count"],
        "bidExecutionEvents": [
            book_execution(execution)
            for execution in row["bid_executions"]
        ],
        "askExecutionEvents": [
            book_execution(execution)
            for execution in row["ask_executions"]
        ],
        "bidQty": number(row["bid_qty"]),
        "askQty": number(row["ask_qty"]),
        "bidCcy": (
            None
            if row["bid_ccy"] is None
            else Currency(row["bid_ccy"]).name
        ),
        "askCcy": (
            None
            if row["ask_ccy"] is None
            else Currency(row["ask_ccy"]).name
        ),
        "bidUnit": row["bid_unit"],
        "askUnit": row["ask_unit"],
        "bidVwap": number(row["bid_vwap"]),
        "askVwap": number(row["ask_vwap"]),
        "bidLastBestPx": number(row["bid_last_best_px"]),
        "askLastBestPx": number(row["ask_last_best_px"]),
        "bidLastPx": number(row["bid_last_px"]),
        "askLastPx": number(row["ask_last_px"]),
        "bidLastCcy": (
            None
            if row["bid_last_ccy"] is None
            else Currency(row["bid_last_ccy"]).name
        ),
        "askLastCcy": (
            None
            if row["ask_last_ccy"] is None
            else Currency(row["ask_last_ccy"]).name
        ),
        "bidLastUnit": row["bid_last_unit"],
        "askLastUnit": row["ask_last_unit"],
        "vwap": number(row["vwap"]),
        "lastExecPx": number(row["last_exec_px"]),
        "spread": number(row["spread"]),
        "midPx": number(row["mid_px"]),
        "imbalance": number(row["imbalance"]),
    }


def instrument_statistics(
    symbol: str,
    snapshots: list[dict[str, object]],
    *,
    message_rows: int,
    order_rows: int,
    execution_rows: int,
    trade_rows: int,
) -> dict[str, object]:
    spreads = [
        float(snapshot["spread"])
        for snapshot in snapshots
        if snapshot["spread"] is not None
        and float(snapshot["spread"]) >= 0
    ]
    return {
        "symbol": symbol,
        "messageRows": message_rows,
        "bookRows": len(snapshots),
        "orderRows": order_rows,
        "executionRows": execution_rows,
        "tradeRows": trade_rows,
        "snapshotCount": len(snapshots),
        "eventSnapshots": sum(
            snapshot["sunix"] is None for snapshot in snapshots
        ),
        "scheduledSnapshots": sum(
            snapshot["sunix"] is not None for snapshot in snapshots
        ),
        "firstTime": snapshots[0]["time"] if snapshots else None,
        "lastTime": snapshots[-1]["time"] if snapshots else None,
        "maxBidOrders": max(
            (int(snapshot["bidOrders"]) for snapshot in snapshots),
            default=0,
        ),
        "maxAskOrders": max(
            (int(snapshot["askOrders"]) for snapshot in snapshots),
            default=0,
        ),
        "executionEvents": sum(
            int(snapshot["bidExecutions"])
            + int(snapshot["askExecutions"])
            for snapshot in snapshots
        ),
        "averageSpread": (
            sum(spreads) / len(spreads) if spreads else None
        ),
        "crossedSnapshots": sum(
            snapshot["spread"] is not None
            and float(snapshot["spread"]) < 0
            for snapshot in snapshots
        ),
    }


def main() -> None:
    messages = pl.read_parquet(
        MESSAGE_PATH / "**" / "*.parquet",
        hive_partitioning=True,
    )
    books = pl.read_parquet(
        BOOK_PATH / "**" / "*.parquet",
        hive_partitioning=True,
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

    if OUTPUT_PATH.exists():
        shutil.rmtree(OUTPUT_PATH)
    OUTPUT_PATH.mkdir(parents=True)
    if LEGACY_OUTPUT_PATH.exists():
        LEGACY_OUTPUT_PATH.unlink()

    records = [
        record_preview(row)
        for row in messages.sort(
            "unix",
            descending=True,
        ).iter_rows(named=True)
    ]
    record_index = []
    for offset, record in enumerate(records):
        page = offset // RECORD_PAGE_SIZE
        index = offset % RECORD_PAGE_SIZE
        record_index.append(
            {
                "hash": record["hash"],
                "xhash": record["xhash"],
                "unix": record["unix"],
                "time": record["time"],
                "instrument": record["instrument"],
                "symbol": record["symbol"],
                "rtype": record["rtype"],
                "state": record["state"],
                "side": record["side"],
                "senderSession": record["senderSession"],
                "targetSession": record["targetSession"],
                "account": record["account"],
                "user": record["user"],
                "errorCount": record["errorCount"],
                "page": page,
                "index": index,
            }
        )
    write_json(OUTPUT_PATH / "record-index.json", record_index)
    for page, start in enumerate(
        range(0, len(records), RECORD_PAGE_SIZE)
    ):
        write_json(
            OUTPUT_PATH / "records" / f"page-{page:04d}.json",
            {
                "page": page,
                "records": records[start : start + RECORD_PAGE_SIZE],
            },
        )

    audit_resources = write_audit_resources(orders, executions)
    trade_records = [
        trade_record(row)
        for row in trades.sort(
            ["unix", "hash"],
            descending=[True, False],
        ).iter_rows(named=True)
    ]
    write_json(
        OUTPUT_PATH / "trades" / "index.json",
        {"trades": trade_records},
    )

    snapshots_by_instrument: dict[
        str, list[dict[str, object]]
    ] = defaultdict(list)
    for row in books.sort(["instrument", "unix"]).iter_rows(named=True):
        snapshots_by_instrument[row["instrument"]].append(
            snapshot_row(row)
        )

    instruments = []
    for symbol, snapshots in sorted(snapshots_by_instrument.items()):
        statistics = instrument_statistics(
            symbol,
            snapshots,
            message_rows=messages.filter(
                pl.col("instrument") == symbol
            ).height,
            order_rows=orders.filter(
                pl.col("instrument") == symbol
            ).height,
            execution_rows=executions.filter(
                pl.col("instrument") == symbol
            ).height,
            trade_rows=trades.filter(
                pl.col("instrument") == symbol
            ).height,
        )
        instruments.append(statistics)
        write_json(
            OUTPUT_PATH
            / "books"
            / f"{quote(symbol, safe='')}.json",
            {
                "instrument": symbol,
                "statistics": statistics,
                "snapshots": snapshots,
            },
        )

    message_count = messages.height
    input_rows, unique_input_rows, source_bytes = source_line_stats()
    parse_errors = messages.select(
        pl.col("fix_errors").is_not_null().sum()
    ).item()
    message_partitions = (
        messages.select(["cat", "instrument", "unix_date"])
        .unique()
        .height
    )
    hash_quality_by_type = []
    for record_type_id in sorted(messages["rtype"].unique().to_list()):
        typed = messages.filter(pl.col("rtype") == record_type_id)
        unique_keys = typed.select(
            pl.struct(["rtype", "hash"]).n_unique()
        ).item()
        hash_quality_by_type.append(
            {
                "recordType": RecordType(record_type_id).name,
                "records": typed.height,
                "unique": unique_keys,
                "duplicates": typed.height - unique_keys,
                "rate": (
                    unique_keys / typed.height
                    if typed.height
                    else 0
                ),
            }
        )
    unique_record_keys = sum(
        item["unique"] for item in hash_quality_by_type
    )
    summary = {
        "inputRows": input_rows,
        "messageCount": message_count,
        "uniqueMessages": unique_record_keys,
        "duplicateMessages": input_rows - unique_input_rows,
        "orderCount": messages.filter(
            pl.col("rtype") == int(RecordType.ORDER)
        ).height,
        "executionCount": messages.filter(
            pl.col("rtype") == int(RecordType.EXECUTION)
        ).height,
        "cancelledCount": messages.filter(
            pl.col("state") == int(State.CANCELLED)
        ).height,
        "filledCount": messages.filter(
            pl.col("state") == int(State.FILLED)
        ).height,
        "parseErrors": parse_errors,
        "parseErrorRate": (
            parse_errors / message_count if message_count else 0
        ),
        "sourceBytes": source_bytes,
        "messagePartitions": message_partitions,
        "bookSnapshots": books.height,
        "orderTableRows": orders.height,
        "executionTableRows": executions.height,
        "tradeTableRows": trades.height,
        "matchedTradeRows": trades.filter(
            (pl.col("buy_count") > 0)
            & (pl.col("sell_count") > 0)
        ).height,
        "orderTablePartitions": (
            orders.select(["instrument", "unix_date"]).unique().height
        ),
        "executionTablePartitions": (
            executions.select(["instrument", "unix_date"]).unique().height
        ),
        "tradeTablePartitions": (
            trades.select(["instrument", "unix_date"]).unique().height
        ),
        "scheduledSnapshots": books.filter(
            pl.col("sunix").is_not_null()
        ).height,
        "datePartitions": messages["unix_date"].n_unique(),
        "instrumentCount": len(instruments),
        "hashQualityByType": hash_quality_by_type,
    }
    write_json(
        OUTPUT_PATH / "manifest.json",
        {
            "source": "saga-parquet",
            "generatedAt": datetime.now(UTC).isoformat(),
            "summary": summary,
            "recordPageSize": RECORD_PAGE_SIZE,
            "recordPageCount": (
                len(records) + RECORD_PAGE_SIZE - 1
            )
            // RECORD_PAGE_SIZE,
            "recordIndexUrl": "/data/record-index.json",
            "recordPageUrlTemplate": "/data/records/page-{page}.json",
            "bookUrlTemplate": "/data/books/{instrument}.json",
            "tradeUrl": "/data/trades/index.json",
            **audit_resources,
            "instruments": instruments,
        },
    )
    print(
        f"{OUTPUT_PATH}: {message_count} indexed messages in "
        f"{(len(records) + RECORD_PAGE_SIZE - 1) // RECORD_PAGE_SIZE} "
        f"pages, {books.height} snapshots across "
        f"{len(instruments)} instrument files"
    )


if __name__ == "__main__":
    main()
