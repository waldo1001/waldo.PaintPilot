"""Which mix of the loaded filaments comes closest to a wanted colour.

PrusaSlicer computes the colour it shows for a mix itself, and does so for hundreds of mixes in about a second. So
PaintPilot asks it instead of guessing. Without PrusaSlicer the estimate of ``palette.blend`` is used.
Both are predictions: how a mix looks in plastic, only a test print tells.
"""

from __future__ import annotations

import itertools
import os
import struct
import subprocess
import sys
import tempfile
import threading

import numpy as np

from . import project3, slicer
from .palette import blend, rgb

BATCH = 240  # numbers up to 255 are free for mixes, the first ones are toolheads
SAME, CLOSE, NEAR = 2.5, 6.0, 12.0  # distance in OKLab x 100; about 2 is just visible
_known: dict[tuple, str] = {}
_lock = threading.Lock()

_LMS = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]])
_LAB = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099], [0.0259040371, 0.7827717662, -0.8086757660]])


def lab(colors: list[str]) -> np.ndarray:
    """OKLab times 100: lightness, green to red, blue to yellow. Equal distances look about equally different."""
    s = np.array([rgb(c) for c in colors], np.float64) / 255
    linear = np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)
    return np.cbrt(linear @ _LMS.T) @ _LAB.T * 100


def _key(colors: list[str], parts) -> tuple:
    """The same filament colours in the same shares, whatever toolhead they are in."""
    return tuple((colors[t - 1].upper(), round(100 * r)) for t, r in parts)


def _tiny_project() -> str:
    """A small tetrahedron as a project, made once: PrusaSlicer wants a model to go with the mixes."""
    settings = slicer.settings_folder()
    path = os.path.join(settings, "mixing.3mf")
    if not os.path.exists(path):
        os.makedirs(settings, exist_ok=True)
        corners = np.array([(0, 0, 0), (20, 0, 0), (0, 20, 0), (0, 0, 20)], np.float32)
        faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
        with tempfile.TemporaryDirectory(dir=settings) as folder:  # on the same disk, or it cannot be moved
            mesh, made = os.path.join(folder, "mixing.stl"), os.path.join(folder, "mixing.3mf")
            with open(mesh, "wb") as f:
                f.write(b"\0" * 80 + struct.pack("<I", len(faces)))
                for face in faces:
                    f.write(struct.pack("<12fH", 0, 0, 0, *corners[list(face)].ravel(), 0))
            slicer.create_project(mesh, made)
            os.replace(made, path)
    return path


def _ask(colors: list[str], recipes: list) -> list[str | None]:
    source = _tiny_project()
    tools = len(project3.read(source).colors)
    found: list[str | None] = []
    with tempfile.TemporaryDirectory() as folder:
        for start in range(0, len(recipes), BATCH):
            batch = recipes[start : start + BATCH]
            mixes = [
                {"id": tools + 1 + i, "kind": "fullspectrum", "components": [{"extruder": t, "ratio": r} for t, r in parts]}
                for i, parts in enumerate(batch)
            ]
            asked, answered = os.path.join(folder, "in.3mf"), os.path.join(folder, "out.3mf")
            project3.write(source, asked, {}, mixes, (colors + ["#FFFFFF"] * tools)[:tools])
            slicer.run([asked, "--export-3mf"], answered, 60)
            theirs = {m["id"]: m.get("color") for m in project3.read(answered).mixes}
            found += [theirs.get(m["id"]) for m in mixes]
    return found


def _groups(recipes: list, most: int = 5) -> list[tuple[list[int], list[int]]]:
    """Spread recipes over groups of at most five filaments, for that is what the project we ask with has."""
    groups: list[tuple[list[int], list[int]]] = []
    for i, recipe in enumerate(recipes):
        need = [t for t, _ in recipe]
        fits = [g for g in groups if len({*g[0], *need}) <= most]
        group = next((g for g in fits if set(need) <= set(g[0])), fits[0] if fits else None)
        if group is None:
            groups.append(group := ([], []))
        group[0].extend(t for t in need if t not in group[0])
        group[1].append(i)
    return groups


def look_up(colors: list[str], recipes: list) -> bool:
    """Make the colours of these mixes known. False when PrusaSlicer could not tell."""
    with _lock:
        new = [r for r in recipes if _key(colors, r) not in _known]
        if not new:
            return True
        if not slicer.available():
            return False
        try:
            answers = [None] * len(new)
            for tools, rows in _groups(new):
                small = [tuple((tools.index(t) + 1, r) for t, r in new[i]) for i in rows]
                for i, color in zip(rows, _ask([colors[t - 1] for t in tools], small)):
                    answers[i] = color
        except (slicer.SlicerError, subprocess.SubprocessError, OSError, ValueError, KeyError) as error:
            print(f"PaintPilot: PrusaSlicer did not tell the colours of the mixes: {error}", file=sys.stderr)
            return False
        for recipe, color in zip(new, answers):
            if color:
                _known[_key(colors, recipe)] = color.upper()
        return all(answers)


def color_of(colors: list[str], parts) -> str:
    """What a mix looks like: as PrusaSlicer shows it when that is known, else the estimate."""
    return _known.get(_key(colors, parts)) or blend([colors[t - 1] for t, _ in parts], [r for _, r in parts])


def recipes(tools: int) -> list:
    """Mixes of two in steps of 5 percent and of three in steps of 10, never less than 10 percent of one."""
    out = [((a, s / 100), (b, 1 - s / 100)) for a, b in itertools.combinations(range(1, tools + 1), 2) for s in range(10, 95, 5)]
    for three in itertools.combinations(range(1, tools + 1), 3):
        out += [tuple(zip(three, (i / 10, j / 10, (10 - i - j) / 10))) for i in range(1, 9) for j in range(1, 10 - i)]
    return out


def distance(got: np.ndarray, wanted: np.ndarray) -> np.ndarray:
    """How different colours look. A wrong tint counts double: a dark brown that is too light is still a brown, a purple is not."""
    light = got[..., 0] - wanted[0]
    strong = np.hypot(got[..., 1], got[..., 2]) - np.hypot(wanted[1], wanted[2])
    tint = np.maximum(((got[..., 1:] - wanted[1:]) ** 2).sum(-1) - strong**2, 0)
    return np.sqrt(light**2 + strong**2 + 4 * tint)


def difference(got: np.ndarray, wanted: np.ndarray) -> list[str]:
    """In words: how the first colour differs from the wanted one."""
    words = []
    if abs(got[0] - wanted[0]) > 2.5:
        words.append("lighter" if got[0] > wanted[0] else "darker")
    strong, asked = np.hypot(*got[1:]), np.hypot(*wanted[1:])
    if abs(strong - asked) > 2:
        words.append("stronger" if strong > asked else "greyer")
    if min(strong, asked) > 2:
        turn = np.degrees(np.arccos(np.clip(got[1:] @ wanted[1:] / (strong * asked), -1, 1)))
        if turn > 12:
            shift = got[1:] - wanted[1:]
            names = ("redder", "greener") if abs(shift[0]) > abs(shift[1]) else ("yellower", "bluer")
            words.append(names[0] if max(shift, key=abs) > 0 else names[1])
    return words


def match(colors: list[str], wanted: str, count: int = 5, mixes: bool = True) -> dict:
    """The toolheads and mixes that come closest to a colour, best first. Without ``mixes`` only toolheads."""
    options = [((t, 1.0),) for t in range(1, len(colors) + 1)] + (recipes(len(colors)) if mixes else [])
    exact = look_up(colors, options[len(colors):])
    shown = [colors[o[0][0] - 1] if len(o) == 1 else color_of(colors, o) for o in options]
    target, every, loaded = lab([wanted])[0], lab(shown), lab(colors)
    off = distance(every, target)
    # Simple recipes win when it hardly shows. Filaments that differ much in lightness may show as fine stripes.
    gap = np.array([np.ptp([loaded[t - 1][0] for t, _ in o]) for o in options])
    cost = off + np.array([0.0, 0.7, 1.5])[[len(o) - 1 for o in options]] + np.maximum(gap - 35, 0) * 0.03
    chosen: list[int] = []
    for i in np.argsort(cost, kind="stable"):
        # no five recipes that look the same
        if all(np.linalg.norm(every[i] - every[j]) > 1.5 or len(options[i]) < len(options[j]) for j in chosen):
            chosen.append(int(i))
        if len(chosen) == count:
            break
    def told(i: int) -> dict:
        return {
            "color": shown[i], "distance": round(float(off[i]), 1),
            "fit": "same" if off[i] < SAME else "close" if off[i] < CLOSE else "visibly off" if off[i] < NEAR else "another colour",
            "compared_with_wanted": difference(every[i], target),
        }

    rows = []
    for i in chosen:
        row = {"parts": [{"toolhead": t, "ratio": round(r, 2)} for t, r in options[i]], **told(i)}
        if gap[i] > 45:
            row["note"] = "light and dark filament: may show as fine stripes"
        rows.append(row)
    single = int(np.argmin(off[:len(colors)]))  # the options start with the toolheads alone
    return {"wanted": "#" + wanted.lstrip("#").upper(), "colors_from": "PrusaSlicer" if exact else "own estimate", "options": rows,
            "plain": {"toolhead": single + 1, **told(single)}}
