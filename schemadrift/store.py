"""A folder of dated snapshots per dataset, so `check` can compare today with the last good drop."""

from __future__ import annotations

import re
from pathlib import Path

from .snapshot import Snapshot

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


class SnapshotStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _dir(self, dataset: str) -> Path:
        name = _SAFE.sub("_", dataset).strip("._") or "dataset"
        return self.root / name

    def history(self, dataset: str) -> list[Path]:
        d = self._dir(dataset)
        return sorted(d.glob("*.json")) if d.exists() else []

    def latest(self, dataset: str) -> Snapshot | None:
        h = self.history(dataset)
        return Snapshot.load(h[-1]) if h else None

    def save(self, dataset: str, snap: Snapshot) -> Path:
        stamp = re.sub(r"[^0-9T]", "", snap.taken_at)[:15]
        d = self._dir(dataset)
        path = d / f"{stamp}.json"
        i = 1
        while path.exists():
            path = d / f"{stamp}_{i}.json"
            i += 1
        return snap.save(path)
