"""Shared helpers for the tab builders: read the stored NSE data and work out
trading weeks / months from it (weeks and months close on their LAST TRADING DAY)."""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
APP = DATA / "app"
STATE = DATA / "state"
UNI = DATA / "universe"
EXCLUDE_DATES = {"2025-10-21"}  # Diwali Muhurat session: one hour on a market holiday


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def num(value):
    value = (str(value) if value is not None else "").strip().replace(",", "")
    if value in ("", "-"):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def pct(new, old):
    if new is None or old is None or old == 0:
        return None
    return round((new / old - 1) * 100, 4)


def stored_dates(kind):
    folder = DATA / ("eq" if kind == "eq" else "index")
    return sorted(p.stem for p in folder.glob("*/*.csv") if p.stem not in EXCLUDE_DATES)


def _read_rows(path):
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_eq(iso):
    """{SYMBOL: {column: float}} for one stored session."""
    path = DATA / "eq" / iso[:4] / f"{iso}.csv"
    if not path.exists():
        return {}
    out = {}
    for r in _read_rows(path):
        out[r["SYMBOL"]] = {k: num(v) for k, v in r.items() if k not in ("SYMBOL", "DATE")}
    return out


def load_index(iso):
    """{INDEX NAME UPPER: closing value} for one stored session."""
    path = DATA / "index" / iso[:4] / f"{iso}.csv"
    if not path.exists():
        return {}
    return {r["INDEX_NAME"].strip().upper(): num(r["CLOSING_INDEX_VALUE"]) for r in _read_rows(path)}


def nifty50():
    """{symbol: company name} from the saved NSE Nifty 50 list."""
    path = UNI / "ind_nifty50list.csv"
    if not path.exists():
        return {}
    rows = _read_rows(path)
    out = {}
    for r in rows:
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
        if r.get("symbol"):
            out[r["symbol"]] = r.get("company name", "")
    return out


def holidays():
    return set(read_json(STATE / "holidays.json", []))


# ---- trading weeks and months ----

def week_key(d):
    y, w, _ = d.isocalendar()
    return (y, w)


def month_key(d):
    return (d.year, d.month)


def _no_trading_day_left(d1, key_fn, hol):
    x = d1 + timedelta(days=1)
    while key_fn(x) == key_fn(d1):
        if x.weekday() < 5 and x.isoformat() not in hol:
            return False
        x += timedelta(days=1)
    return True


def periods(dates):
    """dates: sorted ISO strings of stored sessions. Returns D1, D2 and the period closes."""
    if len(dates) < 2:
        return None
    hol = holidays()
    ds = [date.fromisoformat(x) for x in dates]
    d1 = ds[-1]

    def closes(key_fn):
        by_key = {}
        for d in ds:
            by_key[key_fn(d)] = d  # ascending, so the last one per key wins
        return by_key

    def pick(key_fn):
        by_key = closes(key_fn)
        keys = sorted(by_key)
        i = keys.index(key_fn(d1))
        first = i if _no_trading_day_left(d1, key_fn, hol) else i - 1
        p1 = keys[first] if first >= 0 else None
        p2 = keys[first - 1] if first - 1 >= 0 else None
        prev_of_current = keys[i - 1] if i >= 1 else None
        return by_key, p1, p2, prev_of_current

    wk, w1, w2, _ = pick(week_key)
    mo, m1, m2, m_prev = pick(month_key)
    iso = lambda x: x.isoformat() if x else None
    return {
        "D1": iso(d1), "D2": iso(ds[-2]),
        "W1": iso(wk.get(w1)), "W2": iso(wk.get(w2)),
        "M1": iso(mo.get(m1)), "M2": iso(mo.get(m2)),
        "MTD_BASE": iso(mo.get(m_prev)),
    }
