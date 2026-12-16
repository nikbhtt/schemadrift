import json
import sqlite3

import pytest

from schemadrift import diff_snapshots, snapshot_csv, snapshot_rows, snapshot_sqlite
from schemadrift.diff import Thresholds, worst
from schemadrift.snapshot import Snapshot


def kinds(changes):
    return {(c.kind, c.column, c.severity) for c in changes}


def test_snapshot_profiles_types_nulls_and_uniqueness(tmp_path):
    f = tmp_path / "a.csv"
    f.write_text("id;amount;note\n1;10.5;\n2;3;hi\n3;;hi\n", encoding="utf-8")
    s = snapshot_csv(f)  # semicolon delimiter is sniffed
    assert [c.name for c in s.columns] == ["id", "amount", "note"]
    assert s.column("id").type == "integer" and s.column("id").distinct_ratio == 1.0
    assert s.column("amount").type == "float"
    assert s.column("amount").null_rate == pytest.approx(1 / 3, abs=1e-3)
    assert s.row_count == 3


def test_identical_schema_has_no_drift_and_same_fingerprint():
    a = snapshot_rows(["x", "y"], [[1, "a"], [2, "b"]], "a")
    b = snapshot_rows(["x", "y"], [[3, "c"], [4, "d"]], "b")
    assert diff_snapshots(a, b) == []
    assert a.fingerprint == b.fingerprint


def test_drop_add_and_rename_detection():
    old = snapshot_rows(["order_id", "customer_id", "discount"], [[1, 5, 1.5], [2, 6, 0.5]], "old")
    new = snapshot_rows(["order_id", "customerId", "coupon"], [[3, 5, "X"], [4, 6, "Y"]], "new")
    k = kinds(diff_snapshots(old, new))
    assert ("renamed", "customer_id", "breaking") in k
    assert ("dropped", "discount", "breaking") in k
    assert ("added", "coupon", "info") in k
    # the renamed column must not also be reported as dropped/added
    assert not any(kd == "dropped" and col == "customer_id" for kd, col, _ in k)


def test_rename_needs_same_type():
    old = snapshot_rows(["amount"], [[1.5], [2.5]], "old")
    new = snapshot_rows(["amount_txt"], [["a"], ["b"]], "new")
    k = kinds(diff_snapshots(old, new))
    assert ("dropped", "amount", "breaking") in k and ("added", "amount_txt", "info") in k


def test_type_narrowed_is_breaking_and_widened_is_info():
    old = snapshot_rows(["a", "b"], [["1.5", "1"], ["2.5", "2"]], "old")
    new = snapshot_rows(["a", "b"], [["1", "1.5"], ["2", "2.5"]], "new")
    k = kinds(diff_snapshots(old, new))
    assert ("type_narrowed", "a", "breaking") in k
    assert ("type_widened", "b", "info") in k


def test_null_spike_severity_levels():
    rows_old = [[str(i), "x"] for i in range(100)]
    half = [[str(i), "" if i < 40 else "x"] for i in range(100)]
    empty = [[str(i), ""] for i in range(100)]
    old = snapshot_rows(["id", "email"], rows_old, "old")
    assert ("null_spike", "email", "warning") in kinds(diff_snapshots(old, snapshot_rows(["id", "email"], half, "n")))
    assert ("null_spike", "email", "breaking") in kinds(diff_snapshots(old, snapshot_rows(["id", "email"], empty, "n")))
    # a smaller jump stays below the default threshold
    small = [[str(i), "" if i < 10 else "x"] for i in range(100)]
    assert diff_snapshots(old, snapshot_rows(["id", "email"], small, "n")) == []


def test_reorder_row_drop_and_lost_uniqueness():
    old = snapshot_rows(["id", "v"], [[i, i % 3] for i in range(100)], "old")
    new = snapshot_rows(["v", "id"], [[i % 3, i % 20] for i in range(40)], "new")
    k = kinds(diff_snapshots(old, new))
    assert ("reordered", None, "warning") in k
    assert ("row_drop", None, "warning") in k
    assert ("lost_uniqueness", "id", "warning") in k
    empty = snapshot_rows(["id", "v"], [], "empty")
    assert ("row_drop", None, "breaking") in kinds(diff_snapshots(old, empty))


def test_thresholds_are_configurable():
    old = snapshot_rows(["e"], [["x"]] * 100, "old")
    new = snapshot_rows(["e"], [[""]] * 10 + [["x"]] * 90, "new")
    assert diff_snapshots(old, new) == []
    assert worst(diff_snapshots(old, new, Thresholds(null_jump=0.05))) == "warning"


def test_sqlite_uses_declared_types_and_round_trips(tmp_path):
    db = tmp_path / "w.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE orders (id INTEGER, total DECIMAL(10,2), placed TIMESTAMP)")
    con.executemany("INSERT INTO orders VALUES (?,?,?)", [(1, 10, "2026-12-01 10:00"), (2, 20, None)])
    con.commit()
    con.close()
    s = snapshot_sqlite(db, "orders")
    assert [c.type for c in s.columns] == ["integer", "float", "datetime"]
    path = s.save(tmp_path / "snap.json")
    again = Snapshot.load(path)
    assert again.fingerprint == s.fingerprint
    assert json.loads(path.read_text())["format"] == "schemadrift-snapshot/1"


def test_duplicate_headers_and_bad_snapshot_rejected(tmp_path):
    with pytest.raises(ValueError, match="duplicate"):
        snapshot_rows(["a", "a"], [], "x")
    bad = tmp_path / "bad.json"
    bad.write_text('{"format": "other"}')
    with pytest.raises(ValueError):
        Snapshot.load(bad)
