"""One open project with its paint, views and history. All interfaces drive this class."""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np
from PIL import Image

from . import kernels, library, mixing, printers, project2, project3, projects, smooth, tour
from . import mesh as meshes
from . import streaks as streaking
from . import view as views
from .aftercare import Aftercare
from .errors import PaintError
from .paint import ALL_STATES, Change, PaintState
from .palette import Palette, hexa, later_number, rgb
from .parttools import PartTools

NO_POLYGON = np.zeros((0, 2), np.float64)
FRAMES_KEPT = 12
HAIR = 1e-3  # mm; corners and layers that are this close are at the same height
MOVED = "The model was moved or resized in the file since it was opened. Open the file again"
SAME = 5e-5  # mm; PrusaSlicer compares a layer and the height of a change to 1e-4
KEPT_AS_TOOLHEAD = ("Nothing is painted with these mixes, but an object, a part or a print setting has them as its toolhead, so they stay. "
                    "To remove them, the user first chooses another toolhead there in PrusaSlicer.")


@dataclass
class Operation:
    number: int
    text: str
    color: int
    inverse: list[Change]
    area: float
    redo: list[Change] | None = None
    palette: list | None = None  # [colours, mixes, second colours] before and after, when the operation changed them


class Session(PartTools, Aftercare):
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.project: project3.Project | None = None
        self.version = 0  # goes up with every visible change, for viewers
        self.opened = 0
        self.viewer: str | None = None
        self.in_message = False  # the chat is working on a message
        self.shown_at: tuple | None = None  # how the model was when ``inspect`` had shown all of it

    # ------------------------------------------------------------ project

    def open(self, path: str) -> dict:
        with self.lock:
            path = os.path.abspath(os.path.expanduser(path))
            if not os.path.exists(path):
                raise PaintError(f"{path} does not exist")
            if os.path.getsize(path) == 0:
                raise PaintError(f"{path} is empty. In Dropbox: make the file available offline first.")
            with np.errstate(all="ignore"):  # numbers too large to work with are refused below, not warned about
                project = projects.read(path)
                vertices, triangles, mirrored, ranges = [], [], [], []
                first_vertex = first = 0
                for part in project.parts:
                    world = part.vertices @ part.matrix[:3, :3].T + part.matrix[:3, 3]
                    vertices.append(world)
                    triangles.append(part.triangles + first_vertex)
                    mirrored.append(np.full(len(part.triangles), np.linalg.det(part.matrix[:3, :3]) < 0))
                    ranges.append((first, len(part.triangles)))
                    first_vertex += len(world)
                    first += len(part.triangles)
                mesh = meshes.build(np.concatenate(vertices), np.concatenate(triangles), np.concatenate(mirrored))
                size = np.ptp(mesh.vertices, axis=0), mesh.areas.sum()
            if not all(np.isfinite(value).all() for value in size):  # nothing could be shown or measured
                raise project3.damaged(path, ValueError("the model has no finite size"))
            paint = PaintState(mesh)
            try:  # the paint strings, colours and mixes of the file are only understood here
                for part, (start, count) in zip(project.parts, ranges):
                    if part.paint and max(part.paint) >= count:
                        raise PaintError(f"The paint of {part.name} does not fit its mesh")
                    paint.load(part.paint, start)
                palette = Palette(project.colors, project.filaments, project.mixes, project.later, project.generation == 3)
                mixing.look_up(palette.colors, palette.recipes())
                palette.table()  # every colour and mix must have a colour to show
            except PaintError:
                raise
            except project3.BROKEN as error:
                raise project3.damaged(path, error) from error
            self.project, self.mesh, self.paint, self.ranges = project, mesh, paint, ranges
            self.palette = palette
            self._measure_heights()
            self.has_changes = bool(project.later)  # the file has colour changes that saving must keep up to date
            self.foreign: dict[int, tuple] = {}  # toolhead: a change made elsewhere that stays where it is
            # What the page tells about the colour changes of the file; "until saved" goes when saving has put it right.
            self.change_notes: list[str] = [project.change_note] if project.change_note else []
            self.until_saved: list[str] = []
            self.moved = False  # by another program: the open model then has the old heights
            self._open_changes()
            self.cameras: dict[str, views.Camera] = {}
            self.frames: OrderedDict[str, views.Frame] = OrderedDict()
            self.styles: dict[str, str] = {}
            self.labels: dict[float, np.ndarray] = {}
            self.part_tree = None  # found when first asked for
            self.part_labels: dict = {}
            self.tour = None
            self.tour_fixed = 0  # the stops of the tour that do not depend on the paint
            self.extra_at: tuple | None = None  # the width and paint the other stops were planned for
            self.streaked = None
            self.toured: set[int] = set()
            self.close_ups = 0  # how many inspect has shown since the model was opened; it never goes down
            self.shown_at = None
            self.rows_shown: dict[str, set] = {}  # tool: the rows of its list that were shown, for go_on
            self.banded = np.zeros(len(mesh.triangles), np.bool_)  # has several colours on purpose
            self.region_sets: dict[tuple[str, float], list[int]] = {}
            self.done: list[Operation] = []
            self.undone: list[Operation] = []
            self.counter = self.operations = 0
            self.settings_changed = False
            self.names: dict[str, dict] = {}  # things on the model the user or the agent gave a name
            self.painted: dict[int, list] = {}  # operation number: what it painted, until the names are given
            self.variations: list[dict] = []
            self.saved_at = None
            self.as_opened = self.first = self.moment()
            self.saved_paint = self._digest()
            self.stamp = os.stat(path).st_mtime_ns
            self._heights_moved()
            self.version += 1
            self.opened += 1
            return self.info()

    def _need_project(self) -> None:
        if self.project is None:
            raise PaintError("No project is open. Use open_project first.")

    def info(self) -> dict:
        self._need_project()
        low, high = self.mesh.bounds
        return {
            "path": self.project.path,
            "printer": self.project.printer,
            "saved_by": self.project.application,
            "slicer": projects.NAMES[self.project.generation],
            "colour_mixes": self.palette.can_mix,
            "size_mm": [round(float(v), 1) for v in high - low],
            "parts": [
                {"part": i + 1, "name": p.name, "triangles": count, "prints_unpainted_with_toolhead": p.extruder}
                for i, (p, (_, count)) in enumerate(zip(self.project.parts, self.ranges))
            ],
            "palette": self.entries(),
            "warnings": self.project.warnings,
            "live_viewer": self.viewer,
        }

    def create(self, mesh_path: str, project_path: str, scale: float = 1.0, printer=None, layer=None, filament=None, slicer=None) -> dict:
        mesh_path, project_path = (os.path.abspath(os.path.expanduser(p)) for p in (mesh_path, project_path))
        if not os.path.exists(mesh_path):
            raise PaintError(f"{mesh_path} does not exist")
        if os.path.exists(project_path):
            raise PaintError(f"{project_path} exists already, choose another name")
        made = printers.create(mesh_path, project_path, printer, layer, filament, scale, slicer)
        return {**self.open(project_path), "made_for": made}

    def save(self, path: str | None = None, overwrite_newer: bool = False) -> dict:
        with self.lock:
            self._need_project()
            source = self.project.path
            target = os.path.abspath(os.path.expanduser(path)) if path else source
            if not target.lower().endswith(".3mf"):
                raise PaintError("The project name must end in .3mf")
            if os.stat(source).st_mtime_ns != self.stamp and not overwrite_newer:
                raise PaintError(
                    f"{source} was changed by another program since it was opened. Open it again, or save with "
                    "overwrite_newer to put this paint into the changed project."
                )
            self._reread()
            self._refuse_trouble()  # before anything is written
            backup = None
            if os.path.exists(target):
                backup = target[:-4] + ".before-paintpilot.3mf"
                if os.path.exists(backup):
                    backup = None
                else:
                    shutil.copy2(target, backup)
            changes = self._to_write()
            paint = self._write(target)
            if changes is not None:  # what was written stays at its height
                self.palette.later = changes
                self.has_changes = any(row["z"] is not None for row in changes)
            self.project.path = target
            self.stamp = os.stat(target).st_mtime_ns
            self.settings_changed = False
            for note in self.until_saved:
                self.change_notes.remove(note)
                self.project.warnings.remove(note)
            self.until_saved = []
            self.saved_at, self.saved_paint = self._place(), self._digest()
            self.version += 1
            out = {"saved": target, "backup_of_previous_file": backup, "painted_triangles": sum(len(p[0]) for p in paint.values())}
            if self._bare() > 0.05:
                prints = {p.extruder: self.palette.colors[p.extruder - 1] for p in self.project.parts if 1 <= p.extruder <= self.palette.tools}
                out["warning"] = f"{self._bare():.1f} percent is unpainted. It prints with toolhead " + ", ".join(f"{t} ({c})" for t, c in prints.items()) + ". Tell the user."
            return out

    def _reread(self) -> None:
        """After another program wrote the file, take what decides the heights from it as it is now."""
        if os.stat(self.project.path).st_mtime_ns == self.stamp:
            return
        fresh = projects.read(self.project.path)

        def heights(parts):
            return [part.vertices @ part.matrix[2, :3] + part.matrix[2, 3] for part in parts]

        was, now = heights(self.project.parts), heights(fresh.parts)
        if len(was) != len(now) or any(a.shape != b.shape or not np.allclose(a, b, rtol=0, atol=HAIR) for a, b in zip(was, now)):
            self.moved = True
        for name in ("can_change", "layer_height", "first_layer", "other_heights", "named"):
            setattr(self.project, name, getattr(fresh, name))

    def _write(self, target: str) -> dict:
        self._refuse_trouble()
        plain = self._in_toolheads()
        paint: dict[int, tuple[dict[int, str], int]] = {}
        for part, (first, count) in zip(self.project.parts, self.ranges):
            paint.setdefault(part.volume_id, plain.strings(first, count))
        changed = self.settings_changed
        projects.write(self.project, target, paint, self.palette.mixes if changed else None,
                       self.palette.colors if changed else None, self._to_write())
        return paint

    def _in_toolheads(self) -> PaintState:
        """The paint as the file has it: a second colour is the paint of its toolhead. The open paint stays as it is."""
        mixes = {m["id"] for m in self.palette.mixes}
        numbers = {later_number(t): t for t in range(1, self.palette.tools + 1) if later_number(t) not in mixes}
        table = np.arange(256, dtype=np.int16)
        table[list(numbers)] = list(numbers.values())
        plain = PaintState(self.mesh)
        plain.states = np.where(self.paint.states >= 0, table[np.maximum(self.paint.states, 0)], self.paint.states).astype(np.int16)
        plain.trees = {i: np.where(tree < 256, table[np.minimum(tree, 255)], tree).astype(np.int16) for i, tree in self.paint.trees.items()}
        return plain

    def _to_write(self) -> list[dict] | None:
        """The colour changes for the file, or None to leave what it has."""
        if self.project.can_change or not (self.palette.later or self.has_changes):
            return None
        heights = {row["toolhead"]: row["z"] for row in self.color_changes()}
        return [{**row, "z": heights[row["toolhead"]]} for row in self.palette.later]

    def write_copy(self, target: str) -> None:
        """The project as it is now in another file; the open project and what is unsaved in it stay as they are."""
        with self.lock:
            self._need_project()
            self._reread()
            self._write(target)

    def import_v2(self, path: str, copy_colors: bool = True) -> dict:
        """Bring paint of a 2.x project over to the open project of the same mesh."""
        with self.lock:
            self._need_project()
            old = project2.read_v2(os.path.abspath(os.path.expanduser(path)))
            painted = [p for p in old.parts if p.paint]
            if not painted:
                raise PaintError("That project has no multimaterial paint")
            strings: dict[int, str] = {}
            report = []
            free = list(range(len(self.ranges)))
            for source in painted:
                problems = []
                for i in free:
                    error = _mesh_difference(source, self.project.parts[i])
                    if error is None:
                        first = self.ranges[i][0]
                        strings.update({first + k: v for k, v in source.paint.items()})
                        report.append({"from": source.name, "to": self.project.parts[i].name, "triangles": len(source.paint)})
                        free.remove(i)
                        break
                    problems.append(f"{self.project.parts[i].name}: {error}")
                else:
                    raise PaintError(f"No part has the mesh of {source.name!r}. " + "; ".join(problems))
            before = PaintState(self.mesh)
            before.load(strings)
            touched = np.flatnonzero((before.states != 0) | (self.paint.states != 0))
            change = Change(touched, before.states[touched], before.trees)
            self._commit(f"import 2.x paint from {os.path.basename(path)}", 0, [change])
            if copy_colors and old.colors:
                for i, color in enumerate(old.colors[: self.palette.tools]):
                    if color:
                        self.palette.colors[i] = hexa(rgb(color))
                self.settings_changed = True
            return self._told({"imported": report, "palette": self.entries()})

    def moment(self) -> dict:
        """What ``restore`` and ``as_it_was`` need to come back to now."""
        with self.lock:
            return {"operation": self.done[-1].number if self.done else 0, "colors": list(self.palette.colors),
                    "mixes": [dict(m) for m in self.palette.mixes], "later": [dict(r) for r in self.palette.later]}

    def _digest(self) -> str:
        from .memory import digest

        return digest(self.paint.states, self.paint.trees)

    def _place(self) -> int | None:
        """The operation the history stands at."""
        return self.done[-1].number if self.done else None

    def unsaved(self) -> bool:
        with self.lock:
            return self.project is not None and (self.settings_changed or self._place() != self.saved_at)

    # ------------------------------------------------------------ paint from outside

    def put_paint(self, text: str, states, trees, colors: list[str], mixes: list[dict], later=()) -> dict:
        """Replace all paint, the colours, the mixes and the second colours, as one operation."""
        with self.lock:
            self._need_project()
            states = np.array(states, np.int16)
            if len(states) != len(self.paint.states):
                raise PaintError("That paint does not fit this model.")
            trees = {int(i): np.array(t, np.int16) for i, t in trees.items()}
            differs = states != self.paint.states
            for i in set(trees) | set(self.paint.trees):
                differs[i] = not np.array_equal(trees.get(i), self.paint.trees.get(i))
            changed = np.flatnonzero(differs)
            before = self._palette_now()
            after = [list(colors), [dict(m) for m in mixes], [dict(r) for r in later]]
            if before != after:
                self._set_palette(after, before)
            change = Change(changed, states[changed], {int(i): trees[int(i)] for i in changed if int(i) in trees})
            operation = self._commit(text, -1, [change])
            operation.palette = [before, after] if before != after else None
            return {"operation": operation.number, "changed_triangles": len(changed)}

    def _palette_now(self) -> list:
        """A copy of the colours, the mixes and the second colours."""
        return [list(self.palette.colors), [dict(m) for m in self.palette.mixes], [dict(r) for r in self.palette.later]]

    def _set_palette(self, wanted: list, other: list) -> None:
        """Colours, mixes and second colours of one side of an operation. Mixes that were made since stay."""
        colors, mixes, *later = wanted  # a memory from before the second colours has none
        self.palette.later = [dict(r) for r in later[0]] if later else []
        known = {m["id"] for m in [*mixes, *other[1]]}
        self.palette.colors = list(colors)
        self.palette.mixes = [dict(m) for m in mixes] + [m for m in self.palette.mixes if m["id"] not in known]
        mixing.look_up(self.palette.colors, self.palette.recipes())
        self.settings_changed = True

    # ------------------------------------------------------------ palette

    def define_mix(self, components, color=None, mix_id=None) -> dict:
        with self.lock:
            self._need_project()
            number = self.palette.define_mix(components, color, mix_id)
            mixing.look_up(self.palette.colors, self.palette.recipes())
            self.settings_changed = True
            self.version += 1
            return next(e for e in self.palette.entries() if e["id"] == number)

    def match_color(self, color: str, count: int = 5) -> dict:
        """What the loaded filaments can do for a wanted colour: single toolheads and mixes, best first."""
        with self.lock:
            self._need_project()
            out = mixing.match(self.palette.colors, hexa(rgb(color)), count, self.palette.can_mix)
            if not self.palette.can_mix:
                out["note"] = "This project is for PrusaSlicer 2.9, which cannot mix colours: only the toolheads are compared."
            have = {recipe: m["id"] for m in self.palette.mixes if not m.get("color") and m.get("kind", "fullspectrum") == "fullspectrum"
                    for recipe in [frozenset((p["extruder"], round(100 * p["ratio"])) for p in m["components"])]}
            for row in out["options"]:
                parts = row["parts"]
                number = parts[0]["toolhead"] if len(parts) == 1 else have.get(frozenset((p["toolhead"], round(100 * p["ratio"])) for p in parts))
                if number:
                    row["palette_number"] = number
            if out["options"][0]["fit"] != "same" and (own := library.nearest(color)):
                out["closest_filaments_he_owns"] = own
            if out["options"][0]["fit"] in ("visibly off", "another colour"):
                share = {row["color"]: row["percent"] for row in self.stats()["colors"]}
                out["use_of_toolheads_percent"] = {
                    t: round(share.get(t, 0) + share.get(later_number(t), 0) + sum(share.get(m["id"], 0) for m in self.palette.mixes if any(p["extruder"] == t for p in m["components"])), 1)
                    for t in range(1, self.palette.tools + 1)}
                out["advice"] = (("No mix of these filaments gives this colour. " if self.palette.can_mix else "None of the loaded filaments has this colour. ")
                                 + "Use the best one and tell the user what is different, "
                                 "or name a filament of this colour and the least used toolhead for it.")
            return out

    def _unpainted_mixes(self) -> list[int]:
        """The numbers of the mixes that no whole triangle and no piece of a split triangle has."""
        used = set(np.unique(self.paint.states).tolist()) | set(np.unique(self.paint.leaves().state).tolist())
        return sorted(m["id"] for m in self.palette.mixes if m["id"] not in used)

    def unused_mixes(self) -> list[int]:
        """The mixes that nothing is painted with and that no setting has as its toolhead."""
        with self.lock:
            return [n for n in self._unpainted_mixes() if n not in self.project.named]

    def toolhead_mixes(self) -> list[int]:
        """The mixes that nothing is painted with, that stay because a setting has them as its toolhead."""
        with self.lock:
            return [n for n in self._unpainted_mixes() if n in self.project.named]

    def remove_unused_mixes(self) -> dict:
        with self.lock:
            self._need_project()
            unused, kept = self.unused_mixes(), self.toolhead_mixes()
            why = {"kept_as_toolhead": kept, "why_kept": KEPT_AS_TOOLHEAD} if kept else {}
            if not unused:
                return {"removed": [], "left": len(self.palette.mixes), "note": "Every mix in the list is used.", **why}
            before = self._palette_now()
            self.palette.remove_mixes(unused)
            self._palette_operation(f"remove {len(unused)} unused mixes", -1, [], before)
            return self._told({"operation": self.done[-1].number, "removed": unused, "left": len(self.palette.mixes), **why})

    def set_toolhead_color(self, toolhead: int, color: str) -> dict:
        with self.lock:
            self._need_project()
            if not 1 <= toolhead <= self.palette.tools:
                raise PaintError(f"toolhead {toolhead} does not exist")
            self.palette.colors[toolhead - 1] = hexa(rgb(color))
            for mix in self.palette.mixes:  # let blends follow the new filament
                if any(c["extruder"] == toolhead for c in mix["components"]):
                    mix.pop("color", None)
            mixing.look_up(self.palette.colors, self.palette.recipes())
            self.settings_changed = True
            self.version += 1
            entry = self.palette.entries()[toolhead - 1]
            bare = self._bare(toolhead)
            if bare > 0.05:
                entry["warning"] = (f"{bare:.1f} percent of the model is unpainted and prints with toolhead {toolhead}, so in this colour too. "
                                    "Paint it, or use another toolhead.")
            return entry

    def _bare(self, toolhead: int | None = None) -> float:
        """Percent of the surface that is unpainted (and prints with this toolhead)."""
        bare = 0.0
        leaves = self.paint.leaves()
        for part, (first, count) in zip(self.project.parts, self.ranges):
            if toolhead in (None, part.extruder):
                mine = (leaves.root >= first) & (leaves.root < first + count) & (leaves.state == 0)
                bare += self.mesh.areas[first : first + count][self.paint.states[first : first + count] == 0].sum() + leaves.area[mine].sum()
        return float(100 * bare / self.mesh.areas.sum())

    def _color(self, color: int) -> int:
        if color != 0 and color not in self.palette.table():
            known = ", ".join(str(e["id"]) for e in self.palette.entries())
            raise PaintError(f"Colour {color} is not in the palette ({known}; 0 erases)")
        return int(color)

    # ------------------------------------------------------------ colour changes during the print
    #
    # A toolhead prints its first colour up to the change and its later colour above it. Heights are those of the
    # file, as PrusaSlicer's window slices it: an object may float or be sunk into the bed.

    def _measure_heights(self) -> None:
        self.printed_by = np.zeros(len(self.mesh.triangles), np.int64)  # the toolhead of what is unpainted
        for part, (first, count) in zip(self.project.parts, self.ranges):
            self.printed_by[first : first + count] = part.extruder

    def _nodes(self):
        """Per triangle and then per leaf: state, lowest, highest and middle height, mm2, toolhead when unpainted.
        What is below the bed is not printed: its state is -1, like that of a split triangle."""
        leaves = self.paint.leaves()
        z = np.concatenate([self.mesh.vertices[:, 2][self.mesh.triangles], leaves.corners[:, :, 2]])
        printed = (z.max(1) > HAIR) | (z.min(1) > -HAIR)  # the second for a flat bottom on the bed
        state = np.where(printed, np.concatenate([self.paint.states, leaves.state]), -1)
        return (state, np.maximum(z.min(1), 0.0), z.max(1), z.mean(1),
                np.concatenate([self.mesh.areas, leaves.area]), np.concatenate([self.printed_by, self.printed_by[leaves.root]]))

    def _all_paint(self):
        """Per triangle and then per leaf: state and toolhead when unpainted, also of what is below the bed."""
        leaves = self.paint.leaves()
        return np.concatenate([self.paint.states, leaves.state]), np.concatenate([self.printed_by, self.printed_by[leaves.root]])

    def _mixes_of(self, toolhead: int) -> list[int]:
        return sorted(m["id"] for m in self.palette.mixes if any(c["extruder"] == toolhead for c in m["components"]))

    def _colours_of(self, toolhead: int, state: np.ndarray, printed_by: np.ndarray):
        """What is printed in the first colour of a toolhead, and what in its later colour."""
        first = (state == toolhead) | ((state == 0) & (printed_by == toolhead)) | np.isin(state, self._mixes_of(toolhead))
        return first, state == later_number(toolhead)

    def _first_layer(self, state: np.ndarray, printed_by: np.ndarray) -> float:
        """Height of the first layer: PrusaSlicer takes the lowest of the toolheads that print."""
        mixes = {m["id"]: m for m in self.palette.mixes}
        used = set(printed_by[state == 0].tolist())
        for number in np.unique(state[state > 0]).tolist():
            if number in mixes:
                used |= {c["extruder"] for c in mixes[number]["components"]}
            else:
                used.add(number if number <= self.palette.tools else 256 - number)
        heights = self.project.first_layer
        return min((heights[t - 1] for t in used if 1 <= t <= len(heights)), default=self.project.layer_height)

    def _layer_of(self, z: float, first: float) -> int:
        """The layer on which custom G-code at this height comes."""
        return max(int(np.ceil((z - first - HAIR) / self.project.layer_height)), 0)

    def _height(self, layer: int, first: float) -> float:
        return round(first + layer * self.project.layer_height, 6)

    def _layers(self, low: float, high: float, first: float, taken: set) -> list[int]:
        """Free layers from one height to another."""
        h = self.project.layer_height
        return [n for n in range(max(int(np.ceil((low - first - HAIR) / h)), 0), int(np.floor((high - first + HAIR) / h)) + 1)
                if n not in taken]

    def _fingerprint(self, toolhead: int, state: np.ndarray, printed_by: np.ndarray) -> str:
        """The same as long as the same surface is printed by a toolhead, in the same colours."""
        first, later = self._colours_of(toolhead, state, printed_by)
        mine = first | later
        n, leaves = len(self.mesh.triangles), self.paint.leaves()
        whole, split = np.flatnonzero(mine[:n]), np.flatnonzero(mine[n:])
        h = hashlib.sha1()
        for part in (whole, state[whole], leaves.root[split], leaves.bary[split], state[n:][split]):
            h.update(np.ascontiguousarray(part).tobytes() + b"|")
        return h.hexdigest()

    def color_changes(self) -> list[dict]:
        """Per change: toolhead, z, from, to, and trouble. z is None while there is nothing to change at."""
        with self.lock:
            self._need_project()
            if not self.palette.later:
                return []
            state, lowest, highest, _, _, printed_by = self._nodes()
            first = self._first_layer(state, printed_by)
            taken = {self._layer_of(z, first) for z in self.project.other_heights}
            rows, open_rows = [], []
            for kept in sorted(self.palette.later, key=lambda r: r["toolhead"]):
                t = kept["toolhead"]
                before, after = self.palette.colors[t - 1], kept["color"]
                row = {"toolhead": t, "z": None, "from": before, "to": after, "trouble": ""}
                rows.append(row)
                if self.project.can_change:  # it came since this colour was added: nothing would tell the printer to stop
                    if self._colours_of(t, state, printed_by)[1].any():
                        row["trouble"] = f"{self.project.can_change} Repaint the areas in {after} first."
                    continue
                elsewhere = self.foreign.get(t)
                if elsewhere and elsewhere[1:] == (after, self._fingerprint(t, state, printed_by)):
                    row["z"] = elsewhere[0]
                    taken.add(self._layer_of(row["z"], first))
                    continue
                old, new = self._colours_of(t, state, printed_by)
                if not new.any():
                    continue  # nothing has the second colour: the first prints as it is
                if not old.any():
                    row["trouble"] = (f"Toolhead {t} has nothing left in {before}, so {after} would come out as {before}. "
                                      f"Paint something in {before}, or repaint the areas in {after}.")
                    continue
                top = np.flatnonzero(old)[np.argmax(highest[old])]
                low, high = float(highest[top]), float(lowest[new].min())
                open_rows.append((row, kept["z"], low, high, int(state[top])))
            h = self.project.layer_height
            fits = {id(row): self._layers(low + h, high, first, taken) for row, _, low, high, _ in open_rows}
            left = []
            for found in open_rows:  # first the heights that are there already and still fit
                row, z = found[0], found[1]
                layer = None if z is None else self._layer_of(z, first)
                if layer in fits[id(row)] and layer not in taken and abs(self._height(layer, first) - z) < HAIR:
                    row["z"] = self._height(layer, first)
                    taken.add(layer)
                else:
                    left.append(found)
            for row, _, low, high, top in sorted(left, key=lambda found: len(fits[id(found[0])])):  # the narrowest gap first
                free = [n for n in fits[id(row)] if n not in taken]
                if free:
                    layer = min(free, key=lambda n: (round(abs(self._height(n, first) - (low + high) / 2), 3), n))  # a tie: the lower
                    row["z"] = self._height(layer, first)
                    taken.add(layer)
                else:
                    mix = f" (mix {top})" if top in {m["id"] for m in self.palette.mixes} else ""
                    row["trouble"] = (f"Toolhead {row['toolhead']} needs {row['from']} up to {low:.1f} mm{mix} and {row['to']} from "
                                      f"{high:.1f} mm. One colour must be finished before the other starts.")
            return rows

    def entries(self) -> list[dict]:
        """The palette, with the height at which each second colour comes."""
        with self.lock:
            heights = {row["toolhead"]: row["z"] for row in self.color_changes()}
            return [{**e, "z": heights[e["toolhead"]]} if e["kind"] == "later" else e for e in self.palette.entries()]

    def _trouble(self) -> list[str]:
        return [row["trouble"] for row in self.color_changes() if row["trouble"]]

    def _told(self, result: dict) -> dict:
        if self.palette.later and (trouble := self._trouble()):
            result["color_change_trouble"] = trouble
        return result

    def _refuse_trouble(self) -> None:
        if self.moved and self.palette.later:
            raise PaintError(f"{MOVED} before saving: a toolhead has a second colour, and its height would be wrong.")
        if trouble := self._trouble():
            raise PaintError(" ".join(trouble))

    def _open_changes(self) -> None:
        """Give what a toolhead prints above its change the second colour. A change that does not suit the paint, made
        elsewhere, keeps its height for as long as that paint stays as it is."""
        if not self.palette.later:
            return
        for row in self.palette.later:
            t = row["toolhead"]
            state, _, _, middle, _, printed_by = self._nodes()
            above = ((state == t) | ((state == 0) & (printed_by == t))) & (middle >= row["z"] - HAIR)
            if above.any():
                self.paint.apply(self.paint.fill_change(above, later_number(t)))
        state, _, highest, _, _, printed_by = self._nodes()
        stored = {row["toolhead"]: row["z"] for row in self.palette.later}
        elsewhere = {}
        for row in self.color_changes():
            t = row["toolhead"]
            if row["z"] is None or row["trouble"]:
                elsewhere[t] = (stored[t], row["to"], self._fingerprint(t, state, printed_by))
            old, new = self._colours_of(t, state, printed_by)
            if row["trouble"] and old.any() and new.any():
                self._note(f"Toolhead {t} changes colour at {stored[t]:g} mm, through paint. It is shown as it prints. "
                           "It can be saved as long as the paint of that toolhead stays as it is.")
            elif not row["trouble"] and (np.isin(state, self._mixes_of(t)) & (highest > stored[t] + HAIR)).any():
                self._note(f"Toolhead {t} changes colour at {stored[t]:g} mm, and a mix that uses it goes higher. "
                           "Above the change the mix prints another colour, which PaintPilot does not show.")
        self.foreign = elsewhere

    def _note(self, text: str) -> None:
        self.project.warnings.append(text)
        self.change_notes.append(text)

    def _heights_moved(self) -> None:
        """A height that no longer fits the file, for instance after another layer height, has to be saved."""
        rows = self._to_write()
        if rows is None:
            return
        heights = {row["toolhead"]: row["z"] for row in rows}
        for row in self.project.later:
            t, was, now = row["toolhead"], row["z"], heights.get(row["toolhead"])
            if now is None or abs(now - was) > SAME:
                then = "It is taken out when you save." if now is None else f"PaintPilot puts it at {now:g} mm. Save to have that in the file."
                self._note(f"The colour change of toolhead {t} is at {was:g} mm in the file, which does not fit. {then}")
                self.until_saved.append(self.change_notes[-1])
                self.settings_changed = True

    def color_change_options(self, z_from: float, z_to: float) -> dict:
        """Toolheads that could print something between these heights in an extra colour."""
        with self.lock:
            self._need_project()
            if self.project.can_change or self.moved:
                return {"reason": self.project.can_change or f"{MOVED}."}
            if not z_to >= z_from:
                raise PaintError("z_to must not be below z_from")
            state, lowest, highest, _, area, printed_by = self._nodes()
            first = self._first_layer(state, printed_by)
            taken = {self._layer_of(z, first) for z in self.project.other_heights}
            taken |= {self._layer_of(row["z"], first) for row in self.color_changes() if row["z"] is not None}
            h = self.project.layer_height
            changed = {row["toolhead"] for row in self.palette.later}
            out = []
            for t in range(1, self.palette.tools + 1):
                if t in changed:
                    continue
                groups = []
                for number in (t, 0, *self._mixes_of(t)):
                    mine = (state == number) & (printed_by == t) if number == 0 else state == number
                    if mine.any():
                        groups.append({"color": number, "mm2": round(float(area[mine].sum()), 1),
                                       "z_from": round(float(lowest[mine].min()), 3), "z_to": round(float(highest[mine].max()), 3)})
                bottom = min((g["z_from"] for g in groups), default=None)
                top = max((g["z_to"] for g in groups), default=None)
                # A mix keeps using what is loaded at the start, so with a new colour there it is always in the way.
                mixes = self._mixes_of(t)
                not_first = [g for g in groups if g["color"] in mixes or g["z_from"] < z_to + h - HAIR]
                not_later = [g for g in groups if g["z_to"] > z_from - h + HAIR]
                extra = None
                if not not_first and (bottom is None or self._layers(z_to + h, bottom, first, taken)):
                    extra = "first"
                elif not not_later and self._layers((top or 0) + h, z_from, first, taken):
                    extra = "later"
                blocked = [] if extra else min(not_first, not_later, key=lambda rows: sum(g["mm2"] for g in rows))
                out.append({"toolhead": t, "color": self.palette.colors[t - 1], "used_from": bottom, "used_to": top,
                            "extra": extra, "blocked_by": blocked})
            return {"toolheads": out}

    def add_color_change(self, toolhead: int, color: str, extra: str) -> dict:
        """Give a toolhead a second colour. extra: 'first' loads the new colour at the start, 'later' during the print."""
        with self.lock:
            self._need_project()
            if self.project.can_change or self.moved:
                raise PaintError(self.project.can_change or f"{MOVED}.")
            if not 1 <= toolhead <= self.palette.tools:
                raise PaintError(f"toolhead {toolhead} does not exist")
            if any(row["toolhead"] == toolhead for row in self.palette.later):
                raise PaintError(f"Toolhead {toolhead} has a colour change already, and it can have one.")
            if extra not in ("first", "later"):
                raise PaintError("extra is 'first' (the new colour is loaded at the start) or 'later' (during the print)")
            number = later_number(toolhead)
            if any(m["id"] == number for m in self.palette.mixes):
                raise PaintError(f"Number {number} is a mix already, so toolhead {toolhead} cannot have a second colour.")
            color = hexa(rgb(color))
            before = self._palette_now()
            changes = []
            if extra == "first":  # what is there keeps its colour, which is now the one that comes later
                state, printed_by = self._all_paint()
                mine = (state == toolhead) | ((state == 0) & (printed_by == toolhead))
                changes = [c for c in [self.paint.fill_change(mine, number)] if len(c)]
                self.palette.later.append({"toolhead": toolhead, "color": self.palette.colors[toolhead - 1], "z": None})
                self.palette.colors[toolhead - 1] = color
                for mix in self.palette.mixes:
                    if mix["id"] in self._mixes_of(toolhead):
                        mix.pop("color", None)
                mixing.look_up(self.palette.colors, self.palette.recipes())
                new = toolhead
            else:
                self.palette.later.append({"toolhead": toolhead, "color": color, "z": None})
                new = number
            self._palette_operation(f"colour change on toolhead {toolhead}", new, changes, before)
            out = next(e for e in self.entries() if e["id"] == new)
            return self._told({**out, "mixes_that_change": self._mixes_of(toolhead)})

    def remove_color_change(self, toolhead: int) -> dict:
        with self.lock:
            self._need_project()
            row = next((r for r in self.palette.later if r["toolhead"] == toolhead), None)
            if row is None:
                raise PaintError(f"Toolhead {toolhead} has no colour change")
            if (self._all_paint()[0] == later_number(toolhead)).any():
                raise PaintError(f"Repaint the areas in {row['color']} first.")
            before = self._palette_now()
            self.palette.later.remove(row)
            self._palette_operation(f"no colour change on toolhead {toolhead}", -1, [], before)
            return self._told({"removed": toolhead})

    def _palette_operation(self, text: str, color: int, changes: list[Change], before: list) -> None:
        operation = self._commit(text, color, changes)
        operation.palette = [before, self._palette_now()]
        self.settings_changed = True

    # ------------------------------------------------------------ views

    def look(
        self, view: str = "front", azimuth: float | None = None, elevation: float | None = None, zoom: float = 1.0,
        center: tuple[str, float, float] | None = None, center_mm=None, width: int = 1000, height: int = 1000,
        style: str = "paint",
    ) -> str:
        """Define a view and return its id. ``center`` is (view id, x, y) of an earlier picture."""
        with self.lock:
            self._need_project()
            if view not in views.NAMED:
                raise PaintError(f"Unknown view {view!r}: {', '.join(views.NAMED)}")
            if style not in ("paint", "print", "clay", "flat"):
                raise PaintError("style is paint, print, clay or flat")
            if not 0.05 <= zoom <= 200:
                raise PaintError("zoom must be between 0.05 and 200")
            if not (64 <= width <= 2400 and 64 <= height <= 2400):
                raise PaintError("width and height must be between 64 and 2400")
            named = views.NAMED[view]
            target = center_mm
            if center is not None:
                hit = self.frame(center[0]).hit(center[1], center[2])
                target = hit[1] if hit else self.cameras[center[0]].world(center[1], center[2], 0.0)
            camera = views.fit(
                self.mesh, named[0] if azimuth is None else azimuth, named[1] if elevation is None else elevation,
                width, height, zoom, target,
            )
            self.counter += 1
            name = f"v{self.counter}"
            self.cameras[name] = camera
            self.styles[name] = style
            return name

    def see(self, camera: views.Camera, style: str = "print") -> str:
        """A view id for a camera of the viewer."""
        with self.lock:
            self._need_project()
            self.counter += 1
            name = f"v{self.counter}"
            self.cameras[name], self.styles[name] = camera, style
            return name

    def restore(self, operation: int, colors: list[str], mixes: list[dict], later=()) -> dict:
        """Take back everything after this operation, and the colours that were changed since. New mixes stay in the palette."""
        with self.lock:
            self._need_project()
            count = sum(o.number > operation for o in self.done)
            out = self.undo(count) if count else {"undone": []}
            old = {m["id"]: dict(m) for m in mixes}
            back = [old.get(m["id"], m) for m in self.palette.mixes]
            def told(rows):  # the height follows from the paint
                return sorted((r["toolhead"], r["color"]) for r in rows)

            if back != self.palette.mixes or colors != self.palette.colors or told(later) != told(self.palette.later):
                self.palette.colors, self.palette.mixes = list(colors), back
                self.palette.later = [dict(r) for r in later]
                self.settings_changed = True
                self.version += 1
            return out

    def as_it_was(self, operation: int, colors: list[str], mixes: list[dict], later=()):
        """States, split triangles and palette after this operation. The history and the open paint stay as they are."""
        with self.lock:
            self._need_project()
            since = [o for o in self.done if o.number > operation]
            again = [[self.paint.apply(c) for c in reversed(o.inverse)] for o in reversed(since)]
            try:
                states, leaves = self.paint.states.copy(), self.paint.leaves()
            finally:
                for changes in reversed(again):
                    for change in reversed(changes):
                        self.paint.apply(change)
            return states, leaves, Palette(colors, self.palette.filaments, mixes, later, self.palette.can_mix).entries()

    def frame(self, view: str) -> views.Frame:
        """Current picture data of a view; drawn again when the paint changed."""
        if view not in self.cameras:
            raise PaintError(f"There is no view {view!r}. Use render_view and take the view id it returns.")
        found = self.frames.get(view)
        if found is None:
            found = views.rasterize(self.mesh, self.paint, self.cameras[view])
            self.frames[view] = found
            while len(self.frames) > FRAMES_KEPT:
                self.frames.popitem(last=False)
        self.frames.move_to_end(view)
        return found

    def picture(self, view: str, grid: bool = True, highlight=None, marks=()) -> Image.Image:
        with self.lock:
            style = self.styles.get(view, "paint")
            colors = self.palette.table()
            if style == "print":
                colors[0] = colors.get(self.project.parts[0].extruder, views.UNPAINTED)
            image = views.shade(self.mesh, self.paint, self.frame(view), colors, highlight, style == "clay", style == "flat")
            if marks:
                image = views.draw_marks(image, list(marks))
            return views.draw_grid(image) if grid else image

    def _hit(self, view: str, x: float, y: float) -> tuple[int, np.ndarray]:
        """Original triangle and world point under a pixel."""
        found = self.frame(view).hit(x, y)
        if found is None:
            raise PaintError(f"There is no model at ({x:g}, {y:g}) in view {view}")
        node, point = found
        n = len(self.mesh.triangles)
        return (node if node < n else int(self.paint.leaves().root[node - n])), point

    def pick(self, view: str, x: float, y: float) -> dict:
        with self.lock:
            node, point = self.frame(view).hit(x, y) or (None, None)
            if node is None:
                return {"hit": False}
            n = len(self.mesh.triangles)
            leaves = self.paint.leaves()
            root = node if node < n else int(leaves.root[node - n])
            state = int(self.paint.states[root] if node < n else leaves.state[node - n])
            return {"hit": True, "triangle": root, "color": state, "point_mm": [round(float(v), 3) for v in point],
                    "normal": [round(float(v), 3) for v in self.mesh.normals[root]]}

    # ------------------------------------------------------------ operations

    @staticmethod
    def _over(only_over) -> np.ndarray:
        if not only_over:
            return ALL_STATES
        mask = np.zeros(256, np.bool_)
        for state in only_over:
            if not 0 <= int(state) <= 255:
                raise PaintError("only_over holds palette numbers, 0 is unpainted")
            mask[int(state)] = True
        return mask

    def smart_fill(self, view, points, color, angle=30.0, max_distance=0.0, only_over=None, preview=False) -> dict:
        with self.lock:
            color = self._color(color)
            hits = [self._hit(view, x, y) for x, y in points]
            if not hits:
                raise PaintError("Give at least one point")
            selected = kernels.smart_fill(
                np.array([h[0] for h in hits], np.int64), self.mesh.neighbors, self.mesh.normals, self.mesh.areas,
                np.cos(np.radians(angle)) - 1e-4, 0.02, self.mesh.centers, np.array([h[1] for h in hits]),
                float(max_distance or 0),
            )
            change = self.paint.fill_change(selected, color, self._over(only_over))
            where = " ".join(f"({x:g},{y:g})" for x, y in points[:4]) + (" ..." if len(points) > 4 else "")
            result = self._finish(f"smart fill {where} angle {angle:g}", color, [change], preview, view)
            result["selected_mm2"] = round(float(self.mesh.areas[selected].sum()), 2)
            return result

    def bucket_fill(self, view, x, y, color, angle=180.0, preview=False) -> dict:
        with self.lock:
            color = self._color(color)
            root, point = self._hit(view, x, y)
            seed = self._leaf_at(root, point)
            leaves = self.paint.leaves()
            first, to = self.paint.links()
            selected = kernels.bucket_fill(
                seed, self.mesh.neighbors, self.paint.states, leaves.state, leaves.root, self.mesh.normals, first, to,
                np.cos(np.radians(min(angle, 90.0))) - 1e-4,
            )
            return self._finish(f"bucket fill ({x:g},{y:g})", color, [self.paint.fill_change(selected, color)], preview, view)

    def _leaf_at(self, root: int, point: np.ndarray) -> int:
        if self.paint.states[root] >= 0:
            return root
        leaves = self.paint.leaves()
        mine = np.flatnonzero(leaves.root == root)
        a, b, c = self.mesh.vertices[self.mesh.triangles[root]]
        (u, v), *_ = np.linalg.lstsq(np.stack([b - a, c - a], axis=1), point - a, rcond=None)
        t = leaves.bary[mine]
        d = lambda i, j: (t[:, j, 0] - t[:, i, 0]) * (v - t[:, i, 1]) - (t[:, j, 1] - t[:, i, 1]) * (u - t[:, i, 0])
        inside = np.minimum(np.minimum(d(0, 1), d(1, 2)), d(2, 0))
        return len(self.mesh.triangles) + int(mine[np.argmax(inside)])

    def brush(
        self, view, points, color, radius=1.0, shape="sphere", only_over=None, connect=True, preview=False, label="brush",
    ) -> dict:
        """Stamp a cursor at points, or drag it along them."""
        with self.lock:
            color = self._color(color)
            if shape not in ("sphere", "circle"):
                raise PaintError("shape is sphere or circle")
            if not 0.05 <= radius <= 500:
                raise PaintError("radius must be between 0.05 and 500 mm")
            if not points:
                raise PaintError("Give at least one point")
            camera = self.cameras.get(view)
            self.frame(view)
            stamps = [tuple(points[0])]
            if connect:
                step = max(radius * camera.scale / 3, 1.0)
                for (x0, y0), (x1, y1) in zip(points, points[1:]):
                    count = max(int(np.ceil(np.hypot(x1 - x0, y1 - y0) / step)), 1)
                    stamps += [(x0 + (x1 - x0) * k / count, y0 + (y1 - y0) * k / count) for k in range(1, count + 1)]
            else:
                stamps = [tuple(p) for p in points]
            hits, missed = [], 0
            for x, y in stamps:
                try:
                    hits.append(self._hit(view, x, y))
                except PaintError:
                    missed += 1
            if not hits:
                raise PaintError("None of the points is on the model")
            forward = camera.axes()[2]
            if shape == "sphere":
                kind, space = kernels.SPHERE, self.mesh.vertices
            else:
                kind, space = kernels.CIRCLE, camera.plane(self.mesh.vertices)
            facing = self.mesh.normals @ forward < 0
            limit = float(np.clip(radius / 8, 0.05, 0.4))
            over = self._over(only_over)
            inverse: list[Change] = []
            try:
                for root, point in hits:
                    center = point if shape == "sphere" else camera.plane(point)
                    center = np.ascontiguousarray(center, np.float64)
                    roots = kernels.touched_by_cursor(
                        root, self.mesh.neighbors, space, self.mesh.triangles, facing, kind, center, radius**2, NO_POLYGON
                    )
                    change = self.paint.cursor_change(roots, space, kind, center, radius, NO_POLYGON, limit, color, over)
                    if len(change):
                        inverse.append(self.paint.apply(change))
            finally:
                changes = [self.paint.apply(c) for c in reversed(inverse)][::-1]
            text = f"{label} {shape} radius {radius:g} at " + " ".join(f"({x:g},{y:g})" for x, y in points[:4])
            result = self._finish(text, color, changes, preview, view)
            if missed:
                result["stamps_off_the_model"] = missed
            return result

    def lasso(self, view, polygon, color, only_over=None, pocket=0.0, preview=False) -> dict:
        """Paint everything visible inside an outline drawn on a view.

        ``pocket`` continues up to that many mm over connected surface that this view cannot see,
        such as the inside of an eye socket behind its rim.
        """
        with self.lock:
            color = self._color(color)
            if len(polygon) < 3:
                raise PaintError("An outline needs at least 3 points")
            frame = self.frame(view)
            camera = frame.camera
            outline = np.array(polygon, np.float64) * views.SUPERSAMPLE
            box = np.concatenate([outline.min(0), outline.max(0)])
            pixel = 1.0 / camera.scale
            screen = camera.project(self.mesh.vertices, views.SUPERSAMPLE)

            def visible(area):
                return kernels.visible_in_box(
                    screen, self.mesh.triangles, self.mesh.normals, camera.axes()[2], frame.depth,
                    camera.scale * views.SUPERSAMPLE, area,
                )

            roots = visible(box)
            plane = np.array([camera.plane_of_pixel(x, y) for x, y in polygon], np.float64)
            limit = float(np.clip(pixel, 0.05, 0.2))  # finer than a printed line, also from far away
            change = self.paint.cursor_change(
                roots, camera.plane(self.mesh.vertices), kernels.POLYGON, np.zeros(3), 0.0, plane, limit, color,
                self._over(only_over),
            )
            changes = [change]
            if pocket > 0:
                height, width = frame.depth.shape
                seen = np.zeros(len(self.mesh.triangles), np.bool_)
                seen[visible(np.array([0.0, 0.0, width, height]))] = True
                inside = kernels.covered(
                    roots, camera.plane(self.mesh.vertices), self.mesh.triangles, kernels.POLYGON, np.zeros(3), 0.0, plane
                )
                hidden = np.zeros(len(seen), np.bool_)
                hidden[kernels.pocket(inside, self.mesh.neighbors, seen, self.mesh.centers, float(pocket))] = True
                hidden[change.triangles] = False
                changes.append(self.paint.fill_change(hidden, color, self._over(only_over)))
            return self._finish(f"lasso with {len(polygon)} points", color, changes, preview, view)

    def fill_all(self, color, only_over=None, part: int | None = None, preview=False, view=None) -> dict:
        with self.lock:
            self._need_project()
            color = self._color(color)
            selected = np.zeros(len(self.mesh.triangles), np.bool_)
            if part is None:
                selected[:] = True
            else:
                if not 1 <= part <= len(self.ranges):
                    raise PaintError(f"There is no part {part}")
                first, count = self.ranges[part - 1]
                selected[first : first + count] = True
            change = self.paint.fill_change(selected, color, self._over(only_over))
            return self._finish("fill all", color, [change], preview, view)

    def height_band(self, z_min, z_max, color, only_over=None, preview=False, view=None) -> dict:
        """Paint between two heights in world millimetres, with a clean cut."""
        with self.lock:
            self._need_project()
            color = self._color(color)
            if not z_max > z_min:
                raise PaintError("z_max must be above z_min")
            low, high = self.mesh.bounds
            points = np.ascontiguousarray(self.mesh.vertices[:, [0, 2, 1]])
            box = np.array([[low[0] - 9, z_min], [high[0] + 9, z_min], [high[0] + 9, z_max], [low[0] - 9, z_max]])
            z = self.mesh.vertices[:, 2][self.mesh.triangles]
            roots = np.flatnonzero((z.max(1) > z_min) & (z.min(1) < z_max))
            change = self.paint.cursor_change(
                roots, points, kernels.POLYGON, np.zeros(3), 0.0, box, 0.15, color, self._over(only_over)
            )
            return self._finish(f"height band {z_min:g} to {z_max:g} mm", color, [change], preview, view)

    def clean_up(self, color=None, max_area=2.0, preview=False, view=None) -> dict:
        """Give small specks that lie completely inside ``color`` that colour too. Without a colour: all specks
        on the model, except small parts that have a colour of their own."""
        with self.lock:
            self._need_project()
            if color is None:
                changes = self._specks(float(max_area))
                return self._finish(f"clean up all specks to {max_area:g} mm2", -1, changes, preview, view)
            color = self._color(color)
            leaves = self.paint.leaves()
            first, to = self.paint.links()
            selected = kernels.islands(
                self.mesh.neighbors, self.paint.states, leaves.state, self.mesh.areas, leaves.area, first, to, color,
                float(max_area),
            )
            return self._finish(
                f"clean up specks to {max_area:g} mm2", color, [self._spare(self.paint.fill_change(selected, color))], preview, view
            )

    def _specks(self, max_area: float) -> list:
        labels = self._parts("fine")
        leaves = self.paint.leaves()
        patch, count, pairs = smooth.patches(self.mesh.neighbors, self.paint.states, leaves.state, *self.paint.links())
        used = np.flatnonzero(patch >= 0)
        part = np.concatenate([labels, labels[leaves.root]])[used]
        area = np.concatenate([self.mesh.areas, leaves.area])[used]
        size = np.bincount(patch[used], weights=area, minlength=count)
        # The part that holds most of the speck, and how much of that part the speck fills.
        both, back = np.unique(patch[used] * (int(labels.max()) + 1) + part, return_inverse=True)
        held = np.bincount(back, weights=area)
        whole = np.bincount(labels, weights=self.mesh.areas)
        fills = np.zeros(count)
        np.maximum.at(fills, both // (int(labels.max()) + 1), held / np.maximum(whole[both % (int(labels.max()) + 1)], 1e-12))
        around, times = np.unique(pairs[:, 0] * 256 + pairs[:, 1], return_counts=True)
        order = np.argsort(times, kind="stable")
        most = np.full(count, -1, np.int64)
        most[around[order] // 256] = around[order] % 256
        most[(size > max_area) | (fills > 0.5)] = -1
        target = np.where(patch >= 0, most[np.maximum(patch, 0)], -1)
        return [self._spare(self.paint.fill_change(target == c, int(c))) for c in np.unique(most) if c > 0]

    def _streaked(self) -> np.ndarray:
        """Triangles in parts with streaks of several colours. Those are there on purpose."""
        if self.streaked is None or self.streaked[0] != self.version:
            self.streaked = self.version, streaking.find(
                self.mesh, self.paint, self._parts("fine"), self._parts("medium"), self._parts("coarse")
            ) | self._made_streaks()
        return self.streaked[1]

    def _spare(self, change: Change) -> Change:
        """The change without what it would do to streaked parts."""
        keep = ~self._streaked()[change.triangles]
        kept = set(change.triangles[keep].tolist())
        return Change(change.triangles[keep], change.states[keep], {i: t for i, t in change.trees.items() if i in kept})

    def smooth_edges(self, radius=0.5, colors=None, preview=False, view=None) -> dict:
        """Turn jagged colour borders into even lines. Details narrower than about ``radius`` can vanish."""
        with self.lock:
            self._need_project()
            if not 0.1 <= radius <= 3:
                raise PaintError("radius must be between 0.1 and 3 mm")
            if colors is not None and len(set(colors)) < 2:
                raise PaintError("Give at least two colours: only borders between them are smoothed")
            change = self._spare(self.paint.smooth_change(float(radius), self._over(colors)))
            return self._finish(f"smooth edges {radius:g} mm", -1, [change], preview, view)

    def snap_to_parts(self, detail="finest", max_part=400.0, share=0.75, min_part=0.5, colors=None, preview=False, view=None) -> dict:
        """Give small parts (beads, teeth, studs) one colour when most of the part has it already."""
        with self.lock:
            labels = self._parts(detail)
            if detail not in ("holes", "raised"):
                # The rim of a hole is an edge too: what is inside and what is outside are separate parts.
                holes = self._parts("holes")
                both = labels.astype(np.int64) * (int(holes.max()) + 1) + holes
                labels = np.unique(both, return_inverse=True)[1].astype(np.int32) + 1
            if not 0.5 <= share <= 1:
                raise PaintError("share must be between 0.5 and 1")
            if not 0 < min_part < max_part:
                raise PaintError("max_part must be above min_part")
            size, main, held = self._part_colors(labels)
            over = self._over(colors)
            size[0] = 0  # number 0 is no part
            win = (held > share) & (held < 1 - 1e-6) & (size >= min_part) & (size <= max_part) & over[main]
            wanted = np.where(win, main, -1)[labels]
            wanted[self._streaked() | (self._sight() <= 1e-3)] = -1  # nor what nobody sees, such as the side on the bed
            changes = [self.paint.fill_change(wanted == c, int(c), over) for c in np.unique(main[win])]
            result = self._finish(f"snap to {detail} parts", -1, changes, preview, view)
            result["parts"] = int(win.sum())
            return result

    def _next_rows(self, tool: str, keys: list[tuple], limit: int, go_on: bool) -> tuple[list[int], int, int]:
        """Which rows of a list to show now. ``keys`` names every row of the whole list, in its order. Without ``go_on``
        what was shown is forgotten. Gives the places of the first ``limit`` rows that were not shown, how many such
        rows are left after those, and how many rows were shown before."""
        if not go_on:
            self.rows_shown[tool] = set()
        shown = self.rows_shown.setdefault(tool, set())
        times: dict[tuple, int] = {}
        entries = []
        for key in keys:  # equal keys are told apart by how many of them came before
            entries.append((key, times.get(key, 0)))
            times[key] = entries[-1][1] + 1
        fresh = [i for i, entry in enumerate(entries) if entry not in shown]
        places, before = fresh[:limit], len(shown)
        shown.update(entries[i] for i in places)
        return places, len(fresh) - len(places), before

    def patches(self, color=None, max_area=20.0, min_area=0.05, limit=9, go_on=False) -> dict:
        """Small one-colour areas, largest first, each with a view that looks straight at it."""
        with self.lock:
            self._need_project()
            if color is not None:
                self._color(color)
            limit = min(max(int(limit), 1), FRAMES_KEPT)
            leaves = self.paint.leaves()
            n = len(self.mesh.triangles)
            label, count, pairs = smooth.patches(
                self.mesh.neighbors, self.paint.states, leaves.state, *self.paint.links()
            )
            used = np.flatnonzero(label >= 0)
            root = np.concatenate([np.arange(n), leaves.root])[used]
            states = np.concatenate([self.paint.states, leaves.state])[used]
            areas = np.concatenate([self.mesh.areas, leaves.area])[used]
            centers = np.concatenate([self.mesh.centers, leaves.corners.reshape(-1, 3, 3).mean(1)])[used]
            label = label[used]
            size = np.bincount(label, weights=areas, minlength=count)
            state = np.zeros(count, np.int64)
            state[label] = states
            wanted = (size <= max_area) & (size >= min_area)
            wanted[label[self._streaked()[root]]] = False
            if color is not None:
                wanted &= state == color
            found = np.flatnonzero(wanted)
            found = found[np.argsort(-size[found], kind="stable")]
            lowest = np.full(count, n)
            np.minimum.at(lowest, label, root)
            keys = [(int(state[k]), round(float(size[k]), 2), int(lowest[k])) for k in found]
            places, left, before = self._next_rows("patches", keys, limit, go_on)
            rows, pictures = [], []
            for k in found[places]:
                mine = np.flatnonzero(label == k)
                facing = (self.mesh.normals[root[mine]] * areas[mine, None]).sum(0)
                view, x, y, seen = self._aim(centers[mine], areas[mine], facing, root[mine])
                around, times = np.unique(pairs[pairs[:, 0] == k, 1], return_counts=True)
                rows.append({
                    "patch": before + len(rows) + 1, "color": int(state[k]), "area_mm2": round(float(size[k]), 2),
                    "mostly_next_to": int(around[np.argmax(times)]) if len(around) else None,
                    "view": view, "x": round(x), "y": round(y), "visible": seen,
                })
                small = views.draw_marks(self.picture(view, grid=False), [(x, y, str(rows[-1]["patch"]))])
                pictures.append(small.resize((400, 400)))
            out = {"found": len(found), "left": left, "total_mm2": round(float(size[found].sum()), 2), "patches": rows}
            if pictures:
                out["image"] = _sheet(pictures)
            return out

    def _aim(self, centers, areas, facing, roots=None) -> tuple[str, float, float, bool]:
        """A view at a patch: view id, pixel, and whether nothing is in front of it. The view looks straight at it;
        when that does not show it and ``roots``, the triangle of every centre, are given, it looks from the
        direction that sees most of it."""
        def middle_one(which):
            # aim at the piece nearest the middle, the middle itself may lie in the air
            middle = (centers[which] * areas[which, None]).sum(0) / areas[which].sum()
            return centers[which][np.argmin(((centers[which] - middle) ** 2).sum(1))]

        at = middle_one(slice(None))
        length = np.linalg.norm(facing)
        facing = facing / length if length > 0 else np.array([0.0, -1.0, 0.0])
        span = float(np.ptp(centers, axis=0).max())
        low, high = self.mesh.bounds
        zoom = float(np.clip((high - low).max() / max(span * 4, 8.0), 1, 60))

        def look_along(toward, at):
            view = self.look(
                azimuth=float(np.degrees(np.arctan2(toward[0], -toward[1]))),
                elevation=float(np.degrees(np.arcsin(np.clip(toward[2], -1, 1)))), zoom=zoom, center_mm=at,
            )
            x, y = (float(v) for v in self.cameras[view].project(at[None])[0, :2])
            hit = self.pick(view, x, y)
            seen = hit["hit"] and bool(np.linalg.norm(np.array(hit["point_mm"]) - at) < 0.5)
            return view, x, y, seen

        view, x, y, seen = look_along(facing, at)
        if seen or roots is None:
            return view, x, y, seen
        table = self._sights()
        direction, share = tour.best_direction(table, self.mesh, roots, areas)
        if share == 0:
            return view, x, y, seen
        for held in (self.cameras, self.styles, self.frames):
            held.pop(view, None)
        shown = tour.seen_from(table, self.mesh, direction, tour.SEE_SLANT)[roots]
        return look_along(tour.all_directions()[direction], middle_one(shown))

    # ------------------------------------------------------------ commit, preview, history

    def _commit(self, text: str, color: int, changes: list[Change]) -> Operation:
        area = self._area(color)
        inverse = [self.paint.apply(c) for c in changes]
        self._frames_stale()
        self.operations += 1
        changed = self._area(color) - area if color >= 0 else sum(float(self.mesh.areas[c.triangles].sum()) for c in changes)
        operation = Operation(self.operations, text, color, inverse, changed)
        self.done.append(operation)
        self.undone.clear()
        self.version += 1
        return operation

    def _frames_stale(self) -> None:
        self.frames.clear()

    def _area(self, color: int) -> float:
        if color < 0:
            return 0.0
        leaves = self.paint.leaves()
        return float(self.mesh.areas[self.paint.states == color].sum() + leaves.area[leaves.state == color].sum())

    def _marked(self, changes: list[Change], color: int) -> np.ndarray:
        roots = np.zeros(len(self.mesh.triangles), np.bool_)
        for change in changes:
            roots[change.triangles] = True
        leaves = self.paint.leaves()
        if color < 0:
            return np.concatenate([roots, roots[leaves.root]])
        return np.concatenate([roots & (self.paint.states == color), roots[leaves.root] & (leaves.state == color)])

    def _finish(self, text: str, color: int, changes: list[Change], preview: bool, view: str | None) -> dict:
        changes = [c for c in changes if len(c)]
        if not changes:
            return {"changed_mm2": 0.0, "note": "Nothing changed: that area has this colour already, or is protected."}
        triangles = len(np.unique(np.concatenate([c.triangles for c in changes])))
        if not preview:
            operation = self._commit(text, color, changes)
            return self._told({"operation": operation.number, "changed_mm2": round(operation.area, 2), "triangles": triangles})
        before = self._area(color)
        inverse = [self.paint.apply(c) for c in changes]
        frames, self.frames = self.frames, OrderedDict()
        try:
            area = self._area(color) - before if color >= 0 else sum(float(self.mesh.areas[c.triangles].sum()) for c in changes)
            out = {"preview": True, "changed_mm2": round(area, 2), "triangles": triangles}
            if view:
                out["image"] = self.picture(view, highlight=self._marked(changes, color))
        finally:
            for change in reversed(inverse):
                self.paint.apply(change)
            self.frames = frames
        return out

    def undo(self, count: int = 1) -> dict:
        with self.lock:
            self._need_project()
            names = []
            for _ in range(min(count, len(self.done))):
                operation = self.done.pop()
                operation.redo = [self.paint.apply(c) for c in reversed(operation.inverse)][::-1]
                if operation.palette:
                    now = self._palette_now()  # Redo brings back what is there now, also what was changed since
                    self._set_palette(*operation.palette)
                    operation.palette = [operation.palette[0], now]
                self.undone.append(operation)
                names.append(f"{operation.number}: {operation.text}")
            if names:
                self._frames_stale()
                self.version += 1
            return {"undone": names, "left_to_undo": len(self.done)}

    def redo(self, count: int = 1) -> dict:
        with self.lock:
            self._need_project()
            names = []
            for _ in range(min(count, len(self.undone))):
                operation = self.undone.pop()
                operation.inverse = [self.paint.apply(c) for c in operation.redo]
                if operation.palette:
                    now = self._palette_now()  # and the next Undo what is there now
                    self._set_palette(*operation.palette[::-1])
                    operation.palette = [now, operation.palette[1]]
                self.done.append(operation)
                names.append(f"{operation.number}: {operation.text}")
            if names:
                self._frames_stale()
                self.version += 1
            return {"redone": names, "left_to_redo": len(self.undone)}

    def log(self) -> list[dict]:
        rows = [(o, True) for o in self.done] + [(o, False) for o in reversed(self.undone)]
        return [{"operation": o.number, "what": o.text, "color": o.color, "mm2": round(o.area, 2), "active": a} for o, a in rows]

    def stats(self) -> dict:
        with self.lock:
            self._need_project()
            total = float(self.mesh.areas.sum())
            out = []
            for state, row in sorted(self.paint.stats().items()):
                out.append({"color": state, **{k: round(v, 3) for k, v in row.items()},
                            "percent": round(100 * row["area_mm2"] / total, 2)})
            return {"total_mm2": round(total, 2), "colors": out}

    # ------------------------------------------------------------ candidate regions

    def regions(self, view: str, angle: float = 30.0, limit: int = 30) -> dict:
        """Smart fill regions that can be seen, largest first, each with a pixel inside it."""
        with self.lock:
            labels = self._labels(angle)
            areas = np.bincount(labels, weights=self.mesh.areas)
            seen = self._seen(view, labels)
            values, counts = np.unique(seen[seen >= 0], return_counts=True)
            order = [i for i in np.argsort(-counts, kind="stable")[:limit] if counts[i] >= 25]
            self.region_sets[view, float(angle)] = [int(values[i]) for i in order]
            image = np.array(self.picture(view, grid=False), np.float32)
            marks, rows = [], []
            hues = np.random.default_rng(3).uniform(40, 255, (len(order), 3))
            for k, i in enumerate(order):
                mask = seen == values[i]
                image[mask] = image[mask] * 0.5 + hues[k] * 0.5
                x, y = _inner_pixel(mask)
                rows.append({"region": len(rows) + 1, "x": x, "y": y, "visible_pixels": int(counts[i]),
                             "area_mm2": round(float(areas[values[i]]), 2)})
                marks.append((x, y, str(len(rows))))
            picture = views.draw_marks(Image.fromarray(image.astype(np.uint8)), marks)
            return {"angle": angle, "regions": rows, "image": picture}

    def fill_regions(self, view, colors: dict[int, int], angle=30.0, only_over=None, preview=False) -> dict:
        """Paint regions by the numbers of ``regions`` with the same view and angle."""
        with self.lock:
            self._need_project()
            known = self.region_sets.get((view, float(angle)))
            if known is None:
                raise PaintError(f"Use show_regions on view {view} with angle {angle:g} first")
            wrong = [r for r in colors if not 1 <= r <= len(known)]
            if wrong or not colors:
                raise PaintError(f"Regions are numbered 1 to {len(known)}, not {wrong}")
            labels = self._labels(angle)
            over = self._over(only_over)
            changes = []
            for color in sorted(set(colors.values())):
                self._color(color)
                table = np.zeros(int(labels.max()) + 1, np.bool_)
                table[[known[r - 1] for r, c in colors.items() if c == color]] = True
                changes.append(self.paint.fill_change(table[labels], color, over))
            color = colors[min(colors)] if len(set(colors.values())) == 1 else -1
            return self._finish(f"fill {len(colors)} regions at angle {angle:g}", color, changes, preview, view)

    def _labels(self, angle: float) -> np.ndarray:
        found = self.labels.get(float(angle))
        if found is None:
            found = kernels.components(self.mesh.neighbors, self.mesh.normals, np.cos(np.radians(angle)) - 1e-4)
            while len(self.labels) >= 8:
                self.labels.pop(next(iter(self.labels)))
            self.labels[float(angle)] = found
        return found


def _sheet(pictures: list[Image.Image], tile: int = 400) -> Image.Image:
    wide = min(len(pictures), 3)
    sheet = Image.new("RGB", (tile * wide, tile * -(-len(pictures) // wide)), "white")
    for i, small in enumerate(pictures):
        sheet.paste(small, (tile * (i % wide), tile * (i // wide)))
    return sheet


def _inner_pixel(mask: np.ndarray) -> tuple[int, int]:
    """A pixel well inside a mask: erode until the next step would leave nothing."""
    ys, xs = np.nonzero(mask)
    y0, x0 = ys.min(), xs.min()
    m = np.pad(mask[y0 : ys.max() + 1, x0 : xs.max() + 1], 1)
    while True:
        smaller = m.copy()
        smaller[1:-1, 1:-1] &= m[:-2, 1:-1] & m[2:, 1:-1] & m[1:-1, :-2] & m[1:-1, 2:]
        if not smaller.any():
            break
        m = smaller
    ys, xs = np.nonzero(m)
    k = np.argmin((ys - ys.mean()) ** 2 + (xs - xs.mean()) ** 2)
    return int(xs[k] - 1 + x0), int(ys[k] - 1 + y0)


def _mesh_difference(old: project2.PartV2, new: project3.Part) -> str | None:
    """None when both meshes are the same, triangle by triangle, up to placement and scale."""
    if len(old.triangles) != len(new.triangles):
        return f"{len(new.triangles)} triangles instead of {len(old.triangles)}"
    a = old.vertices[old.triangles].reshape(-1, 3)
    b = new.vertices[new.triangles].reshape(-1, 3)
    pick = np.linspace(0, len(a) - 1, min(len(a), 3000)).astype(np.int64)
    ones = np.ones((len(pick), 1))
    fitted, *_ = np.linalg.lstsq(np.hstack([a[pick], ones]), b[pick], rcond=None)
    off = np.abs(a @ fitted[:3] + fitted[3] - b).max()
    if off > 1e-4 * max(float(np.ptp(b, axis=0).max()), 1.0):
        return f"the triangles are in another place or order (up to {off:.3g} mm off)"
    return None
