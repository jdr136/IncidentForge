"""
Run the full real pipeline in one process: start API, run benchmark, stop API.

Usage:
    python3 scripts/run_real_benchmark.py [--trials N] [--scenario ID ...]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def wait_healthy(timeout: int = 30) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--scenario", action="append", dest="scenarios")
    args = parser.parse_args()

    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{REPO / 'services' / 'api'}"

    log_path = Path("/tmp/incidentforge-api.log")
    log = log_path.open("w")
    proc = subprocess.Popen(
        [
            "uv", "run", "--directory", str(REPO),
            "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000",
        ],
        cwd=str(REPO / "services" / "api"),
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    print(f"API started (pid {proc.pid}), waiting for health...")

    try:
        if not wait_healthy():
            print("API did not become healthy. Log tail:")
            print(log_path.read_text()[-3000:])
            return 1

        cmd = [
            sys.executable, "scripts/benchmark.py",
            "--trials", str(args.trials),
        ]
        if args.scenarios:
            for scenario in args.scenarios:
                cmd += ["--scenario", scenario]

        result = subprocess.run(cmd, cwd=str(REPO))
        return result.returncode
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        print("API stopped.")


if __name__ == "__main__":
    sys.exit(main())
