#!/usr/bin/env python3
"""
Tab 05 - Weekly Breakout, stock level (build spec Phase 7.1 - 7.3).
For the last two completed trading weeks (W1 = latest, W2 = the one before) and every Nifty 50 stock:
  - Peak Volume Day (max TTL_TRD_QNTY) and Peak Delivery Day (max DELIV_QTY); earliest day wins a tie
  - week High / Low and whether each peak day touched them (High >= week High or Low <= week Low)
Default result (W1 vs W2, High/Low exclusion ON):
  BREAKOUT  = W1 peak volume > W2 peak volume AND W1 peak delivery > W2 peak delivery,
              and neither W1 peak day made the W1 week High or Low.
The app can flip the direction and switch the exclusion off, using the raw numbers below.
Writes data/app/05_weekly.json
"""
import sys
from datetime import date, datetime, timedelta, timezone

from calc_common import APP, load_eq, nifty50, periods, stored_dates, week_key, write_json

IST = timezone(timedelta(hours=5, minutes=30))
NO_BREAKOUT = "NO BREAKOUT"
EXCLUDED = "NO BREAKOUT \u2013 WEEKLY HIGH/LOW EXCLUSION"


def week_days(dates, close_iso):
    key = week_key(date.fromisoformat(close_iso))
    return [d for d in dates if week_key(date.fromisoformat(d)) == key]


def week_stats(days, data, sym):
    """days: ISO dates of the week (ascending). data: {iso: {symbol: row}}."""
    rows = [(d, data[d][sym]) for d in days if sym in data.get(d, {})]
    if not rows:
        return None
    peak_vol = peak_del = None
    for d, r in rows:
        v, q = r.get("TTL_TRD_QNTY"), r.get("DELIV_QTY")
        if v is not None and (peak_vol is None or v > peak_vol[1]):
            peak_vol = (d, v)
        if q is not None and (peak_del is None or q > peak_del[1]):
            peak_del = (d, q)
    highs = [r["HIGH_PRICE"] for _, r in rows if r.get("HIGH_PRICE") is not None]
    lows = [r["LOW_PRICE"] for _, r in rows if r.get("LOW_PRICE") is not None]
    if not highs or not lows or peak_vol is None or peak_del is None:
        return None
    wh, wl = max(highs), min(lows)
    by_day = dict(rows)
    vd, dd = by_day[peak_vol[0]], by_day[peak_del[0]]
    st = {
        "peak_vol": peak_vol[1], "peak_vol_date": peak_vol[0],
        "peak_deliv": peak_del[1], "peak_deliv_date": peak_del[0],
        "week_high": wh, "week_low": wl,
        "vol_day_high_touch": vd["HIGH_PRICE"] >= wh, "vol_day_low_touch": vd["LOW_PRICE"] <= wl,
        "deliv_day_high_touch": dd["HIGH_PRICE"] >= wh, "deliv_day_low_touch": dd["LOW_PRICE"] <= wl,
    }
    st["excluded"] = any(st[k] for k in ("vol_day_high_touch", "vol_day_low_touch",
                                         "deliv_day_high_touch", "deliv_day_low_touch"))
    return st


def main():
    dates = stored_dates("eq")
    p = periods(dates)
    if not p or not p["W1"] or not p["W2"]:
        print("ERROR: two completed weeks are not available yet.")
        return 1
    wk = {"W1": week_days(dates, p["W1"]), "W2": week_days(dates, p["W2"])}
    data = {d: load_eq(d) for d in wk["W1"] + wk["W2"]}
    rows = []
    for sym, company in sorted(nifty50().items()):
        w1, w2 = week_stats(wk["W1"], data, sym), week_stats(wk["W2"], data, sym)
        if w1 is None or w2 is None:
            breakout, reason = None, "NO DATA"
        elif not (w1["peak_vol"] > w2["peak_vol"] and w1["peak_deliv"] > w2["peak_deliv"]):
            breakout, reason = False, NO_BREAKOUT
        elif w1["excluded"]:
            breakout, reason = False, EXCLUDED
        else:
            breakout, reason = True, "BREAKOUT"
        rows.append({"symbol": sym, "company": company, "w1": w1, "w2": w2,
                     "breakout": breakout, "reason": reason})
    write_json(APP / "05_weekly.json", {
        "generated_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
        "D1": p["D1"],
        "weeks": {k: {"days": v, "start": v[0], "end": v[-1]} for k, v in wk.items()},
        "rows": rows,
    })
    yes = sum(1 for r in rows if r["breakout"] is True)
    print(f"Tab 05 built: W1={wk['W1'][0]}..{wk['W1'][-1]} W2={wk['W2'][0]}..{wk['W2'][-1]} "
          f"stocks={len(rows)} breakouts={yes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
