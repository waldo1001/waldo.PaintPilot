"""Install the built package apart from this folder, start the app and ask it for its page. Standard library only.

    smoke.py            builds the package first
    smoke.py FOLDER     uses the .whl in that folder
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


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        if len(sys.argv) > 1:
            place = Path(sys.argv[1])
        else:
            place = Path(folder) / "dist"
            subprocess.run(["uv", "build", "--wheel", "-q", "-o", str(place)], cwd=ROOT, check=True)
        wheel = next(place.resolve().glob("*.whl"))
        room = Path(folder) / "venv"
        subprocess.run(["uv", "venv", "-q", "--python", "3.12", str(room)], check=True)
        python = room / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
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
    print(f"smoke: ok ({wheel.name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
