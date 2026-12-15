"""Tab 07 - Live Movers snapshot (run at ~09:25 IST). Writes data/app/07_movers.json
Exit codes (for retry.py): 0 = saved, 3 = NSE has no movers data yet."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm
import nse_http

URL = nse_http.B + "/api/live-analysis-variations?index={which}"
GROUPS = {"NIFTY": "Nifty 50", "NIFTYNEXT50": "Nifty Next 50", "FOSec": "F&O stocks", "allSec": "All securities"}


def num(v):
    try:
        return None if v in (None, "", "-") else float(str(v).replace(",", ""))
    except ValueError:
        return None


def norm(r):
    ltp, prev = num(r.get("ltp") or r.get("lastPrice")), num(r.get("prev_price") or r.get("previousClose"))
    pct = num(r.get("perChange") if r.get("perChange") is not None else r.get("pChange"))
    if ltp is not None and prev:
        pct = round((ltp - prev) / prev * 100, 2)
    return {"symbol": r.get("symbol"), "ltp": ltp, "prev_close": prev, "pct": pct,
            "change": None if ltp is None or prev is None else round(ltp - prev, 2),
            "open": num(r.get("open_price") or r.get("open")), "high": num(r.get("high_price") or r.get("dayHigh")),
            "low": num(r.get("low_price") or r.get("dayLow")),
            "volume": num(r.get("trade_quantity") or r.get("totalTradedVolume")),
            "turnover": num(r.get("turnover") or r.get("totalTradedValue"))}


def build(get):
    g, l = get(URL.format(which="gainers")), get(URL.format(which="loosers"))
    if not isinstance(g, dict) or not isinstance(l, dict):
        return None
    out = {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "groups": {}, "error": None}
    for key, label in GROUPS.items():
        gr = [norm(r) for r in ((g.get(key) or {}).get("data") or [])]
        lo = [norm(r) for r in ((l.get(key) or {}).get("data") or [])]
        gr = sorted([r for r in gr if r["symbol"] and r["pct"] is not None], key=lambda r: -r["pct"])[:15]
        lo = sorted([r for r in lo if r["symbol"] and r["pct"] is not None], key=lambda r: r["pct"])[:15]
        out["groups"][key] = {"label": label, "timestamp": (g.get(key) or {}).get("timestamp"), "gainers": gr, "losers": lo}
    if not out["groups"]["NIFTY"]["gainers"]:
        return None
    return out


def main(get=None):
    out = build(get or nse_http.make_json_getter())
    if out is None:
        print("Tab 07: no movers data yet"); sys.exit(3)
    sm.write_json(sm.DATA / "app" / "07_movers.json", out)
    print("Tab 07 built: " + ", ".join(f"{k}={len(v['gainers'])}/{len(v['losers'])}" for k, v in out["groups"].items()))


if __name__ == "__main__":
    if "--live" not in sys.argv:   # build_all.py also runs tab*.py in the evening: do nothing there
        print("live-only script: skipped (use --live)"); sys.exit(0)
    main()
