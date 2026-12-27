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

    w1_days, w2_days, weeks_src = sm.get_weeks(dates, d1)
    if not w1_days or not w2_days:
        by_week = defaultdict(list)
        for d in dates[-20:]:
            iso = date.fromisoformat(d).isocalendar()[:2]
            by_week[iso].append(d)
        sorted_weeks = sorted(by_week.keys())
        w1_days = by_week[sorted_weeks[-1]] if sorted_weeks else []
        w2_days = by_week[sorted_weeks[-2]] if len(sorted_weeks) >= 2 else []
        weeks_src = "fallback_last_two_iso_weeks"

    needed_days = sorted(set([d1, d2] + w1_days + w2_days))
    eq_cache = {d: load_eq(d) for d in needed_days}
    eq_d1, eq_d2 = eq_cache.get(d1, {}), eq_cache.get(d2, {})

    # Read NEXT 50 industry sector aggregates (matching NSE Industry keys)
    f04 = sm.read_json(APP / "04_sector_delivery_next50.json") or {}
    f05b = sm.read_json(APP / "05b_weekly_sector_next50.json") or {}
    f11 = sm.read_json(APP / "11_results.json")
    sec04 = {r["sector_index"]: r for r in f04.get("rows", [])}
    sec05b = {r["sector_index"]: r for r in f05b.get("rows", [])}

    results_available = bool(f11 and f11.get("stocks") is not None and f11.get("NTD") == ntd)
    res_map = f11["stocks"] if results_available else None

    def week_stats(days_list, sym):
        """Exact same logic as tab05.py: peak vol/deliv + High/Low touch exclusion."""
        if not days_list:
            return None
        items = [(d, eq_cache[d][sym]) for d in days_list if sym in eq_cache.get(d, {})]
        if not items:
            return None
        peak_vol = peak_del = None
        for d, r in items:
            v, q = r.get("TTL_TRD_QNTY"), r.get("DELIV_QTY")
            if v is not None and (peak_vol is None or v > peak_vol[1]):
                peak_vol = (d, v)
            if q is not None and (peak_del is None or q > peak_del[1]):
                peak_del = (d, q)
        highs = [r["HIGH_PRICE"] for _, r in items if r.get("HIGH_PRICE") is not None]
        lows = [r["LOW_PRICE"] for _, r in items if r.get("LOW_PRICE") is not None]
        if not highs or not lows or peak_vol is None or peak_del is None:
            return None
        wh, wl = max(highs), min(lows)
        by_day = dict(items)
        vd, dd = by_day[peak_vol[0]], by_day[peak_del[0]]
        excluded = (
            (vd.get("HIGH_PRICE") is not None and vd["HIGH_PRICE"] >= wh)
            or (vd.get("LOW_PRICE") is not None and vd["LOW_PRICE"] <= wl)
            or (dd.get("HIGH_PRICE") is not None and dd["HIGH_PRICE"] >= wh)
            or (dd.get("LOW_PRICE") is not None and dd["LOW_PRICE"] <= wl)
        )
        return {
            "peak_vol": peak_vol[1],
            "peak_deliv": peak_del[1],
            "excluded": excluded,
        }

    rows = []
    for sym, meta in sorted(nn50.items()):
        r1 = eq_d1.get(sym) or {}
        r2 = eq_d2.get(sym) or {}
        w1 = week_stats(w1_days, sym)
        w2 = week_stats(w2_days, sym)
        sector = meta["industry"] or "OTHER"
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
            "sector_index": sector,
            "w1_peak_vol": w1 and w1["peak_vol"],
            "w2_peak_vol": w2 and w2["peak_vol"],
            "w1_peak_deliv": w1 and w1["peak_deliv"],
            "w2_peak_deliv": w2 and w2["peak_deliv"],
            "w1_excluded": w1 and w1["excluded"],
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

        # Default evaluation matching tab08.py (app recomputes live with non-blocking C5)
        def gt(a, b):
            return None if a is None or b is None else a > b

        c = {}
        c[1] = None if not (w1 and w2) else bool(
            w1["peak_vol"] > w2["peak_vol"]
            and w1["peak_deliv"] > w2["peak_deliv"]
            and not w1.get("excluded")
        )
        c[2] = gt(row["sector_w1_vol"], row["sector_w2_vol"])
        c[3] = None if not d2_vol or d1_vol is None else (d1_vol / d2_vol) > DEFAULTS["minVolRatio"]
        c[4] = None if not d2_del or d1_del is None else (d1_del / d2_del) > DEFAULTS["minDelivRatio"]
        c[5] = None if d1_pct is None else d1_pct > DEFAULTS["minDelivPct"]
        c[6] = (
            None
            if not row["sector_d2_deliv"] or row["sector_d1_deliv"] is None
            else (row["sector_d1_deliv"] / row["sector_d2_deliv"]) > DEFAULTS["minSectorRatio"]
        )
        c[7] = None if res_map is None else not (ntd in (row["board_meeting_date"], row["result_date"]))
        row["conditions"] = {str(k): v for k, v in c.items()}
        blocking = [c[1], c[2], c[3], c[4], c[6]]
        row["pass_count"] = sum(1 for v in c.values() if v is True)
        if any(v is False for v in blocking) or c[7] is False:
            row["status"] = "NOT QUALIFIED"
        elif any(v is None for v in blocking):
            row["status"] = "NO DATA"
        elif c[7] is None:
            row["status"] = "PENDING RESULT CHECK"
        else:
            row["status"] = "QUALIFIED"
        rows.append(row)

    order = {"QUALIFIED": 0, "PENDING RESULT CHECK": 1, "NOT QUALIFIED": 2, "NO DATA": 3}
    rows.sort(key=lambda x: (order[x["status"]], -x["pass_count"], x["symbol"]))

    out = {
        "generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"),
        "group": "NIFTY NEXT 50",
        "D1": d1,
        "NTD": ntd,
        "defaults": DEFAULTS,
        "results_available": results_available,
        "sources": {
            "eq_d1": d1,
            "eq_d2": d2,
            "w1_days": len(w1_days),
            "w2_days": len(w2_days),
            "weeks_source": weeks_src,
            "sector_04": "04_sector_delivery_next50.json",
            "sector_05b": "05b_weekly_sector_next50.json",
        },
        "rows": rows,
        "notes": ["Additive NIFTY NEXT 50 Final Action dataset using Next 50 industry aggregates; 08_final.json unchanged."],
        "error": None,
    }
    sm.write_json(APP / "08_final_next50.json", out)
    n = lambda s: sum(1 for x in rows if x["status"] == s)
    print(
        f"Tab 08 Next 50 built: D1={d1} NTD={ntd} stocks={len(rows)} "
        f"qualified={n('QUALIFIED')} pending={n('PENDING RESULT CHECK')} "
        f"not_qualified={n('NOT QUALIFIED')} no_data={n('NO DATA')}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
