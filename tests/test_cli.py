import json
import subprocess
import sys
from pathlib import Path

from schemadrift.cli import main

ROOT = Path(__file__).resolve().parents[1]


def _make_drops(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "examples" / "make_drops.py"), str(tmp_path)], check=True)
    return tmp_path / "orders_2026-12-15.csv", tmp_path / "orders_2026-12-16.csv"


def test_diff_on_example_drops_finds_every_planted_change(tmp_path):
    d1, d2 = _make_drops(tmp_path)
    out = tmp_path / "r.json"
    code = main(["diff", str(d1), str(d2), "--format", "json", "--out", str(out)])
    rep = json.loads(out.read_text())
    found = {(c["kind"], c["column"]) for c in rep["changes"]}
    assert code == 1 and rep["worst"] == "breaking"
    assert found == {
        ("renamed", "customer_id"),
        ("dropped", "discount"),
        ("added", "coupon_code"),
        ("type_widened", "pincode"),
        ("null_spike", "email"),
        ("lost_uniqueness", "order_id"),
    }


def test_check_keeps_last_good_baseline(tmp_path, capsys):
    d1, d2 = _make_drops(tmp_path)
    store = tmp_path / "store"
    assert main(["check", str(d1), "--store", str(store), "--dataset", "orders"]) == 0
    assert "stored first snapshot" in capsys.readouterr().out
    hook = tmp_path / "hook.json"
    assert main(["check", str(d2), "--store", str(store), "--dataset", "orders", "--webhook-file", str(hook)]) == 1
    assert len(list((store / "orders").glob("*.json"))) == 1  # failing drop not stored
    assert "breaking drift" in json.loads(hook.read_text())["text"]
    # a clean drop passes and becomes the new baseline
    assert main(["check", str(d1), "--store", str(store), "--dataset", "orders"]) == 0
    assert len(list((store / "orders").glob("*.json"))) == 2


def test_cli_errors_exit_2(tmp_path, capsys):
    assert main(["snapshot", str(tmp_path / "missing.csv"), "-o", str(tmp_path / "s.json")]) == 2
    db = tmp_path / "x.db"
    db.write_bytes(b"")
    assert main(["snapshot", str(db), "-o", str(tmp_path / "s.json")]) == 2
    assert "--table" in capsys.readouterr().err
