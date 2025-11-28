from __future__ import annotations

import struct
from datetime import datetime, timezone
from pathlib import Path

import recycle


def filetime_from_datetime(value: datetime) -> int:
    """Convert a datetime to Windows FILETIME ticks."""

    WINDOWS_EPOCH_OFFSET = 116_444_736_000_000_000
    seconds = value.timestamp()
    return int(seconds * 10_000_000) + WINDOWS_EPOCH_OFFSET


def create_dollar_i(
    path: Path, *, original_path: str, file_size: int, deleted_time: datetime
) -> None:
    """Write the bytes of a $I file to disk."""

    buffer = bytearray(24)
    struct.pack_into("<Q", buffer, 0, 2)  # version
    struct.pack_into("<Q", buffer, 8, file_size)
    struct.pack_into("<Q", buffer, 16, filetime_from_datetime(deleted_time))
    buffer.extend(original_path.encode("utf-16le"))
    buffer.extend(b"\x00\x00")
    path.write_bytes(buffer)


def test_parse_dollar_i_round_trip(tmp_path: Path) -> None:
    source_path = tmp_path / "$I12345678"
    deleted_time = datetime(2023, 1, 1, 12, tzinfo=timezone.utc)
    original_path = r"C:\Users\demo\Documents\resume.docx"
    create_dollar_i(source_path, original_path=original_path, file_size=42, deleted_time=deleted_time)

    parsed_path, filename, size, parsed_deleted_time = recycle.parse_dollar_i(source_path)

    assert parsed_path == original_path
    assert filename == "resume.docx"
    assert size == 42
    assert parsed_deleted_time == deleted_time


def test_recover_records_copies_payload(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    output_dir = tmp_path / "output"
    source_dir.mkdir()

    file_id = "ABCDEF01"
    original_path = r"C:\Data\important.txt"
    deleted_time = datetime(2024, 3, 15, 8, 30, tzinfo=timezone.utc)
    create_dollar_i(
        source_dir / f"$I{file_id}",
        original_path=original_path,
        file_size=5,
        deleted_time=deleted_time,
    )

    payload = b"hello"
    (source_dir / f"$R{file_id}").write_bytes(payload)

    records = list(recycle.discover_records(source_dir))
    assert len(records) == 1

    recovered = recycle.recover_records(
        records=records,
        output_dir=output_dir,
        dry_run=False,
        preserve_paths=True,
    )

    assert recovered == 1
    expected_path = output_dir / "Data" / "important.txt"
    assert expected_path.read_bytes() == payload
