#!/usr/bin/env python3
"""
Tab 08 Next 50 - Final Action List for NIFTY NEXT 50 (additive; keeps 08_final.json untouched).
Uses stored daily eq/ files + tab 04/05b sector aggregates + optional tab 11 results.
Writes data/app/08_final_next50.json
"""
import csv
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm
from calc_common import UNI, load_eq, stored_dates

APP = sm.DATA / "app"
DEFAULTS = {"minDelivPct": 50.0, "minSectorRatio": 1.0, "minVolRatio": 1.0, "minDelivRatio": 1.0}


def load_next50():
    path = UNI / "ind_niftynext50list.csv"
    out = {}
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                sym = (r.get("Symbol") or "").strip().upper()
                if sym:
                    out[sym] = {
                        "company": (r.get("Company Name") or sym).strip(),
                        "industry": (r.get("Industry") or "").strip(),
                    }
    return out


def next_trading_day(d1):
    hol = sm.holidays()
    d = date.fromisoformat(d1) + timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in hol:
        d += timedelta(days=1)
    return d.isoformat()


def main():
    dates = stored_dates("eq")
    if len(dates) < 2:
        print("Tab 08 Next 50 WARNING: not enough stored eq/ sessions.")
        return 0
    d1 = dates[-1]
    d2 = dates[-2]
    ntd = next_trading_day(d1)
    nn50 = load_next50()
    if not nn50:
        print("Tab 08 Next 50 WARNING: ind_niftynext50list.csv missing.")
        return 0

    by_week = defaultdict(list)
    for d in dates[-20:]:
        iso = date.fromisoformat(d).isocalendar()[:2]
        by_week[iso].append(d)
    sorted_weeks = sorted(by_week.keys())
    w1_days = by_week[sorted_weeks[-1]] if sorted_weeks else []
    w2_days = by_week[sorted_weeks[-2]] if len(sorted_weeks) >= 2 else []

    needed_days = sorted(set([d1, d2] + w1_days + w2_days))
    eq_cache = {d: load_eq(d) for d in needed_days}
    eq_d1, eq_d2 = eq_cache.get(d1, {}), eq_cache.get(d2, {})

    f04 = sm.read_json(APP / "04_sector_delivery.json") or {}
    f05b = sm.read_json(APP / "05b_weekly_sector.json") or {}
    f11 = sm.read_json(APP / "11_results.json")
    sec04 = {r["sector_index"]: r for r in f04.get("rows", [])}
    sec05b = {r["sector_index"]: r for r in f05b.get("rows", [])}

    results_available = bool(f11 and f11.get("stocks") is not None and f11.get("NTD") == ntd)
    res_map = f11["stocks"] if results_available else None

    def weekly_peak(days_list, sym):
        if not days_list:
            return None, None
        vols, dels = [], []
        for d in days_list:
            row = eq_cache.get(d, {}).get(sym)
            if not row:
                continue
            v = row.get("TTL_TRD_QNTY")
            dl = row.get("DELIV_QTY")
            if v is not None:
                vols.append(v)
            if dl is not None:
                dels.append(dl)
        return (max(vols) if vols else None), (max(dels) if dels else None)

    rows = []
    for sym, meta in sorted(nn50.items()):
        r1 = eq_d1.get(sym) or {}
        r2 = eq_d2.get(sym) or {}
        w1_vol, w1_del = weekly_peak(w1_days, sym)
        w2_vol, w2_del = weekly_peak(w2_days, sym)
        sector = meta["industry"] or None
        s4, s5 = sec04.get(sector), sec05b.get(sector)

        d1_vol, d2_vol = r1.get("TTL_TRD_QNTY"), r2.get("TTL_TRD_QNTY")
        d1_del, d2_del = r1.get("DELIV_QTY"), r2.get("DELIV_QTY")
        d1_pct = r1.get("DELIV_PER")
        d2_pct = r2.get("DELIV_PER")
        if d2_pct is None and d2_del is not None and d2_vol and d2_vol > 0:
            d2_pct = round((d2_del / d2_vol) * 100.0, 2)

        row = {
            "symbol": sym,
            "company": meta["company"],
            "group": "NIFTY NEXT 50",
            "sector_index": sector or "NIFTY NEXT 50",
            "w1_peak_vol": w1_vol,
            "w2_peak_vol": w2_vol,
            "w1_peak_deliv": w1_del,
            "w2_peak_deliv": w2_del,
            "w1_excluded": False,
            "sector_w1_vol": s5 and s5.get("w1_vol"),
            "sector_w2_vol": s5 and s5.get("w2_vol"),
            "d1_volume": d1_vol,
            "d2_volume": d2_vol,
            "d1_deliv_qty": d1_del,
            "d2_deliv_qty": d2_del,
            "d1_deliv_pct": d1_pct,
            "d2_deliv_pct": d2_pct,
            "sector_d1_deliv": s4 and s4.get("d1_deliv"),
            "sector_d2_deliv": s4 and s4.get("d2_deliv"),
            "board_meeting_date": None,
            "result_date": None,
        }
        if res_map is not None:
            x = res_map.get(sym) or {}
            row["board_meeting_date"] = x.get("board_meeting_date")
            row["result_date"] = x.get("result_date")
        rows.append(row)

    out = {
        "generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"),
        "group": "NIFTY NEXT 50",
        "D1": d1,
        "NTD": ntd,
        "defaults": DEFAULTS,
        "results_available": results_available,
        "sources": {"eq_d1": d1, "eq_d2": d2, "w1_days": len(w1_days), "w2_days": len(w2_days)},
        "rows": rows,
        "notes": ["Additive NIFTY NEXT 50 Final Action dataset; 08_final.json unchanged."],
        "error": None,
    }
    sm.write_json(APP / "08_final_next50.json", out)
    print(f"Tab 08 Next 50 built: D1={d1} NTD={ntd} stocks={len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
