"""Run a command with a BOUNDED number of retries.
  python fetcher/retry.py TRIES WAIT_SECONDS -- python fetcher/tab07.py
Command exit codes: 0 = data saved (stop), 3 = 'no data yet' (wait, try again), anything else = real error (stop, red).
After the last try with 3, we stop quietly (exit 0) - no endless runs.
"""
import subprocess
import sys
import time


def main():
    if len(sys.argv) < 5 or sys.argv[3] != "--":
        print("usage: retry.py TRIES WAIT_SECONDS -- command ..."); sys.exit(2)
    tries, wait, cmd = int(sys.argv[1]), int(sys.argv[2]), sys.argv[4:]
    for i in range(1, tries + 1):
        print(f"--- try {i}/{tries}: {' '.join(cmd)}", flush=True)
        code = subprocess.call(cmd)
        if code == 0:
            print("data saved - stopping"); sys.exit(0)
        if code != 3:
            print(f"error (exit {code}) - stopping"); sys.exit(code)
        if i < tries:
            print(f"no data yet - waiting {wait}s", flush=True)
            time.sleep(wait)
    print(f"no data after {tries} tries - stopping for today")
    sys.exit(0)


if __name__ == "__main__":
    main()
