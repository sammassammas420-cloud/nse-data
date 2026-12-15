"""Tab 06 - Pre-Open (run at ~09:11 IST). Writes data/app/06_preopen.json
Exit codes (for retry.py): 0 = saved, 3 = NSE has no pre-open data yet."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm
import nse_http

URL = nse_http.B + "/api/market-data-pre-open?key={key}"


def dig(d, *paths, default=None):
    """First non-None value among dotted paths (tolerant to NSE renaming)."""
    for p in paths:
        cur = d
        for k in p.split("."):
            cur = cur.get(k) if isinstance(cur, dict) else None
            if cur is None:
                break
        if cur is not None:
            return cur
    return default


def num(v):
    try:
        return None if v in (None, "", "-") else float(str(v).replace(",", ""))
    except ValueError:
        return None


def normalize(item):
    m, pm = item.get("metadata") or {}, dig(item, "detail.preOpenMarket", default={}) or {}
    sym = m.get("symbol") or item.get("symbol")
    prev = num(m.get("previousClose"))
    iep = num(m.get("iep")) or num(pm.get("IEP")) or num(pm.get("finalPrice")) or num(m.get("lastPrice"))
    pct = num(m.get("pChange"))
    if iep is not None and prev:
        pct = round((iep - prev) / prev * 100, 2)
    return {"symbol": sym, "prev_close": prev, "iep": iep, "pct": pct,
            "change": None if iep is None or prev is None else round(iep - prev, 2),
            "final_qty": num(m.get("finalQuantity")) or num(pm.get("finalQuantity")),
            "turnover": num(m.get("totalTurnover")),
            "buy_qty": num(pm.get("totalBuyQuantity")), "sell_qty": num(pm.get("totalSellQuantity")),
            "year_high": num(m.get("yearHigh")), "year_low": num(m.get("yearLow")),
            "updated": pm.get("lastUpdateTime")}


def classify(rows, hl, d1):
    """User rule: IEP > previous day High -> GAP UP; IEP < previous day Low -> GAP DOWN; otherwise INSIDE RANGE.
    Previous day = D1, the last completed session in our own bhavcopy (HIGH_PRICE / LOW_PRICE)."""
    for r in rows:
        h = hl.get(r["symbol"]) or {}
        r["prev_day_high"], r["prev_day_low"], r["prev_day"] = h.get("high"), h.get("low"), d1
        if r["iep"] is None or r["prev_day_high"] is None or r["prev_day_low"] is None:
            r["gap_class"] = None
        elif r["iep"] > r["prev_day_high"]:
            r["gap_class"] = "GAP UP"
        elif r["iep"] < r["prev_day_low"]:
            r["gap_class"] = "GAP DOWN"
        else:
            r["gap_class"] = "INSIDE RANGE"
        ref = r["prev_day_high"] if r["gap_class"] == "GAP UP" else (r["prev_day_low"] if r["gap_class"] == "GAP DOWN" else None)
        r["beyond_pct"] = None if ref is None else round((r["iep"] - ref) / ref * 100, 2)


def build(get):
    n50 = get(URL.format(key="NIFTY"))
    rows = [normalize(i) for i in (n50 or {}).get("data", [])] if isinstance(n50, dict) else []
    rows = [r for r in rows if r["symbol"] and r["iep"] is not None]
    if len(rows) < 10:
        return None
    fo = get(URL.format(key="FO"))
    forows = [normalize(i) for i in (fo or {}).get("data", [])] if isinstance(fo, dict) else []
    forows = [r for r in forows if r["symbol"] and r["pct"] is not None]
    dates = sm.trading_dates()
    d1, _ = sm.get_d1_d2(dates)
    hl = sm.load_eq(d1) if d1 else {}
    classify(rows, hl, d1)
    classify(forows, hl, d1)
    rows.sort(key=lambda r: -(r["pct"] if r["pct"] is not None else -999))
    adv = sum(1 for r in rows if (r["pct"] or 0) > 0)
    dec = sum(1 for r in rows if (r["pct"] or 0) < 0)
    forows.sort(key=lambda r: -r["pct"])
    return {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "api_timestamp": (n50 or {}).get("timestamp"),
            "nifty50": rows, "breadth": {"advances": adv, "declines": dec, "unchanged": len(rows) - adv - dec},
            "gap": {"up": sum(1 for r in rows if r["gap_class"] == "GAP UP"), "down": sum(1 for r in rows if r["gap_class"] == "GAP DOWN"),
                    "inside": sum(1 for r in rows if r["gap_class"] == "INSIDE RANGE"), "prev_day": d1,
                    "rule": "IEP > prev day High = GAP UP; IEP < prev day Low = GAP DOWN; otherwise INSIDE RANGE"},
            "fo_top_gainers": forows[:10], "fo_top_losers": forows[-10:][::-1], "fo_count": len(forows), "error": None}


def main(get=None):
    out = build(get or nse_http.make_json_getter())
    if out is None:
        print("Tab 06: no pre-open data yet"); sys.exit(3)
    sm.write_json(sm.DATA / "app" / "06_preopen.json", out)
    print(f"Tab 06 built: nifty50_rows={len(out['nifty50'])} fo_rows={out['fo_count']} gap={out['gap']}")


if __name__ == "__main__":
    if "--live" not in sys.argv:   # build_all.py also runs tab*.py in the evening: do nothing there
        print("live-only script: skipped (use --live)"); sys.exit(0)
    main()
