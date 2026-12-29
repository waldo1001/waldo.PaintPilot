"""Which printer a new project is for. PrusaSlicer itself says what there is; the user chooses once."""

from __future__ import annotations

import functools
import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from . import library, slicer
from .errors import PaintError


def _prusaslicer_data() -> Path:
    """Where the betas keep the settings of the user."""
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


LAST_USED = _prusaslicer_data() / "PrusaSlicer3-dev/presets/preset-last-selection.json"


def _query(*arguments: str) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "answer.json")
        slicer.run(list(arguments), target, 60)
        with open(target, encoding="utf-8") as f:
            return json.load(f)


@functools.lru_cache(1)
def printers() -> tuple[str, ...]:
    """Printers that can change filament during a print; the others cannot print paint."""
    names = {p["name"] for m in _query("--query-printer-models")["printer_models"] if m.get("technology") == "FFF"
             for v in m.get("variants", []) for p in v.get("printer_profiles", []) if p.get("extruders_cnt", 1) > 1 or "MMU" in p["name"]}
    return tuple(sorted(names))


def short(printer: str) -> str:
    """Prusa XL 5T 0.4, 0.4, 0.4, 0.4, 0.4 becomes Prusa XL 5T, 0.4 mm."""
    found = re.match(r"(.*?) (\d\.\d+)((?: HF)?)(?:, .*)?$", printer)
    return f"{found[1]}, {found[2]} mm{' high flow' if found[3] else ''}" if found else printer


@functools.lru_cache(16)
def settings(printer: str) -> dict:
    """Layer heights and filaments for a printer. A layer height is a pair: print profile, tool profile."""
    if printer not in printers():
        raise PaintError(f"PrusaSlicer has no printer {printer!r} that can change filament.")
    layers, filaments = [], {}
    for profile in _query("--query-print-tool-filament-profiles", "--printer-profile", printer)["print_profiles"]:
        for tool in dict.fromkeys(profile.get("tool_print_profiles") or ["no tool"]):
            layers.append({"print": profile["name"], "tool": tool, "name": (profile["name"] if tool == "no tool" else tool).split("@")[0].strip()})
        for name in profile["filament_profiles"]:
            filaments.setdefault(name.split("@")[0].strip(), name)
    if not layers or not filaments:
        raise PaintError(f"PrusaSlicer has no settings for {short(printer)}.")
    return {"layers": layers, "filaments": filaments}


def _wanted(have, *wishes):
    return next((w for w in wishes if w in have), None)


def _last_used() -> tuple[str | None, str | None]:
    """The printer and filament that were last chosen in PrusaSlicer."""
    try:
        told = json.loads(LAST_USED.read_text(encoding="utf-8"))
        return told["hw_config"]["config_name"], (told.get("material_ids") or [None])[0]
    except (OSError, ValueError, KeyError, TypeError):
        return None, None


def options(printer: str | None = None) -> dict:
    """What the page shows, with a choice filled in: the last one here, else the one in PrusaSlicer."""
    kept = library._read(library.FOLDER / "printer.json", {})
    used, filament = _last_used()
    names = printers()
    if not names:
        raise PaintError("PrusaSlicer has no printer that can change filament.")
    printer = printer or _wanted(names, kept.get("printer"), used)
    out = {"printers": [{"name": p, "title": short(p)} for p in names], "printer": printer}
    if printer is None:
        return out
    have = settings(printer)
    layers = [row["name"] for row in have["layers"]]
    filaments = sorted(have["filaments"], key=lambda f: (not f.startswith("Generic"), f.lower()))
    mine = kept if kept.get("printer") == printer else {}
    return {**out, "layers": layers, "filaments": filaments,
            "layer": _wanted(layers, mine.get("layer")) or next((n for n in layers if n.startswith("0.20mm")), layers[0]),
            "filament": _wanted(filaments, mine.get("filament"), filament, "Generic PLA") or filaments[0]}


def create(mesh: str, project: str, printer: str | None = None, layer: str | None = None, filament: str | None = None, scale: float = 1.0) -> dict:
    """Make a project; what is not given is filled in as in ``options``."""
    chosen = options(printer)
    if chosen["printer"] is None:
        raise PaintError("Say which printer it is for: " + ", ".join(printers()))
    printer, have = chosen["printer"], settings(chosen["printer"])
    layer, filament = layer or chosen["layer"], filament or chosen["filament"]
    row = next((r for r in have["layers"] if r["name"] == layer), None)
    if row is None or filament not in have["filaments"]:
        raise PaintError(f"{short(printer)} has no {layer if row is None else filament!r}.")
    slicer.create_project(mesh, project, printer, row["print"], row["tool"], have["filaments"][filament], scale)
    choice = {"printer": printer, "layer": layer, "filament": filament}
    library._write(library.FOLDER / "printer.json", choice)
    return choice


def same_as(mesh: str, project: str, example: str) -> None:
    """Make a project for the same printer, layer height and filament as another project."""
    with zipfile.ZipFile(example) as z:
        preset = json.loads(z.read("Metadata/PrusaSlicer3_project.json"))["config_containers"][0]["preset"]
    try:
        slicer.create_project(mesh, project, preset["hw_config"]["config_name"], preset["print"]["name"], preset["tools"][0]["name"], preset["materials"][0]["name"])
    except (KeyError, IndexError, TypeError) as error:
        raise PaintError("The printer settings of this project cannot be read.") from error
