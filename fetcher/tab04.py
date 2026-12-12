"""Tab 04 - Sector Delivery Breakout.
Sum DELIV_QTY of all mapped Nifty 50 members per sector for D2 and D1.
Breakout = TRUE when D1 sum > D2 sum (ratio threshold is applied in the app).
Writes data/app/04_sector_delivery.json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm


def main():
    out = {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "D1": None, "D2": None,
           "defaults": {"minRatio": 1.0}, "rows": [], "stock_sector": {}, "notes": [], "error": None}
    dates = sm.trading_dates()
    d1, d2 = sm.get_d1_d2(dates)
    out["D1"], out["D2"] = d1, d2
    m = sm.load_mapping()
    out["stock_sector"] = m["stock_sector"]
    if m["error"] or not d1 or not d2:
        out["error"] = m["error"] or "not enough trading days stored"
        sm.write_json(sm.DATA / "app" / "04_sector_delivery.json", out)
        print("Tab 04 WARNING:", out["error"])
        return
    e1, e2 = sm.load_eq(d1), sm.load_eq(d2)
    if m["unmapped"]:
        out["notes"].append("Unmapped (excluded): " + ", ".join(m["unmapped"]))
    rows = []
    for sector, info in m["by_sector"].items():
        s1 = s2 = 0.0
        members, missing = [], []
        for sym in info["symbols"]:
            a, b = e1.get(sym), e2.get(sym)
            q1 = a["deliv"] if a else None
            q2 = b["deliv"] if b else None
            members.append({"symbol": sym, "d1_deliv": q1, "d2_deliv": q2})
            if q1 is None or q2 is None:
                missing.append(sym)  # skipped on both days so the comparison stays like-for-like
                continue
            s1 += q1
            s2 += q2
        used = len(info["symbols"]) - len(missing)
        if used == 0 or s2 <= 0:
            ratio, brk = None, None
        else:
            ratio = round(s1 / s2, 4)
            brk = s1 > s2
        rows.append({"sector_index": sector, "sector_group": info["group"], "n_stocks": len(info["symbols"]),
                     "n_used": used, "d1_deliv": s1 if used else None, "d2_deliv": s2 if used else None,
                     "ratio": ratio, "breakout": brk, "single_stock": len(info["symbols"]) == 1,
                     "partial": bool(missing), "missing": missing, "members": members})
    rows.sort(key=lambda r: (r["ratio"] is None, -(r["ratio"] or 0)))
    out["rows"] = rows
    sm.write_json(sm.DATA / "app" / "04_sector_delivery.json", out)
    print(f"Tab 04 built: D1={d1} D2={d2} sectors={len(rows)} "
          f"TRUE={sum(1 for r in rows if r['breakout'] is True)} partial={sum(1 for r in rows if r['partial'])}")


if __name__ == "__main__":
    main()
