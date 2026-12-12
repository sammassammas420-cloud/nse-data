"""Tab 05B - Weekly Sector Volume Breakout.
Sum daily TTL_TRD_QNTY of all mapped Nifty 50 members per sector for W2 and W1 (completed weeks).
Breakout = TRUE when W1 total > W2 total (direction can be flipped in the app).
Writes data/app/05b_weekly_sector.json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm


def week_info(days):
    return {"days": days, "start": days[0] if days else None, "end": days[-1] if days else None}


def main():
    out = {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "D1": None,
           "weeks": {"W1": None, "W2": None}, "weeks_source": None, "rows": [],
           "stock_sector": {}, "notes": [], "error": None}
    dates = sm.trading_dates()
    d1, _ = sm.get_d1_d2(dates)
    out["D1"] = d1
    m = sm.load_mapping()
    out["stock_sector"] = m["stock_sector"]
    w1, w2, src = sm.get_weeks(dates, d1) if d1 else (None, None, "no data")
    out["weeks_source"] = src
    if m["error"] or not w1 or not w2:
        out["error"] = m["error"] or "not enough completed weeks stored"
        sm.write_json(sm.DATA / "app" / "05b_weekly_sector.json", out)
        print("Tab 05B WARNING:", out["error"])
        return
    out["weeks"] = {"W1": week_info(w1), "W2": week_info(w2)}
    if m["unmapped"]:
        out["notes"].append("Unmapped (excluded): " + ", ".join(m["unmapped"]))
    cache = {d: sm.load_eq(d) for d in w1 + w2}
    rows = []
    for sector, info in m["by_sector"].items():
        t1 = t2 = 0.0
        members, partial = [], []
        for sym in info["symbols"]:
            v1 = v2 = 0.0
            n1 = n2 = 0
            for d in w1:
                r = cache[d].get(sym)
                if r and r["vol"] is not None:
                    v1 += r["vol"]; n1 += 1
            for d in w2:
                r = cache[d].get(sym)
                if r and r["vol"] is not None:
                    v2 += r["vol"]; n2 += 1
            if n1 < len(w1) or n2 < len(w2):
                partial.append(f"{sym} (W1 {n1}/{len(w1)} days, W2 {n2}/{len(w2)} days)")
            members.append({"symbol": sym, "w1_vol": v1, "w2_vol": v2})
            t1 += v1
            t2 += v2
        if t2 <= 0:
            ratio, brk = None, None
        else:
            ratio, brk = round(t1 / t2, 4), t1 > t2
        rows.append({"sector_index": sector, "sector_group": info["group"], "n_stocks": len(info["symbols"]),
                     "w1_vol": t1, "w2_vol": t2, "ratio": ratio, "breakout": brk,
                     "single_stock": len(info["symbols"]) == 1, "partial": partial, "members": members})
    rows.sort(key=lambda r: (r["ratio"] is None, -(r["ratio"] or 0)))
    out["rows"] = rows
    sm.write_json(sm.DATA / "app" / "05b_weekly_sector.json", out)
    print(f"Tab 05B built: W1={w1[0]}..{w1[-1]} W2={w2[0]}..{w2[-1]} sectors={len(rows)} "
          f"TRUE={sum(1 for r in rows if r['breakout'] is True)}")


if __name__ == "__main__":
    main()
