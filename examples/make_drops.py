"""Generate two days of a synthetic orders export, where day 2 has realistic drift.

Day 2 simulates what upstream teams actually ship without telling you:
  - `customer_id` renamed to `customerId`
  - `discount` dropped
  - `pincode` now has leading zeros in some rows (integer -> string)
  - `coupon_code` added
  - `email` mostly empty after a form change
  - `order_id` has duplicates after a bad merge
Run: python examples/make_drops.py examples/data
"""

import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

CITIES = ["Gurugram", "Delhi", "Noida", "Bengaluru", "Pune", "Mumbai"]


def day1(rng, n):
    rows = []
    for i in range(n):
        rows.append({
            "order_id": 100000 + i,
            "order_date": (date(2026, 12, 1) + timedelta(days=rng.randrange(14))).isoformat(),
            "customer_id": rng.randrange(1, 4000),
            "email": f"user{rng.randrange(1, 4000)}@example.com" if rng.random() > 0.03 else "",
            "city": rng.choice(CITIES),
            "pincode": rng.randrange(110001, 560100),
            "amount": round(rng.uniform(99, 9999), 2),
            "discount": round(rng.uniform(0, 300), 2),
            "paid": rng.choice(["true", "false"]),
        })
    return rows


def day2(rng, n):
    rows = []
    for i in range(n):
        oid = 200000 + i if rng.random() > 0.05 else 200000 + rng.randrange(max(i, 1))
        pin = rng.randrange(110001, 560100)
        rows.append({
            "order_id": oid,
            "order_date": (date(2026, 12, 15) + timedelta(days=rng.randrange(2))).isoformat(),
            "customerId": rng.randrange(1, 4000),
            "email": f"user{rng.randrange(1, 4000)}@example.com" if rng.random() > 0.6 else "",
            "city": rng.choice(CITIES),
            "pincode": f"0{pin}" if rng.random() < 0.1 else pin,
            "amount": round(rng.uniform(99, 9999), 2),
            "paid": rng.choice(["true", "false"]),
            "coupon_code": rng.choice(["", "NEWYEAR", "FLAT100", ""]),
        })
    return rows


def write(path, rows):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "examples/data")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(7)
    write(out / "orders_2026-12-15.csv", day1(rng, 5000))
    write(out / "orders_2026-12-16.csv", day2(rng, 5000))
    print(f"wrote 2 drops to {out}")
