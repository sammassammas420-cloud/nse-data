"""Shared helpers: sector mapping (with fallback filter), calendar, bhavcopy loading.

Fallback rule (user decision): a stock with NO sectoral index goes to the best THEMATIC index,
but group / ownership / ESG / factor indices are skipped (Conglomerate, Tata Group, CPSE,
Railways PSU, ESG, Liquid, Select-5 groups ...). Next highest-weight thematic index is used.
Edit SKIP_PATTERNS below if you want to skip more or fewer indices.
"""
import csv
import json
import re
from datetime import datetime, timedelta, timezone, date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
IST = timezone(timedelta(hours=5, minutes=30))
EXCLUDE_DATES = {"2025-10-21"}  # Diwali Muhurat session (1 hour), not a normal day

SKIP_PATTERNS = [
    r"\bESG\b", r"LIQUID", r"CONGLOMERATE", r"\bGROUPS?\b", r"\bCPSE\b", r"\bPSE\b",
    r"RAILWAYS PSU", r"SELECT 5", r"MAATR",
    r"ALPHA", r"MOMENTUM", r"LOW VOLATILITY", r"QUALITY", r"DIVIDEND", r"EQUAL WEIGHT",
    r"MULTICAP",
    r"^NIFTY ?(50|100|200|500|NEXT 50|MIDCAP ?\d*|SMALLCAP ?\d*|LARGEMIDCAP ?250|TOTAL MARKET|MICROCAP ?250)$",
]
_SKIP_RE = [re.compile(p) for p in SKIP_PATTERNS]
_MEM_RE = re.compile(r"^(.*?)\s*\(([\d.]+)%\)\s*$")


def ist_now():
    return datetime.now(IST)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False, allow_nan=False)


def is_skipped(index_name):
    n = (index_name or "").upper().strip()
    return any(r.search(n) for r in _SKIP_RE)


def parse_memberships(items):
    out = []
    for s in items or []:
        m = _MEM_RE.match(str(s))
        if m:
            out.append((m.group(1).strip(), float(m.group(2))))
    return out


def apply_fallback_filter(rows):
    """Re-map rows whose index is a skipped (ownership/ESG/group) index. Idempotent."""
    changed = 0
    for r in rows:
        cur = r.get("sector_index")
        needs = r.get("status") == "UNMAPPED" or not cur or is_skipped(cur)
        if not needs:
            continue
        best = None
        for name, w in parse_memberships(r.get("all_memberships")):
            if is_skipped(name):
                continue
            if best is None or w > best[1]:
                best = (name, w)
        if best:
            r["sector_index"], r["sector_weight_pct"] = best[0], best[1]
            r["sector_group"] = "THEMATIC"
            r["status"] = "MAPPED"
            r["method"] = "highest weight (thematic, group/ESG indices skipped)"
        else:
            r["sector_index"], r["sector_weight_pct"] = None, None
            r["sector_group"] = None
            r["status"] = "UNMAPPED"
            r["method"] = "no usable index"
        changed += 1
    return changed


def load_mapping(write_back=True):
    """Return {'rows','by_sector','stock_sector','unmapped','error'}; optionally fix 01_universe.json."""
    path = DATA / "app" / "01_universe.json"
    uni = read_json(path)
    if not uni or not uni.get("rows"):
        return {"rows": [], "by_sector": {}, "stock_sector": {}, "unmapped": [],
                "error": "data/app/01_universe.json missing or empty"}
    rows = uni["rows"]
    changed = apply_fallback_filter(rows)
    uni["unmapped"] = [r["symbol"] for r in rows if r.get("status") == "UNMAPPED"]
    uni["fallback_filter"] = "group/ownership/ESG thematic indices skipped"
    if write_back and changed:
        write_json(path, uni)
    by_sector, stock_sector = {}, {}
    for r in rows:
        if r.get("status") == "UNMAPPED" or not r.get("sector_index"):
            continue
        s = r["sector_index"]
        by_sector.setdefault(s, {"group": r.get("sector_group"), "symbols": []})
        by_sector[s]["symbols"].append(r["symbol"])
        stock_sector[r["symbol"]] = s
    return {"rows": rows, "by_sector": by_sector, "stock_sector": stock_sector,
            "unmapped": uni["unmapped"], "error": None}


# ---------- calendar & bhavcopy ----------
def trading_dates():
    no_session = set(read_json(DATA / "state" / "no_session.json", []) or [])
    out = []
    for p in (DATA / "eq").glob("*/*.csv"):
        d = p.stem
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) and d not in no_session and d not in EXCLUDE_DATES:
            out.append(d)
    return sorted(set(out))


def holidays():
    return set(read_json(DATA / "state" / "holidays.json", []) or [])


def _num(v):
    if v is None:
        return None
    v = str(v).strip().replace(",", "")
    if v in ("", "-", "nan", "NaN"):
        return None
    try:
        return float(v)
    except ValueError:
        return None


_cache = {}


def load_eq(d):
    """{symbol: {'vol','deliv','deliv_per','high','low','close'}} for ISO date d."""
    if d in _cache:
        return _cache[d]
    p = DATA / "eq" / d[:4] / f"{d}.csv"
    out = {}
    if p.exists():
        with open(p, "r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
                if row.get("SERIES") and row["SERIES"] != "EQ":
                    continue
                sym = row.get("SYMBOL")
                if sym:
                    out[sym] = {"vol": _num(row.get("TTL_TRD_QNTY")), "deliv": _num(row.get("DELIV_QTY")),
                                "deliv_per": _num(row.get("DELIV_PER")), "high": _num(row.get("HIGH_PRICE")),
                                "low": _num(row.get("LOW_PRICE")), "close": _num(row.get("CLOSE_PRICE"))}
    _cache[d] = out
    return out


def get_d1_d2(dates):
    st = read_json(DATA / "state" / "status.json", {}) or {}
    d1 = st.get("D1") if st.get("D1") in dates else (dates[-1] if dates else None)
    if not d1:
        return None, None
    i = dates.index(d1)
    return d1, (dates[i - 1] if i > 0 else None)


def get_weeks(dates, d1):
    """(W1_days, W2_days, source). W1 = latest completed trading week, W2 = the one before."""
    wj = read_json(DATA / "app" / "05_weekly.json")
    if wj and wj.get("D1") == d1:
        try:
            w1, w2 = wj["weeks"]["W1"]["days"], wj["weeks"]["W2"]["days"]
            if w1 and w2:
                return sorted(w1), sorted(w2), "05_weekly.json"
        except Exception:
            pass
    d1d = date.fromisoformat(d1)
    hol = holidays()
    weeks = {}
    for s in dates:
        d = date.fromisoformat(s)
        if d <= d1d:
            weeks.setdefault(d.isocalendar()[:2], []).append(s)
    keys = sorted(weeks)
    complete = True
    for wd in range(d1d.weekday() + 1, 5):
        nxt = (d1d + timedelta(days=wd - d1d.weekday())).isoformat()
        if nxt not in hol:
            complete = False
    if not complete and keys and keys[-1] == d1d.isocalendar()[:2]:
        keys = keys[:-1]
    if len(keys) < 2:
        return None, None, "not enough weeks"
    return sorted(weeks[keys[-1]]), sorted(weeks[keys[-2]]), "computed"
