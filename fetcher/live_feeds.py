#!/usr/bin/env python3
"""
Live NSE feeds (build spec Phase 8):
  Tab 06 Pre-Open : IEP of every Nifty 50 stock + gap vs the previous session's High / Low
                    (IEP > prev High = Gap Up, IEP < prev Low = Gap Down, else Inside Range)
  Tab 07 Live Movers : Nifty 50 stocks sorted by % change (top gainers / top losers)
Both come from NSE's live API, so they are snapshots (the app shows the NSE update time).
Writes data/app/06_preopen.json, data/app/07_movers.json and data/state/live_debug.json
(the debug file shows exactly what NSE returned, so a changed format can be fixed quickly).
"""
import json
import sys
from datetime import datetime, timedelta, timezone

from calc_common import APP, STATE, load_eq, nifty50, read_json, stored_dates, write_json
from nse_fetch import NSE, flush_log

IST = timezone(timedelta(hours=5, minutes=30))
PREOPEN_URL = "https://www.nseindia.com/api/market-data-pre-open?key=NIFTY"
NIFTY50_URL = ("https://www.nseindia.com/api/NextApi/apiClient/marketWatchApi"
               "?functionName=getIndicesData&symbol=NIFTY%2050")
REFERER = "https://www.nseindia.com/market-data/live-equity-market"
DEBUG = {}


# ---------- tolerant JSON helpers (NSE changes formats without notice) ----------

def flat(obj, prefix=""):
    """Flatten nested dicts to {'a.b.c': value}; lists are skipped."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(flat(v, f"{prefix}{k}."))
    elif not isinstance(obj, list):
        out[prefix[:-1]] = obj
    return out


def pick(fd, *names):
    """First non-empty value whose LAST key segment equals one of names (case-insensitive)."""
    for name in names:
        for k, v in fd.items():
            if k.split(".")[-1].lower() == name.lower() and v not in (None, "", "-"):
                return v
    return None


def find_rows(obj):
    """First list of dicts in the JSON that look like stock rows (a 'symbol' key, here or one level down)."""
    def has_symbol(d):
        if not isinstance(d, dict):
            return False
        if any(str(k).lower() == "symbol" for k in d):
            return True
        return any(isinstance(v, dict) and any(str(k).lower() == "symbol" for k in v) for v in d.values())
    if isinstance(obj, list):
        if obj and has_symbol(obj[0]):
            return obj
        for x in obj:
            found = find_rows(x)
            if found:
                return found
    elif isinstance(obj, dict):
        for v in obj.values():
            found = find_rows(v)
            if found:
                return found
    return None


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def fetch(nse, name, url):
    result, text = nse.get(url, name, referer=REFERER)
    data = None
    if result == "ok":
        try:
            data = json.loads(text)
        except ValueError:
            result = "not JSON"
    rows = find_rows(data) if data is not None else None
    DEBUG[name] = {
        "url": url, "result": result, "bytes": len(text or ""), "start": (text or "")[:500],
        "top_keys": list(data)[:15] if isinstance(data, dict) else None,
        "rows_found": len(rows) if rows else 0,
        "first_row_paths": sorted(flat(rows[0]).keys())[:60] if rows else None,
    }
    return data, rows, result


# ---------- Tab 07: live movers ----------

def build_movers(rows, n50):
    items = []
    for it in rows:
        fd = flat(it)
        sym = str(pick(fd, "symbol") or "").strip()
        if not sym or sym.upper() == "NIFTY 50" or fd.get("priority") == 1:
            continue
        items.append({
            "symbol": sym, "company": n50.get(sym, ""),
            "last": num(pick(fd, "lastPrice")), "pchange": num(pick(fd, "pChange")),
            "change": num(pick(fd, "change")), "prev_close": num(pick(fd, "previousClose")),
            "open": num(pick(fd, "open")), "high": num(pick(fd, "dayHigh")), "low": num(pick(fd, "dayLow")),
            "volume": num(pick(fd, "totalTradedVolume")), "value": num(pick(fd, "totalTradedValue")),
            "updated": pick(fd, "lastUpdateTime"),
        })
    mine = [i for i in items if i["symbol"] in n50] or items
    mine = [i for i in mine if i["pchange"] is not None]
    mine.sort(key=lambda i: (-i["pchange"], i["symbol"]))
    updated = max((i["updated"] for i in mine if i["updated"]), default=None)
    return {
        "available": bool(mine), "nse_update_time": updated,
        "advances": sum(1 for i in mine if i["pchange"] > 0), "declines": sum(1 for i in mine if i["pchange"] < 0),
        "unchanged": sum(1 for i in mine if i["pchange"] == 0),
        "gainers": mine[:10], "losers": list(reversed(mine[-10:])), "rows": mine,
    }


# ---------- Tab 06: pre-open ----------

def previous_session(today):
    dates = stored_dates("eq")
    if not dates:
        return None
    return dates[-2] if len(dates) > 1 and dates[-1] >= today.isoformat() else dates[-1]


def build_preopen(rows, n50, prev_iso):
    prev = load_eq(prev_iso) if prev_iso else {}
    out = []
    for it in rows:
        fd = flat(it)
        sym = str(pick(fd, "symbol") or "").strip()
        if not sym or sym.upper() == "NIFTY 50":
            continue
        iep = num(pick(fd, "iep", "indicativeEquilibriumPrice"))
        p = prev.get(sym) or {}
        hi, lo, close = p.get("HIGH_PRICE"), p.get("LOW_PRICE"), p.get("CLOSE_PRICE")
        gap = None
        if iep is not None and hi is not None and lo is not None:
            gap = "Gap Up" if iep > hi else "Gap Down" if iep < lo else "Inside Range"
        out.append({
            "symbol": sym, "company": n50.get(sym, ""), "iep": iep,
            "iep_change_pct": round((iep / close - 1) * 100, 2) if iep and close else None,
            "nse_prev_close": num(pick(fd, "previousClose")), "final_quantity": num(pick(fd, "finalQuantity")),
            "prev_close": close, "prev_high": hi, "prev_low": lo, "gap": gap,
            "updated": pick(fd, "lastUpdateTime"),
        })
    mine = [r for r in out if r["symbol"] in n50] or out
    mine = [r for r in mine if r["iep"] is not None]
    mine.sort(key=lambda r: r["symbol"])
    return {"available": bool(mine), "prev_session": prev_iso, "rows": mine,
            "gap_up": sum(1 for r in mine if r["gap"] == "Gap Up"),
            "gap_down": sum(1 for r in mine if r["gap"] == "Gap Down"),
            "inside": sum(1 for r in mine if r["gap"] == "Inside Range")}


def main():
    now = datetime.now(IST)
    n50 = nifty50()
    nse = NSE()
    nse.warm_up()
    stamp = {"generated_ist": now.strftime("%Y-%m-%d %H:%M"), "date_ist": now.date().isoformat()}

    _, rows, res = fetch(nse, "nifty50_live", NIFTY50_URL)
    movers = build_movers(rows, n50) if rows else {"available": False, "rows": [], "gainers": [], "losers": []}
    movers["note"] = None if movers["available"] else f"NSE returned no stock rows ({res})"
    write_json(APP / "07_movers.json", {**stamp, **movers})

    _, rows, res = fetch(nse, "preopen", PREOPEN_URL)
    pre = build_preopen(rows, n50, previous_session(now.date())) if rows else {"available": False, "rows": []}
    old = read_json(APP / "06_preopen.json", {})
    if pre["available"] or old.get("date_ist") != stamp["date_ist"] or not old.get("available"):
        pre["note"] = None if pre["available"] else (
            "No pre-open data yet (NSE publishes it after the 09:00-09:08 pre-open session)")
        write_json(APP / "06_preopen.json", {**stamp, **pre})
    else:
        print("Pre-open empty now; keeping today's earlier snapshot.")

    DEBUG["time_ist"] = stamp["generated_ist"]
    write_json(STATE / "live_debug.json", DEBUG)
    flush_log()
    print(f"Movers available={movers['available']} rows={len(movers['rows'])} | "
          f"Pre-open available={pre['available']} rows={len(pre['rows'])}")
    return 1 if nse.blocked else 0


if __name__ == "__main__":
    sys.exit(main())
