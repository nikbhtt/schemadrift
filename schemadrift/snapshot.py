"""Build a schema snapshot (types, null rates, cardinality) from a data drop."""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

from .infer import infer_type, is_null, merge_types, normalise_sql_type

FORMAT = "schemadrift-snapshot/1"


@dataclass
class ColumnProfile:
    name: str
    position: int
    type: str
    null_rate: float
    distinct_ratio: float
    declared_type: str | None = None  # from a database catalogue, if any


@dataclass
class Snapshot:
    source: str
    row_count: int
    columns: list[ColumnProfile]
    taken_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    sampled_rows: int = 0
    format: str = FORMAT

    def column(self, name: str) -> ColumnProfile | None:
        for c in self.columns:
            if c.name == name:
                return c
        return None

    @property
    def fingerprint(self) -> str:
        """Hash of names and types only, so identical schemas match across days."""
        key = "|".join(f"{c.name}:{c.type}" for c in self.columns)
        return hashlib.sha256(key.encode()).hexdigest()[:12]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["fingerprint"] = self.fingerprint
        return d

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")
        return path

    @classmethod
    def from_dict(cls, d: dict) -> "Snapshot":
        if d.get("format") != FORMAT:
            raise ValueError(f"not a {FORMAT} file (format={d.get('format')!r})")
        cols = [ColumnProfile(**{k: v for k, v in c.items()}) for c in d["columns"]]
        return cls(
            source=d["source"],
            row_count=d["row_count"],
            columns=cols,
            taken_at=d["taken_at"],
            sampled_rows=d.get("sampled_rows", 0),
        )

    @classmethod
    def load(cls, path: str | Path) -> "Snapshot":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def snapshot_rows(
    header: Sequence[str],
    rows: Iterable[Sequence],
    source: str,
    sample: int = 100_000,
    declared: dict[str, str] | None = None,
) -> Snapshot:
    """Profile rows in one pass. Types use up to `sample` rows; counts use all rows."""
    names = [str(h).strip() for h in header]
    if len(set(names)) != len(names):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise ValueError(f"duplicate column names: {dupes}")
    n = len(names)
    types = ["null"] * n
    nulls = [0] * n
    distinct: list[set] = [set() for _ in range(n)]
    total = 0
    for row in rows:
        total += 1
        row = list(row) + [None] * (n - len(row))
        for i in range(n):
            v = row[i]
            if is_null(v):
                nulls[i] += 1
                continue
            if total <= sample:
                types[i] = merge_types(types[i], infer_type(v))
                if len(distinct[i]) < 50_000:
                    distinct[i].add(v)
    sampled = min(total, sample)
    cols = []
    for i, name in enumerate(names):
        non_null_sampled = max(sampled - min(nulls[i], sampled), 0)
        dt = (declared or {}).get(name)
        col_type = normalise_sql_type(dt) if dt else types[i]
        cols.append(
            ColumnProfile(
                name=name,
                position=i,
                type=col_type,
                null_rate=round(nulls[i] / total, 4) if total else 0.0,
                distinct_ratio=round(len(distinct[i]) / non_null_sampled, 4) if non_null_sampled else 0.0,
                declared_type=dt,
            )
        )
    return Snapshot(source=source, row_count=total, columns=cols, sampled_rows=sampled)


def _sniff_dialect(sample: str) -> type[csv.Dialect] | csv.Dialect:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;|\t")
    except csv.Error:
        return csv.excel


def snapshot_csv(path: str | Path, sample: int = 100_000, encoding: str = "utf-8-sig") -> Snapshot:
    path = Path(path)
    with path.open(newline="", encoding=encoding) as fh:
        dialect = _sniff_dialect(fh.read(8192))
        fh.seek(0)
        reader = csv.reader(fh, dialect)
        try:
            header = next(reader)
        except StopIteration:
            raise ValueError(f"{path} is empty") from None
        return snapshot_rows(header, reader, source=path.name, sample=sample)


def snapshot_sqlite(db_path: str | Path, table: str, sample: int = 100_000) -> Snapshot:
    con = sqlite3.connect(str(db_path))
    try:
        info = con.execute(f'PRAGMA table_info("{table}")').fetchall()
        if not info:
            raise ValueError(f"table {table!r} not found in {db_path}")
        header = [r[1] for r in info]
        declared = {r[1]: r[2] for r in info if r[2]}
        cur = con.execute(f'SELECT * FROM "{table}"')
        return snapshot_rows(header, cur, source=f"{Path(db_path).name}:{table}", sample=sample, declared=declared)
    finally:
        con.close()


def snapshot_path(path: str | Path, sample: int = 100_000, table: str | None = None) -> Snapshot:
    """Dispatch on file type: .csv/.tsv/.txt, .db/.sqlite (needs table), .parquet (needs pyarrow)."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in {".db", ".sqlite", ".sqlite3"}:
        if not table:
            raise ValueError("--table is required for SQLite files")
        return snapshot_sqlite(p, table, sample=sample)
    if suffix == ".parquet":
        try:
            import pyarrow.parquet as pq  # optional dependency
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise RuntimeError("reading parquet needs `pip install pyarrow`") from exc
        tbl = pq.read_table(p)
        rows = zip(*[col.to_pylist() for col in tbl.columns]) if tbl.num_columns else iter(())
        return snapshot_rows(tbl.column_names, rows, source=p.name, sample=sample)
    return snapshot_csv(p, sample=sample)
