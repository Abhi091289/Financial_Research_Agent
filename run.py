#!/usr/bin/env python3
"""Start the backend and the frontend together and open the dashboard.

    python run.py                 # starts both, opens http://127.0.0.1:5173
    python run.py --no-browser    # same, without opening a browser tab
    python run.py --reinstall     # delete frontend/node_modules + package-lock.json and install again

Press Ctrl+C once to stop both.
"""
import argparse
import importlib.util
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
HOST = "127.0.0.1"                     # IPv4 on purpose: 'localhost' can resolve to IPv6 and miss the servers
API_PORT, WEB_PORT = 8000, 5173
IS_WINDOWS = os.name == "nt"


def fail(message: str):
    print(f"\n[run] {message}")
    sys.exit(1)


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex((HOST, port)) == 0


def node_major(npm: str) -> int:
    node = shutil.which("node")
    if not node:
        fail("Node.js was not found. Install Node.js 18 or newer from https://nodejs.org and try again.")
    match = re.match(r"v(\d+)", subprocess.check_output([node, "--version"], text=True).strip())
    return int(match.group(1)) if match else 0


def reinstall_frontend(npm: str) -> None:
    """Fresh install - fixes npm's optional-dependency bug (missing native binaries for your OS)."""
    print("[run] Removing frontend/node_modules and package-lock.json ...")
    shutil.rmtree(FRONTEND / "node_modules", ignore_errors=True)
    (FRONTEND / "package-lock.json").unlink(missing_ok=True)
    print("[run] Installing frontend packages (npm install)...")
    if subprocess.call([npm, "install"], cwd=FRONTEND) != 0:
        fail("npm install failed.")


def check_setup(reinstall: bool) -> str:
    for package in ("fastapi", "uvicorn", "yfinance", "pandas"):
        if importlib.util.find_spec(package) is None:
            fail(f"Missing Python package ({package}). Run:  pip install -r requirements.txt")
    npm = shutil.which("npm")
    if not npm:
        fail("npm was not found. Install Node.js 18 or newer from https://nodejs.org and try again.")
    if node_major(npm) < 18:
        fail("Node.js 18 or newer is required. Install the current LTS from https://nodejs.org and try again.")
    for port, name in ((API_PORT, "backend"), (WEB_PORT, "frontend")):
        if port_in_use(port):
            fail(f"Port {port} is already in use, so the {name} cannot start. Close the other program and retry.")
    if reinstall:
        reinstall_frontend(npm)
    elif not (FRONTEND / "node_modules").exists():
        print("[run] First run: installing frontend packages (npm install)...")
        if subprocess.call([npm, "install"], cwd=FRONTEND) != 0:
            fail("npm install failed.")
    return npm


def start(command: list[str], cwd: Path) -> subprocess.Popen:
    extra = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if IS_WINDOWS else {"start_new_session": True}
    return subprocess.Popen(command, cwd=cwd, **extra)


def stop(process: subprocess.Popen) -> None:
    """Stop a process and everything it started (npm spawns node, which spawns vite)."""
    if process.poll() is not None:
        return
    if IS_WINDOWS:
        subprocess.call(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except ProcessLookupError:
        pass


def wait_until_up(url: str, process: subprocess.Popen, name: str, timeout: int = 90, hint: str = "") -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            fail(f"The {name} stopped unexpectedly (see the messages above). {hint}".strip())
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    fail(f"The {name} did not start within {timeout} seconds.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run backend + frontend and open the dashboard")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    parser.add_argument("--reinstall", action="store_true", help="reinstall the frontend packages from scratch")
    args = parser.parse_args()

    npm = check_setup(args.reinstall)
    processes: list[subprocess.Popen] = []

    def on_terminate(signum, frame):                 # closing the terminal / kill: shut down cleanly too
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, on_terminate)
    try:
        print(f"[run] Starting backend  on http://{HOST}:{API_PORT}")
        backend = start([sys.executable, "-m", "uvicorn", "research.api:app", "--host", HOST, "--port", str(API_PORT)], ROOT)
        processes.append(backend)
        wait_until_up(f"http://{HOST}:{API_PORT}/api/health", backend, "backend")

        print(f"[run] Starting frontend on http://{HOST}:{WEB_PORT}")
        frontend = start([npm, "run", "dev", "--", "--host", HOST, "--port", str(WEB_PORT), "--strictPort"], FRONTEND)
        processes.append(frontend)
        wait_until_up(f"http://{HOST}:{WEB_PORT}/", frontend, "frontend",
                      hint="If it mentions a missing native binding, run:  python run.py --reinstall")

        url = f"http://{HOST}:{WEB_PORT}"
        print(f"\n[run] Ready:  {url}   (the first search can take a minute while FinBERT loads)")
        print("[run] Press Ctrl+C to stop both.\n")
        if not args.no_browser:
            webbrowser.open(url)

        while all(p.poll() is None for p in processes):
            time.sleep(1)
        print("\n[run] A server stopped, shutting down.")
    except KeyboardInterrupt:
        print("\n[run] Stopping...")
    finally:
        for p in reversed(processes):
            stop(p)


if __name__ == "__main__":
    main()
