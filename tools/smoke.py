"""Install the built package apart from this folder, start the app and ask it for its page. Standard library only.

    smoke.py            builds the package first
    smoke.py FOLDER     uses the .whl in that folder
    smoke.py --newest   runs the app on the newest stable Python that uv installs by itself, not on 3.12
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent.parent


def ask(address: str) -> bytes:
    with urllib.request.urlopen(address, timeout=5) as answer:
        return answer.read()


def venv(room: Path, newest: bool) -> Path:
    """A venv for the app, and the path of its Python."""
    python = room / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not newest:
        subprocess.run(["uv", "venv", "-q", "--python", "3.12", str(room)], check=True)
        return python
    # A user without Python has none for uv to reuse. An empty install folder and only uv's own Pythons give the same: uv downloads the newest.
    env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(room.parent / "pythons")}
    subprocess.run(["uv", "venv", "-q", "--no-project", "--managed-python", "--python", ">=3.12", str(room)], env=env, check=True)
    return python


def newest_stable() -> str:
    """The newest stable CPython in the list of this uv."""
    command = ["uv", "python", "list", "--only-downloads", "--output-format", "json"]
    found = json.loads(subprocess.run(command, check=True, capture_output=True, encoding="utf-8").stdout)
    stable = [p["version"] for p in found if p["implementation"] == "cpython" and p["variant"] == "default" and p["version"].replace(".", "").isdigit()]
    return max(stable, key=lambda v: tuple(map(int, v.split("."))))


def main() -> int:
    arguments = sys.argv[1:]
    newest = "--newest" in arguments
    if newest:
        arguments.remove("--newest")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        if arguments:
            place = Path(arguments[0])
        else:
            place = Path(folder) / "dist"
            subprocess.run(["uv", "build", "--wheel", "-q", "-o", str(place)], cwd=ROOT, check=True)
        wheel = next(place.resolve().glob("*.whl"))
        room = Path(folder) / "venv"
        python = venv(room, newest)
        version = subprocess.run([str(python), "-c", "import platform; print(platform.python_version())"], check=True, capture_output=True, encoding="utf-8").stdout.strip()
        print(f"smoke: the app runs on Python {version}", flush=True)
        if newest and version != newest_stable():
            print(f"smoke: that is not the newest stable Python, {newest_stable()}")
            return 1
        subprocess.run(["uv", "pip", "install", "-q", "--python", str(python), str(wheel)], check=True)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {**os.environ, "PAINTPILOT_DATA": str(Path(folder) / "data")}
        with open(Path(folder) / "log", "w+", encoding="utf-8") as log:
            app = subprocess.Popen([str(python), "-m", "paintpilot", "app", "--no-browser", "--port", str(port)], cwd=folder, env=env, stdout=log, stderr=log)
            try:
                end = time.monotonic() + 120
                while True:
                    try:
                        page = ask(f"http://127.0.0.1:{port}/")
                        break
                    except OSError:
                        if app.poll() is not None or time.monotonic() > end:
                            log.seek(0)
                            print(log.read())
                            print("smoke: the app did not start")
                            return 1
                        time.sleep(0.5)
                state = json.loads(ask(f"http://127.0.0.1:{port}/api/state"))
                assert b"PaintPilot" in page and state["project"] is None and state["chat"], state
            finally:
                app.terminate()
                app.wait(20)
    print(f"smoke: ok ({wheel.name}, Python {version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
