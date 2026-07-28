from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pyarrow as pa
import pytest

from saga import MessageRecorder
from saga.recorder import SparkRecorder
from tests.resources import persisted_fix_log


def _first_log_line() -> bytes:
    with persisted_fix_log().open("rb") as lines:
        return next(lines).rstrip(b"\r\n")


def _zip_content(*lines: bytes) -> bytes:
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        archive.writestr("messages.txt", b"\n".join(lines))
    return content.getvalue()


def test_spark_recorder_parses_partition_zip_contents() -> None:
    input_batch = pa.RecordBatch.from_arrays(
        [
            pa.array(
                [
                    _zip_content(_first_log_line()),
                    _zip_content(_first_log_line()),
                ],
                type=pa.binary(),
            )
        ],
        names=["content"],
    )

    batches = list(
        SparkRecorder.arrow_parse_zip_batches(
            [input_batch],
            row_size=1,
        )
    )

    assert [batch.num_rows for batch in batches] == [1, 1]
    assert all(
        batch.schema == MessageRecorder.message_schema()
        for batch in batches
    )


def test_spark_recorder_validates_partition_arrow_input() -> None:
    missing_content = pa.RecordBatch.from_arrays(
        [pa.array([b"value"])],
        names=["other"],
    )
    null_content = pa.RecordBatch.from_arrays(
        [pa.array([None], type=pa.binary())],
        names=["content"],
    )

    with pytest.raises(ValueError, match="content column"):
        next(
            SparkRecorder.arrow_parse_zip_batches(
                [missing_content]
            )
        )
    with pytest.raises(TypeError, match="non-null bytes"):
        next(
            SparkRecorder.arrow_parse_zip_batches(
                [null_content]
            )
        )
    with pytest.raises(TypeError, match="row_size"):
        next(
            SparkRecorder.arrow_parse_zip_batches(
                [],
                row_size=1.5,  # type: ignore[arg-type]
            )
        )
    with pytest.raises(ValueError, match="byte_size"):
        next(
            SparkRecorder.arrow_parse_zip_batches(
                [],
                byte_size=0,
            )
        )


def test_spark_recorder_maps_paths_and_contents_in_partitions(
    tmp_path: Path,
) -> None:
    path = tmp_path / "messages.zip"
    content = _zip_content(_first_log_line())
    recorder = MessageRecorder(
        [path, content],
        start_unix=0,
        end_unix=2**63,
    )
    spark = Mock()
    path_archives = (
        spark.read.format.return_value.load.return_value
        .select.return_value
    )
    content_archives = spark.createDataFrame.return_value
    archives = path_archives.unionByName.return_value
    partitioned = archives.repartition.return_value
    dataframe = partitioned.mapInArrow.return_value

    result = SparkRecorder(
        recorder,
        spark=spark,
    ).to_dataframe(
        row_size=1,
        byte_size=1024,
        partitions=2,
    )

    assert result is dataframe
    spark.read.format.assert_called_once_with("binaryFile")
    spark.read.format.return_value.load.assert_called_once_with(
        [path.resolve().as_uri()]
    )
    (
        spark.read.format.return_value.load.return_value
        .select.assert_called_once_with("content")
    )
    spark.createDataFrame.assert_called_once_with(
        [(content,)],
        "content BINARY",
    )
    path_archives.unionByName.assert_called_once_with(content_archives)
    archives.repartition.assert_called_once_with(2)
    parser, schema_code = partitioned.mapInArrow.call_args.args
    assert "fix_tags MAP<INT, ARRAY<STRING>> NOT NULL" in schema_code
    assert parser.keywords["start_unix"] == 0
    assert parser.keywords["end_unix"] == 2**63
    parsed = list(
        parser(
            [
                pa.RecordBatch.from_arrays(
                    [pa.array([content], type=pa.binary())],
                    names=["content"],
                )
            ]
        )
    )
    assert [batch.num_rows for batch in parsed] == [1]


def test_spark_recorder_defaults_to_one_partition_per_source() -> None:
    spark = Mock()
    archives = spark.createDataFrame.return_value
    partitioned = archives.repartition.return_value

    SparkRecorder(
        MessageRecorder(),
        spark=spark,
    ).to_dataframe()

    spark.createDataFrame.assert_called_once_with(
        [],
        "content BINARY",
    )
    archives.repartition.assert_called_once_with(1)
    partitioned.mapInArrow.assert_called_once()


def test_spark_recorder_validates_configuration() -> None:
    spark_recorder = SparkRecorder(MessageRecorder(), spark=Mock())

    with pytest.raises(TypeError, match="recorder"):
        SparkRecorder(object())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="row_size"):
        spark_recorder.to_dataframe(row_size=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="row_size"):
        spark_recorder.to_dataframe(row_size=0)
    with pytest.raises(TypeError, match="byte_size"):
        spark_recorder.to_dataframe(byte_size=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="byte_size"):
        spark_recorder.to_dataframe(byte_size=0)
    with pytest.raises(TypeError, match="partitions"):
        spark_recorder.to_dataframe(partitions=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="partitions"):
        spark_recorder.to_dataframe(partitions=0)
    with pytest.raises(ValueError, match="end_unix"):
        next(
            SparkRecorder.arrow_parse_zip_batches(
                [],
                start_unix=2,
                end_unix=1,
            )
        )


def test_spark_recorder_reports_missing_optional_runtime() -> None:
    if find_spec("pyspark") is not None:
        pytest.skip("PySpark is installed")

    with pytest.raises(RuntimeError, match=r"saga\[spark\]"):
        SparkRecorder(MessageRecorder()).to_dataframe()

