"""Tab 11 - Results Calendar (Nifty 50 only) from NSE live APIs.
Scheduled board meetings (financial-results purpose) and actual result filings are kept SEPARATE.
Writes data/app/11_results.json, then re-runs tab 08 so condition 7 uses fresh data.
If NSE blocks/fails, the old file is NOT touched and a warning is printed (exit 0).
"""
import csv
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import requests
import sector_map as sm
import tab08

B = "https://www.nseindia.com"
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9", "Referer": B + "/"}
FILING = B + "/api/integrated-filing-results?index=equities&period_ended=all&type=Integrated%20Filing-%20Financials"


def iso(s):
    s = (s or "").strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y", "%B %d, %Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def nifty50():
    p = sm.DATA / "universe" / "ind_nifty50list.csv"
    with open(p, "r", encoding="utf-8-sig", newline="") as f:
        return {(r.get("Symbol") or "").strip() for r in csv.DictReader(f) if r.get("Symbol")}


def make_getter():
    s = requests.Session()
    s.headers.update(HEAD)
    try:
        s.get(B + "/market-data/live-equity-market", timeout=25)
    except Exception:
        pass

    def get(url):
        for _ in range(2):
            try:
                r = s.get(url, timeout=25)
                t = r.text.lstrip()
                if r.status_code == 200 and t[:1] in "[{":
                    return r.json()
            except Exception:
                pass
            time.sleep(2)
        return None
    return get


def is_results(text):
    t = (text or "").lower()
    return "financial result" in t or "results" in t or "result" in t


def build(get, today, d1):
    syms = nifty50()
    ntd = tab08.next_trading_day(d1)
    f, t = today.strftime("%d-%m-%Y"), (today + timedelta(days=21)).strftime("%d-%m-%Y")
    bm = get(f"{B}/api/corporate-board-meetings?index=equities&from_date={f}&to_date={t}")
    ev = get(f"{B}/api/event-calendar?index=equities&from_date={f}&to_date={t}")
    if bm is None and ev is None:
        return None
    cal, notes = [], []
    for r in (bm or []):
        if r.get("bm_symbol") in syms:
            txt = f"{r.get('bm_purpose', '')} {r.get('bm_desc', '')}"
            cal.append({"symbol": r["bm_symbol"], "company": r.get("sm_name"), "date": iso(r.get("bm_date")),
                        "purpose": r.get("bm_purpose"), "detail": r.get("bm_desc"),
                        "is_results": is_results(txt), "source": "board_meetings"})
    for r in (ev or []):
        if r.get("symbol") in syms:
            txt = f"{r.get('purpose', '')} {r.get('bm_desc', '')}"
            cal.append({"symbol": r["symbol"], "company": r.get("company"), "date": iso(r.get("date")),
                        "purpose": r.get("purpose"), "detail": r.get("bm_desc"),
                        "is_results": is_results(txt), "source": "event_calendar"})
    if bm is None:
        notes.append("Board meetings feed failed this run (event calendar only).")
    if ev is None:
        notes.append("Event calendar feed failed this run (board meetings only).")
    # actual result filings (paged; stop when a page brings nothing new)
    filings, seen = {}, set()
    for page in range(1, 11):
        j = get(f"{FILING}&page={page}&size=100")
        rows = (j or {}).get("data") if isinstance(j, dict) else None
        if not rows:
            break
        new = 0
        for r in rows:
            key = r.get("seq_Id") or (r.get("symbol"), r.get("creation_Date"))
            if key in seen:
                continue
            seen.add(key)
            new += 1
            if r.get("symbol") in syms:
                d = iso(r.get("creation_Date"))
                cur = filings.get(r["symbol"])
                if d and (not cur or d > cur["filed"]):
                    filings[r["symbol"]] = {"filed": d, "quarter_end": r.get("qe_Date"), "type_sub": r.get("type_Sub")}
        if not new:
            break
        time.sleep(1)
    stocks = {}
    for sym in syms:
        mine = sorted({c["date"] for c in cal if c["symbol"] == sym and c["is_results"] and c["date"] and c["date"] >= today.strftime("%Y-%m-%d")})
        stocks[sym] = {"board_meeting_date": ntd if ntd in mine else (mine[0] if mine else None),
                       "board_meeting_dates": mine,
                       "result_date": (filings.get(sym) or {}).get("filed"),
                       "quarter_end": (filings.get(sym) or {}).get("quarter_end")}
    cal.sort(key=lambda c: (c["date"] or "9999", c["symbol"]))
    return {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "D1": d1, "NTD": ntd,
            "results_available": True, "stocks": stocks, "calendar": cal, "notes": notes, "error": None}


def main(get=None):
    dates = sm.trading_dates()
    d1, _ = sm.get_d1_d2(dates)
    if not d1:
        print("Tab 11 WARNING: no trading data yet")
        return
    out = build(get or make_getter(), sm.ist_now().date(), d1)
    if out is None:
        print("Tab 11 WARNING: NSE returned nothing; old 11_results.json kept")
        return
    sm.write_json(sm.DATA / "app" / "11_results.json", out)
    n = sum(1 for s in out["stocks"].values() if s["board_meeting_date"])
    print(f"Tab 11 built: NTD={out['NTD']} nifty50_with_result_meeting={n} calendar_rows={len(out['calendar'])}")
    tab08.main()


if __name__ == "__main__":
    main()
