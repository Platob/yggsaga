"""Test-resource persistence helpers."""

from pathlib import Path
from zipfile import ZipFile

FIX_LOG_ARCHIVE = (
    Path(__file__).parents[3]
    / "demo"
    / "public"
    / "fix_logs.txt.zip"
)
FIX_LOG_PATH = Path(__file__).with_name("fix_logs.txt")


def persisted_fix_log() -> Path:
    """Return the persisted FIX log, extracting it once when absent."""
    if FIX_LOG_PATH.is_file():
        return FIX_LOG_PATH
    if not FIX_LOG_ARCHIVE.is_file():
        raise FileNotFoundError(
            f"missing FIX log archive: {FIX_LOG_ARCHIVE}"
        )
    with ZipFile(FIX_LOG_ARCHIVE) as archive:
        entries = [
            entry
            for entry in archive.infolist()
            if not entry.is_dir()
        ]
        if len(entries) != 1 or entries[0].filename != FIX_LOG_PATH.name:
            raise ValueError(
                "FIX log archive must contain only fix_logs.txt"
            )
        with archive.open(entries[0]) as source:
            with FIX_LOG_PATH.open("xb") as target:
                while chunk := source.read(1024 * 1024):
                    target.write(chunk)
    return FIX_LOG_PATH


__all__ = ["FIX_LOG_ARCHIVE", "FIX_LOG_PATH", "persisted_fix_log"]
