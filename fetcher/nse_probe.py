"""Probe NSE live endpoints (results calendar, pre-open, movers) from GitHub Actions.
Saves what NSE really answers to data/state/probe_live.json. Never fails the run."""
import json, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests

IST = timezone(timedelta(hours=5, minutes=30))
OUT = Path(__file__).resolve().parent.parent / "data" / "state" / "probe_live.json"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
     "Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9",
     "Referer": "https://www.nseindia.com/"}
B = "https://www.nseindia.com"
now = datetime.now(IST)
f, t = now.strftime("%d-%m-%Y"), (now + timedelta(days=14)).strftime("%d-%m-%Y")
PAST = (now - timedelta(days=30)).strftime("%d-%m-%Y")
URLS = {
    "board_meetings": f"{B}/api/corporate-board-meetings?index=equities&from_date={f}&to_date={t}",
    "event_calendar": f"{B}/api/event-calendar?index=equities&from_date={f}&to_date={t}",
    "results_declared": f"{B}/api/corporates-financial-results?index=equities&period=Quarterly&from_date={PAST}&to_date={f}",
    "integrated_filing": f"{B}/api/integrated-filing-results?index=equities&period_ended=all&type=Integrated%20Filing-%20Financials",
    "preopen_nifty": f"{B}/api/market-data-pre-open?key=NIFTY",
    "movers_gainers": f"{B}/api/live-analysis-variations?index=gainers",
    "movers_losers": f"{B}/api/live-analysis-variations?index=loosers",
    "nextapi_preopen": f"{B}/api/NextApi/apiClient/marketWatchApi?functionName=getPreOpenData&symbol=NIFTY",
    "nextapi_gainers": f"{B}/api/NextApi/apiClient/marketWatchApi?functionName=getTopGainers&symbol=NIFTY%2050",
}


def shape(o, depth=0):
    if isinstance(o, dict):
        return {k: (shape(v, depth + 1) if depth < 1 else type(v).__name__) for k, v in list(o.items())[:25]}
    if isinstance(o, list):
        return {"list_len": len(o), "first": shape(o[0], depth + 1) if o and depth < 2 else None}
    return type(o).__name__


def main():
    res = {"time_ist": now.strftime("%Y-%m-%d %H:%M"), "cookies": [], "probes": {}}
    s = requests.Session()
    s.headers.update(H)
    try:
        s.get(f"{B}/market-data/live-equity-market", timeout=25)
        res["cookies"] = sorted(s.cookies.keys())
    except Exception as e:
        res["cookie_error"] = str(e)[:200]
    for name, url in URLS.items():
        p = {"url": url}
        try:
            r = s.get(url, timeout=25)
            p.update(status=r.status_code, bytes=len(r.content), start=r.text[:200])
            try:
                p["shape"] = shape(r.json())
                j = r.json()
                rows = j if isinstance(j, list) else (j.get("data") if isinstance(j, dict) else None)
                if isinstance(j, dict) and isinstance(j.get("NIFTY"), dict):
                    rows = j["NIFTY"].get("data")
                if isinstance(rows, list) and rows:
                    p["sample_row"] = rows[0]
            except Exception:
                pass
        except Exception as e:
            p["error"] = str(e)[:200]
        res["probes"][name] = p
        time.sleep(1.5)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1, default=str)[:60000], encoding="utf-8")
    print({k: v.get("status", v.get("error")) for k, v in res["probes"].items()})


if __name__ == "__main__":
    main()
