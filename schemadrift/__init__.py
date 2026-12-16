"""schemadrift: catch schema changes in recurring data drops before they break pipelines."""

from .infer import infer_type, merge_types
from .snapshot import Snapshot, ColumnProfile, snapshot_csv, snapshot_sqlite, snapshot_rows
from .diff import Change, diff_snapshots

__all__ = [
    "infer_type",
    "merge_types",
    "Snapshot",
    "ColumnProfile",
    "snapshot_csv",
    "snapshot_sqlite",
    "snapshot_rows",
    "Change",
    "diff_snapshots",
]
__version__ = "0.1.0"
