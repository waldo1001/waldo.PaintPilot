"""Record a real chat on the example chest into src/paintpilot/chest.json. Never in CI.

    record_example.py

It uses your own Claude Code: three messages with the model Sonnet, on your account. The project is made in a temporary
folder, with its own PAINTPILOT_DATA. When an answer fails, nothing is written.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
import threading
import time
from datetime import date

SENTENCES = (
    "Make the box brown and the lid dark red. The straps and the lock are gold.",
    "The rivets should be black.",
    "Now make it a ghost chest: pale green wood and a dark blue lid. You may change the filaments.",
)
MODEL = "sonnet"
NOT_A_TOOL = ("Thinking", "Checking for missed bits")


def record(folder: str, command: str) -> dict:
    """The app as ``paintpilot app`` starts it, with the sentences sent one by one."""
    # Only now: PaintPilot reads PAINTPILOT_DATA when it is imported.
    from paintpilot import example, web
    from paintpilot.chat import Chat, Claude
    from paintpilot.memory import Keeper
    from paintpilot.session import Session

    class Listening(Chat):
        """Also keeps every text that the chat shows while the tools run."""

        doing: list[str] = []

        def _changed(self) -> None:
            super()._changed()
            step = self.messages[-1].get("step") if self.messages else None
            if step and step not in NOT_A_TOOL and self.doing[-1:] != [step]:
                self.doing.append(step)

    project = os.path.join(folder, "Treasure chest.3mf")
    example.project(project)
    session = Session()
    chat = Listening(session, Claude(command))
    keeper = Keeper(session, chat)
    keeper.open(project)
    listening = web._socket(0)
    server = web._server(session, chat, keeper)
    chat.tools_at = f"http://127.0.0.1:{listening.getsockname()[1]}/mcp"
    serving = threading.Thread(target=server.run, kwargs={"sockets": [listening]}, daemon=True)
    serving.start()
    try:
        while not server.started:
            if not serving.is_alive():
                raise RuntimeError("The app did not start.")
            time.sleep(0.05)
        steps = []
        for say in SENTENCES:
            print(f"> {say}", flush=True)
            chat.doing = []
            chat.send(say, [], None, MODEL)
            while chat.busy:
                time.sleep(0.2)
            answer = chat.messages[-1]
            if answer["state"] != "done":
                raise RuntimeError(f"No answer, nothing is written: {answer['text']}")
            print(f"{answer['text']} ({answer['seconds']} s, {answer['steps']} steps)", flush=True)
            with session.lock:
                steps.append({
                    "say": say, "answer": answer["text"], "seconds": answer["seconds"], "tools": answer["steps"], "doing": chat.doing,
                    "states": base64.b64encode(session.paint.states.astype("<i2").tobytes()).decode(),
                    "trees": {str(i): [int(t) for t in tokens] for i, tokens in sorted(session.paint.trees.items())},
                    "colors": list(session.palette.colors), "mixes": [dict(m) for m in session.palette.mixes],
                    "later": [dict(r) for r in session.palette.later],
                    "palette": {str(e["id"]): e["color"] for e in session.palette.entries()},
                })
    finally:
        chat.stop()
        server.should_exit = True
        serving.join(10)
    return {"format": 1, "triangles": example.fingerprint(example.mesh()[1]), "model": MODEL, "recorded": date.today().isoformat(), "steps": steps}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--claude", default="claude", help="the Claude Code program")
    parser.add_argument("--out", help="the file to write, default chest.json beside example.py")
    options = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    if options.out and not os.path.isdir(folder := os.path.dirname(os.path.abspath(options.out))):
        print(f"There is no folder {folder}", file=sys.stderr)  # said now, not after the three messages are spent
        return 1
    with tempfile.TemporaryDirectory(prefix="paintpilot-record-", ignore_cleanup_errors=True) as folder:
        os.environ["PAINTPILOT_DATA"] = os.path.join(folder, "data")
        try:
            kept = record(folder, options.claude)
        except (RuntimeError, ValueError, OSError) as error:
            print(error, file=sys.stderr)
            return 1
    from paintpilot import example

    out = os.path.abspath(options.out or example.RECORDING)
    handle, temporary = tempfile.mkstemp(suffix=".json", dir=os.path.dirname(out))
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        json.dump(kept, file, ensure_ascii=False, separators=(",", ":"))
        file.write("\n")
    os.chmod(temporary, 0o644)
    os.replace(temporary, out)
    print(f"Written: {out}, {os.path.getsize(out) // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
