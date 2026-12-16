"""Compare two snapshots and classify every change by how much it can hurt.

Severity:
  breaking  - downstream code will fail or silently load wrong data
              (column dropped or renamed, type narrowed, required column now mostly null)
  warning   - probably fine but worth a look
              (null-rate jump, row count collapse, column order change, key column lost uniqueness)
  info      - safe changes (new column, type widened such as integer -> float)
"""

from __future__ import annotations

import difflib
from dataclasses import asdict, dataclass

from .infer import is_widening
from .snapshot import Snapshot

SEVERITY_ORDER = {"info": 0, "warning": 1, "breaking": 2}


@dataclass
class Change:
    kind: str
    column: str | None
    severity: str
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Thresholds:
    null_jump: float = 0.20        # absolute increase in null rate that triggers a warning
    null_breaking: float = 0.95    # a column that was mostly filled and is now this empty is breaking
    row_drop: float = 0.50         # row count fell by more than this fraction
    rename_similarity: float = 0.75
    unique_ratio: float = 0.999    # columns at or above this distinct ratio are treated as keys


def _rename_pairs(dropped, added, old: Snapshot, new: Snapshot, t: Thresholds):
    """Match dropped and added columns that look like the same column under a new name.

    A pair needs the same type and a similar name; position is used to break ties.
    Each column is used at most once, best scores first.
    """
    candidates = []
    for d in dropped:
        oc = old.column(d)
        for a in added:
            nc = new.column(a)
            if oc.type != nc.type:
                continue
            norm = lambda s: s.lower().replace("_", "").replace(" ", "").replace("-", "")
            score = difflib.SequenceMatcher(None, norm(d), norm(a)).ratio()
            if score >= t.rename_similarity:
                candidates.append((score, -abs(oc.position - nc.position), d, a))
    pairs, used_d, used_a = [], set(), set()
    for score, _, d, a in sorted(candidates, reverse=True):
        if d in used_d or a in used_a:
            continue
        pairs.append((d, a, score))
        used_d.add(d)
        used_a.add(a)
    return pairs


def diff_snapshots(old: Snapshot, new: Snapshot, thresholds: Thresholds | None = None) -> list[Change]:
    t = thresholds or Thresholds()
    changes: list[Change] = []
    old_names = [c.name for c in old.columns]
    new_names = [c.name for c in new.columns]
    dropped = [n for n in old_names if n not in new_names]
    added = [n for n in new_names if n not in old_names]

    for d, a, score in _rename_pairs(dropped, added, old, new, t):
        dropped.remove(d)
        added.remove(a)
        changes.append(Change("renamed", d, "breaking", f"'{d}' looks renamed to '{a}' (name similarity {score:.2f}, same type)"))

    for n in dropped:
        changes.append(Change("dropped", n, "breaking", f"column '{n}' ({old.column(n).type}) is missing"))
    for n in added:
        changes.append(Change("added", n, "info", f"new column '{n}' ({new.column(n).type})"))

    for n in old_names:
        oc, nc = old.column(n), new.column(n)
        if nc is None:
            continue
        if oc.type != nc.type and "null" not in (oc.type, nc.type):
            if is_widening(oc.type, nc.type):
                sev = "warning" if nc.type == "string" else "info"
                changes.append(Change("type_widened", n, sev, f"{oc.type} -> {nc.type}"))
            else:
                changes.append(Change("type_narrowed", n, "breaking", f"{oc.type} -> {nc.type}: old values may no longer parse"))
        jump = nc.null_rate - oc.null_rate
        if nc.null_rate >= t.null_breaking and oc.null_rate < 0.5:
            changes.append(Change("null_spike", n, "breaking", f"null rate {oc.null_rate:.1%} -> {nc.null_rate:.1%}: column is effectively empty"))
        elif jump >= t.null_jump:
            changes.append(Change("null_spike", n, "warning", f"null rate {oc.null_rate:.1%} -> {nc.null_rate:.1%}"))
        if oc.distinct_ratio >= t.unique_ratio and nc.distinct_ratio < t.unique_ratio and new.row_count > 1:
            changes.append(Change("lost_uniqueness", n, "warning", f"was unique (key-like), now distinct ratio {nc.distinct_ratio:.3f}: duplicates appeared"))

    common_old = [n for n in old_names if n in new_names]
    common_new = [n for n in new_names if n in old_names]
    if common_old != common_new:
        changes.append(Change("reordered", None, "warning", "column order changed; positional loaders (COPY without a column list, iloc) will misalign"))

    if old.row_count and new.row_count == 0:
        changes.append(Change("row_drop", None, "breaking", f"row count {old.row_count:,} -> 0: empty drop"))
    elif old.row_count and new.row_count < old.row_count * (1 - t.row_drop):
        changes.append(Change("row_drop", None, "warning", f"row count {old.row_count:,} -> {new.row_count:,}"))

    changes.sort(key=lambda c: (-SEVERITY_ORDER[c.severity], c.kind, c.column or ""))
    return changes


def worst(changes: list[Change]) -> str | None:
    if not changes:
        return None
    return max(changes, key=lambda c: SEVERITY_ORDER[c.severity]).severity
