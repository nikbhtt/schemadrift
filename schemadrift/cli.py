"""Command line: snapshot, diff, check."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .diff import SEVERITY_ORDER, Thresholds, diff_snapshots, worst
from .report import to_json, to_markdown, to_webhook
from .snapshot import Snapshot, snapshot_path
from .store import SnapshotStore


def _load_or_snapshot(path: str, table: str | None, sample: int) -> Snapshot:
    if path.endswith(".json"):
        return Snapshot.load(path)
    return snapshot_path(path, sample=sample, table=table)


def _emit(old, new, changes, args) -> int:
    text = to_json(old, new, changes) if args.format == "json" else to_markdown(old, new, changes)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    if args.webhook_file:
        Path(args.webhook_file).write_text(json.dumps(to_webhook(new, changes)), encoding="utf-8")
    w = worst(changes)
    if w is not None and SEVERITY_ORDER[w] >= SEVERITY_ORDER[args.fail_on]:
        return 1
    return 0


def _thresholds(args) -> Thresholds:
    return Thresholds(null_jump=args.null_jump, row_drop=args.row_drop)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="schemadrift", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--table", help="table name for SQLite inputs")
        sp.add_argument("--sample", type=int, default=100_000, help="rows used for type inference")

    def output(sp):
        sp.add_argument("--format", choices=["md", "json"], default="md")
        sp.add_argument("--out", help="write the report here instead of stdout")
        sp.add_argument("--webhook-file", help="also write a chat webhook payload (JSON) here")
        sp.add_argument("--fail-on", choices=["info", "warning", "breaking"], default="breaking",
                        help="exit 1 when a change at or above this severity is found")
        sp.add_argument("--null-jump", type=float, default=0.20)
        sp.add_argument("--row-drop", type=float, default=0.50)

    s = sub.add_parser("snapshot", help="profile a file and write a snapshot JSON")
    s.add_argument("path")
    s.add_argument("-o", "--output", required=True)
    common(s)

    d = sub.add_parser("diff", help="compare two files or snapshot JSONs")
    d.add_argument("old")
    d.add_argument("new")
    common(d)
    output(d)

    c = sub.add_parser("check", help="compare a new drop with the latest stored snapshot, then store it")
    c.add_argument("path")
    c.add_argument("--store", required=True, help="snapshot folder")
    c.add_argument("--dataset", help="dataset name (default: file stem)")
    c.add_argument("--keep-on-fail", action="store_true",
                   help="store the new snapshot even when the check fails (default: keep the last good baseline)")
    common(c)
    output(c)

    args = p.parse_args(argv)
    try:
        if args.cmd == "snapshot":
            snap = snapshot_path(args.path, sample=args.sample, table=args.table)
            snap.save(args.output)
            print(f"{snap.source}: {len(snap.columns)} columns, {snap.row_count:,} rows, fingerprint {snap.fingerprint}")
            return 0
        if args.cmd == "diff":
            old = _load_or_snapshot(args.old, args.table, args.sample)
            new = _load_or_snapshot(args.new, args.table, args.sample)
            return _emit(old, new, diff_snapshots(old, new, _thresholds(args)), args)
        if args.cmd == "check":
            store = SnapshotStore(args.store)
            dataset = args.dataset or Path(args.path).stem
            new = snapshot_path(args.path, sample=args.sample, table=args.table)
            old = store.latest(dataset)
            if old is None:
                store.save(dataset, new)
                print(f"no baseline for '{dataset}': stored first snapshot ({len(new.columns)} columns)")
                return 0
            code = _emit(old, new, diff_snapshots(old, new, _thresholds(args)), args)
            if code == 0 or args.keep_on_fail:
                store.save(dataset, new)
            return code
    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
