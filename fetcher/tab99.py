"""Tab 99 - Home dashboard summary. One small file (data/app/home.json) so the Home screen loads fast on mobile.
Only reads other tabs' JSON files; never calls NSE. Missing files are tolerated (section shows as unavailable)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm

APP = sm.DATA / "app"


def rd(name):
    return sm.read_json(APP / name)


def main():
    st = sm.read_json(sm.DATA / "state" / "status.json", {}) or {}
    f01, f02, f03, f04 = rd("01_universe.json"), rd("02_premarket.json"), rd("03_delivery.json"), rd("04_sector_delivery.json")
    f05, f05b, f08, f11, f12 = rd("05_weekly.json"), rd("05b_weekly_sector.json"), rd("08_final.json"), rd("11_results.json"), rd("12_options.json")
    d1 = st.get("D1")
    out = {"generated_ist": sm.ist_now().strftime("%Y-%m-%d %H:%M"), "D1": d1, "D2": st.get("D2"),
           "status": {k: st.get(k) for k in ("last_run_ist", "blocked_by_nse", "backfill_complete", "eq_days_stored", "pending")},
           "rejected_count": len(st.get("rejected") or {}), "freshness": {}, "market": None, "sectors": None,
           "stocks": None, "breakouts": None, "action": None, "results": None, "options": None}

    for key, f in (("01", f01), ("02", f02), ("03", f03), ("04", f04), ("05", f05), ("05b", f05b), ("08", f08), ("11", f11), ("12", f12)):
        out["freshness"][key] = None if not f else {"generated_ist": f.get("generated_ist"), "D1": f.get("D1"),
                                                    "ok": (f.get("D1") in (None, d1)) and not f.get("error")}
    if f02:
        out["market"] = {"volume": f02.get("volume"), "dates": f02.get("dates")}
        sr = sorted([r for r in f02.get("sector_rank", []) if r.get("composite_rank") is not None], key=lambda r: r["composite_rank"])
        out["sectors"] = {"top": [{"index": r["index"], "daily_pct": r.get("daily_pct"), "weekly_pct": r.get("weekly_pct")} for r in sr[:5]],
                          "bottom": [{"index": r["index"], "daily_pct": r.get("daily_pct"), "weekly_pct": r.get("weekly_pct")} for r in sr[-3:]]}
        stk = f02.get("stock_rank", [])
        counts = {}
        for r in stk:
            counts[r.get("status")] = counts.get(r.get("status"), 0) + 1
        top = sorted([r for r in stk if r.get("avg_rank") is not None], key=lambda r: r["avg_rank"])
        out["stocks"] = {"status_counts": counts,
                         "top": [{"symbol": r["symbol"], "avg_rank": r["avg_rank"], "daily_pct": r.get("daily_pct"), "status": r.get("status")} for r in top[:5]]}
    br = {}
    if f03: br["delivery_true"] = [r["symbol"] for r in f03.get("rows", []) if r.get("breakout") is True]
    if f05: br["weekly_true"] = [r["symbol"] for r in f05.get("rows", []) if r.get("breakout") == "BREAKOUT" or r.get("breakout") is True]
    if f04: br["sector_delivery_true"] = [r["sector_index"] for r in f04.get("rows", []) if r.get("breakout") is True]
    if f05b: br["sector_weekly_true"] = [r["sector_index"] for r in f05b.get("rows", []) if r.get("breakout") is True]
    out["breakouts"] = br or None
    if f08:
        rows = f08.get("rows", [])
        pick = lambda s: [{"symbol": r["symbol"], "sector": r.get("sector_index"), "passed": r.get("pass_count")} for r in rows if r.get("status") == s]
        out["action"] = {"NTD": f08.get("NTD"), "results_available": f08.get("results_available"),
                         "qualified": pick("QUALIFIED"), "pending_result": pick("PENDING RESULT CHECK"),
                         "close_calls": [{"symbol": r["symbol"], "passed": r.get("pass_count")} for r in rows
                                         if r.get("status") == "NOT QUALIFIED" and (r.get("pass_count") or 0) >= 5][:5],
                         "counts": {s: sum(1 for r in rows if r.get("status") == s) for s in ("QUALIFIED", "PENDING RESULT CHECK", "NOT QUALIFIED", "NO DATA")}}
    if f11 and f11.get("stocks") is not None:
        ntd = f11.get("NTD")
        out["results"] = {"NTD": ntd, "on_ntd": [s for s, v in f11["stocks"].items() if v.get("board_meeting_date") == ntd],
                          "upcoming": sorted([{"symbol": s, "date": v["board_meeting_date"]} for s, v in f11["stocks"].items()
                                              if v.get("board_meeting_date") and v["board_meeting_date"] != ntd], key=lambda x: x["date"])[:5]}
    if f12:
        fl = f12.get("final_list", [])
        out["options"] = {"universe_count": f12.get("universe_count"),
                          "final": [{"symbol": r["symbol"], "direction": r.get("direction"), "target_strike": r.get("target_strike"), "status": r.get("status")} for r in fl][:10]}
    sm.write_json(APP / "home.json", out)
    print(f"Tab 99 built: D1={d1} sections=" + ",".join(k for k in ("market", "sectors", "stocks", "breakouts", "action", "results", "options") if out[k]))


if __name__ == "__main__":
    main()
