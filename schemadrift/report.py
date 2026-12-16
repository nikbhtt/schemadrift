"""Render a diff as Markdown, JSON or a chat-webhook payload."""

from __future__ import annotations

import json

from .diff import Change, worst
from .snapshot import Snapshot

ICON = {"breaking": "BREAKING", "warning": "WARN", "info": "info"}


def to_markdown(old: Snapshot, new: Snapshot, changes: list[Change]) -> str:
    lines = [f"# Schema drift: {new.source}", ""]
    lines.append(f"Baseline: {old.source} ({old.taken_at}, {old.row_count:,} rows, fingerprint {old.fingerprint})  ")
    lines.append(f"Current:  {new.source} ({new.taken_at}, {new.row_count:,} rows, fingerprint {new.fingerprint})")
    lines.append("")
    if not changes:
        lines.append("No drift: same columns, same types, null rates within thresholds.")
        return "\n".join(lines) + "\n"
    counts = {s: sum(c.severity == s for c in changes) for s in ("breaking", "warning", "info")}
    lines.append(f"**{counts['breaking']} breaking, {counts['warning']} warning, {counts['info']} info**")
    lines.append("")
    lines.append("| Severity | Change | Column | Detail |")
    lines.append("|---|---|---|---|")
    for c in changes:
        detail = c.detail.replace("|", "\\|")
        lines.append(f"| {ICON[c.severity]} | {c.kind} | {c.column or '-'} | {detail} |")
    return "\n".join(lines) + "\n"


def to_json(old: Snapshot, new: Snapshot, changes: list[Change]) -> str:
    return json.dumps(
        {
            "baseline": {"source": old.source, "taken_at": old.taken_at, "fingerprint": old.fingerprint},
            "current": {"source": new.source, "taken_at": new.taken_at, "fingerprint": new.fingerprint},
            "worst": worst(changes),
            "changes": [c.to_dict() for c in changes],
        },
        indent=2,
    )


def to_webhook(new: Snapshot, changes: list[Change]) -> dict:
    """Slack/Teams-style {"text": ...} payload. Writing it to a file keeps the tool offline;
    post it with curl from your scheduler if you want chat alerts."""
    w = worst(changes)
    if w is None:
        return {"text": f"schemadrift: {new.source} matches baseline."}
    top = [c for c in changes if c.severity != "info"][:5] or changes[:5]
    body = "\n".join(f"- [{c.severity}] {c.kind} {c.column or ''}: {c.detail}" for c in top)
    return {"text": f"schemadrift: {new.source} has {w} drift ({len(changes)} changes)\n{body}"}
