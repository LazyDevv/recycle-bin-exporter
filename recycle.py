"""Recover original files from Windows recycle bin $I and $R pairs.

Windows stores metadata about deleted files in hidden $I files that sit next to
their binary content in $R files.  This utility reconstructs the original file
names, sizes, and deletion timestamps and copies the $R payloads to a user
specified directory.
"""

import argparse
import logging
import os
import shutil
import struct
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Optional

LOGGER = logging.getLogger("recycle_recovery")


class RecycleRecord:
    """Container for a matching $I/$R pair."""

    def __init__(
        self,
        file_id: str,
        source_dir: Path,
        dollar_i: Path,
        dollar_r: Path,
        original_path: str,
        original_name: str,
        original_size: int,
        deleted_time: Optional[datetime],
    ) -> None:
        self.file_id = file_id
        self.source_dir = source_dir
        self.dollar_i = dollar_i
        self.dollar_r = dollar_r
        self.original_path = original_path
        self.original_name = original_name
        self.original_size = original_size
        self.deleted_time = deleted_time

    @property
    def payload_exists(self) -> bool:
        """Return True when the $R file exists on disk."""
        return self.dollar_r.exists()


def filetime_to_datetime(raw_value: int) -> Optional[datetime]:
    """Convert a unsigned 64-bit Windows FILETIME to a datetime."""

    if not raw_value:
        return None

    # FILETIME counts 100-nanosecond intervals since 1601-01-01 UTC.
    WINDOWS_EPOCH_OFFSET = 116_444_736_000_000_000
    if raw_value < WINDOWS_EPOCH_OFFSET:
        return None

    seconds = (raw_value - WINDOWS_EPOCH_OFFSET) / 10_000_000
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


def parse_dollar_i(dollar_i: Path):
    """Extract metadata from a $I file."""

    data = dollar_i.read_bytes()
    if len(data) < 24:
        raise ValueError("File too small to be a valid $I file.")

    file_size = struct.unpack_from("<Q", data, 8)[0]
    raw_deleted_ts = struct.unpack_from("<Q", data, 16)[0]
    deleted_time = filetime_to_datetime(raw_deleted_ts)

    try:
        original_path = data[24:].decode("utf-16le").rstrip("\x00")
    except UnicodeDecodeError:
        original_path = ""

    original_name = os.path.basename(original_path) or dollar_i.stem[2:]
    return original_path, original_name, file_size, deleted_time


def discover_records(source_dir: Path):
    """Yield records for all $I files in the provided directory."""

    for entry in sorted(source_dir.iterdir()):
        if not entry.name.startswith("$I"):
            continue

        file_id = entry.name[2:]
        dollar_r = source_dir / f"$R{file_id}"
        try:
            original_path, original_name, file_size, deleted_time = parse_dollar_i(entry)
        except (OSError, ValueError) as exc:
            LOGGER.warning("Skipping %s: %s", entry.name, exc)
            continue

        yield RecycleRecord(
            file_id=file_id,
            source_dir=source_dir,
            dollar_i=entry,
            dollar_r=dollar_r,
            original_path=original_path,
            original_name=original_name,
            original_size=file_size,
            deleted_time=deleted_time,
        )


def ensure_directory(path: Path) -> None:
    """Create a directory (and parents) when it does not already exist."""

    path.mkdir(parents=True, exist_ok=True)


def _sanitize_relative_path(original_path: str, fallback_name: str) -> Path:
    """Return a safe relative path derived from the original absolute path."""

    pure_path = PureWindowsPath(original_path)
    anchor = pure_path.anchor
    relative = pure_path
    if anchor:
        try:
            relative = pure_path.relative_to(anchor)
        except ValueError:
            relative = pure_path

    parts = [part for part in relative.parts if part not in ("", ".", "..")]

    return Path(*parts) if parts else Path(fallback_name)


def build_destination_path(
    base_output: Path,
    record: RecycleRecord,
    preserve_paths: bool,
) -> Path:
    """Create the destination path for the recovered file."""

    if preserve_paths and record.original_path:
        relative_path = _sanitize_relative_path(record.original_path, record.original_name)
        dest_path = base_output / relative_path
    else:
        dest_path = base_output / record.original_name

    ensure_directory(dest_path.parent)

    counter = 1
    final_path = dest_path
    base, suffix = os.path.splitext(dest_path.name)
    while final_path.exists():
        final_path = dest_path.with_name(f"{base}_{counter}{suffix}")
        counter += 1

    return final_path


def recover_records(records, output_dir: Path, dry_run: bool = False, preserve_paths: bool = False) -> int:
    """Copy recovered files to the output directory."""

    ensure_directory(output_dir)
    recovered_count = 0

    for record in records:
        if not record.payload_exists:
            LOGGER.warning("Missing $R counterpart for %s", record.dollar_i.name)
            continue

        delete_info = (
            record.deleted_time.isoformat() if record.deleted_time else "unknown time"
        )
        LOGGER.debug(
            "Record %s | %s bytes | deleted %s | original %s",
            record.file_id,
            record.original_size,
            delete_info,
            record.original_path or record.original_name,
        )

        dest_path = build_destination_path(output_dir, record, preserve_paths)
        try:
            display_target = dest_path.relative_to(output_dir)
        except ValueError:
            display_target = dest_path

        LOGGER.info("Recovering %s -> %s", record.original_name, display_target)

        if dry_run:
            continue

        shutil.copy2(record.dollar_r, dest_path)
        recovered_count += 1

    return recovered_count


def configure_logging(verbosity: int) -> None:
    """Adjust logging verbosity."""

    level = logging.WARNING
    if verbosity == 1:
        level = logging.INFO
    elif verbosity >= 2:
        level = logging.DEBUG

    logging.basicConfig(level=level, format="%(levelname)s: %(message)s")


def parse_args() -> argparse.Namespace:
    """Build and parse the CLI arguments."""

    parser = argparse.ArgumentParser(
        description="Recover files from Windows recycle bin $I/$R pairs."
    )
    parser.add_argument(
        "-s",
        "--source",
        required=True,
        type=Path,
        help="Directory that contains $I and $R files (e.g. C:\\$Recycle.Bin\\SID).",
    )
    parser.add_argument(
        "-d",
        "--destination",
        type=Path,
        default=None,
        help="Output directory for recovered files. Defaults to ./recovered_output_<timestamp>.",
    )
    parser.add_argument(
        "--preserve-paths",
        action="store_true",
        help="Recreate the original directory structure inside the destination.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Discover files and show what would be recovered without copying data.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase verbosity (use twice for debug logging).",
    )
    return parser.parse_args()


def main() -> None:
    """Entry point."""

    args = parse_args()
    configure_logging(args.verbose)

    source_dir = args.source.expanduser().resolve()
    if not source_dir.exists():
        raise SystemExit(f"Source directory does not exist: {source_dir}")
    if not source_dir.is_dir():
        raise SystemExit(f"Source must be a directory: {source_dir}")

    output_dir = (
        args.destination
        if args.destination
        else Path(__file__).parent / f"recovered_output_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )
    output_dir = output_dir.expanduser().resolve()

    records = list(discover_records(source_dir))
    if not records:
        LOGGER.warning("No $I files found under %s", source_dir)
        return

    if args.dry_run:
        LOGGER.info("Dry-run enabled: no files will be copied.")

    recovered_count = recover_records(
        records=records,
        output_dir=output_dir,
        dry_run=args.dry_run,
        preserve_paths=args.preserve_paths,
    )

    LOGGER.warning("Recovered %s file(s) to %s", recovered_count, output_dir)


if __name__ == "__main__":
    main()
