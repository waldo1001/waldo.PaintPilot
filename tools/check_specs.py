"""The specs are complete, and a pull request that changes behaviour has an approved one.

    check_specs.py                 every spec has its fields and sections
    check_specs.py --title TITLE   the title of a pull request fits the rules
    check_specs.py --queue         what can be built now
"""

import argparse
import re
import sys
from pathlib import Path

FOLDER = Path(__file__).parent.parent / "docs/specs"
STATUS = ("draft", "approved", "built", "dropped")
SECTIONS = ("1. Why", "2. Scope", "3. Safety", "4. Verified", "5. Contract", "6. Acceptance criteria", "7. Tests", "8. Smoke",
            "9. Decisions", "10. Left for the maintainer", "11. Built")
FREE = re.compile(r"(fix|docs|test|ci|chore)(\([\w-]+\))?: \S|release: v\d+\.\d+\.\d+$")


def read(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    head = re.match(r"---\n(.*?)\n---\n", text, re.S)
    fields = dict(re.findall(r"^(\w+):[ \t]*(.*)$", head[1], re.M)) if head else {}
    return {**fields, "text": text, "depends": [int(n) for n in re.findall(r"\d+", fields.get("depends", ""))]}


def specs(folder: Path = FOLDER) -> dict[int, dict]:
    return {int(p.name[:4]): {**read(p), "file": p.name} for p in sorted(folder.glob("[0-9][0-9][0-9][0-9]-*.md"))}


def problems(all_specs: dict[int, dict]) -> list[str]:
    out = []
    for number, spec in all_specs.items():
        name = spec["file"]
        if not spec.get("issue", "").isdigit() or int(spec["issue"]) != number:
            out.append(f"{name}: issue must be {number}, the number in the file name")
        if not spec.get("title"):
            out.append(f"{name}: no title")
        if spec.get("status") not in STATUS:
            out.append(f"{name}: status is one of {', '.join(STATUS)}")
        if spec.get("status") in ("approved", "built") and not spec.get("approved"):
            out.append(f"{name}: 'approved' must say when and where the maintainer said yes")
        parts = dict(re.findall(r"^## (.+?)\n(.*?)(?=^## |\Z)", spec["text"], re.M | re.S))
        out += [f"{name}: section '{s}' is missing" for s in SECTIONS if s not in parts]
        needed = SECTIONS if spec.get("status") == "built" else SECTIONS[:-1]
        if spec.get("status") in ("approved", "built"):
            out += [f"{name}: section '{s}' is empty" for s in needed if s in parts and not parts[s].strip()]
        out += [f"{name}: depends on {d}, which has no spec" for d in spec["depends"] if d not in all_specs]
    return out


def title_problem(title: str, all_specs: dict[int, dict]) -> str | None:
    found = re.match(r"spec (\d{4}): \S", title)
    if not found:
        return None if FREE.match(title) else "A title starts with 'spec NNNN: ', 'fix: ', 'docs: ', 'test: ', 'ci: ', 'chore: ' or is 'release: vX.Y.Z'"
    spec = all_specs.get(int(found[1]))
    if spec is None:
        return f"There is no spec {found[1]} in docs/specs"
    return None if spec.get("status") in ("approved", "built") else f"Spec {found[1]} is '{spec.get('status')}': the maintainer has to approve it first"


def queue(all_specs: dict[int, dict]) -> list[str]:
    done = {n for n, s in all_specs.items() if s.get("status") == "built"}
    return [f"{n:04} {s['title']}" for n, s in all_specs.items() if s.get("status") == "approved" and done.issuperset(s["depends"])]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title")
    parser.add_argument("--queue", action="store_true")
    options = parser.parse_args()
    found = specs()
    if options.queue:
        print("\n".join(queue(found)) or "nothing is approved and ready")
        return 0
    if options.title is not None:
        wrong = title_problem(options.title, found)
        print(wrong or "title: ok")
        return bool(wrong)
    wrong = problems(found)
    print("\n".join(wrong) or f"specs: ok ({len(found)})")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
