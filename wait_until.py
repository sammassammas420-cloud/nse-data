"""Sleep until HH:MM IST today (so a late GitHub cron still hits the target time).
  python fetcher/wait_until.py 09:11 [MAX_WAIT_MINUTES=20]
If the time has already passed, returns immediately. If the wait would exceed MAX, exits 1 (do not run)."""
import sys
import time
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def main():
    hh, mm = map(int, sys.argv[1].split(":"))
    max_min = float(sys.argv[2]) if len(sys.argv) > 2 else 20
    now = datetime.now(IST)
    target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    wait = (target - now).total_seconds()
    if wait <= 0:
        print(f"{now:%H:%M:%S} IST is already past {sys.argv[1]} - running now"); return
    if wait > max_min * 60:
        print(f"too early ({wait/60:.1f} min to go) - not running"); sys.exit(1)
    print(f"waiting {wait:.0f}s until {sys.argv[1]} IST", flush=True)
    time.sleep(wait)


if __name__ == "__main__":
    main()
