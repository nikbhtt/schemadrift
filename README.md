# schemadrift

**Catch schema changes in recurring data drops before they break your pipeline.**

Most data pipelines break quietly. An upstream team renames `customer_id` to `customerId`, drops a column, or a form change leaves `email` empty for half the rows. The load job still "succeeds", and the dashboard is wrong for a week before anyone notices.

`schemadrift` takes a snapshot of every daily drop (CSV, SQLite table or parquet) and compares it with the last good one. It reports what changed and how much it matters, and exits non-zero so your scheduler or CI stops the load.

It is pure Python with no required dependencies (parquet needs `pyarrow`).

## What it detects

| Change | Severity | Example |
|---|---|---|
| Column dropped | breaking | `discount` missing |
| Column renamed | breaking | `customer_id` → `customerId` (same type, similar name) |
| Type narrowed | breaking | `float` → `integer`, `string` → `date` |
| Column became empty | breaking | `email` 3% null → 98% null |
| Empty drop | breaking | 5,000 rows → 0 |
| Null-rate jump | warning | `email` 3% → 60% null (threshold configurable) |
| Key lost uniqueness | warning | `order_id` was unique, now has duplicates |
| Type widened to string | warning | `pincode` integer → string (leading zeros appeared) |
| Column order changed | warning | positional loaders will misalign |
| Row count collapse | warning | 5,000 → 1,800 rows |
| Type widened | info | `integer` → `float` |
| Column added | info | new `coupon_code` |

## Quick start

```bash
pip install .            # or: pip install ".[parquet]"
python examples/make_drops.py examples/data

# compare two drops directly
schemadrift diff examples/data/orders_2026-12-15.csv examples/data/orders_2026-12-16.csv
```

Output on the bundled example (day 2 has six planted changes, and all six are found):

```
**2 breaking, 3 warning, 1 info**

| Severity | Change | Column | Detail |
|---|---|---|---|
| BREAKING | dropped | discount | column 'discount' (float) is missing |
| BREAKING | renamed | customer_id | 'customer_id' looks renamed to 'customerId' (name similarity 1.00, same type) |
| WARN | lost_uniqueness | order_id | was unique (key-like), now distinct ratio 0.952: duplicates appeared |
| WARN | null_spike | email | null rate 2.6% -> 59.6% |
| WARN | type_widened | pincode | integer -> string |
| info | added | coupon_code | new column 'coupon_code' (string) |
```

### Daily use: `check` with a snapshot store

```bash
# first run stores the baseline
schemadrift check drops/orders_today.csv --store .schemadrift --dataset orders

# later runs compare with the last good snapshot
schemadrift check drops/orders_today.csv --store .schemadrift --dataset orders \
    --fail-on warning --webhook-file alert.json
```

- Exit code `0` means no change at or above `--fail-on`, `1` means drift found, and `2` means a usage or input error.
- A failing drop is **not** stored, so tomorrow is still compared with the last good baseline. Use `--keep-on-fail` to accept the new shape.
- `--webhook-file` writes a `{"text": ...}` payload for Slack or Teams. The tool itself never touches the network; post the file with `curl` from your scheduler.

Other inputs:

```bash
schemadrift snapshot warehouse.db --table orders -o snaps/orders.json
schemadrift diff snaps/orders.json warehouse.db --table orders --format json
schemadrift diff old.parquet new.parquet      # needs pyarrow
```

## Design choices

- **Its own type inference.** CSV has no types, and pandas guesses differently by version. Types are inferred value by value on two small lattices (`boolean < integer < float < string` and `date < datetime < string`), so a CSV snapshot and a SQLite snapshot are comparable. Values with leading zeros (`0110001`) are treated as strings, because PIN codes and account numbers are identifiers.
- **Renames are guessed conservatively.** A dropped column and an added column are paired only when they have the same type and a name similarity of at least 0.75 (ignoring case, `_`, `-` and spaces). Each column is paired at most once, best match first. Anything else is reported as a separate drop and add.
- **Severity follows the downstream impact.** Widening `integer → float` is safe (info). Widening to `string` keeps every value, but loaders that expect numbers will choke, so it is a warning. Narrowing is breaking.
- **One pass, bounded memory.** Counts use every row; type inference and distinct counts use the first `--sample` rows (default 100,000) and cap distinct tracking at 50,000 values per column.
- **Snapshots are plain JSON** with a versioned `format` field and a fingerprint (a hash of names and types), so you can commit them to git and review schema changes in pull requests.

## Project layout

```
schemadrift/
  infer.py     value-level type inference and the type lattice
  snapshot.py  profiles CSV / SQLite / parquet into a Snapshot
  diff.py      compares snapshots and assigns severities
  report.py    Markdown, JSON and webhook output
  store.py     dated snapshot history per dataset
  cli.py       snapshot / diff / check commands
examples/make_drops.py   synthetic two-day orders export with planted drift
tests/                   pytest suite (18 tests)
```

## Tests

```bash
pip install pytest
pytest -q
```

This is an open-source demo project; all data in the examples is synthetic.

## License

MIT
