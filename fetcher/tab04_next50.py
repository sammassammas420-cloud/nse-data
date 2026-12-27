#!/usr/bin/env python3
"""Tab 04 Next 50 - Sector/Industry Delivery Breakout for NIFTY NEXT 50.
Additive only: keeps 04_sector_delivery.json untouched.
Writes data/app/04_sector_delivery_next50.json
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm
from calc_common import UNI


def load_next50_by_industry():
    path = UNI / "ind_niftynext50list.csv"
    by_sector = defaultdict(list)
    stock_sector = {}
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                sym = (r.get("Symbol") or "").strip().upper()
                ind = (r.get("Industry") or "OTHER").strip()
                if sym:
                    by_sector[ind].append(sym)
                    stock_sector[sym] = ind
    return dict(by_sector), stock_sector


def main():
    out = {
        "generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"),
        "group": "NIFTY NEXT 50",
        "D1": None,
        "D2": None,
        "defaults": {"minRatio": 1.0},
        "rows": [],
        "stock_sector": {},
        "notes": ["Additive NIFTY NEXT 50 industry delivery sums; 04_sector_delivery.json unchanged."],
        "error": None,
    }
    dates = sm.trading_dates()
    d1, d2 = sm.get_d1_d2(dates)
    out["D1"], out["D2"] = d1, d2
    by_sector, stock_sector = load_next50_by_industry()
    out["stock_sector"] = stock_sector
    if not by_sector or not d1 or not d2:
        out["error"] = "missing next50 universe or not enough trading days stored"
        sm.write_json(sm.DATA / "app" / "04_sector_delivery_next50.json", out)
        return 0

    e1, e2 = sm.load_eq(d1), sm.load_eq(d2)
    rows = []
    for sector, syms in sorted(by_sector.items()):
        d1_sum = 0.0
        d2_sum = 0.0
        d1_cnt = 0
        d2_cnt = 0
        members = []
        for s in sorted(syms):
            r1 = e1.get(s) or {}
            r2 = e2.get(s) or {}
            q1 = r1.get("DELIV_QTY")
            q2 = r2.get("DELIV_QTY")
            if q1 is not None:
                d1_sum += q1
                d1_cnt += 1
            if q2 is not None:
                d2_sum += q2
                d2_cnt += 1
            members.append({
                "symbol": s,
                "d1_deliv": q1,
                "d2_deliv": q2,
                "ratio": round(q1 / q2, 4) if (q1 is not None and q2 and q2 > 0) else None,
            })
        ratio = round(d1_sum / d2_sum, 4) if d2_sum > 0 else None
        rows.append({
            "sector_index": sector,
            "sector_label": sector,
            "mapped_count": len(syms),
            "d1_count": d1_cnt,
            "d2_count": d2_cnt,
            "d1_deliv": round(d1_sum, 2),
            "d2_deliv": round(d2_sum, 2),
            "ratio": ratio,
            "breakout": bool(ratio is not None and ratio > 1.0),
            "members": members,
        })

    rows.sort(key=lambda r: (r["ratio"] is None, -(r["ratio"] or 0), r["sector_index"]))
    out["rows"] = rows
    sm.write_json(sm.DATA / "app" / "04_sector_delivery_next50.json", out)
    print(f"Tab 04 Next 50 built: D1={d1} D2={d2} sectors={len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
