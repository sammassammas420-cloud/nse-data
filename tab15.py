"""Tab 15 - 3G Structural Alignment and Pre-Open Opening Engine (HPFAS Stage 3).
Writes data/app/15_alignment.json. Analysis flags only - it never touches the Final Action List's 7 conditions.
Evening run (build_all): D1 context only. Morning run (after tab06 at ~09:11 IST): adds pre-open based fields.
The live parts (live price, live A/D, 5-minute candle confirmation, MIC levels) are finished inside the app.
Thresholds the framework text leaves open are in CONFIG."""
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm
import tab14  # load_full(): PREV_CLOSE / HIGH / LOW / CLOSE / DELIV_QTY per symbol

CONFIG = {"nifty_index": "NIFTY 50", "ad_bull": 1.5, "ad_bear": 0.67, "touch_pct": 0.2, "at_level_pct": 0.2,
          "top_n": 10, "sector_top": 3, "sector_bottom": 3, "deliv_strong": 1.0, "deliv_weak": 0.8}
GROUPS = {"FINANCIAL SERVICES": [r"BANK", r"FINANCIAL"], "IT": [r"^NIFTY IT$"], "ENERGY": [r"OIL & GAS", r"ENERGY", r"POWER"]}
STATE_A, STATE_B, STATE_C = "STATE A: BULLISH / TRENDING UP", "STATE B: BEARISH / TRENDING DOWN", "STATE C: RANGE-BOUND / SIDEWAYS"
BIAS = {STATE_A: {"buy": True, "sell": False, "strategies": ["BREAK-OUT BUY", "BREAK-INSIDE BUY"]},
        STATE_B: {"buy": False, "sell": True, "strategies": ["BREAK-OUT SELL", "BREAK-INSIDE SELL"]},
        STATE_C: {"buy": True, "sell": True, "strategies": ["BREAK-INSIDE BUY", "BREAK-INSIDE SELL"]}}
SEQ_HIGH = "Expect RESISTANCE FIRST -> Dip to Support -> Buy Confirmation at Support"
SEQ_LOW = "Expect SUPPORT FIRST -> Bounce to Resistance -> Sell Confirmation at Resistance"


def r2(x):
    return None if x is None else round(x, 2)


def parse_date(s, fallback=None):
    for f in ("%d-%m-%Y", "%d-%b-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime((s or "").strip(), f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    m = re.search(r"(\d{2})(\d{2})(\d{4})", fallback or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def load_index_rows(index_name, d1):
    """{date: (open, high, low, close)} for one index from the ind_close_all files found under data/."""
    out, files = {}, 0
    for p in sm.DATA.rglob("*.csv"):
        if "ind_close" not in p.name.lower():
            continue
        files += 1
        try:
            with open(p, "r", encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    r = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
                    if (r.get("index name") or "").upper() != index_name:
                        continue
                    d = parse_date(r.get("index date"), p.name)
                    vals = tuple(sm._num(r.get(k)) for k in ("open index value", "high index value", "low index value", "closing index value"))
                    if d and d <= d1 and vals[3] is not None:
                        out[d] = vals
        except Exception:
            continue
    return out, files


def classify_level1(opening, live, pdh, pdl, pwh, pwl, ad):
    """Exact HPFAS rule. A: open > PDH OR (live > PDH AND A/D > 1.5). B: open < PDL OR (live < PDL AND A/D < 0.67).
    C: PDL <= open <= PDH AND open inside weekly high/low."""
    if pdh is None or pdl is None or opening is None:
        return None, "waiting for opening price"
    a = opening > pdh or (live is not None and live > pdh and ad is not None and ad > CONFIG["ad_bull"])
    b = opening < pdl or (live is not None and live < pdl and ad is not None and ad < CONFIG["ad_bear"])
    c = pdl <= opening <= pdh and pwh is not None and pwl is not None and pwl <= opening <= pwh
    if a and b:
        return None, "conflicting triggers (A and B)"
    if a:
        return STATE_A, "opening above PDH" if opening > pdh else "live above PDH with A/D > 1.5"
    if b:
        return STATE_B, "opening below PDL" if opening < pdl else "live below PDL with A/D < 0.67"
    if c:
        return STATE_C, "opening inside PDL-PDH and inside weekly range"
    return None, "opening inside PDL-PDH but outside weekly range (unclassified)"


def main():
    dates = sm.trading_dates()
    d1, d2 = sm.get_d1_d2(dates)
    out = {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "D1": d1, "config": CONFIG, "error": None, "diagnostics": {}}
    path = sm.DATA / "app" / "15_alignment.json"
    if not d1:
        out["error"] = "no bhavcopy stored"; sm.write_json(path, out); print("Tab 15 WARNING:", out["error"]); return
    m = sm.load_mapping(write_back=False)
    srow = {r["symbol"]: r for r in m["rows"]}
    pre = sm.read_json(sm.DATA / "app" / "06_preopen.json") or {}
    pre_rows = {r["symbol"]: r for r in pre.get("nifty50", [])}
    out["pre_open_available"] = bool(pre_rows)
    out["pre_open_timestamp"] = pre.get("api_timestamp") or pre.get("generated_ist")
    out["basis"] = "PRE-OPEN" if pre_rows else "D1 CLOSE"
    e1 = tab14.load_full(d1)
    w = (sm.read_json(sm.DATA / "app" / "05_weekly.json") or {}).get("weeks", {})
    w1, w2 = (w.get("W1") or {}).get("days") or [], (w.get("W2") or {}).get("days") or []
    wk1, wk2 = [tab14.load_full(d) for d in w1], [tab14.load_full(d) for d in w2]

    # ---- Level 1: Nifty 50 ----
    idx, nfiles = load_index_rows(CONFIG["nifty_index"], d1)
    out["diagnostics"] = {"index_files_found": nfiles, "nifty_days": len(idx), "weeks_known": bool(w1 and w2)}
    drow = idx.get(d1)
    wr = [idx[d] for d in w1 if d in idx]
    pdh, pdl = (drow[1], drow[2]) if drow else (None, None)
    pwh = max((x[1] for x in wr if x[1] is not None), default=None)
    pwl = min((x[2] for x in wr if x[2] is not None), default=None)
    if not drow or pdh is None:
        out["error"] = "Nifty 50 index data (ind_close_all) for D1 not found under data/ - see diagnostics"
    n_close = drow[3] if drow else None
    wsum = sum((srow[s].get("nifty50_weight_pct") or 0) for s in pre_rows if s in srow)
    implied = None
    if pre_rows and n_close and wsum:
        wp = sum((srow[s].get("nifty50_weight_pct") or 0) * (pre_rows[s].get("pct") or 0) for s in pre_rows if s in srow) / wsum
        implied = n_close * (1 + wp / 100)
    adv = sum(1 for r in pre_rows.values() if (r.get("pct") or 0) > 0)
    dec = sum(1 for r in pre_rows.values() if (r.get("pct") or 0) < 0)
    ad = None if not pre_rows else (999.0 if dec == 0 else round(adv / dec, 2))
    state, why = classify_level1(implied, None, pdh, pdl, pwh, pwl, ad)
    out["level1"] = {"index": CONFIG["nifty_index"], "d1_open": r2(drow[0]) if drow else None, "pdh": r2(pdh), "pdl": r2(pdl),
                     "d1_close": r2(n_close), "pwh": r2(pwh), "pwl": r2(pwl), "opening_price": r2(implied),
                     "opening_basis": "IMPLIED from pre-open IEPs of the 50 stocks (weights x gap %)" if implied else None,
                     "advances": adv if pre_rows else None, "declines": dec if pre_rows else None, "ad_ratio": ad,
                     "state": state, "state_reason": why, "bias": BIAS.get(state),
                     "live_rule": "Live clause (live price vs PDH/PDL with A/D ratio) is evaluated in the app with Fyers quotes."}

    # ---- Level 2: 23-sector stack rank, sector delivery ratio, heavyweights ----
    f02 = sm.read_json(sm.DATA / "app" / "02_premarket.json") or {}
    sec23 = {r["index"].upper(): r for r in f02.get("sector_rank", [])}
    stk0 = {}
    for s, sr in srow.items():
        x = e1.get(s)
        if x and x["close"] and x["prev"]:
            p = pre_rows.get(s) or {}
            pct = p.get("pct") if p.get("pct") is not None else (x["close"] / x["prev"] - 1) * 100
            stk0[s] = pct
    by_sec = {}
    for s, sr in srow.items():
        if sr.get("sector_index"):
            by_sec.setdefault(sr["sector_index"], []).append(s)

    def implied_sector(members):
        ws = [(srow[s].get("nifty50_weight_pct") or 0, stk0[s]) for s in members if s in stk0]
        tw = sum(a for a, _ in ws)
        return sum(a * b for a, b in ws) / tw if tw else None

    sectors = []
    for name, rr in sec23.items():
        mem = by_sec.get(rr["index"]) or by_sec.get(name) or []
        sectors.append({"sector": rr["index"], "d1_return_pct": rr.get("daily_pct"), "weekly_pct": rr.get("weekly_pct"),
                        "implied_pct": r2(implied_sector(mem)) if (pre_rows and mem) else None, "stocks": len(mem)})
    use_implied = bool(pre_rows) and sum(1 for s in sectors if s["implied_pct"] is not None) >= 3
    key = "implied_pct" if use_implied else "d1_return_pct"
    ranked = sorted([s for s in sectors if s[key] is not None], key=lambda s: -s[key])
    for i, s in enumerate(ranked, 1):
        s["rank"] = i
    for s in sectors:
        s.setdefault("rank", None)
    out["level2"] = {"rank_basis": "PRE-OPEN IMPLIED (Nifty 50 members, provisional)" if use_implied else "D1 INDEX RETURN",
                     "ranked_count": len(ranked)}
    n_rank = len(ranked)

    ratio = {}
    for name, mem in by_sec.items():
        s1 = sum((wd[s]["deliv"] or 0) for wd in wk1 for s in mem if s in wd)
        s2 = sum((wd[s]["deliv"] or 0) for wd in wk2 for s in mem if s in wd)
        ratio[name] = round(s1 / s2, 2) if s2 else None
    sec_info = {}
    for name in by_sec:
        rk = next((s["rank"] for s in sectors if s["sector"].upper() == name.upper()), None)
        rt = ratio.get(name)
        tag = None if rt is None else "STRONG SECTOR (Accumulation Active)" if rt > CONFIG["deliv_strong"] else "WEAK SECTOR (Distribution Active)" if rt < CONFIG["deliv_weak"] else "NEUTRAL"
        allow_buy = (rk is not None and rk <= CONFIG["sector_top"]) or (rt is not None and rt > CONFIG["deliv_strong"])
        allow_sell = (rk is not None and rk > n_rank - CONFIG["sector_bottom"]) or (rt is not None and rt < CONFIG["deliv_weak"])
        sec_info[name] = {"rank": rk, "ratio": rt, "tag": tag, "allow_buy": allow_buy, "allow_sell": allow_sell}
    for s in sectors:
        si = sec_info.get(s["sector"]) or sec_info.get(next((k for k in sec_info if k.upper() == s["sector"].upper()), ""), {})
        s.update({"delivery_ratio": si.get("ratio"), "delivery_tag": si.get("tag"), "allow_buy": si.get("allow_buy"), "allow_sell": si.get("allow_sell")})
    out["level2"]["sectors"] = sorted(sectors, key=lambda s: (s["rank"] is None, s["rank"] or 0))
    out["level2"]["weeks"] = {"P_WEEK": w1, "PP_WEEK": w2}
    hw, dirs = [], []
    for g, pats in GROUPS.items():
        names = [n for n in by_sec if any(re.search(p, n.upper()) for p in pats)]
        mem = [s for n in names for s in by_sec[n]]
        wsum_g = sum(srow[s].get("nifty50_weight_pct") or 0 for s in mem)
        wp = sum((srow[s].get("nifty50_weight_pct") or 0) * stk0.get(s, 0) for s in mem) / wsum_g if wsum_g else None
        d = None if wp is None else "BULLISH" if wp > 0 else "BEARISH" if wp < 0 else "FLAT"
        dirs.append(d)
        hw.append({"group": g, "sector_indices": names, "stocks": mem, "nifty_weight_pct": r2(wsum_g), "weighted_pct": r2(wp), "direction": d})
    out["level2"]["heavyweights"] = hw
    out["level2"]["triad_weight_pct"] = r2(sum(h["nifty_weight_pct"] or 0 for h in hw))
    out["level2"]["nifty_default_direction"] = dirs[0] if dirs and all(d == dirs[0] for d in dirs) and dirs[0] in ("BULLISH", "BEARISH") else "MIXED"

    # ---- stocks: opening type, touch, level 3 matrix, gated signals ----
    ranked_stocks = sorted(stk0.items(), key=lambda kv: -kv[1])
    N = CONFIG["top_n"]
    gainers, losers = [s for s, _ in ranked_stocks[:N]], [s for s, _ in ranked_stocks[-N:]]
    bias = BIAS.get(state)
    tol = CONFIG["at_level_pct"] / 100
    stocks = []
    for sym, sr in srow.items():
        x = e1.get(sym)
        if not x or None in (x["close"], x["high"], x["low"]):
            continue
        hi, lo, cl = x["high"], x["low"], x["close"]
        near_hi, near_lo = (hi - cl) / hi * 100 <= CONFIG["touch_pct"], (cl - lo) / lo * 100 <= CONFIG["touch_pct"]
        touch = "NARROW RANGE (both)" if near_hi and near_lo else "PREVIOUS DAY HIGH TOUCH" if near_hi else "PREVIOUS DAY LOW TOUCH" if near_lo else None
        seq = SEQ_HIGH if touch == "PREVIOUS DAY HIGH TOUCH" else SEQ_LOW if touch == "PREVIOUS DAY LOW TOUCH" else None
        p = pre_rows.get(sym) or {}
        iep = p.get("iep")
        otype = None
        cands = []
        if iep is not None:
            if iep > hi:
                otype = "TYPE B: GAP-UP TRENDING OPENING"
                cands = [("BUY", "BREAK-OUT BUY", hi, "PDH becomes new support: buy on retest of PDH + 5-min green candle")]
            elif iep < lo:
                otype = "TYPE C: GAP-DOWN TRENDING OPENING"
                cands = [("SELL", "BREAK-OUT SELL", lo, "PDL becomes new resistance: sell on retest of PDL + 5-min red candle")]
            else:
                otype = "TYPE A: IN-RANGE OPENING"
                cands = [("BUY", "BREAK-INSIDE BUY", lo, "Price at support (PDL / MIC Low) + 5-min green candle"),
                         ("SELL", "BREAK-INSIDE SELL", hi, "Price at resistance (PDH / MIC High) + 5-min red candle")]
        sec = sec_info.get(sr.get("sector_index"), {})
        pct = stk0.get(sym)
        val = "EXPENSIVE (top gainer)" if sym in gainers else "CHEAP (top loser)" if sym in losers else None
        matrix = None
        high_prio = None
        if state == STATE_A and val and val.startswith("EXPENSIVE"):
            matrix = "Expensive in a bullish market: do NOT buy at highs - wait for dip to support, then BUY"
        elif state == STATE_A and val and val.startswith("CHEAP"):
            matrix = "Cheap in a bullish market: if price is at strong support (PDL / MIC Low) = HIGH PRIORITY BREAK-INSIDE BUY"
            high_prio = ("BUY", lo) if iep is not None and abs(iep - lo) / lo <= tol else None
        elif state == STATE_B and val and val.startswith("CHEAP"):
            matrix = "Weakest in a bearish market: follow-through short (BREAK-OUT SELL)"
        elif state == STATE_B and val and val.startswith("EXPENSIVE"):
            matrix = "Expensive in a bearish market: if price is at strong resistance (PDH / MIC High) = HIGH PRIORITY BREAK-INSIDE SELL"
            high_prio = ("SELL", hi) if iep is not None and abs(iep - hi) / hi <= tol else None
        signals, disabled = [], []
        for direction, strat, level, trig in cands:
            if not bias:
                disabled.append({"direction": direction, "strategy": strat, "reason": "Level 1 state not classified yet"}); continue
            if strat not in bias["strategies"]:
                disabled.append({"direction": direction, "strategy": strat, "reason": f"Disabled by Level 1 bias ({state.split(':')[0]})"}); continue
            ok = sec.get("allow_buy") if direction == "BUY" else sec.get("allow_sell")
            if not ok:
                disabled.append({"direction": direction, "strategy": strat,
                                 "reason": "Sector not in Top-3 (BUY) / Bottom-3 (SELL) and sector delivery ratio does not qualify"}); continue
            prio = "HIGH" if high_prio and high_prio[0] == direction else "NORMAL"
            signals.append({"direction": direction, "strategy": strat, "watch_level": r2(level), "trigger": trig, "priority": prio,
                            "status": "ARMED - waiting for 5-minute confirmation"})
        badge = ("3G ALIGNED: BUY SUPPORT" if any(s["direction"] == "BUY" for s in signals) else
                 "3G ALIGNED: SELL RESISTANCE" if any(s["direction"] == "SELL" for s in signals) else None)
        stocks.append({"symbol": sym, "sector": sr.get("sector_index"), "weight": sr.get("nifty50_weight_pct"),
                       "sector_rank": sec.get("rank"), "sector_ratio": sec.get("ratio"), "sector_tag": sec.get("tag"),
                       "sector_allow_buy": sec.get("allow_buy"), "sector_allow_sell": sec.get("allow_sell"),
                       "d1_close": r2(cl), "pdh": r2(hi), "pdl": r2(lo), "touch": touch, "touch_sequence": seq,
                       "iep": iep, "pct": r2(pct), "opening_type": otype, "valuation": val, "matrix_note": matrix,
                       "signals": signals, "disabled": disabled, "badge": badge})
    out["stocks"] = sorted(stocks, key=lambda s: -(s["pct"] if s["pct"] is not None else -999))
    out["widget"] = {"top_n": N, "expensive": gainers, "cheap": losers[::-1],
                     "buy_support": [s["symbol"] for s in stocks if s["badge"] == "3G ALIGNED: BUY SUPPORT"],
                     "sell_resistance": [s["symbol"] for s in stocks if s["badge"] == "3G ALIGNED: SELL RESISTANCE"]}
    sm.write_json(path, out)
    print(f"Tab 15 built: D1={d1} state={state} basis={out['basis']} stocks={len(stocks)} "
          f"buy={len(out['widget']['buy_support'])} sell={len(out['widget']['sell_resistance'])}")


if __name__ == "__main__":
    main()
