"""Tab 14 - Market Analysis (end-of-day, prepares next day's strategy). Writes data/app/14_analysis.json
Numbers are calculated from the official bhavcopy (same data NSE's Market Activity Report uses).
It also TRIES to download NSE's Daily Market Activity Report (MA<ddmmyy>.csv) and cross-checks advances/declines.
Never fails the run: if the MA report is unavailable the tab still works from the bhavcopy."""
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm

MIN_TURNOVER_LACS = 10.0   # drop illiquid noise from the ranked lists (the app can raise this)
AVG_DAYS = 20
LIST_SIZE = 100
MA_URLS = ["https://nsearchives.nseindia.com/archives/equities/mkt/MA{ddmmyy}.csv",
           "https://nsearchives.nseindia.in/archives/equities/mkt/MA{ddmmyy}.csv",
           "https://archives.nseindia.com/archives/equities/mkt/MA{ddmmyy}.csv"]


def load_full(d):
    p = sm.DATA / "eq" / d[:4] / f"{d}.csv"
    out = {}
    if not p.exists():
        return out
    with open(p, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
            if row.get("SERIES") and row["SERIES"] != "EQ":
                continue
            s = row.get("SYMBOL")
            if s:
                n = sm._num
                out[s] = {"prev": n(row.get("PREV_CLOSE")), "open": n(row.get("OPEN_PRICE")), "high": n(row.get("HIGH_PRICE")),
                          "low": n(row.get("LOW_PRICE")), "last": n(row.get("LAST_PRICE")), "close": n(row.get("CLOSE_PRICE")),
                          "vol": n(row.get("TTL_TRD_QNTY")), "turn": n(row.get("TURNOVER_LACS")),
                          "trades": n(row.get("NO_OF_TRADES")), "deliv": n(row.get("DELIV_QTY")), "dper": n(row.get("DELIV_PER"))}
    return out


def r2(x):
    return None if x is None else round(x, 2)


def parse_ma(text):
    rows = list(csv.reader(text.splitlines()))
    res = {}
    for row in rows:
        cells = [c.strip() for c in row]
        for i, c in enumerate(cells):
            key = c.lower().rstrip(":")
            if key in ("advances", "declines", "unchanged", "advance", "decline") and key not in res:
                for nxt in cells[i + 1:]:
                    nn = sm._num(nxt)
                    if nn is not None:
                        res[key.rstrip("s") + "s" if key in ("advance", "decline") else key] = int(nn)
                        break
    return res, [[c.strip() for c in r] for r in rows[:80]]


def fetch_ma(d1, get):
    ddmmyy = datetime.strptime(d1, "%Y-%m-%d").strftime("%d%m%y")
    for u in MA_URLS:
        t = get(u.format(ddmmyy=ddmmyy))
        if t:
            try:
                (sm.DATA / "ma").mkdir(parents=True, exist_ok=True)
                (sm.DATA / "ma" / f"MA{ddmmyy}.csv").write_text(t, encoding="utf-8")
            except Exception:
                pass
            parsed, preview = parse_ma(t)
            return {"available": True, "url": u.format(ddmmyy=ddmmyy), "parsed": parsed, "preview": preview}
    return {"available": False, "url": None, "parsed": {}, "preview": []}


def main(text_getter=None):
    dates = sm.trading_dates()
    d1, d2 = sm.get_d1_d2(dates)
    out = {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "D1": d1, "D2": d2, "error": None}
    if not d1:
        out["error"] = "no bhavcopy stored"
        sm.write_json(sm.DATA / "app" / "14_analysis.json", out); print("Tab 14 WARNING:", out["error"]); return
    today = load_full(d1)
    hist_dates = [d for d in dates if d < d1][-AVG_DAYS:]
    hist = [load_full(d) for d in hist_dates]
    m = sm.load_mapping(write_back=False)
    srow = {r["symbol"]: r for r in m["rows"]}
    rows = []
    for s, x in today.items():
        if not x["close"] or not x["prev"]:
            continue
        vols = [h[s]["vol"] for h in hist if s in h and h[s]["vol"]]
        dels = [h[s]["deliv"] for h in hist if s in h and h[s]["deliv"]]
        avg_v = sum(vols) / len(vols) if len(vols) >= 10 else None
        avg_d = sum(dels) / len(dels) if len(dels) >= 10 else None
        pct = (x["close"] - x["prev"]) / x["prev"] * 100
        sr = srow.get(s, {})
        rows.append({"symbol": s, "close": r2(x["close"]), "prev_close": r2(x["prev"]), "change": r2(x["close"] - x["prev"]),
                     "pct": round(pct, 2), "open": r2(x["open"]), "high": r2(x["high"]), "low": r2(x["low"]),
                     "volume": x["vol"], "turnover_lacs": r2(x["turn"]), "deliv_qty": x["deliv"], "deliv_pct": r2(x["dper"]),
                     "vol_x": r2(x["vol"] / avg_v) if avg_v and x["vol"] is not None else None,
                     "deliv_x": r2(x["deliv"] / avg_d) if avg_d and x["deliv"] is not None else None,
                     "from_high_pct": r2((x["close"] - x["high"]) / x["high"] * 100) if x["high"] else None,
                     "n50": s in srow, "sector": sr.get("sector_index"), "weight": sr.get("nifty50_weight_pct")})
    adv = [r for r in rows if r["pct"] > 0]; dec = [r for r in rows if r["pct"] < 0]
    unch = len(rows) - len(adv) - len(dec)
    bands = lambda lo, hi: sum(1 for r in rows if lo <= r["pct"] < hi)
    liquid = [r for r in rows if (r["turnover_lacs"] or 0) >= MIN_TURNOVER_LACS]
    n50 = [r for r in rows if r["n50"]]
    out["breadth"] = {"total": len(rows), "advances": len(adv), "declines": len(dec), "unchanged": unch,
                      "ad_ratio": r2(len(adv) / len(dec)) if dec else None,
                      "bands": {"ge_5": bands(5, 1e9), "2_to_5": bands(2, 5), "0_to_2": bands(0.0001, 2), "flat": unch,
                                "m2_to_0": bands(-2, -0.0001), "m5_to_m2": bands(-5, -2), "le_m5": bands(-1e9, -5)},
                      "nifty50": {"advances": sum(1 for r in n50 if r["pct"] > 0), "declines": sum(1 for r in n50 if r["pct"] < 0),
                                  "unchanged": sum(1 for r in n50 if r["pct"] == 0)},
                      "turnover_cr": r2(sum((r["turnover_lacs"] or 0) for r in rows) / 100)}
    out["min_turnover_lacs"] = MIN_TURNOVER_LACS
    out["gainers"] = sorted(liquid, key=lambda r: -r["pct"])[:LIST_SIZE]
    out["losers"] = sorted(liquid, key=lambda r: r["pct"])[:LIST_SIZE]
    big = [r for r in liquid if (r["turnover_lacs"] or 0) >= 500]
    out["volume_spikes"] = sorted([r for r in big if r["vol_x"]], key=lambda r: -r["vol_x"])[:40]
    out["delivery_leaders"] = sorted([r for r in big if r["deliv_pct"] is not None], key=lambda r: -r["deliv_pct"])[:40]
    out["delivery_spikes"] = sorted([r for r in big if r["deliv_x"]], key=lambda r: -r["deliv_x"])[:40]
    out["turnover_leaders"] = sorted(rows, key=lambda r: -(r["turnover_lacs"] or 0))[:30]
    out["nifty50"] = sorted(n50, key=lambda r: -r["pct"])
    contrib = sorted([{"symbol": r["symbol"], "pct": r["pct"], "weight": r["weight"],
                       "contribution": round((r["weight"] or 0) * r["pct"] / 100, 3)} for r in n50 if r["weight"]], key=lambda c: -c["contribution"])
    out["contributors"] = {"top": contrib[:8], "bottom": contrib[-8:][::-1],
                           "net_points": round(sum(c["contribution"] for c in contrib), 3)}
    sectors = {}
    for r in n50:
        if r["sector"]:
            s = sectors.setdefault(r["sector"], {"sector": r["sector"], "n": 0, "adv": 0, "dec": 0, "sum": 0.0, "wsum": 0.0, "w": 0.0})
            s["n"] += 1; s["adv"] += r["pct"] > 0; s["dec"] += r["pct"] < 0; s["sum"] += r["pct"]
            s["wsum"] += (r["weight"] or 0) * r["pct"]; s["w"] += (r["weight"] or 0)
    out["sectors"] = sorted([{"sector": s["sector"], "stocks": s["n"], "advances": s["adv"], "declines": s["dec"],
                              "avg_pct": round(s["sum"] / s["n"], 2), "weighted_pct": round(s["wsum"] / s["w"], 2) if s["w"] else None}
                             for s in sectors.values()], key=lambda s: -s["avg_pct"])
    out["near_extremes"] = {"closing_at_high": [r["symbol"] for r in big if r["from_high_pct"] is not None and r["from_high_pct"] >= -0.1 and r["pct"] > 1][:25],
                            "closing_at_low": [r["symbol"] for r in big if r["low"] and r["close"] <= r["low"] * 1.001 and r["pct"] < -1][:25]}
    get = text_getter
    if get is None:
        try:
            import nse_http
            get = nse_http.make_text_getter()
        except Exception:
            get = lambda u: None
    ma = fetch_ma(d1, get)
    cmp_ = None
    if ma["available"] and ma["parsed"].get("advances") is not None:
        cmp_ = {"ma": ma["parsed"], "bhavcopy": {"advances": len(adv), "declines": len(dec), "unchanged": unch}}
    out["market_activity"] = {"available": ma["available"], "url": ma["url"], "parsed": ma["parsed"], "comparison": cmp_, "preview": ma["preview"]}
    sm.write_json(sm.DATA / "app" / "14_analysis.json", out)
    print(f"Tab 14 built: D1={d1} stocks={len(rows)} adv={len(adv)} dec={len(dec)} MA_report={'yes' if ma['available'] else 'no'}")


if __name__ == "__main__":
    main()
