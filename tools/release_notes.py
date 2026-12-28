"""Print the text of a version from CHANGELOG.md, after checking that the tag fits the version of the package."""

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent


def notes(tag: str, version: str, changelog: str) -> str:
    if tag != f"v{version}":
        raise SystemExit(f"Tag {tag} does not fit version {version} in pyproject.toml")
    found = re.search(rf"^## {re.escape(version)}\b.*?\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not found or not found[1].strip():
        raise SystemExit(f"CHANGELOG.md says nothing about {version}")
    return found[1].strip()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    print(notes(sys.argv[1], package["version"], (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")))
