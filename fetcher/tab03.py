#!/usr/bin/env python3
"""
Tab 03 - Stock Delivery Breakout (build spec Phase 6.1).
For every Nifty 50 stock: D1 vs D2 traded volume and delivery quantity, ratios, D1 delivery %.
Breakout = TRUE when  D1 DELIV_QTY > D2 DELIV_QTY  AND  ratio >= minMultiplier  AND  D1 DELIV_PER >= minDeliveryPct
(defaults 1.00x and 0%; the app lets you change both). D2 delivery 0 or missing -> NO DATA.
Writes data/app/03_delivery.json
"""
import sys
from datetime import datetime, timedelta, timezone

from calc_common import APP, load_eq, nifty50, periods, stored_dates, write_json

IST = timezone(timedelta(hours=5, minutes=30))
MIN_MULTIPLIER = 1.0
MIN_DELIVERY_PCT = 0.0


def ratio(a, b):
    if a is None or b is None or b <= 0:
        return None
    return round(a / b, 4)


def main():
    p = periods(stored_dates("eq"))
    if not p:
        print("ERROR: not enough stored sessions.")
        return 1
    d1, d2 = load_eq(p["D1"]), load_eq(p["D2"])
    rows = []
    for sym, company in sorted(nifty50().items()):
        a, b = d1.get(sym), d2.get(sym)
        if not a:
            continue
        b = b or {}
        dq1, dq2 = a.get("DELIV_QTY"), b.get("DELIV_QTY")
        r_deliv = ratio(dq1, dq2)
        if r_deliv is None or a.get("DELIV_PER") is None:
            breakout = None  # NO DATA
        else:
            breakout = bool(dq1 > dq2 and r_deliv >= MIN_MULTIPLIER and a["DELIV_PER"] >= MIN_DELIVERY_PCT)
        rows.append({
            "symbol": sym, "company": company,
            "d1_volume": a.get("TTL_TRD_QNTY"), "d2_volume": b.get("TTL_TRD_QNTY"),
            "volume_ratio": ratio(a.get("TTL_TRD_QNTY"), b.get("TTL_TRD_QNTY")),
            "d1_deliv_qty": dq1, "d2_deliv_qty": dq2, "deliv_ratio": r_deliv,
            "d1_deliv_pct": a.get("DELIV_PER"), "d2_deliv_pct": b.get("DELIV_PER"),
            "breakout": breakout,
        })
    write_json(APP / "03_delivery.json", {
        "generated_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
        "D1": p["D1"], "D2": p["D2"],
        "defaults": {"minMultiplier": MIN_MULTIPLIER, "minDeliveryPct": MIN_DELIVERY_PCT},
        "rows": rows,
    })
    yes = sum(1 for r in rows if r["breakout"] is True)
    print(f"Tab 03 built: D1={p['D1']} stocks={len(rows)} breakouts={yes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
