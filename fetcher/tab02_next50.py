#!/usr/bin/env python3
"""
Tab 02 Next 50 - Pre-Market Prep for NIFTY NEXT 50 (additive; keeps 02_premarket.json untouched).
Writes data/app/02_premarket_next50.json with separate 1-50 Stock Stack Ranks.
"""
import csv
import re
import sys
from datetime import datetime, timedelta, timezone

from calc_common import (APP, UNI, load_eq, load_index, pct, periods,
                         read_json, stored_dates, write_json)

IST = timezone(timedelta(hours=5, minutes=30))
ALIASES = {
    "NIFTY FINANCIAL SERVICES": ["NIFTY FIN SERVICE"],
    "NIFTY PRIVATE BANK": ["NIFTY PVT BANK"],
}


def load_next50():
    path = UNI / "ind_niftynext50list.csv"
    out = {}
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                sym = (r.get("Symbol") or "").strip().upper()
                if sym:
                    out[sym] = (r.get("Company Name") or sym).strip()
    return out


def norm(name):
    n = name.upper().replace("&", " AND ")
    n = re.sub(r"[^A-Z0-9 ]", " ", n)
    n = re.sub(r"\bINDEX\b", " ", n)
    return " ".join(n.split())


def rank_desc(values):
    valid = sorted((k for k, v in values.items() if v is not None), key=lambda k: (-values[k], k))
    return {k: i + 1 for i, k in enumerate(valid)}


def status(avg, monthly, mtd):
    if avg is None or monthly is None or mtd is None:
        return "NO DATA"
    if avg <= 15 and monthly > 0 and mtd > 0:
        return "Primary Long Focus"
    if avg <= 25 and mtd >= 0:
        return "Momentum Watch"
    if avg >= 36 or (monthly < 0 and mtd < 0):
        return "Avoid / Weak"
    return "Neutral / Range"


def main():
    dates = stored_dates("eq")
    p = periods(dates)
    if not p:
        print("ERROR: not enough stored sessions.")
        return 1
    nn50 = load_next50()
    if not nn50:
        print("ERROR: ind_niftynext50list.csv not found.")
        return 1

    notes = []
    eq = {k: load_eq(p[k]) for k in ("D1", "D2", "W1", "W2", "M1", "M2", "MTD_BASE") if p[k]}
    for k in ("D1", "D2", "W1", "W2", "M1", "M2", "MTD_BASE"):
        if not p[k]:
            notes.append(f"{k} date not available")

    def total(day):
        rows = eq.get(day, {})
        return sum((rows[s].get("TTL_TRD_QNTY") or 0) for s in nn50 if s in rows)

    v1, v2 = total("D1"), total("D2")
    volume = {
        "d1_total": v1,
        "d2_total": v2,
        "ratio": round(v1 / v2, 4) if v2 else None,
        "status": bool(v1 > v2) if v2 else None,
    }

    def last(day, sym):
        return (eq.get(day, {}).get(sym) or {}).get("LAST_PRICE")

    stocks = {}
    for sym, company in nn50.items():
        l1 = last("D1", sym)
        if l1 is None:
            continue
        stocks[sym] = {
            "symbol": sym,
            "company": company,
            "group": "NIFTY NEXT 50",
            "last_price": l1,
            "daily_pct": pct(l1, last("D2", sym)),
            "weekly_pct": pct(last("W1", sym), last("W2", sym)),
            "monthly_pct": pct(last("M1", sym), last("M2", sym)),
            "mtd_pct": pct(l1, last("MTD_BASE", sym)),
        }

    ranks = {
        c: rank_desc({s: v[c] for s, v in stocks.items()})
        for c in ("daily_pct", "weekly_pct", "monthly_pct", "mtd_pct")
    }
    for s, v in stocks.items():
        rs = [ranks[c].get(s) for c in ("daily_pct", "weekly_pct", "monthly_pct", "mtd_pct")]
        v["rank_daily"], v["rank_weekly"], v["rank_monthly"], v["rank_mtd"] = rs
        v["avg_rank"] = round(sum(rs) / 4, 2) if None not in rs else None
        v["status"] = status(v["avg_rank"], v["monthly_pct"], v["mtd_pct"])

    stock_rows = sorted(
        stocks.values(),
        key=lambda v: (v["avg_rank"] is None, v["avg_rank"] or 0, -(v["mtd_pct"] or -1e9), v["symbol"]),
    )

    missing = sorted(set(nn50) - set(stocks))
    if missing:
        notes.append("Nifty Next 50 symbols missing from D1 file: " + ", ".join(missing))

    groups = read_json(UNI / "index_groups.json", {})
    sector_names = groups.get("SECTORAL", [])
    idx = {k: load_index(p[k]) for k in ("D1", "D2", "W1", "W2", "M1", "M2") if p[k]}
    lookup = {norm(name): name for name in idx.get("D1", {})}
    sectors, unmatched = {}, []
    for name in sector_names:
        cands = [norm(name)] + [norm(a) for a in ALIASES.get(name.upper(), [])]
        hit = next((lookup[c] for c in cands if c in lookup), None)
        if not hit:
            unmatched.append(name)
            continue
        close = lambda day: idx.get(day, {}).get(hit)
        sectors[name] = {
            "index": name,
            "daily_pct": pct(close("D1"), close("D2")),
            "weekly_pct": pct(close("W1"), close("W2")),
            "monthly_pct": pct(close("M1"), close("M2")),
        }
    sranks = {
        c: rank_desc({s: v[c] for s, v in sectors.items()})
        for c in ("daily_pct", "weekly_pct", "monthly_pct")
    }
    for s, v in sectors.items():
        rs = [sranks[c].get(s) for c in ("daily_pct", "weekly_pct", "monthly_pct")]
        v["rank_daily"], v["rank_weekly"], v["rank_monthly"] = rs
        v["rank_sum"] = sum(rs) if None not in rs else None
    sector_rows = sorted(
        sectors.values(),
        key=lambda v: (v["rank_sum"] is None, v["rank_sum"] or 0, -(v["monthly_pct"] or -1e9), v["index"]),
    )
    for i, v in enumerate(sector_rows, 1):
        v["composite_rank"] = i if v["rank_sum"] is not None else None

    write_json(APP / "02_premarket_next50.json", {
        "generated_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
        "group": "NIFTY NEXT 50",
        "dates": p,
        "volume": volume,
        "sector_rank": sector_rows,
        "sector_unmatched": unmatched,
        "stock_rank": stock_rows,
        "notes": notes,
    })
    print(f"Tab 02 Next 50 built: D1={p['D1']} stocks={len(stock_rows)} sectors={len(sector_rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
