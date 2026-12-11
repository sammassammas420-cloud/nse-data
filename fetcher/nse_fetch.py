#!/usr/bin/env python3
"""
NSE EOD fetcher - build spec Phases 1-3.

- Trading calendar: weekends + NSE holiday list + weekdays that never got a bhavcopy.
- Downloads only MISSING dates: sec_bhavdata_full (equity + delivery) and ind_close_all (index closes).
- Validates every file before saving. Saves trimmed CSVs under data/.
- Writes data/state/status.json so you can see D1, D2, pending dates and problems.
"""
import csv
import io
import json
import os
import random
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE = DATA / "state"

EQ_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{:%d%m%Y}.csv"
IDX_URL = "https://nsearchives.nseindia.com/content/indices/ind_close_all_{:%d%m%Y}.csv"
N50_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv"
HOLIDAY_URL = "https://www.nseindia.com/api/holiday-master?type=trading"
HOLIDAY_PAGE = "https://www.nseindia.com/resources/exchange-communication-holidays"
HOME_URL = "https://www.nseindia.com/"

MAX_DOWNLOADS = 800          # per run; if hit, the next run continues the backfill
NO_SESSION_AFTER_DAYS = 3    # a weekday still 404 after this many days = no trading session
PUBLISH_TIME_IST = (17, 30)  # today's files are not requested before 17:30 IST
IDX_MONTHS_BACK = 4          # index closes kept for the last 4 months

REQ_EQ = ["SYMBOL", "SERIES", "DATE1", "PREV_CLOSE", "OPEN_PRICE", "HIGH_PRICE",
          "LOW_PRICE", "LAST_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY", "TURNOVER_LACS",
          "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER"]
EQ_VALUES = REQ_EQ[3:]
EQ_OUT = ["SYMBOL", "DATE"] + EQ_VALUES
PRICE_COLS = ["PREV_CLOSE", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "LAST_PRICE", "CLOSE_PRICE"]

IDX_REQ = ["index name", "index date", "open index value", "high index value",
           "low index value", "closing index value"]
IDX_OUT = ["INDEX_NAME", "DATE", "OPEN_INDEX_VALUE", "HIGH_INDEX_VALUE",
           "LOW_INDEX_VALUE", "CLOSING_INDEX_VALUE"]

LOG_PATH = STATE / "fetch_log.csv"
_log_rows = []


# ---------- small helpers ----------

def now_ist():
    return datetime.now(IST)


def log(kind, url, status, size, note=""):
    t = now_ist().strftime("%Y-%m-%d %H:%M:%S")
    _log_rows.append([t, kind, url, status, size, note])
    print(f"{t} {kind:8} {str(status):9} {size:>9} {url} {note}", flush=True)


def flush_log(keep=3000):
    old = []
    if LOG_PATH.exists():
        with LOG_PATH.open(newline="", encoding="utf-8") as f:
            old = list(csv.reader(f))[1:]
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time_ist", "kind", "url", "status", "bytes", "note"])
        w.writerows((old + _log_rows)[-keep:])


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, sort_keys=True), encoding="utf-8")


def num(value):
    value = (value or "").strip().replace(",", "")
    if value in ("", "-"):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def parse_date(text, formats):
    text = (text or "").strip()
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def save_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    tmp.replace(path)


# ---------- polite NSE session ----------

class NSE:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate",
            "Referer": HOME_URL,
            "Connection": "keep-alive",
        })
        self.blocked = False
        self._last = 0.0

    def _pause(self):
        wait = self._last + 2.0 + random.random() - time.time()
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()

    def warm_up(self):
        """Open the NSE home page once so the session gets cookies."""
        self._pause()
        try:
            r = self.s.get(HOME_URL, timeout=20)
            log("warmup", HOME_URL, r.status_code, len(r.content))
        except requests.RequestException as e:
            log("warmup", HOME_URL, "ERR", 0, type(e).__name__)

    def get(self, url, kind, referer=None):
        """Return (result, text). result = ok / missing / blocked / error."""
        headers = {"Referer": referer} if referer else None
        refreshed = False
        waits = [10, 30, 90]
        for attempt in range(4):
            self._pause()
            try:
                r = self.s.get(url, timeout=20, headers=headers)
            except requests.RequestException as e:
                log(kind, url, "ERR", 0, type(e).__name__)
                if attempt < 3:
                    time.sleep(waits[attempt])
                    continue
                return "error", ""
            code, body = r.status_code, r.content
            log(kind, url, code, len(body))
            if code == 200:
                text = body.decode("utf-8-sig", errors="replace")
                if text.strip() and not text.lstrip().startswith("<"):
                    return "ok", text
                code = 403  # an HTML or empty page is a block/error page, never data
            if code == 404:
                return "missing", ""
            if code in (401, 403):
                if not refreshed:
                    refreshed = True
                    self.warm_up()
                    continue
                self.blocked = True
                return "blocked", ""
            if code in (429, 503) and attempt == 0:
                time.sleep(300)
                continue
            if attempt < 3:
                time.sleep(waits[attempt])
                continue
            return "error", ""
        return "error", ""


# ---------- reference data ----------

def load_holidays(nse):
    path = STATE / "holidays.json"
    known = set(read_json(path, []))
    nse.warm_up()
    result, text = nse.get(HOLIDAY_URL, "holiday", referer=HOLIDAY_PAGE)
    if result == "ok":
        try:
            data = json.loads(text)
            items = data.get("CM") or next((v for v in data.values() if isinstance(v, list)), [])
            got = {d.isoformat() for d in
                   (parse_date(i.get("tradingDate"), ["%d-%b-%Y"]) for i in items) if d}
            if got:
                known |= got
                write_json(path, sorted(known))
        except (ValueError, AttributeError, TypeError):
            log("holiday", HOLIDAY_URL, "PARSE", len(text), "could not read holiday list")
    nse.blocked = False  # a blocked live API must not stop archive downloads
    return known


def symbols_from_list(text):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return set()
    head = [h.strip().lower() for h in rows[0]]
    if "symbol" not in head:
        return set()
    i = head.index("symbol")
    return {r[i].strip() for r in rows[1:] if len(r) > i and r[i].strip()}


def load_nifty50(nse):
    path = DATA / "universe" / "ind_nifty50list.csv"
    result, text = nse.get(N50_URL, "n50list")
    if result == "ok":
        symbols = symbols_from_list(text)
        if len(symbols) >= 45:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            return symbols
        log("n50list", N50_URL, "INVALID", len(text), f"{len(symbols)} symbols")
    if path.exists():
        return symbols_from_list(path.read_text(encoding="utf-8"))
    return set()


# ---------- validation (Phase 3) ----------

def validate_eq(text, day, nifty50):
    """Return (rows_to_save, error)."""
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        return None, "file is empty"
    head = [h.strip().upper() for h in rows[0]]
    missing = [h for h in REQ_EQ if h not in head]
    if missing:
        return None, "missing headers: " + ", ".join(missing)
    ix = {h: head.index(h) for h in REQ_EQ}
    seen, out, n50_valid = set(), [], set()
    eq_total = eq_bad = 0
    for raw in rows[1:]:
        if not any(c.strip() for c in raw):
            continue
        r = [c.strip() for c in raw] + [""] * (len(head) - len(raw))
        sym, series = r[ix["SYMBOL"]], r[ix["SERIES"]]
        if (sym, series) in seen:
            return None, f"duplicate row {sym} {series}"
        seen.add((sym, series))
        if parse_date(r[ix["DATE1"]], ["%d-%b-%Y"]) != day:
            return None, f"DATE1 '{r[ix['DATE1']]}' does not match file date {day}"
        if series != "EQ":
            continue
        eq_total += 1
        v = {k: num(r[ix[k]]) for k in EQ_VALUES}
        if sym in nifty50 and any(x is None for x in v.values()):
            return None, f"Nifty 50 stock {sym} has a missing value"
        vol, dq, dp = v["TTL_TRD_QNTY"], v["DELIV_QTY"], v["DELIV_PER"]
        ok = all(v[c] is not None and v[c] > 0 for c in PRICE_COLS) and vol is not None and vol >= 0
        if ok:
            o, h, l, c = v["OPEN_PRICE"], v["HIGH_PRICE"], v["LOW_PRICE"], v["CLOSE_PRICE"]
            ok = h >= l and h >= max(o, c) and l <= min(o, c)
        if ok and dq is not None and dp is not None:
            ok = 0 <= dq <= vol and 0 <= dp <= 100
        if not ok:
            eq_bad += 1
            continue
        if sym in nifty50:
            n50_valid.add(sym)
        out.append([sym, day.isoformat()] + ["" if r[ix[k]] == "-" else r[ix[k]] for k in EQ_VALUES])
    if eq_total == 0:
        return None, "no EQ rows"
    if eq_bad / eq_total > 0.15:
        return None, f"{eq_bad} of {eq_total} EQ rows failed checks (more than 15%)"
    if len(n50_valid) < 45:
        return None, f"only {len(n50_valid)} Nifty 50 stocks valid (need 45)"
    return out, None


def validate_idx(text, day):
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        return None, "file is empty"
    head = [h.strip().lower() for h in rows[0]]
    missing = [h for h in IDX_REQ if h not in head]
    if missing:
        return None, "missing headers: " + ", ".join(missing)
    ix = [head.index(h) for h in IDX_REQ]
    out, nifty_ok = [], False
    for raw in rows[1:]:
        r = [c.strip() for c in raw] + [""] * (len(head) - len(raw))
        name = r[ix[0]]
        if not name:
            continue
        d = parse_date(r[ix[1]], ["%d-%m-%Y", "%d-%b-%Y", "%d/%m/%Y", "%Y-%m-%d"])
        if d is not None and d != day:
            return None, f"Index Date '{r[ix[1]]}' does not match file date {day}"
        values = ["" if r[i] == "-" else r[i] for i in ix[2:]]
        close = num(values[3])
        if name.upper() == "NIFTY 50" and close and close > 0:
            nifty_ok = True
        out.append([name, day.isoformat()] + values)
    if not nifty_ok:
        return None, "NIFTY 50 close missing"
    return out, None


# ---------- main run ----------

def main():
    now = now_ist()
    today = now.date()
    eq_start = parse_date(os.environ.get("START_DATE", ""), ["%Y-%m-%d"]) or date(today.year - 1, 1, 1)
    y, m = divmod(today.year * 12 + today.month - 1 - IDX_MONTHS_BACK, 12)
    idx_start = date(y, m + 1, 1)

    nse = NSE()
    holidays = load_holidays(nse)
    nifty50 = load_nifty50(nse)
    if len(nifty50) < 45:
        print("ERROR: Nifty 50 constituent list not available - stopping.")
        flush_log()
        return 1

    no_session = set(read_json(STATE / "no_session.json", []))
    rejected = read_json(STATE / "rejected.json", {})

    # Candidate trading days, newest first (recent data matters most)
    d = today if (now.hour, now.minute) >= PUBLISH_TIME_IST else today - timedelta(days=1)
    first = min(eq_start, idx_start)
    days = []
    while d >= first:
        iso = d.isoformat()
        if d.weekday() < 5 and iso not in holidays and iso not in no_session:
            days.append(d)
        d -= timedelta(days=1)

    downloads, saved, pending = 0, [], []
    for d in days:
        iso, age = d.isoformat(), (today - d).days
        for kind in ("eq", "idx"):
            if nse.blocked or downloads >= MAX_DOWNLOADS:
                break
            if (kind == "eq" and d < eq_start) or (kind == "idx" and d < idx_start):
                continue
            path = DATA / ("eq" if kind == "eq" else "index") / f"{d:%Y}" / f"{iso}.csv"
            key = f"{kind}:{iso}"
            if path.exists() or (key in rejected and age > NO_SESSION_AFTER_DAYS):
                continue
            url = (EQ_URL if kind == "eq" else IDX_URL).format(d)
            result, text = nse.get(url, kind)
            downloads += 1
            if result == "ok":
                if kind == "eq":
                    rows, err = validate_eq(text, d, nifty50)
                    header = EQ_OUT
                else:
                    rows, err = validate_idx(text, d)
                    header = IDX_OUT
                if err:
                    rejected[key] = err
                    log(kind, url, "REJECTED", len(text), err)
                else:
                    save_csv(path, header, rows)
                    rejected.pop(key, None)
                    saved.append(key)
            elif result == "missing":
                if age < NO_SESSION_AFTER_DAYS:
                    pending.append(key)       # not published yet - next run tries again
                elif kind == "eq":
                    no_session.add(iso)       # weekday with no bhavcopy = no session
                else:
                    rejected[key] = "404: file not on NSE"
                if kind == "eq":
                    break
            else:
                pending.append(key)

    eq_dates = sorted(p.stem for p in (DATA / "eq").glob("*/*.csv"))
    idx_dates = sorted(p.stem for p in (DATA / "index").glob("*/*.csv"))
    status = {
        "last_run_ist": now.strftime("%Y-%m-%d %H:%M"),
        "D1": eq_dates[-1] if eq_dates else None,
        "D2": eq_dates[-2] if len(eq_dates) > 1 else None,
        "eq_first_date": eq_dates[0] if eq_dates else None,
        "eq_days_stored": len(eq_dates),
        "index_days_stored": len(idx_dates),
        "downloads_this_run": downloads,
        "saved_this_run": len(saved),
        "pending": pending,
        "rejected": rejected,
        "holidays_known": len(holidays),
        "blocked_by_nse": nse.blocked,
        "backfill_complete": downloads < MAX_DOWNLOADS and not nse.blocked,
    }
    write_json(STATE / "status.json", status)
    write_json(STATE / "no_session.json", sorted(no_session))
    write_json(STATE / "rejected.json", rejected)
    flush_log()
    print(json.dumps({k: status[k] for k in ("D1", "D2", "eq_days_stored", "index_days_stored",
                                             "downloads_this_run", "blocked_by_nse")}, indent=1))
    if nse.blocked:
        print("NSE blocked this run. Use the manual upload fallback or run from a home PC.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
