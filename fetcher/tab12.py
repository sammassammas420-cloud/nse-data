#!/usr/bin/env python3
"""
Tab 12 - Option scanner, multi-timeframe breakouts (build spec Phase 12).

Universe : Nifty 50 + Nifty Next 50 + Nifty Midcap 50 constituent lists (150 stocks).
Periods  : previous COMPLETED calendar month / quarter / half-year / year (relative to D1).
Per stock and period: max volume, max delivery, period High, period Low.
Volume BO   = "BO" if D1 volume   > period max volume   ("0" if not, "NO DATA" if unknown)
Delivery BO = "BO" if D1 delivery > period max delivery
Final Monthly Option List = Monthly Volume BO AND Monthly Delivery BO.
For those stocks: direction, nearest expiry, strike gap (from NSE's F&O bhavcopy), Strike Value = gap x 5,
Final Target Strike = CEILING (HIGH) / FLOOR (LOW) of Monthly High + Strike Value / Monthly Low - Strike Value,
rounded to a multiple of Strike Value.
Writes data/app/12_options.json
"""
import csv
import io
import json
import math
import sys
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from calc_common import APP, DATA, STATE, UNI, holidays, num, read_json, stored_dates, write_json

IST = timezone(timedelta(hours=5, minutes=30))
TFS = ["monthly", "quarterly", "half_yearly", "yearly"]
TF_NAMES = {"monthly": "Monthly Only", "quarterly": "Quarterly Only",
            "half_yearly": "Half-Yearly Only", "yearly": "Yearly Only"}
# (group name, file). The Nifty 50 file is refreshed daily by nse_fetch.py; the other two are downloaded here.
UNIVERSE_FILES = [("NIFTY 50", "ind_nifty50list.csv"),
                  ("NIFTY NEXT 50", "ind_niftynext50list.csv"),
                  ("NIFTY MIDCAP 50", "ind_niftymidcap50list.csv")]
LISTS = {
    "ind_niftynext50list.csv": "https://nsearchives.nseindia.com/content/indices/ind_niftynext50list.csv",
    "ind_niftymidcap50list.csv": "https://nsearchives.nseindia.com/content/indices/ind_niftymidcap50list.csv",
}
FO_URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{:%Y%m%d}_F_0000.csv.zip"
INDEX_UNDERLYINGS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}


# ---------- universe (150 stocks) ----------

def symbols_of(path):
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    head = [h.strip().lower() for h in rows[0]]
    if "symbol" not in head:
        return []
    i = head.index("symbol")
    return [r[i].strip() for r in rows[1:] if len(r) > i and r[i].strip()]


def ensure_lists():
    """Download the two constituent lists when missing or older than 7 days."""
    meta_path = STATE / "lists_updated.json"
    meta = read_json(meta_path, {})
    today = datetime.now(IST).date()
    need = [n for n in LISTS if not (UNI / n).exists()
            or (today - date.fromisoformat(meta.get(n, "2000-01-01"))).days > 7]
    if not need:
        return
    from nse_fetch import NSE  # network only when a list is due
    nse = NSE()
    nse.warm_up()
    for name in need:
        result, text = nse.get(LISTS[name], "list")
        syms = [r[2].strip() for r in csv.reader(io.StringIO(text))][1:] if result == "ok" else []
        if len(syms) >= 40:
            (UNI / name).write_text(text, encoding="utf-8")
            meta[name] = today.isoformat()
        else:
            print(f"WARNING: could not refresh {name} ({result}); using the saved copy if any.")
    write_json(meta_path, meta)


def universe():
    """{symbol: group}, de-duplicated; a stock in two lists keeps the first group."""
    out = {}
    for group, name in UNIVERSE_FILES:
        p = UNI / name
        if p.exists():
            for sym in symbols_of(p):
                out.setdefault(sym, group)
    return out


# ---------- completed periods ----------

def last_day(y, m):
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return nxt - timedelta(days=1)


def completed_periods(d1):
    y, m = d1.year, d1.month
    pm_y, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    q = (m - 1) // 3
    pq_y, pq = (y, q - 1) if q > 0 else (y - 1, 3)
    ph_y, ph = (y, 0) if m > 6 else (y - 1, 1)
    return {
        "monthly": (date(pm_y, pm, 1), last_day(pm_y, pm), f"{pm_y}-{pm:02d}"),
        "quarterly": (date(pq_y, pq * 3 + 1, 1), last_day(pq_y, pq * 3 + 3), f"{pq_y}-Q{pq + 1}"),
        "half_yearly": (date(ph_y, ph * 6 + 1, 1), last_day(ph_y, ph * 6 + 6), f"{ph_y}-H{ph + 1}"),
        "yearly": (date(y - 1, 1, 1), date(y - 1, 12, 31), str(y - 1)),
    }


def read_rows(iso, wanted):
    """{symbol: (volume, delivery, high, low, close)} for the wanted symbols of one stored session."""
    path = DATA / "eq" / iso[:4] / f"{iso}.csv"
    out = {}
    if not path.exists():
        return out
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["SYMBOL"] in wanted:
                out[r["SYMBOL"]] = (num(r["TTL_TRD_QNTY"]), num(r["DELIV_QTY"]), num(r["HIGH_PRICE"]),
                                    num(r["LOW_PRICE"]), num(r["CLOSE_PRICE"]))
    return out


def scan(dates, wanted, periods):
    stats = {tf: {} for tf in periods}
    period_days = {tf: 0 for tf in periods}
    for iso in dates:
        d = date.fromisoformat(iso)
        tfs = [tf for tf, (s, e, _) in periods.items() if s <= d <= e]
        if not tfs:
            continue
        for tf in tfs:
            period_days[tf] += 1
        for sym, (v, q, h, l, _c) in read_rows(iso, wanted).items():
            for tf in tfs:
                s = stats[tf].setdefault(sym, {"vol_max": None, "deliv_max": None, "high": None,
                                               "low": None, "days": 0})
                s["days"] += 1
                if v is not None and (s["vol_max"] is None or v > s["vol_max"]):
                    s["vol_max"] = v
                if q is not None and (s["deliv_max"] is None or q > s["deliv_max"]):
                    s["deliv_max"] = q
                if h is not None and (s["high"] is None or h > s["high"]):
                    s["high"] = h
                if l is not None and (s["low"] is None or l < s["low"]):
                    s["low"] = l
    return stats, period_days


def bo(today, period_max):
    if today is None or period_max is None:
        return "NO DATA"
    return "BO" if today > period_max else "0"


def summary(flags):
    hit = [tf for tf in TFS if flags[tf] == "BO"]
    if len(hit) >= 2:
        return "Multi-Timeframe BO"
    return TF_NAMES[hit[0]] if hit else "None"


def direction(d1_high, d1_low, d1_close, m_high, m_low):
    up, down = d1_high > m_high, d1_low < m_low
    if up and not down:
        return "HIGH"
    if down and not up:
        return "LOW"
    return "HIGH" if d1_close >= (m_high + m_low) / 2 else "LOW"  # both or neither: midpoint rule


# ---------- F&O strikes ----------

def parse_date(text):
    text = (text or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def parse_fo(raw_zip, wanted):
    """{symbol: {expiry date: sorted strikes}} for stock options of the wanted symbols."""
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        text = z.read(name).decode("utf-8-sig", errors="replace")
    rdr = csv.reader(io.StringIO(text))
    head = [h.strip().upper() for h in next(rdr)]
    col = {h: i for i, h in enumerate(head)}
    need = ["TCKRSYMB", "XPRYDT", "STRKPRIC", "OPTNTP"]
    if any(n not in col for n in need):
        raise ValueError("F&O file columns not recognised: " + ", ".join(head[:12]))
    out = {}
    for r in rdr:
        if len(r) <= max(col[n] for n in need):
            continue
        sym = r[col["TCKRSYMB"]].strip()
        if sym not in wanted or sym in INDEX_UNDERLYINGS or r[col["OPTNTP"]].strip() not in ("CE", "PE"):
            continue
        if "FININSTRMTP" in col and r[col["FININSTRMTP"]].strip() not in ("STO", ""):
            continue
        exp, strike = parse_date(r[col["XPRYDT"]]), num(r[col["STRKPRIC"]])
        if exp and strike is not None:
            out.setdefault(sym, {}).setdefault(exp, set()).add(strike)
    return {s: {e: sorted(k) for e, k in d.items()} for s, d in out.items()}


def download_fo(d1, wanted):
    """Returns ({symbol: {expiry: strikes}} or None, note)."""
    from nse_fetch import NSE
    nse = NSE()
    nse.warm_up()
    url = FO_URL.format(d1)
    for attempt in range(2):
        nse._pause()
        try:
            r = nse.s.get(url, timeout=90)
        except Exception as e:  # network error
            return None, f"F&O bhavcopy download failed: {type(e).__name__}"
        print(f"fo-bhav {r.status_code} {len(r.content)} bytes {url}", flush=True)
        if r.status_code == 200 and r.content[:2] == b"PK":
            try:
                return parse_fo(r.content, wanted), "F&O bhavcopy of " + d1.isoformat()
            except (ValueError, StopIteration, zipfile.BadZipFile) as e:
                return None, f"F&O bhavcopy could not be read: {e}"
        if r.status_code in (401, 403) and attempt == 0:
            nse.warm_up()
            continue
        if r.status_code == 404:
            return None, "F&O bhavcopy for D1 is not published yet"
        break
    return None, "F&O bhavcopy not available (NSE refused or sent a non-zip file)"


def next_trading_day(d1):
    hol = holidays()
    x = d1 + timedelta(days=1)
    while x.weekday() >= 5 or x.isoformat() in hol:
        x += timedelta(days=1)
    return x


def strike_engine(by_expiry, ntd, price, side, m_high, m_low):
    expiries = sorted(e for e in by_expiry if e >= ntd)
    if not expiries:
        return {"status": "Calculation Pending: no non-expired expiry"}
    exp = expiries[0]
    strikes = by_expiry[exp]
    if len(strikes) < 3:
        return {"status": "Calculation Pending: too few strikes", "expiry": exp.isoformat()}
    atm_i = min(range(len(strikes)), key=lambda i: (abs(strikes[i] - price), strikes[i]))
    window = strikes[max(0, atm_i - 5): atm_i + 6]
    gaps = Counter(round(b - a, 6) for a, b in zip(window, window[1:]))
    top = max(gaps.values())
    gap = min(g for g, c in gaps.items() if c == top)  # most common gap; smaller one on a tie
    value = round(gap * 5, 6)
    if side == "HIGH":
        calc = m_high + value
        target = math.ceil(calc / value - 1e-9) * value
    else:
        calc = m_low - value
        target = math.floor(calc / value + 1e-9) * value
    return {"status": "OK", "expiry": exp.isoformat(), "atm_strike": strikes[atm_i], "strike_gap": gap,
            "strike_value": value, "calculated_value": round(calc, 2), "target_strike": round(target, 2)}


# ---------- main ----------

def main():
    ensure_lists()
    groups = universe()
    wanted = set(groups)
    dates = stored_dates("eq")
    if len(dates) < 2 or len(wanted) < 100:
        print(f"ERROR: need stored sessions and the three index lists (universe={len(wanted)}).")
        return 1
    d1_iso = dates[-1]
    d1 = date.fromisoformat(d1_iso)
    periods = completed_periods(d1)
    stats, period_days = scan(dates, wanted, periods)
    today_rows = read_rows(d1_iso, wanted)

    rows, final = [], []
    for sym, group in groups.items():
        t = today_rows.get(sym)
        row = {"symbol": sym, "group": group}
        if not t:
            row["note"] = "not in D1 file"
        else:
            v, q, h, l, c = t
            row.update({"d1_volume": v, "d1_deliv": q, "d1_high": h, "d1_low": l, "d1_close": c})
        vflags, dflags = {}, {}
        for tf in TFS:
            s = stats[tf].get(sym)
            vflags[tf] = bo(t[0] if t else None, s["vol_max"] if s else None)
            dflags[tf] = bo(t[1] if t else None, s["deliv_max"] if s else None)
            row[tf] = {"vol_max": s["vol_max"] if s else None, "deliv_max": s["deliv_max"] if s else None,
                       "high": s["high"] if s else None, "low": s["low"] if s else None,
                       "vol_bo": vflags[tf], "deliv_bo": dflags[tf],
                       "partial": bool(s and s["days"] < period_days[tf])}
        row["vol_summary"], row["deliv_summary"] = summary(vflags), summary(dflags)
        rows.append(row)
        m = row["monthly"]
        if t and vflags["monthly"] == "BO" and dflags["monthly"] == "BO" and m["high"] and m["low"]:
            final.append({"symbol": sym, "group": group, "period": periods["monthly"][2],
                          "direction": direction(t[2], t[3], t[4], m["high"], m["low"]),
                          "monthly_high": m["high"], "monthly_low": m["low"], "d1_close": t[4]})

    fo_note = "No stock qualified for the Final Monthly Option List"
    if final:
        fo, fo_note = download_fo(d1, {f["symbol"] for f in final})
        ntd = next_trading_day(d1)
        for f in final:
            if fo is None:
                f["status"] = "Calculation Pending: " + fo_note
            elif f["symbol"] not in fo:
                f["status"] = "Calculation Pending: not in F&O"
            else:
                f.update(strike_engine(fo[f["symbol"]], ntd, f["d1_close"], f["direction"],
                                       f["monthly_high"], f["monthly_low"]))
    seen, unique = set(), []
    for f in final:  # de-duplicate by (symbol, monthly period, direction)
        key = (f["symbol"], f["period"], f["direction"])
        if key not in seen:
            seen.add(key)
            unique.append(f)

    write_json(APP / "12_options.json", {
        "generated_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
        "D1": d1_iso,
        "universe_count": len(wanted),
        "groups": dict(Counter(groups.values())),
        "periods": {tf: {"label": periods[tf][2], "start": periods[tf][0].isoformat(),
                         "end": periods[tf][1].isoformat(), "trading_days": period_days[tf]} for tf in TFS},
        "fo_note": fo_note,
        "final_list": unique,
        "rows": rows,
    })
    print(f"Tab 12 built: D1={d1_iso} universe={len(wanted)} final list={len(unique)} ({fo_note})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
