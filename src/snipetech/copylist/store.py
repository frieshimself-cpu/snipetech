"""The copy list's files, one folder in the data directory (<data>/copylist/), a file per kind and day.

copies_<day>.parquet (day_copies' table, its schema metadata kept), pairs_<day>.parquet (the day's companion counts),
list_<day>.json and paper_<day>.json. Every write goes to a temporary file in the same folder and is moved into place
(os.replace): a write cut short leaves no file that reads as the day.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from snipetech.copylist.companions import DayCounts

JSON_KINDS = ("list", "paper")


def root(cfg) -> Path:
    """<data>/copylist/: next to the database. Not created until something is written."""
    return Path(cfg.storage.db_path).resolve().parent / "copylist"


def _path(folder: Path, kind: str, day: date, suffix: str) -> Path:
    return Path(folder) / f"{kind}_{day.isoformat()}.{suffix}"


def _atomic(path: Path, write) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
    try:
        write(tmp)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _write_table(folder: Path, kind: str, day: date, table: pa.Table) -> None:
    _atomic(_path(folder, kind, day, "parquet"), lambda tmp: pq.write_table(table, tmp))


def _read_table(folder: Path, kind: str, day: date) -> pa.Table | None:
    path = _path(folder, kind, day, "parquet")
    return pq.read_table(path) if path.exists() else None


def write_copies(folder: Path, day: date, table: pa.Table) -> None:
    _write_table(folder, "copies", day, table)


def read_copies(folder: Path, day: date) -> pa.Table | None:
    return _read_table(folder, "copies", day)


def write_counts(folder: Path, day: date, counts: DayCounts) -> None:
    _write_table(folder, "pairs", day, counts.to_table())


def read_counts(folder: Path, day: date) -> DayCounts | None:
    table = _read_table(folder, "pairs", day)
    return None if table is None else DayCounts.from_table(table)


def write_json(folder: Path, kind: str, day: date, obj: dict) -> None:
    """The day's list or paper file, plain JSON written whole: a value json cannot write (a numpy number, a date) fails
    the write (TypeError) and leaves no file, where it was once written as a string the live copier could misread."""
    if kind not in JSON_KINDS:
        raise ValueError(f"kind is one of {JSON_KINDS}, not {kind!r}")

    def dump(tmp: Path) -> None:
        with open(tmp, "w") as f:
            json.dump(obj, f, indent=1)

    _atomic(_path(folder, kind, day, "json"), dump)


def read_json(folder: Path, kind: str, day: date) -> dict | None:
    path = _path(folder, kind, day, "json")
    return json.loads(path.read_text()) if path.exists() else None


def stored_days(folder: Path, prefix: str) -> list[date]:
    """The days with a `<prefix>_<day>` file in the folder, oldest first."""
    pat = re.compile(rf"^{re.escape(prefix)}_(\d{{4}}-\d{{2}}-\d{{2}})\.(?:parquet|json)$")
    out = []
    for p in Path(folder).glob(f"{prefix}_*") if Path(folder).is_dir() else []:
        m = pat.match(p.name)
        if m:
            try:
                out.append(date.fromisoformat(m.group(1)))
            except ValueError:
                pass
    return sorted(set(out))
