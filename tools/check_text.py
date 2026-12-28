"""What must never get into this public repository: models, secrets, personal paths, and dashes used as punctuation."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
NOT_OURS = ("src/paintpilot/static/three/", "uv.lock")
FILES = re.compile(r"\.(3mf|stl|obj|amf|step|gcode|bgcode|npz|npy|env|pem|key)$", re.I)
PICTURES = re.compile(r"\.(png|jpe?g|webp|gif|heic)$", re.I)
WRONG = {
    "an em or en dash": re.compile("[\u2013\u2014]"),
    "a personal path": re.compile(r"/Users/(?!me/|you/)\w+|/home/(?!me/|you/|runner/)\w+|C:\\\\?Users\\\\?(?!me|you)\w+"),
    "something like a key": re.compile(r"sk-ant-[\w-]{10}|gh[opsu]_\w{20}|github_pat_\w{20}|BEGIN [A-Z ]*PRIVATE KEY"),
}


def wrong(name: str, text: str | None) -> list[str]:
    if name.startswith(NOT_OURS):
        return []
    if FILES.search(name):
        return [f"{name}: models, G-code and secrets do not belong here"]
    if PICTURES.search(name):
        return [] if name.startswith("docs/images/") else [f"{name}: pictures only in docs/images, and never of a paid model"]
    return [f"{name}:{number}: {what}" for number, line in enumerate((text or "").splitlines(), 1) for what, pattern in WRONG.items() if pattern.search(line)]


def main() -> int:
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode().split("\0")
    found = []
    for name in filter(None, names):
        path = ROOT / name
        if path.is_file():
            found += wrong(name, None if PICTURES.search(name) else path.read_text(encoding="utf-8", errors="replace"))
    print("\n".join(found) or "text: ok")
    return bool(found)


if __name__ == "__main__":
    sys.exit(main())
