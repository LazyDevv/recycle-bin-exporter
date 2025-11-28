# Recycle Bin Exporter

Recover files from Windows recycle bin `$I` / `$R` pairs without relying on the
shell UI. The script parses the `$I` metadata to reconstruct the original name,
path, file size, and deletion timestamp before copying the `$R` payload into a
clean output directory.

## Features

- Works directly against `$Recycle.Bin\SID` folders or exported `$I/$R` pairs.
- Displays useful metadata (size, deletion time) while recovering files.
- Optional dry-run mode to review what would be copied.
- Ability to recreate the original directory structure in the destination.
- File name collision handling to ensure nothing is accidentally overwritten.

## Requirements

- Python 3.9+
- Access to the hidden directory that contains `$I` and `$R` files (the script
  does **not** need administrator rights if you copy those files elsewhere).

## Usage

```powershell
python recycle.py --source "C:\$Recycle.Bin\S-1-5-21-..." --destination recovered
```

Key options:

- `--preserve-paths` recreates the original directory tree relative to the
  destination (handy when restoring lots of files).
- `--dry-run` lists the files that would be recovered without copying data.
- `-v` / `-vv` increase log verbosity.

If no destination is provided the script will create a timestamped
`recovered_output_YYYYmmdd_HHMMSS` folder next to the script.

## Development

Create a virtual environment (optional), install `pytest`, and run the tests:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt  # optional convenience
python -m pytest
```

The root of the repository contains `recycle.py`, so local changes can simply be
executed with `python recycle.py --help`.

## Limitations

- This utility reads metadata that already exists in `$I` files; it cannot
  recover files that no longer have matching `$R` payloads.
- The script is meant for forensic-style recovery and will not delete anything
  from the recycle bin.
