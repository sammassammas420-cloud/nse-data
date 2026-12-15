"""Gate checks so GitHub runs stop early instead of wasting minutes.
  python fetcher/gate.py trading_day   -> exit 0 if today (IST) is a trading day, else exit 1
  python fetcher/gate.py eod_pending   -> exit 0 if the latest EXPECTED session's bhavcopy is not stored yet, else exit 1
Exit code 1 always means "skip". Any other code (crash, missing file) must be treated by the workflow as "go on and fetch".

Expected session = today if today is a trading day and it is 17:30 IST or later, otherwise the previous trading day.
So the same check also works as the next-morning catch-up (it asks: is yesterday's file missing?)."""
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_map as sm


def is_trading_day(d, hol):
    return d.weekday() < 5 and d.isoformat() not in hol


def expected_session(now, hol):
    d = now.date()
    if is_trading_day(d, hol) and (now.hour, now.minute) >= (17, 30):
        return d
    d -= timedelta(days=1)
    while not is_trading_day(d, hol):
        d -= timedelta(days=1)
    return d


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    now = sm.ist_now()
    hol = sm.holidays()
    today = now.date()
    if mode == "trading_day":
        ok = is_trading_day(today, hol)
        print(f"{today}: {'trading day' if ok else 'weekend/holiday -> skip'}")
        sys.exit(0 if ok else 1)
    if mode == "eod_pending":
        exp = expected_session(now, hol).isoformat()
        no_session = set(sm.read_json(sm.DATA / "state" / "no_session.json", []) or [])
        if exp in no_session:
            print(f"expected session {exp}: marked no-session -> skip"); sys.exit(1)
        if (sm.DATA / "eq" / exp[:4] / f"{exp}.csv").exists():
            print(f"expected session {exp}: bhavcopy already stored -> skip"); sys.exit(1)
        print(f"expected session {exp}: bhavcopy pending"); sys.exit(0)
    print("usage: gate.py trading_day|eod_pending"); sys.exit(2)


if __name__ == "__main__":
    main()
