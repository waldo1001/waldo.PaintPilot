"""Things that outlive one project: the filaments the user owns, and looks to use on other models."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import sys
from pathlib import Path

from . import mixing
from .errors import PaintError
from .palette import hexa, rgb


def _folder() -> Path:
    """Where a program keeps its data on this system."""
    if own := os.environ.get("PAINTPILOT_DATA"):
        return Path(own)
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/PaintPilot"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home())) / "PaintPilot"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "paintpilot"


FOLDER = _folder()


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".new")
    fresh.write_text(json.dumps(data, indent=1), encoding="utf-8")
    fresh.replace(path)


def _read(path: Path, other):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return other


# ---------------------------------------------------------------- filaments


def filaments() -> list[dict]:
    return _read(FOLDER / "filaments.json", [])


def add_filament(name: str, color: str) -> list[dict]:
    name = " ".join(name.split())[:60]
    if not name:
        raise PaintError("Give the filament a name, such as Galaxy Black.")
    rows = [f for f in filaments() if f["name"].lower() != name.lower()] + [{"name": name, "color": hexa(rgb(color))}]
    rows.sort(key=lambda f: f["name"].lower())
    _write(FOLDER / "filaments.json", rows)
    return rows


def remove_filament(name: str) -> list[dict]:
    rows = [f for f in filaments() if f["name"] != name]
    _write(FOLDER / "filaments.json", rows)
    return rows


def nearest(color: str, count: int = 3) -> list[dict]:
    """The user's own filaments that come closest to a colour."""
    rows = filaments()
    if not rows:
        return []
    off = mixing.distance(mixing.lab([f["color"] for f in rows]), mixing.lab([hexa(rgb(color))])[0])
    return [{**rows[i], "distance": round(float(off[i]), 1)} for i in off.argsort(kind="stable")[:count]]


# ---------------------------------------------------------------- looks


def _place(name: str) -> Path:
    return FOLDER / "looks" / (re.sub(r"[^\w -]", "_", name)[:60] + ".json")


def looks() -> list[str]:
    return sorted((_read(f, {}).get("name", f.stem) for f in (FOLDER / "looks").glob("*.json")), key=str.lower)


def save_look(session, name: str) -> list[str]:
    """Colours, what they are used for, and two pictures of the open model."""
    name = " ".join(name.split())[:60]
    if not name:
        raise PaintError("Give the look a name, such as Captain.")
    with session.lock:
        session._need_project()
        shares = {row["color"]: row["percent"] for row in session.stats()["colors"]}
        pictures = []
        for view in ("front_left", "back_right"):
            shot = session.look(view, width=800, height=800)
            data = io.BytesIO()
            session.picture(shot, grid=False).save(data, "JPEG", quality=85)
            session.cameras.pop(shot), session.styles.pop(shot), session.frames.pop(shot, None)
            pictures.append(base64.b64encode(data.getvalue()).decode())
        # A look has no second colours: those depend on the heights of one model.
        used = [e for e in session.palette.entries() if e["kind"] == "toolhead" or (e["kind"] != "later" and shares.get(e["id"]))]
        _write(_place(name), {
            "name": name, "toolheads": list(session.palette.colors), "pictures": pictures,
            "colors": [{**e, "percent": shares.get(e["id"], 0)} for e in used],
            "things": [{"name": t["name"], "color": t["color"]} for t in session.things()],
        })
    return looks()


def remove_look(name: str) -> list[str]:
    _place(name).unlink(missing_ok=True)
    return looks()


def use_look(session, name: str) -> tuple[str, list[str]]:
    """Load the filaments and mixes of a look into the open project. Returns what to tell the agent, and the pictures."""
    look = _read(_place(name), None)
    if look is None:
        raise PaintError(f"There is no look {name!r}")
    with session.lock:
        session._need_project()
        if len(look["toolheads"]) != session.palette.tools:
            raise PaintError(f"That look is made for {len(look['toolheads'])} toolheads, this printer has {session.palette.tools}.")
        for tool, color in enumerate(look["toolheads"], 1):
            if session.palette.colors[tool - 1] != color:
                session.set_toolhead_color(tool, color)
        here = {}
        for entry in look["colors"]:
            if entry["kind"] == "toolhead":
                here[entry["id"]] = entry["id"]
                continue
            recipe = {(c["extruder"], round(100 * c["ratio"])) for c in entry["components"] if "ratio" in c}
            if len(recipe) < 2:
                continue  # a gradient; those are not made here
            have = next((m["id"] for m in session.palette.mixes if {(c["extruder"], round(100 * c.get("ratio", 0))) for c in m["components"]} == recipe), None)
            if not session.palette.can_mix:  # PrusaSlicer 2.9: the toolhead that comes closest
                here[entry["id"]] = mixing.match(session.palette.colors, entry["color"], 1, False)["options"][0]["parts"][0]["toolhead"]
                continue
            here[entry["id"]] = have or session.define_mix([(t, r) for t, r in recipe])["id"]
        rows = [f"{here[e['id']]} {e['color']} ({e['percent']}% of that model)" for e in look["colors"] if e["id"] in here]
        things = [f"{t['name']}: colour {here[t['color']]}" for t in look["things"] if t["color"] in here]
    told = (f"This model must get the look \"{look['name']}\", of another part of the same kit. The first two pictures of this message show that part, painted. "
            f"Its filaments and mixes are loaded here, with these palette numbers: {'; '.join(rows)}. "
            + (f"There, these things had these colours: {'; '.join(things)}. " if things else "")
            + "Give the same kind of thing the same colour here.")
    return told, look["pictures"]
