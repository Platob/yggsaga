"""Optional distributed Spark integration for ZIP-backed recorders."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from functools import partial
from pathlib import Path
from typing import Any

import pyarrow as pa

from .message import MessageRecorder

_CONTENT_SCHEMA_CODE = "content BINARY"


class SparkRecorder:
    """Run one ``MessageRecorder`` across Spark binary-file partitions."""

    __slots__ = ("recorder", "spark")

    def __init__(
        self,
        recorder: MessageRecorder,
        spark: Any = None,
    ) -> None:
        if not isinstance(recorder, MessageRecorder):
            raise TypeError("recorder must be a MessageRecorder")
        self.recorder = recorder
        self.spark = spark

    def to_dataframe(
        self,
        *,
        row_size: int = 10_000,
        byte_size: int = 64 * 1024 * 1024,
        partitions: int | None = None,
    ) -> Any:
        """Read ZIPs as binary rows and parse them with ``mapInArrow``."""
        _validate_size("row_size", row_size)
        _validate_size("byte_size", byte_size)
        partition_count = _partition_count(
            partitions,
            len(self.recorder.zip_sources),
        )
        spark = self._spark_session()
        archives = self._zip_dataframe(spark)
        archives = archives.repartition(partition_count)
        parser = partial(
            type(self).arrow_parse_zip_batches,
            row_size=row_size,
            byte_size=byte_size,
            start_unix=self.recorder.start_unix,
            end_unix=self.recorder.end_unix,
        )
        return archives.mapInArrow(
            parser,
            _spark_schema_code(self.recorder.message_schema()),
        )

    @staticmethod
    def arrow_parse_zip_batches(
        batches: Iterable[pa.RecordBatch],
        *,
        row_size: int = 10_000,
        byte_size: int = 64 * 1024 * 1024,
        start_unix: int | None = None,
        end_unix: int | None = None,
    ) -> Iterator[pa.RecordBatch]:
        """Parse binary ZIP columns inside one Spark Arrow partition."""
        _validate_size("row_size", row_size)
        _validate_size("byte_size", byte_size)
        _validate_unix_bound("start_unix", start_unix)
        _validate_unix_bound("end_unix", end_unix)
        if (
            start_unix is not None
            and end_unix is not None
            and end_unix < start_unix
        ):
            raise ValueError("end_unix must not precede start_unix")
        for batch in batches:
            content_id = batch.schema.get_field_index("content")
            if content_id < 0:
                raise ValueError(
                    "Spark ZIP batches must contain a content column"
                )
            for content in batch.column(content_id):
                zip_content = content.as_py()
                if not isinstance(zip_content, bytes):
                    raise TypeError(
                        "Spark ZIP content must be non-null bytes"
                    )
                yield from MessageRecorder(
                    [zip_content],
                    start_unix=start_unix,
                    end_unix=end_unix,
                ).to_arrow_batches(
                    row_size=row_size,
                    byte_size=byte_size,
                )

    def _spark_session(self) -> Any:
        if self.spark is not None:
            return self.spark
        try:
            from pyspark.sql import SparkSession
        except ImportError as error:
            raise RuntimeError(
                "Spark support requires `pip install saga[spark]`"
            ) from error
        self.spark = SparkSession.builder.getOrCreate()
        return self.spark

    def _zip_dataframe(self, spark: Any) -> Any:
        paths = [
            source.resolve().as_uri()
            for source in self.recorder.zip_sources
            if isinstance(source, Path)
        ]
        contents = [
            source
            for source in self.recorder.zip_sources
            if isinstance(source, bytes)
        ]
        archives = None
        if paths:
            archives = (
                spark.read.format("binaryFile")
                .load(paths)
                .select("content")
            )
        if contents:
            content_rows = [(content,) for content in contents]
            content_archives = spark.createDataFrame(
                content_rows,
                _CONTENT_SCHEMA_CODE,
            )
            archives = (
                content_archives
                if archives is None
                else archives.unionByName(content_archives)
            )
        if archives is None:
            archives = spark.createDataFrame(
                [],
                _CONTENT_SCHEMA_CODE,
            )
        return archives


def _validate_size(name: str, value: int) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an int")
    if value <= 0:
        raise ValueError(f"{name} must be positive")


def _validate_unix_bound(name: str, value: int | None) -> None:
    if value is not None and type(value) is not int:
        raise TypeError(f"{name} must be an int or None")


def _partition_count(
    partitions: int | None,
    source_count: int,
) -> int:
    if partitions is None:
        return max(1, source_count)
    if type(partitions) is not int:
        raise TypeError("partitions must be an int or None")
    if partitions <= 0:
        raise ValueError("partitions must be positive")
    return partitions


def _spark_schema_code(schema: pa.Schema) -> str:
    return ",\n".join(
        (
            f"{field.name} {_spark_type_code(field.type)}"
            + ("" if field.nullable else " NOT NULL")
        )
        for field in schema
    )


def _spark_type_code(data_type: pa.DataType) -> str:
    if pa.types.is_int64(data_type):
        return "BIGINT"
    if pa.types.is_int32(data_type):
        return "INT"
    if pa.types.is_string(data_type):
        return "STRING"
    if pa.types.is_decimal(data_type):
        return (
            f"DECIMAL({data_type.precision}, {data_type.scale})"
        )
    if pa.types.is_list(data_type):
        return f"ARRAY<{_spark_type_code(data_type.value_type)}>"
    if pa.types.is_map(data_type):
        return (
            f"MAP<{_spark_type_code(data_type.key_type)}, "
            f"{_spark_type_code(data_type.item_type)}>"
        )
    raise TypeError(f"unsupported Arrow type for Spark: {data_type}")


__all__ = ["SparkRecorder"]
