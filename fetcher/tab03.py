#!/usr/bin/env python3
"""Run every tab builder (fetcher/tab*.py) in order. One failing tab does not stop the others."""
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
failed = []
for script in sorted(here.glob("tab*.py")):
    print(f"--- {script.name}", flush=True)
    if subprocess.run([sys.executable, str(script)], cwd=str(here)).returncode != 0:
        failed.append(script.name)
if failed:
    print("FAILED:", ", ".join(failed))
    sys.exit(1)
