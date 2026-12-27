#!/usr/bin/env python3
"""Tab 05B Next 50 - Weekly Sector/Industry Volume Breakout for NIFTY NEXT 50.
Additive only: keeps 05b_weekly_sector.json untouched.
Writes data/app/05b_weekly_sector_next50.json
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


def week_info(days):
    return {"days": days, "start": days[0] if days else None, "end": days[-1] if days else None}


def main():
    out = {
        "generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"),
        "group": "NIFTY NEXT 50",
        "D1": None,
        "weeks": {"W1": None, "W2": None},
        "weeks_source": None,
        "rows": [],
        "stock_sector": {},
        "notes": ["Additive NIFTY NEXT 50 industry weekly volume sums; 05b_weekly_sector.json unchanged."],
        "error": None,
    }
    dates = sm.trading_dates()
    d1, _ = sm.get_d1_d2(dates)
    out["D1"] = d1
    by_sector, stock_sector = load_next50_by_industry()
    out["stock_sector"] = stock_sector
    w1, w2, src = sm.get_weeks(dates, d1) if d1 else (None, None, "no data")
    out["weeks_source"] = src
    if not by_sector or not w1 or not w2:
        out["error"] = "missing next50 universe or not enough completed weeks stored"
        sm.write_json(sm.DATA / "app" / "05b_weekly_sector_next50.json", out)
        return 0

    out["weeks"] = {"W1": week_info(w1), "W2": week_info(w2)}
    eq_cache = {d: sm.load_eq(d) for d in set(w1 + w2)}

    rows = []
    for sector, syms in sorted(by_sector.items()):
        w1_vol = 0.0
        w2_vol = 0.0
        members = []
        for s in sorted(syms):
            m_w1 = sum((eq_cache.get(d, {}).get(s) or {}).get("TTL_TRD_QNTY") or 0 for d in w1)
            m_w2 = sum((eq_cache.get(d, {}).get(s) or {}).get("TTL_TRD_QNTY") or 0 for d in w2)
            w1_vol += m_w1
            w2_vol += m_w2
            members.append({
                "symbol": s,
                "w1_vol": m_w1,
                "w2_vol": m_w2,
                "ratio": round(m_w1 / m_w2, 4) if m_w2 > 0 else None,
            })
        ratio = round(w1_vol / w2_vol, 4) if w2_vol > 0 else None
        rows.append({
            "sector_index": sector,
            "sector_label": sector,
            "mapped_count": len(syms),
            "w1_vol": round(w1_vol, 2),
            "w2_vol": round(w2_vol, 2),
            "ratio": ratio,
            "breakout": bool(w1_vol > w2_vol) if w2_vol > 0 else None,
            "members": members,
        })

    rows.sort(key=lambda r: (r["ratio"] is None, -(r["ratio"] or 0), r["sector_index"]))
    out["rows"] = rows
    sm.write_json(sm.DATA / "app" / "05b_weekly_sector_next50.json", out)
    print(f"Tab 05B Next 50 built: D1={d1} sectors={len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
