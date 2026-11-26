"""One-click launcher (stdlib only, Windows/macOS/Linux): venv -> dependencies -> synthetic data -> seed -> server.

Shows a live progress bar with percentage and time left for every long step.

  python scripts/bootstrap.py [--reset] [--no-browser] [--port 8000] [--no-run] [--test]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
PORTABLE_PY = ROOT / "runtime" / "python.exe"      # bundled interpreter + packages (the portable zip ships this)
PORTABLE = os.name == "nt" and PORTABLE_PY.exists()
PY = PORTABLE_PY if PORTABLE else VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
_rt = str(ROOT / "runtime")
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONWARNINGS": "ignore"}
if PORTABLE:  # make the bundled DLLs win over anything installed on the host
    ENV["PATH"] = os.pathsep.join([_rt, _rt + r"\Library\bin", _rt + r"\DLLs", ENV.get("PATH", "")])
    ENV["PYTHONHOME"] = _rt
    ENV["PYTHONNOUSERSITE"] = "1"
try:
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass


def fmt(sec: float) -> str:
    sec = int(max(sec, 0))
    return f"{sec // 60}:{sec % 60:02d}"


class Bar:
    """Single-line progress bar: [#####-----]  54%  label   elapsed 0:42  left ~0:35"""

    def __init__(self, label: str, total_hint: float = 100.0):
        self.label, self.t0, self.pct, self.last = label, time.time(), 0.0, ""
        self.draw(0)

    def draw(self, pct: float, note: str = "") -> None:
        self.pct = max(self.pct, min(pct, 100.0))
        el = time.time() - self.t0
        left = (el / self.pct * (100 - self.pct)) if self.pct > 3 else None
        w = 28
        n = int(w * self.pct / 100)
        line = f"\r[{'#' * n}{'-' * (w - n)}] {self.pct:5.1f}%  {self.label:<26} elapsed {fmt(el)}  left {'~' + fmt(left) if left is not None else '...':>6}  {note[:34]:<34}"
        sys.stdout.write(line)
        sys.stdout.flush()

    def done(self, ok: bool = True) -> None:
        self.pct = 100.0 if ok else self.pct
        self.draw(self.pct)
        sys.stdout.write("  OK\n" if ok else "  FAILED\n")
        sys.stdout.flush()


def run_stream(cmd: list[str], on_line, cwd: Path = ROOT) -> int:
    p = subprocess.Popen(cmd, cwd=cwd, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
    tail: list[str] = []
    assert p.stdout
    for line in p.stdout:
        tail.append(line.rstrip())
        tail[:] = tail[-25:]
        on_line(line.rstrip())
    rc = p.wait()
    if rc:
        print("\n--- last output ---\n" + "\n".join(tail))
    return rc


def step_venv() -> None:
    if PORTABLE or PY.exists():
        return
    bar = Bar("Creating virtual env")
    venv.EnvBuilder(with_pip=True, clear=False, symlinks=os.name != "nt").create(VENV)
    bar.done()


def step_deps() -> None:
    if PORTABLE:
        return
    req = ROOT / "backend" / "requirements.txt"
    stamp = VENV / ".deps-stamp"
    digest = hashlib.sha256(req.read_bytes()).hexdigest()
    if stamp.exists() and stamp.read_text() == digest:
        print("Dependencies already installed.")
        return
    n_expected = 36  # typical number of "Collecting ..." lines for requirements.txt
    bar = Bar("Installing dependencies")
    seen = {"n": 0}

    def on(line: str) -> None:
        if line.startswith("Collecting"):
            seen["n"] += 1
            bar.draw(min(seen["n"] / n_expected * 85, 85), line[11:45])
        elif line.startswith("Downloading") or line.startswith("  Downloading"):
            bar.draw(bar.pct + 0.15, "downloading wheels")
        elif line.startswith("Installing collected"):
            bar.draw(90, "installing")
        elif line.startswith("Successfully installed"):
            bar.draw(99)

    rc = run_stream([str(PY), "-m", "pip", "install", "--progress-bar", "off", "-r", str(req)], on)
    if rc:
        bar.done(False)
        sys.exit("Dependency installation failed (see output above). Check your internet connection and Python version (3.10+).")
    stamp.write_text(digest)
    bar.done()


def step_seed(reset: bool) -> None:
    db = ROOT / "data" / "coprof.db"
    if db.exists() and not reset:
        print("Demo data already present (use --reset to rebuild).")
        return
    total = 16  # number of [seed] progress lines the seeder prints
    bar = Bar("Generating data + seeding")
    n = {"i": 0}

    def on(line: str) -> None:
        if line.startswith("[seed]"):
            n["i"] += 1
            bar.draw(n["i"] / total * 99, line[7:41])

    rc = run_stream([str(PY), str(ROOT / "scripts" / "seed_demo.py")] + (["--reset"] if reset else []), on)
    if rc:
        bar.done(False)
        sys.exit("Seeding failed (see output above).")
    bar.done()


def free_port(start: int) -> int:
    for p in range(start, start + 20):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    return start


def serve(port: int, open_browser: bool) -> None:
    port = free_port(port)
    url = f"http://127.0.0.1:{port}"
    print(f"\nStarting CoProfessor on {url}  (Ctrl+C to stop)\n")

    def opener() -> None:
        bar = Bar("Starting server")
        for i in range(60):
            try:
                urllib.request.urlopen(url + "/api/health", timeout=1).read()
                bar.done()
                print(f"\n  Open {url}\n  Login: prof@demo.edu / demo1234   (API docs: {url}/docs)\n")
                if open_browser:
                    webbrowser.open(url)
                return
            except Exception:  # noqa: BLE001
                bar.draw(min(i * 3.5, 97))
                time.sleep(0.5)
        print("\nServer did not answer in 30s - check the log above.")

    threading.Thread(target=opener, daemon=True).start()
    try:
        subprocess.run([str(PY), "-m", "uvicorn", "coprof.main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT / "backend", env=ENV)
    except KeyboardInterrupt:
        pass
    print("\nStopped.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="wipe and rebuild the demo data")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-run", action="store_true", help="set up only")
    ap.add_argument("--test", action="store_true", help="run the test suite after setup instead of the server")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10+ is required.")
    os.environ.update(ENV)
    print("CoProfessor Assistant - one-click setup\n")
    step_venv()
    step_deps()
    if a.test:
        sys.exit(subprocess.call([str(PY), "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT / "backend", env={**ENV, "PYTHONWARNINGS": "ignore"}))
    step_seed(a.reset)
    if not a.no_run:
        serve(a.port, not a.no_browser)


if __name__ == "__main__":
    main()
