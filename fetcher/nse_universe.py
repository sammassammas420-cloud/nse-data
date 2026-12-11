#!/usr/bin/env python3
"""
Universe & sector mapping - build spec Phase 4 (tab 01).

- Reads NSE's list of indices and finds the official SECTORAL and THEMATIC ones.
- For every sectoral index, reads its constituents and free-float market cap (FFMC)
  and computes each stock's weight = stock FFMC / index total FFMC.
- Each Nifty 50 stock goes to the SECTORAL index where its weight is highest.
  Only if it is in no sectoral index, the THEMATIC index with the highest weight is used.
  No index at all -> UNMAPPED.
- The mapping stays locked until index constituents (or Nifty 50 members) change.
- Writes data/app/01_universe.json for the app.
"""
import csv
import hashlib
import json
import sys
from urllib.parse import quote

import requests

from nse_fetch import DATA, NSE, STATE, flush_log, log, now_ist, read_json, write_json

ALL_INDICES_URL = "https://www.nseindia.com/api/allIndices"
INDEX_URL = "https://www.nseindia.com/api/equity-stockIndices?index={}"
REFERER = "https://www.nseindia.com/market-data/live-equity-market"
UNI = DATA / "universe"
APP = DATA / "app"
FFMC_KEYS = ("ffmc", "freeFloatMarketCap", "ffMktCap")
# NSE lists these two as sectoral indices, but its allIndices feed files them under "derivatives"
ALSO_SECTORAL = ["NIFTY BANK", "NIFTY FINANCIAL SERVICES"]
WARM_PAGES = ["https://www.nseindia.com/", REFERER]
DEBUG = {"samples": []}


def warm(nse):
    """Visit the home page and the live-market page so the session holds all cookies."""
    for url in WARM_PAGES:
        nse._pause()
        try:
            r = nse.s.get(url, timeout=20)
            log("warmup", url, r.status_code, len(r.content))
        except requests.RequestException as e:
            log("warmup", url, "ERR", 0, type(e).__name__)


def get_json(nse, url, kind):
    result, text = nse.get(url, kind, referer=REFERER)
    if result != "ok":
        return None, result, text
    try:
        return json.loads(text), result, text
    except ValueError:
        log(kind, url, "PARSE", len(text), "not JSON")
        return None, "not JSON", text


def note_debug(url, result, text):
    if len(DEBUG["samples"]) < 3:
        DEBUG["samples"].append({"url": url, "result": result, "bytes": len(text or ""),
                                 "start": (text or "")[:800]})


def index_groups(nse):
    data, result, text = get_json(nse, ALL_INDICES_URL, "allidx")
    groups = {"SECTORAL": [], "THEMATIC": []}
    items = data.get("data", []) if isinstance(data, dict) else []
    if not items:
        note_debug(ALL_INDICES_URL, result, text)
        return groups
    for item in items:
        key = str(item.get("key", "")).upper()
        name = str(item.get("index", "")).strip()
        if not name:
            continue
        if "SECTORAL" in key or name.upper() in ALSO_SECTORAL:
            groups["SECTORAL"].append(name)
        elif "THEMATIC" in key:
            groups["THEMATIC"].append(name)
    for name in ALSO_SECTORAL:
        if name not in [g.upper() for g in groups["SECTORAL"]]:
            groups["SECTORAL"].insert(0, name)
    return groups


def members(nse, index_name):
    """Return {symbol: ffmc or None} for one index."""
    url = INDEX_URL.format(quote(index_name.upper(), safe=""))
    items = []
    for attempt in range(2):
        data, result, text = get_json(nse, url, "index")
        items = data.get("data") if isinstance(data, dict) else None
        if items:
            break
        note_debug(url, result, text)
        if attempt == 0 and not nse.blocked:
            warm(nse)
    out = {}
    for item in items or []:
        sym = str(item.get("symbol", "")).strip()
        if not sym or sym.upper() == index_name.upper() or item.get("priority") == 1:
            continue
        ffmc = None
        for k in FFMC_KEYS:
            try:
                if item.get(k) not in (None, "", "-"):
                    ffmc = float(item[k])
                    break
            except (TypeError, ValueError):
                pass
        out[sym] = ffmc
    return out


def weights(member_map):
    """Weight % of each stock; None for all if any FFMC is missing."""
    values = list(member_map.values())
    if not values or any(v is None or v <= 0 for v in values):
        return {s: None for s in member_map}
    total = sum(values)
    return {s: round(v / total * 100, 4) for s, v in member_map.items()}


def save_debug(nse):
    DEBUG["cookies"] = sorted(nse.s.cookies.keys())
    DEBUG["time_ist"] = now_ist().strftime("%Y-%m-%d %H:%M")
    write_json(STATE / "universe_debug.json", DEBUG)


def read_nifty50():
    path = UNI / "ind_nifty50list.csv"
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    head = [h.strip().lower() for h in rows[0]]
    i_sym, i_co, i_ind = head.index("symbol"), head.index("company name"), head.index("industry")
    return {r[i_sym].strip(): (r[i_co].strip(), r[i_ind].strip())
            for r in rows[1:] if len(r) > i_sym and r[i_sym].strip()}


def choose(candidates):
    """candidates: list of (group, index, weight, size). Returns (best, method)."""
    for group in ("SECTORAL", "THEMATIC"):
        c = [x for x in candidates if x[0] == group]
        if not c:
            continue
        if all(x[2] is not None for x in c):
            return max(c, key=lambda x: (x[2], -x[3])), "highest weight"
        return min(c, key=lambda x: (x[3], x[1])), "weight unavailable: smallest index"
    return None, "UNMAPPED"


def main():
    now = now_ist().strftime("%Y-%m-%d %H:%M")
    n50 = read_nifty50()
    if len(n50) < 45:
        print("ERROR: data/universe/ind_nifty50list.csv missing - run NSE EOD fetch first.")
        return 1

    nse = NSE()
    warm(nse)
    groups = index_groups(nse)
    if len(groups["SECTORAL"]) <= len(ALSO_SECTORAL):
        print("ERROR: could not read NSE's index list.")
        save_debug(nse)
        flush_log()
        return 1

    n50_weight = weights(members(nse, "NIFTY 50"))
    table, memb, failed = [], {}, []

    def add_index(group, name):
        m = members(nse, name)
        if not m:
            failed.append(name)
            return
        w = weights(m)
        for sym, ffmc in m.items():
            table.append([group, name, sym, "" if ffmc is None else ffmc, "" if w[sym] is None else w[sym]])
            memb.setdefault(sym, []).append((group, name, w[sym], len(m)))

    for i, name in enumerate(groups["SECTORAL"]):
        if nse.blocked or (i >= 3 and len(failed) == i):
            break  # blocked, or the first 3 indices all came back empty: NSE is refusing this API
        add_index("SECTORAL", name)
    sectoral_done = len(failed) < len(groups["SECTORAL"]) and not (len(failed) >= 3 and not memb)
    no_sector = [s for s in n50 if not any(x[0] == "SECTORAL" for x in memb.get(s, []))]
    if no_sector and sectoral_done:
        for name in groups["THEMATIC"]:
            if nse.blocked:
                break
            add_index("THEMATIC", name)

    # Mapping lock: recompute only when constituents change
    signature = hashlib.sha1(json.dumps(
        [sorted(n50)] + sorted([g, n, s] for g, n, s, *_ in table)).encode()).hexdigest()
    prev = read_json(UNI / "sector_map.json", {})
    sector_failed = [n for n in failed if n in groups["SECTORAL"]]
    unsure = bool(sector_failed) or nse.blocked  # incomplete data must not change the mapping
    incomplete = nse.blocked or not memb or len(sector_failed) * 2 > len(groups["SECTORAL"])
    if incomplete:
        save_debug(nse)
        if prev.get("map"):
            print("Too many indices failed - keeping the last good mapping unchanged.")
            flush_log()
            return 1
    keep = bool(prev.get("map")) and (prev.get("signature") == signature or unsure)
    mapping = dict(prev["map"]) if keep else {}
    locked_since = prev.get("locked_since", now) if keep else now
    for sym in n50:
        if sym in mapping and keep:
            continue
        best, method = choose(memb.get(sym, []))
        if best:
            mapping[sym] = {"index": best[1], "group": best[0], "method": method}
        else:
            mapping.pop(sym, None)
    mapping = {s: v for s, v in mapping.items() if s in n50}

    rows, unmapped = [], []
    for sym, (company, industry) in sorted(n50.items()):
        m = mapping.get(sym)
        mine = sorted(memb.get(sym, []), key=lambda x: -(x[2] or 0))
        sector_w = next((x[2] for x in mine if m and x[1] == m["index"]), None)
        if not m:
            unmapped.append(sym)
        rows.append({
            "symbol": sym,
            "company": company,
            "industry": industry,
            "nifty50_weight_pct": n50_weight.get(sym),
            "sector_index": m["index"] if m else None,
            "sector_group": m["group"] if m else None,
            "sector_weight_pct": sector_w,
            "method": m["method"] if m else "UNMAPPED",
            "status": "MAPPED" if m else "UNMAPPED",
            "all_memberships": [f"{x[1]} ({x[2]:.2f}%)" if x[2] is not None else x[1] for x in mine],
        })

    UNI.mkdir(parents=True, exist_ok=True)
    with (UNI / "index_members.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["GROUP", "INDEX_NAME", "SYMBOL", "FFMC", "WEIGHT_PCT"])
        w.writerows(sorted(table))
    write_json(UNI / "index_groups.json", groups)
    write_json(UNI / "sector_map.json", {"signature": prev.get("signature") if unsure else signature,
                                         "locked_since": locked_since, "map": mapping})
    write_json(APP / "01_universe.json", {
        "generated_ist": now,
        "mapping_locked_since": locked_since,
        "nifty50_count": len(n50),
        "unmapped": unmapped,
        "failed_indices": failed,
        "blocked_by_nse": nse.blocked,
        "complete": not incomplete,
        "rows": rows,
    })
    flush_log()
    print(f"Mapped {len(n50) - len(unmapped)}/{len(n50)}; unmapped: {unmapped}; failed indices: {failed}")
    if incomplete:
        print("NSE did not return index constituents - see data/state/universe_debug.json")
    return 1 if incomplete else 0


if __name__ == "__main__":
    sys.exit(main())
