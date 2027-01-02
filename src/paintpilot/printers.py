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
LAST_USED2 = _prusaslicer_data() / "PrusaSlicer/PrusaSlicer.ini"  # where 2.9 keeps its last choice; seen on a Mac only
TITLES = {3: "PrusaSlicer 3.0 (beta), with colour mixes", 2: "PrusaSlicer 2.9, colour changes only"}


def _query(*arguments: str, generation: int = 3) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "answer.json")
        slicer.run(list(arguments), target, 60, *(() if generation == 3 else (generation,)))
        with open(target, encoding="utf-8") as f:
            return json.load(f)


def _ask(generation: int, *arguments: str) -> dict:
    return _query(*arguments) if generation == 3 else _query(*arguments, generation=generation)


@functools.lru_cache(2)
def printers(generation: int = 3) -> tuple[str, ...]:
    """Printers that can change filament during a print; the others cannot print paint."""
    names = {p["name"] for m in _ask(generation, "--query-printer-models")["printer_models"] if m.get("technology", "FFF") == "FFF"
             for v in m.get("variants", []) for p in v.get("printer_profiles", []) if p.get("extruders_cnt", 1) > 1 or "MMU" in p["name"]}
    return tuple(sorted(names))


def short(printer: str) -> str:
    """Prusa XL 5T 0.4, 0.4, 0.4, 0.4, 0.4 becomes Prusa XL 5T, 0.4 mm."""
    found = re.match(r"(.*?) (\d\.\d+)((?: HF)?)(?:, .*)?$", printer)
    if found is None and (old := re.match(r"(?:Original )?(.*?) (HF)?(\d\.\d+) nozzle$", printer)):  # the names of 2.9
        return f"{old[1].replace(' - ', ' ')}, {old[3]} mm{' high flow' if old[2] else ''}"
    return f"{found[1]}, {found[2]} mm{' high flow' if found[3] else ''}" if found else printer


@functools.lru_cache(16)
def settings(printer: str, generation: int = 3) -> dict:
    """Layer heights and filaments for a printer. A layer height is a pair: print profile, tool profile (3.0 only)."""
    if printer not in printers(generation):
        raise PaintError(f"PrusaSlicer {slicer.NAMES[generation]} has no printer {printer!r} that can change filament.")
    layers, filaments = [], {}
    asked = "--query-print-tool-filament-profiles" if generation == 3 else "--query-print-filament-profiles"
    for profile in _ask(generation, asked, "--printer-profile", printer)["print_profiles"]:
        for tool in dict.fromkeys(profile.get("tool_print_profiles") or ["no tool"]):
            layers.append({"print": profile["name"], "tool": tool, "name": (profile["name"] if tool == "no tool" else tool).split("@")[0].strip()})
        for name in profile["filament_profiles"]:
            filaments.setdefault(name.split("@")[0].strip(), name)
    if not layers or not filaments:
        raise PaintError(f"PrusaSlicer has no settings for {short(printer)}.")
    return {"layers": layers, "filaments": filaments}


def _usual(layers: list[str]) -> str:
    """0.20 mm for ordinary prints. 2.9 lists the profiles for soluble and breakaway supports first; those are no start."""
    plain = [n for n in layers if n.startswith("0.20mm") and "SOLUBLE" not in n and "BREAKAWAY" not in n]
    return next((n for n in plain if "SPEED" in n), (plain or [n for n in layers if n.startswith("0.20mm")] or layers)[0])


def _wanted(have, *wishes):
    return next((w for w in wishes if w in have), None)


def _last_used(generation: int = 3) -> tuple[str | None, str | None]:
    """The printer and filament that were last chosen in PrusaSlicer."""
    if generation == 2:
        try:
            chosen = re.search(r"^\[presets\]\n(.*?)(?=^\[|\Z)", LAST_USED2.read_text(encoding="utf-8", errors="replace"), re.M | re.S)
            told = dict(re.findall(r"^(\w+) = (.*)$", chosen.group(1), re.M)) if chosen else {}
            return told.get("printer") or None, (told.get("filament") or "").split("@")[0].strip() or None
        except OSError:
            return None, None
    try:
        told = json.loads(LAST_USED.read_text(encoding="utf-8"))
        return told["hw_config"]["config_name"], (told.get("material_ids") or [None])[0]
    except (OSError, ValueError, KeyError, TypeError):
        return None, None


def generation_for(wanted: str | int | None = None) -> int:
    """Which PrusaSlicer a new project is for: the one asked for, else the last one here when it is still installed,
    else 3.0, or 2.9 when only that is installed."""
    if wanted in (2, 3):
        return wanted
    if wanted:
        found = next((g for g, name in slicer.NAMES.items() if str(wanted).strip() == name), None)
        if found is None:
            raise PaintError(f"There is no PrusaSlicer {wanted!r} here; choose 3.0 or 2.9.")
        return found
    kept = next((g for g, name in slicer.NAMES.items() if library._read(library.FOLDER / "printer.json", {}).get("slicer") == name), None)
    if kept and slicer.has(kept):
        return kept
    return 2 if slicer.available2() and not slicer.available() else 3


def options(printer: str | None = None, slicer_version: str | int | None = None) -> dict:
    """What the page shows, with a choice filled in: the last one here, else the one in PrusaSlicer."""
    generation = generation_for(slicer_version)
    kept = library._read(library.FOLDER / "printer.json", {})
    used, filament = _last_used(generation)
    names = printers(generation)
    if not names:
        raise PaintError(f"PrusaSlicer {slicer.NAMES[generation]} has no printer that can change filament.")
    printer = printer or _wanted(names, kept.get("printer"), used)
    out = {"printers": [{"name": p, "title": short(p)} for p in names], "printer": printer, "slicer": slicer.NAMES[generation],
           "slicers": [{"name": slicer.NAMES[g], "title": TITLES[g], "installed": slicer.has(g)} for g in (3, 2)]}
    if printer is None:
        return out
    have = settings(printer, generation)
    layers = [row["name"] for row in have["layers"]]
    filaments = sorted(have["filaments"], key=lambda f: (not f.startswith("Generic"), f.lower()))
    mine = kept if kept.get("printer") == printer else {}
    return {**out, "layers": layers, "filaments": filaments,
            "layer": _wanted(layers, mine.get("layer")) or _usual(layers),
            "filament": _wanted(filaments, mine.get("filament"), filament, "Generic PLA") or filaments[0]}


def create(mesh: str, project: str, printer: str | None = None, layer: str | None = None, filament: str | None = None, scale: float = 1.0,
           slicer_version: str | int | None = None) -> dict:
    """Make a project; what is not given is filled in as in ``options``."""
    generation = generation_for(slicer_version)
    chosen = options(printer, generation)
    if chosen["printer"] is None:
        raise PaintError("Say which printer it is for: " + ", ".join(printers(generation)))
    printer, have = chosen["printer"], settings(chosen["printer"], generation)
    layer, filament = layer or chosen["layer"], filament or chosen["filament"]
    row = next((r for r in have["layers"] if r["name"] == layer), None)
    if row is None or filament not in have["filaments"]:
        raise PaintError(f"{short(printer)} has no {layer if row is None else filament!r}.")
    if generation == 2:
        slicer.create_project2(mesh, project, printer, row["print"], have["filaments"][filament], scale)
    else:
        slicer.create_project(mesh, project, printer, row["print"], row["tool"], have["filaments"][filament], scale)
    choice = {"printer": printer, "layer": layer, "filament": filament, "slicer": slicer.NAMES[generation]}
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
