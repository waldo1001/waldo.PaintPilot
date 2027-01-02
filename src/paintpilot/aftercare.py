"""What follows on painting: checking a job, variations to choose from, and names for things on the model."""

from __future__ import annotations

import numpy as np

from . import kernels, leftovers, mixing, smooth
from .errors import PaintError
from .paint import ALL_STATES, Change
from .palette import Palette, hexa, rgb

SHOWN = 12  # doubtful places at a time
LARGE_MIX = 150.0  # mm2; above it the layers of a mix show as stripes


class Aftercare:
    """Mixed into Session."""

    # ------------------------------------------------------------ checking a job

    def check(self, operation: int, colors: list[str], mixes: list[dict], later=()) -> dict:
        """Compare with the paint after ``operation``: repair what was clearly missed, and list what may be wrong."""
        with self.lock:
            states, leaves, _ = self.as_it_was(operation, colors, mixes, later)
            places = leftovers.find(self, states, leaves)
            missed = [p for p in places if p.kind == "missed" and not p.thing]
            doubts = self._doubts([p for p in places if p.kind != "missed" or p.thing])
            if missed:
                self._repaint(missed, f"check: {len(missed)} missed bits")
            had = sum(area for _, area in self._large_mixes(states, leaves))
            has = sum(area for _, area in self._large_mixes(self.paint.states, self.paint.leaves()))
            return {"repaired": len(missed), "repaired_mm2": round(sum(p.area for p in missed), 2), "doubts": doubts,
                    "mixed": self.large_mixes() if has > had + 1 else None}

    def large_mixes(self) -> dict:
        """Connected areas in a mix that are so large that its layers show as stripes."""
        with self.lock:
            self._need_project()
            patches = self._large_mixes(self.paint.states, self.paint.leaves())
            colors: dict[int, float] = {}
            for color, area in patches:
                colors[color] = colors.get(color, 0.0) + area
            total = sum(colors.values())
            return {"limit_mm2": LARGE_MIX, "found": len(patches), "mm2": round(total, 1),
                    "percent": round(100 * total / float(self.mesh.areas.sum()), 1),
                    "colors": [{"color": c, "mm2": round(a, 1)} for c, a in sorted(colors.items(), key=lambda row: -row[1])]}

    def _large_mixes(self, states, leaves) -> list[tuple[int, float]]:
        """Colour and mm2 of each, largest first."""
        label, count, _ = smooth.patches(self.mesh.neighbors, states, leaves.state, *self._links_of(states, leaves))
        used = label >= 0
        area = np.concatenate([self.mesh.areas, leaves.area])
        size = np.bincount(label[used], weights=area[used], minlength=count)
        color = np.zeros(count, np.int64)
        color[label[used]] = np.concatenate([states, leaves.state])[used]
        mixes = [m["id"] for m in self.palette.mixes]  # a second colour is a plain filament, not a mix
        large = np.flatnonzero(np.isin(color, mixes) & (size >= LARGE_MIX))
        return [(int(color[i]), float(size[i])) for i in large[np.argsort(-size[large], kind="stable")]]

    def _links_of(self, states, leaves):
        """Neighbours at split triangles, as ``PaintState.links`` has them, also for paint from before."""
        if leaves is self.paint.leaves():
            return self.paint.links()
        roots = np.unique(leaves.root)
        tree_of = np.full(len(states), -1, np.int64)
        tree_of[roots] = np.arange(len(roots))
        pairs = kernels.split_links(leaves.tree, leaves.bary, roots, tree_of, self.mesh.neighbors, self.mesh.triangles)
        both = np.concatenate([pairs, pairs[:, ::-1]])
        both = both[np.argsort(both[:, 0], kind="stable")]
        first = np.zeros(len(states) + len(leaves.root) + 1, np.int64)
        np.add.at(first, both[:, 0] + 1, 1)
        return np.cumsum(first), both[:, 1].copy()

    def thin_details(self) -> dict:
        """Loose painted details that are too narrow for the nozzle."""
        with self.lock:
            self._need_project()
            places = leftovers.thin(self)
            return {"found": len(places), "mm2": round(sum(p.area for p in places), 2), "doubts": self._doubts(places)}

    def change_thin_details(self, widen: bool = False) -> dict:
        """Give all of them the colour around them, or make them wide enough to print."""
        with self.lock:
            places = leftovers.thin(self)
            if not places:
                return {"changed_mm2": 0.0, "note": "There are no details that are too narrow."}
            if not widen:
                return self._repaint(places, f"remove {len(places)} details that are too narrow")
            from scipy.spatial import cKDTree

            leaves, n = self.paint.leaves(), len(self.mesh.triangles)
            center = np.concatenate([self.mesh.centers, leaves.corners.reshape(-1, 3, 3).mean(1)])
            area = np.concatenate([self.mesh.areas, leaves.area])
            normal = np.concatenate([self.mesh.normals, self.mesh.normals[leaves.root]])
            real = np.flatnonzero((np.concatenate([self.paint.states, leaves.state]) >= 0) & (area < 0.15))
            tree, target = cKDTree(center[real]), np.full(n + len(leaves.root), -1, np.int64)
            for place in places:
                for node, near in zip(place.nodes, tree.query_ball_point(place.centers, 0.3)):
                    near = real[near]
                    target[near[normal[near] @ normal[node] > 0.5]] = place.color
            changes = [self.paint.fill_change(target == c, int(c)) for c in np.unique(target[target >= 0])]
            return self._finish(f"widen {len(places)} narrow details", -1, changes, False, None)

    def _repaint(self, places, text: str) -> dict:
        target = np.full(len(self.mesh.triangles) + len(self.paint.leaves().root), -1, np.int64)
        for place in places:
            target[place.nodes] = place.beside
        changes = [self.paint.fill_change(target == c, int(c)) for c in np.unique(target[target >= 0])]
        return self._finish(text, -1, changes, False, None)

    def _doubts(self, places) -> list[dict]:
        """The places a user can see, with the camera that shows them."""
        out = []
        for place in places[: 4 * SHOWN]:
            facing = (self.mesh.normals[place.roots] * place.areas[:, None]).sum(0)
            view, x, y, seen = self._aim(place.centers, place.areas, facing, place.roots)
            camera = self.cameras.pop(view)
            hit = self._hit_in(view, camera, x, y) if seen else None
            self.styles.pop(view, None)
            self.frames.pop(view, None)
            if not hit or not np.isin(hit[0], place.roots):
                continue
            out.append({
                "point": [round(float(v), 3) for v in hit[1]], "normal": [round(float(v), 3) for v in self.mesh.normals[hit[0]]],
                "triangle": hit[0], "color": place.color, "beside": place.beside, "mm2": round(place.area, 2), "kind": place.kind,
                "azimuth": camera.azimuth, "elevation": camera.elevation, "scale": camera.scale,
            })
            if len(out) == SHOWN:
                break
        return out

    def _hit_in(self, view, camera, x, y):
        self.cameras[view] = camera
        try:
            return self._hit(view, x, y)
        except PaintError:
            return None
        finally:
            self.cameras.pop(view, None)

    def fix_doubts(self, doubts: list[dict]) -> dict:
        """Give each doubtful place the colour beside it."""
        with self.lock:
            self._need_project()
            mesh, leaves, n = self.mesh, self.paint.leaves(), len(self.mesh.triangles)
            label, count, _ = smooth.patches(mesh.neighbors, self.paint.states, leaves.state, *self.paint.links())
            area = np.concatenate([mesh.areas, leaves.area])
            size = np.bincount(label[label >= 0], weights=area[label >= 0], minlength=count)
            target = np.full(len(label), -1, np.int64)
            for doubt in doubts:
                root, color = int(doubt["triangle"]), int(doubt["color"])
                if not 0 <= root < n:
                    raise PaintError("That spot is not on this model.")
                node = root
                if self.paint.states[root] < 0:
                    mine = np.flatnonzero((leaves.root == root) & (leaves.state == color))
                    if not len(mine):
                        continue
                    middle = leaves.corners[mine].reshape(-1, 3, 3).mean(1)
                    node = n + int(mine[np.argmin(((middle - np.array(doubt["point"], np.float64)) ** 2).sum(1))])
                elif self.paint.states[root] != color:
                    continue  # repainted since
                if size[label[node]] <= 2 * float(doubt["mm2"]) + 0.5:
                    target[label == label[node]] = self._color(int(doubt["beside"]))
            changes = [self.paint.fill_change(target == c, int(c)) for c in np.unique(target[target >= 0])]
            return self._finish(f"repair {len(doubts)} doubtful places", -1, changes, False, None)

    # ------------------------------------------------------------ variations

    def _vary(self, spec: dict, palette: Palette, fits: list) -> list[Change]:
        """Apply one variation to the paint and the palette. Returns what takes the paint back."""
        inverse: list[Change] = []
        for tool, color in (spec.get("toolheads") or {}).items():
            if not 1 <= int(tool) <= palette.tools:
                raise PaintError(f"toolhead {tool} does not exist")
            palette.colors[int(tool) - 1] = hexa(rgb(color))
            for mix in palette.mixes:
                if any(c["extruder"] == int(tool) for c in mix["components"]):
                    mix.pop("color", None)
        try:
            for step in spec.get("recolor") or []:
                to = step["to"]
                if isinstance(to, str) and to.startswith("#"):
                    best = mixing.match(palette.colors, hexa(rgb(to)), 1, palette.can_mix)["options"][0]
                    fits.append({"wanted": to, "got": best["color"], "fit": best["fit"], "difference": best["compared_with_wanted"]})
                    parts = best["parts"]
                    recipe = {(p["toolhead"], round(100 * p["ratio"])) for p in parts}
                    to = parts[0]["toolhead"] if len(parts) == 1 else next(
                        (m["id"] for m in palette.mixes if not m.get("color") and {(p["extruder"], round(100 * p["ratio"])) for p in m["components"]} == recipe), None)
                    if to is None:
                        to = palette.define_mix([(p["toolhead"], p["ratio"]) for p in parts])
                to = int(to)
                if to not in palette.table():
                    raise PaintError(f"Colour {to} is not in the palette")
                over = ALL_STATES if step.get("over") is None else self._over([int(step["over"])])
                roots = np.ones(len(self.mesh.triangles), np.bool_)
                if step.get("parts"):
                    labels = self._parts(step.get("detail") or "medium")
                    roots = np.isin(labels, self._known(labels, step["parts"], step.get("detail") or "medium"))
                elif step.get("over") is None:
                    raise PaintError("Say what to recolour: over (a palette number), or parts")
                change = self.paint.fill_change(roots, to, over)
                if len(change):
                    inverse.append(self.paint.apply(change))
        except Exception:
            for change in reversed(inverse):
                self.paint.apply(change)
            raise
        return inverse

    def propose(self, variations: list[dict]) -> dict:
        """Prepare two to four versions for the user to choose from. The model itself stays as it is."""
        with self.lock:
            self._need_project()
            if not 2 <= len(variations) <= 4:
                raise PaintError("Give two to four variations")
            ready = []
            for spec in variations:
                palette = Palette(self.palette.colors, self.palette.filaments, self.palette.mixes, self.palette.later, self.palette.can_mix)
                fits: list[dict] = []
                inverse = self._vary(spec, palette, fits)
                try:
                    mixing.look_up(palette.colors, palette.recipes())
                    ready.append({"name": str(spec["name"])[:60], "spec": spec, "states": self.paint.states.copy(),
                                  "leaves": self.paint.leaves(), "palette": palette.entries(), "fits": fits})
                finally:
                    for change in reversed(inverse):
                        self.paint.apply(change)
            self.variations, self.varied_at = ready, (self.opened, self._place(), self.operations)
            self.version += 1
            return {"shown": [{"name": v["name"], "wishes": v["fits"]} for v in ready],
                    "note": "The user sees them side by side and picks one himself. Nothing is painted yet."}

    def open_variations(self) -> list[dict]:
        """The ones that still fit the paint."""
        if self.variations and self.varied_at != (self.opened, self._place(), self.operations):
            self.variations = []
        return self.variations

    def pick_variation(self, number: int) -> dict:
        with self.lock:
            ready = self.open_variations()
            if not 0 <= number < len(ready):
                raise PaintError("That variation is not there any more: the paint changed since.")
            name, spec = ready[number]["name"], ready[number]["spec"]
            palette = Palette(self.palette.colors, self.palette.filaments, self.palette.mixes, self.palette.later, self.palette.can_mix)
            # Do it, take it back while keeping the steps, and commit those: then it can be undone.
            changes = [self.paint.apply(c) for c in reversed(self._vary(spec, palette, []))][::-1]
            self.palette.colors, self.palette.mixes = palette.colors, palette.mixes
            self.settings_changed = True
            if changes:
                self._commit(f"variation: {name}", -1, changes)
            self.variations = []
            self.version += 1
            return self._told({"picked": name})

    def drop_variations(self) -> dict:
        with self.lock:
            self.variations = []
            self.version += 1
            return {"picked": None}

    # ------------------------------------------------------------ names

    def name_thing(self, name: str, detail: str, parts: list[int]) -> dict:
        """Remember which parts a thing on the model consists of. Kept by a triangle of each, not by number."""
        with self.lock:
            name = " ".join(name.lower().split())[:40]
            if not name:
                raise PaintError("Give a name")
            if not parts:
                self.names.pop(name, None)
            else:
                labels = self._parts(detail)
                self._known(labels, parts, detail)
                self.names[name] = {"detail": detail, "triangles": self._one_each(labels, parts)}
            self.version += 1
            return {"names": sorted(self.names)}

    def painted_things(self, result: dict, things: list[tuple[str, list[int] | None]], detail: str = "medium") -> dict:
        """Remember what an operation painted: a name, and its parts when it was painted by part."""
        with self.lock:
            named = [(" ".join(name.lower().split())[:40], parts) for name, parts in things]
            if "operation" in result and any(name for name, _ in named):
                labels = self._parts(detail) if any(parts for _, parts in named) else None
                alone = len({name for name, _ in named}) == 1
                self.painted[result["operation"]] = [
                    (name, alone, np.flatnonzero(np.isin(labels, parts)) if parts else np.empty(0, np.int64)) for name, parts in named if name]
            return result

    def name_painted(self, since: int) -> list[str]:
        """Give what was painted after an operation its name, when it consists of whole parts. What was undone does not count."""
        with self.lock:
            order: list[str] = []
            owner = np.full(len(self.mesh.triangles), -1, np.int64)
            for operation in self.done:
                if operation.number <= since:
                    continue
                for name, alone, roots in self.painted.get(operation.number, []):
                    if name not in order:
                        order.append(name)
                    owner[roots] = order.index(name)
                    if alone:
                        for change in operation.inverse:
                            owner[change.triangles] = order.index(name)
            self.painted.clear()
            given = []
            for number, name in enumerate(order):
                inside = owner == number
                if name in self.names:
                    inside |= self._inside(self.names[name])[0]
                total, best = float(self.mesh.areas[inside].sum()), None
                for detail in ("medium", "coarse", "fine"):
                    labels = self._parts(detail)
                    size = np.bincount(labels, weights=self.mesh.areas)
                    held = np.bincount(labels[inside], weights=self.mesh.areas[inside], minlength=len(size))
                    whole = np.flatnonzero((held > 0.6 * size) & (np.arange(len(size)) > 0))
                    share = float(held[whole].sum()) / max(total, 1e-9)
                    if best is None or share > best[0] + 0.1:
                        best = share, detail, whole
                    if share > 0.85:
                        break
                if best and best[0] > 0.5 and len(best[2]):
                    self.name_thing(name, best[1], [int(p) for p in best[2]])
                    given.append(name)
            return given

    def _one_each(self, labels: np.ndarray, parts: list[int]) -> list[int]:
        """The largest triangle of each part."""
        inside = np.flatnonzero(np.isin(labels, parts))
        order = inside[np.lexsort((-self.mesh.areas[inside], labels[inside]))]
        return [int(t) for t in order[np.unique(labels[order], return_index=True)[1]]]

    def _inside(self, kept: dict) -> tuple[np.ndarray, list[int]]:
        labels = self._parts(kept["detail"])
        parts = sorted({int(labels[t]) for t in kept["triangles"]} - {0})
        return np.isin(labels, parts), parts

    def things(self) -> list[dict]:
        """The named things with their part numbers and present main colour."""
        with self.lock:
            out = []
            for name, kept in sorted(self.names.items()):
                inside, parts = self._inside(kept)
                leaves = self.paint.leaves()
                held = np.bincount(self.paint.states[inside & (self.paint.states >= 0)], weights=self.mesh.areas[inside & (self.paint.states >= 0)], minlength=256)
                split = inside[leaves.root]
                held += np.bincount(leaves.state[split], weights=leaves.area[split], minlength=256)
                out.append({"name": name, "detail": kept["detail"], "parts": parts, "color": int(held.argmax()),
                            "color_percent": round(100 * float(held.max() / max(held.sum(), 1e-9)))})
            return out
