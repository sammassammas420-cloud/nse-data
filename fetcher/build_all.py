#!/usr/bin/env python3
"""Run every tab builder (fetcher/tab01.py, tab02.py, ...) in order.
One failing tab does not stop the others. Only files named tabNN.py are run."""
import os
import re
import subprocess
import sys
from pathlib import Path

if os.environ.get("BUILD_ALL_RUNNING"):
    print("build_all.py was started by another build run - stopping to avoid a loop.")
    sys.exit(0)

here = Path(__file__).resolve().parent
env = dict(os.environ, BUILD_ALL_RUNNING="1")
failed = []
for script in sorted(here.glob("tab[0-9][0-9]*.py")):
    if script.name == Path(__file__).name or not re.fullmatch(r"tab\d\d\w*\.py", script.name):
        continue
    print(f"--- {script.name}", flush=True)
    result = subprocess.run([sys.executable, str(script)], cwd=str(here), env=env, timeout=600)
    if result.returncode != 0:
        failed.append(script.name)
if failed:
    print("FAILED:", ", ".join(failed))
    sys.exit(1)
