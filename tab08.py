"""Tab 08 - Final Action List (7 strict AND conditions, prepared for the next trading day).
Reads the JSON files of tabs 03, 04, 05, 05b (and optionally 11_results.json) - no new NSE calls.
Writes data/app/08_final.json
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm

APP = sm.DATA / "app"
DEFAULTS = {"minDelivPct": 50.0, "minSectorRatio": 1.0, "minVolRatio": 1.0, "minDelivRatio": 1.0}


def next_trading_day(d1):
    hol = sm.holidays()
    d = date.fromisoformat(d1) + timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in hol:
        d += timedelta(days=1)
    return d.isoformat()


def main():
    out = {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "D1": None, "NTD": None,
           "defaults": DEFAULTS, "results_available": False, "sources": {}, "rows": [], "notes": [], "error": None}
    f03, f04 = sm.read_json(APP / "03_delivery.json"), sm.read_json(APP / "04_sector_delivery.json")
    f05, f05b = sm.read_json(APP / "05_weekly.json"), sm.read_json(APP / "05b_weekly_sector.json")
    f11 = sm.read_json(APP / "11_results.json")
    missing = [n for n, f in (("03", f03), ("04", f04), ("05", f05), ("05b", f05b)) if not f]
    if missing:
        out["error"] = "Missing input files for tabs: " + ", ".join(missing)
        sm.write_json(APP / "08_final.json", out)
        print("Tab 08 WARNING:", out["error"])
        return
    d1 = f03.get("D1")
    out["D1"], out["NTD"] = d1, next_trading_day(d1)
    for name, f in (("03", f03), ("04", f04), ("05", f05), ("05b", f05b)):
        out["sources"][name] = f.get("D1") or f.get("generated_ist")
        if f.get("D1") and f.get("D1") != d1:
            out["notes"].append(f"Tab {name} D1 ({f['D1']}) differs from Tab 03 D1 ({d1}) - rerun the workflow.")
    sec04 = {r["sector_index"]: r for r in f04["rows"]}
    sec05b = {r["sector_index"]: r for r in f05b["rows"]}
    wk = {r["symbol"]: r for r in f05["rows"]}
    res = None
    if f11 and f11.get("stocks") is not None and f11.get("NTD") == out["NTD"]:
        out["results_available"] = True
        res = f11["stocks"]
    elif f11 and f11.get("NTD") and f11.get("NTD") != out["NTD"]:
        out["notes"].append(f"Results calendar is for {f11['NTD']}, not NTD {out['NTD']}: condition 7 shows PENDING.")
    else:
        out["notes"].append("Results calendar (tab 11) not available: condition 7 shows PENDING.")
    stock_sector = f04.get("stock_sector", {})
    rows = []
    for r in f03["rows"]:
        sym = r["symbol"]
        w = wk.get(sym, {})
        w1, w2 = w.get("w1"), w.get("w2")
        sector = stock_sector.get(sym)
        s4, s5 = sec04.get(sector), sec05b.get(sector)
        # raw values (the app recomputes with live thresholds)
        row = {"symbol": sym, "company": r.get("company"), "sector_index": sector,
               "w1_peak_vol": w1 and w1.get("peak_vol"), "w2_peak_vol": w2 and w2.get("peak_vol"),
               "w1_peak_deliv": w1 and w1.get("peak_deliv"), "w2_peak_deliv": w2 and w2.get("peak_deliv"),
               "w1_excluded": w1 and w1.get("excluded"),
               "sector_w1_vol": s5 and s5.get("w1_vol"), "sector_w2_vol": s5 and s5.get("w2_vol"),
               "d1_volume": r.get("d1_volume"), "d2_volume": r.get("d2_volume"),
               "d1_deliv_qty": r.get("d1_deliv_qty"), "d2_deliv_qty": r.get("d2_deliv_qty"),
               "d1_deliv_pct": r.get("d1_deliv_pct"),
               "sector_d1_deliv": s4 and s4.get("d1_deliv"), "sector_d2_deliv": s4 and s4.get("d2_deliv"),
               "board_meeting_date": None, "result_date": None}
        if res is not None:
            x = res.get(sym) or {}
            row["board_meeting_date"], row["result_date"] = x.get("board_meeting_date"), x.get("result_date")
        # default evaluation
        def gt(a, b):
            return None if a is None or b is None else a > b
        c = {}
        c[1] = None if not (w1 and w2) else bool(w1["peak_vol"] > w2["peak_vol"] and w1["peak_deliv"] > w2["peak_deliv"]
                                                  and not w1.get("excluded"))
        c[2] = gt(row["sector_w1_vol"], row["sector_w2_vol"])
        c[3] = None if not row["d2_volume"] or row["d1_volume"] is None else row["d1_volume"] / row["d2_volume"] > DEFAULTS["minVolRatio"]
        c[4] = None if not row["d2_deliv_qty"] or row["d1_deliv_qty"] is None else row["d1_deliv_qty"] / row["d2_deliv_qty"] > DEFAULTS["minDelivRatio"]
        c[5] = None if row["d1_deliv_pct"] is None else row["d1_deliv_pct"] > DEFAULTS["minDelivPct"]
        c[6] = None if not row["sector_d2_deliv"] or row["sector_d1_deliv"] is None else row["sector_d1_deliv"] / row["sector_d2_deliv"] > DEFAULTS["minSectorRatio"]
        c[7] = None if res is None else not (out["NTD"] in (row["board_meeting_date"], row["result_date"]))
        row["conditions"] = {str(k): v for k, v in c.items()}
        first6 = [c[i] for i in range(1, 7)]
        row["pass_count"] = sum(1 for v in c.values() if v is True)
        if any(v is False for v in c.values()):
            row["status"] = "NOT QUALIFIED"
        elif any(v is None for v in first6):
            row["status"] = "NO DATA"
        elif c[7] is None:
            row["status"] = "PENDING RESULT CHECK"
        else:
            row["status"] = "QUALIFIED"
        rows.append(row)
    order = {"QUALIFIED": 0, "PENDING RESULT CHECK": 1, "NO DATA": 3, "NOT QUALIFIED": 2}
    rows.sort(key=lambda x: (order[x["status"]], -x["pass_count"], x["symbol"]))
    out["rows"] = rows
    sm.write_json(APP / "08_final.json", out)
    n = lambda s: sum(1 for x in rows if x["status"] == s)
    print(f"Tab 08 built: D1={d1} NTD={out['NTD']} qualified={n('QUALIFIED')} pending_result={n('PENDING RESULT CHECK')} no_data={n('NO DATA')}")


if __name__ == "__main__":
    main()
