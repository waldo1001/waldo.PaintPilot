"""How many of the spots that a user marked does a check list, and how much does it list for nothing?

    uv run python tools/case.py CASE.zip [--check NAME]... [--try MODULE:FUNCTION]... [--start ID] [--end ID] [--near MM] [--json OUT]

CASE.zip is a learning case that the app saved. The paint is put back to where it was before the first marked spot, and
the checks are run on it and scored against the marks and against what was repaired since. Nothing is saved, and the
case stays as it is. A check is a function ``check(session) -> list`` of places, each a dict with ``triangles`` (their
numbers) and ``color`` (the colour it proposes, or None). ``--try`` scores a function of your own, from a module in the
current folder or on the path. Without ``--check`` and ``--try`` the five checks of today run.
"""

from __future__ import annotations

import argparse
import functools
import importlib
import json
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from paintpilot import cases, leftovers, memory, smooth
from paintpilot.session import Session

LOST = "The history does not fit the project in this case."


def colours(session: Session) -> np.ndarray:
    """One colour per triangle: of a split one the colour with the most area."""
    out = session.paint.states.astype(np.int64)
    leaves = session.paint.leaves()
    if len(leaves.root):
        keys, back = np.unique(leaves.root.astype(np.int64) * 256 + leaves.state, return_inverse=True)
        area = np.bincount(back, weights=leaves.area)
        order = np.lexsort((area, keys // 256))
        last = order[np.r_[np.diff(keys[order] // 256) != 0, True]]
        out[keys[last] // 256] = keys[last] % 256
    return out


def count(places: list[dict]) -> int:
    """A place stands for one, but the tour says how many close-ups it was."""
    return sum(place.get("count", 1) for place in places)


def _listed(ask, place) -> list[dict]:
    """Every row of a tool that gives nine at a time."""
    places, go_on = [], False
    while True:
        out = ask(limit=9, go_on=go_on)
        places += [place(row) for row in out["parts"]]
        go_on = True
        if not out["left"]:
            return places


def half_painted(session: Session) -> list[dict]:
    places = []
    for detail in ("medium", "fine"):
        labels, now = session._parts(detail), colours(session)

        def place(row):
            wrong = (labels == row["part"]) & (now != row["main_color"])
            return {"triangles": np.flatnonzero(wrong), "color": row["main_color"]}

        places += _listed(functools.partial(session.half_painted, detail=detail), place)
    return places


def odd_parts(session: Session) -> list[dict]:
    labels = session._parts("medium")
    return _listed(functools.partial(session.odd_parts, detail="medium"),
                   lambda row: {"triangles": np.flatnonzero(labels == row["part"]), "color": row["other_color"]})


def islands(session: Session) -> list[dict]:
    """What ``find_patches`` could list, not its first nine: every one-colour area of 0.05 to 20 mm2."""
    leaves, n = session.paint.leaves(), len(session.mesh.triangles)
    label, found, _ = smooth.patches(session.mesh.neighbors, session.paint.states, leaves.state, *session.paint.links())
    used = np.flatnonzero(label >= 0)
    root = np.concatenate([np.arange(n), leaves.root])[used]
    area = np.concatenate([session.mesh.areas, leaves.area])[used]
    label = label[used]
    size = np.bincount(label, weights=area, minlength=found)
    wanted = (size <= 20.0) & (size >= 0.05)
    wanted[label[session._streaked()[root]]] = False
    order = np.argsort(label, kind="stable")
    first = np.searchsorted(label[order], np.arange(found + 1))
    return [{"triangles": np.unique(root[order[first[k] : first[k + 1]]]), "color": None} for k in np.flatnonzero(wanted)]


def tour(session: Session) -> list[dict]:
    """Every triangle that one of the close-ups of ``inspect`` shows first."""
    session.begin_tour()
    while True:
        out = session.inspect()
        if not out["left"]:
            break
    shown = np.isin(session.tour[2], list(session.toured))
    return [{"triangles": np.flatnonzero(shown), "color": None, "count": out["stops"]}]


def after_message(session: Session, before: dict | None) -> list[dict]:
    """The check of the app after a message, on the paint of before it. ``before`` is that of the message before."""
    if before is None:
        return []
    found = leftovers.find(session, *session.as_it_was(**before)[:2])
    return [{"triangles": place.roots, "color": place.beside} for place in found]


CHECKS = {"half_painted": half_painted, "odd_parts": odd_parts, "islands": islands, "tour": tour}
NAMES = (*CHECKS, "after_message")


def score(session: Session, places: list[dict], marked: list[dict], end: np.ndarray, repaired: np.ndarray, near: float) -> dict:
    """The columns of one check. ``marked`` are the marks that count."""
    areas, n = session.mesh.areas, len(session.mesh.triangles)
    listed, agree, other = (np.zeros(n, bool) for _ in range(3))
    for place in places:
        mine = np.asarray(place["triangles"], np.int64)
        listed[mine] = True
        if place["color"] is not None:
            hit = mine[repaired[mine]]
            agree[hit[end[hit] == place["color"]]] = True
            other[hit[end[hit] != place["color"]]] = True
    found = 0
    if marked and listed.any():
        centres = cKDTree(session.mesh.centers[listed])
        found = sum(bool(listed[spot["triangle"]]) or centres.query(spot["point"])[0] <= near for spot in marked)
    total = float(areas[repaired].sum())

    def mm2(mask):
        return round(float(areas[mask].sum()), 2)

    return {
        "places": count(places), "listed_mm2": mm2(listed), "marks": {"found": found, "of": len(marked)},
        "agree_mm2": mm2(agree), "other_mm2": mm2(other), "kept_mm2": mm2(listed & ~repaired),
        "repaired_percent": round(100 * float(areas[listed & repaired].sum()) / total, 1) if total else 0.0,
    }


def _message(users: list[dict], number) -> int:
    """Where the message of the user with this id is."""
    for i, message in enumerate(users):
        if message["id"] == number:
            return i
    raise SystemExit(f"There is no such message: {number}")


def _before(message: dict) -> dict:
    """How the model was when the message was sent. A message from before the history was lost cannot say it."""
    if not message.get("before"):
        raise SystemExit(LOST)
    return message["before"]


def _opened(case_file: Path, room: Path) -> tuple[Session, dict, list[dict]]:
    """The case in a session: what case.json says, and the messages of the user."""
    with zipfile.ZipFile(case_file) as z:
        told = json.loads(z.read("case.json"))
        if told.get("format") != cases.FORMAT:
            raise SystemExit("This case was made by another version of PaintPilot.")
        project, history = room / "project.3mf", room / "history.zip"  # read by name, never extracted
        project.write_bytes(z.read("project.3mf"))
        history.write_bytes(z.read("history.zip"))
    session = Session()
    session.open(str(project))
    if not memory.recall(session, None, history).get("steps"):
        raise SystemExit(LOST)
    with zipfile.ZipFile(history) as z:
        messages = json.loads(z.read("project.json"))["chat"]["messages"]
    return session, told, [m for m in messages if m["who"] == "you"]


def _tried(name: str):
    module, _, function = name.partition(":")
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    return getattr(importlib.import_module(module), function)


def run(options: argparse.Namespace, room: Path) -> dict:
    session, told, users = _opened(options.case, room)
    if options.start is None:
        start = next((i for i, m in enumerate(users) if m.get("spots")), None)
        if start is None:
            raise SystemExit(f"There is no such message: {options.start}")
    else:
        start = _message(users, options.start)
    stop = len(users)
    if options.end is not None:
        stop = _message(users, options.end)
        if stop <= start:
            raise SystemExit(f"There is no such message: {options.end}")
        session.restore(**_before(users[stop]))
    end = colours(session)
    session.restore(**_before(users[start]))
    now = colours(session)
    spots = [spot for message in users[start:stop] for spot in message.get("spots") or []]
    marked = [spot for spot in spots if now[spot["triangle"]] == spot["color"]]
    repaired = now != end

    names = options.check or ([] if options.tried else list(NAMES))
    previous = _before(users[start - 1]) if start and "after_message" in names else None
    checks = {**CHECKS, "after_message": functools.partial(after_message, before=previous)}
    wanted = [(name, checks[name]) for name in names] + [(name, _tried(name)) for name in options.tried or []]
    paint = memory.digest(session.paint.states, session.paint.trees)
    rows = []
    for name, check in wanted:
        began = time.monotonic()
        places = check(session)
        seconds = time.monotonic() - began
        if memory.digest(session.paint.states, session.paint.trees) != paint:
            raise SystemExit(f"The check {name} changed the paint.")
        rows.append({"name": name, **score(session, places, marked, end, repaired, options.near), "seconds": round(seconds, 1)})
    return {
        "case": {"name": told["name"], "triangles": told["triangles"]}, "start": users[start]["id"], "end": options.end,
        "marks": {"counting": len(marked), "all": len(spots)},
        "repaired_mm2": round(float(session.mesh.areas[repaired].sum()), 2), "checks": rows,
    }


COLUMNS = ("places", "listed_mm2", "marks", "agree_mm2", "other_mm2", "kept_mm2", "repaired_percent", "seconds")


def table(out: dict) -> str:
    marks = out["marks"]
    end = "the end of the history" if out["end"] is None else f"message {out['end']}"
    lines = [
        f"case: {out['case']['name']}, {out['case']['triangles']} triangles",
        f"start: message {out['start']}, end: {end}",
        f"marks: {marks['counting']} of {marks['all']} count, {marks['all'] - marks['counting']} not there at the start",
        f"repaired: {out['repaired_mm2']} mm2",
    ]
    rows = [["check", *COLUMNS]]
    for row in out["checks"]:
        shown = {**row, "marks": f"{row['marks']['found']} of {row['marks']['of']}"}
        rows.append([row["name"], *(str(shown[c]) for c in COLUMNS)])
    wide = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    lines += ["  ".join(cell.ljust(w) if not i else cell.rjust(w) for i, (cell, w) in enumerate(zip(r, wide))) for r in rows]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("case", type=Path, metavar="CASE.zip")
    parser.add_argument("--check", action="append", choices=NAMES, metavar="NAME", help=", ".join(NAMES))
    parser.add_argument("--try", action="append", dest="tried", metavar="MODULE:FUNCTION")
    parser.add_argument("--start", type=int, metavar="ID")
    parser.add_argument("--end", type=int, metavar="ID")
    parser.add_argument("--near", type=float, default=0.3, metavar="MM")
    parser.add_argument("--json", type=Path, metavar="OUT")
    options = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as room:
        out = run(options, Path(room))
    if options.json:
        options.json.write_text(json.dumps(out, indent=2), encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):  # a model name can hold a letter that the code page of Windows has not
        sys.stdout.reconfigure(errors="replace")
    print(table(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
