"""Painting by part: the operations of a Session that use the parts found in ``parts``."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from . import grain, kernels, tour
from . import view as views
from .errors import PaintError
from .hollows import find as find_holes
from .hollows import openness
from .leftovers import _border
from .links import continuations
from .parts import Parts
from .raised import candidates, under
from .raised import find as find_raised

DETAIL = {"finest": 0.08, "fine": 0.2, "medium": 0.4, "coarse": 0.8}
HOLES = "holes"  # as detail: every hole is a part, and the rest of the model is number 0, which is no part
STREAKS = "streaks"  # how the undo step of streaks begins
RAISED = "raised"  # the same for raised details, such as barnacles and buttons
NEAR = 20.0  # mm; a wider close-up does not show a border well enough, except on a large model
LOOK_AROUND = [(0, 5), (60, 5), (120, 5), (180, 5), (240, 5), (300, 5), (0, 40), (90, 40), (180, 40), (270, 40), (30, -35), (210, -35)]


def _outline(mask: np.ndarray) -> np.ndarray:
    line = np.zeros_like(mask)
    line[:, 1:] |= mask[:, 1:] != mask[:, :-1]
    line[1:] |= mask[1:] != mask[:-1]
    line[:, :-1] |= line[:, 1:]
    line[:-1] |= line[1:]
    return line


class PartTools:
    """Mixed into Session. Part 1 is the largest; the numbers of a detail level are the same in every view."""

    def _parts(self, detail: str) -> np.ndarray:
        """Part number per triangle, from 1. With detail "holes" or "raised" 0 is the surface outside them."""
        self._need_project()
        if detail == HOLES:
            if HOLES not in self.part_labels:
                self.part_labels[HOLES] = find_holes(self.mesh)
            return self.part_labels[HOLES]
        if detail not in DETAIL and detail != RAISED:
            raise PaintError(f"detail is {', '.join(DETAIL)}, {HOLES} or {RAISED}")
        if self.part_tree is None:
            self.part_tree = Parts(self.mesh)
        if detail == RAISED:
            if RAISED not in self.part_labels:
                self.part_labels["options"] = candidates(self.mesh, self.part_tree.height)
                self.part_labels[RAISED] = find_raised(self.part_labels["options"], len(self.mesh.triangles))
            return self.part_labels[RAISED]
        found = self.part_labels.get(detail)
        if found is None:
            labels = self.part_tree.labels(DETAIL[detail])
            size = np.bincount(labels, weights=self.mesh.areas)
            rank = np.empty(len(size), np.int32)
            rank[np.argsort(-size, kind="stable")] = np.arange(1, len(size) + 1)
            found = self.part_labels[detail] = rank[labels]
        return found

    def _part_colors(self, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Per part: size, its main colour, and the share of that colour. The colour counts by how well it can be
        seen: a hidden back must not outvote the front."""
        sight = self._sight()
        n = int(labels.max()) + 1
        leaves = self.paint.leaves()
        whole = np.flatnonzero(self.paint.states >= 0)
        key = np.concatenate([labels[whole], labels[leaves.root]]).astype(np.int64) * 256
        key += np.concatenate([self.paint.states[whole], leaves.state])
        pairs, back = np.unique(key, return_inverse=True)
        held = np.bincount(back, weights=np.concatenate([(self.mesh.areas * sight)[whole], leaves.area * sight[leaves.root]]))
        main, most = np.zeros(n, np.int64), np.zeros(n)
        order = np.argsort(held, kind="stable")
        main[pairs[order] // 256] = pairs[order] % 256
        most[pairs[order] // 256] = held[order]
        size = np.bincount(labels, weights=self.mesh.areas, minlength=n)
        shown = np.bincount(labels, weights=self.mesh.areas * sight, minlength=n)
        return size, main, most / np.maximum(shown, 1e-12)

    def _sight(self) -> np.ndarray:
        """How much open sky each triangle sees, never quite zero."""
        if "sight" not in self.part_labels:
            sight = np.maximum(openness(self.mesh, 96), 1e-3)
            # What stands on the bed is never seen.
            sight[(self.mesh.normals[:, 2] < -0.99) & (self.mesh.centers[:, 2] < self.mesh.bounds[0][2] + 0.05)] = 1e-3
            self.part_labels["sight"] = sight
        return self.part_labels["sight"]

    def _sights(self) -> np.ndarray:
        """What each of the directions of the tour sees."""
        if "sights" not in self.part_labels:
            self.part_labels["sights"] = tour.sights(self.mesh)
        return self.part_labels["sights"]

    def _near_border(self) -> np.ndarray:
        """Per triangle: is its middle within NEAR_BORDER of something that touches another colour?"""
        leaves = self.paint.leaves()
        border = _border(self.mesh.neighbors, self.paint.states, leaves.state, *self.paint.links())
        middles = np.concatenate([self.mesh.centers, leaves.corners.reshape(-1, 3, 3).mean(1)])[border]
        if not len(middles):
            return np.zeros(len(self.mesh.triangles), np.bool_)
        far, _ = cKDTree(middles).query(self.mesh.centers, distance_upper_bound=tour.NEAR_BORDER, workers=1)
        return far <= tour.NEAR_BORDER

    def _plan_extras(self, width: float) -> None:
        """The close-ups of borders that are hard to reach, for the paint of the moment a tour starts."""
        at = (width, self._place(), self.operations)
        if self.extra_at == at:
            return
        _, stops, first = self.tour
        del stops[self.tour_fixed :]
        first[first >= self.tour_fixed] = -1
        tour.extra(self.mesh, width, first, stops, self._sights(), self._near_border())
        self.extra_at = at

    def _seen(self, view: str, values: np.ndarray) -> np.ndarray:
        """The value of the triangle under every pixel of the picture, -1 beside the model."""
        ids = self.frame(view).ids[::2, ::2]
        n = len(self.mesh.triangles)
        root = np.where(ids < n, np.maximum(ids, 0), 0)
        leaves = self.paint.leaves()
        if len(leaves.root):
            split = ids >= n
            root[split] = leaves.root[ids[split] - n]
        return np.where(ids >= 0, values[root], -1)

    def show_parts(self, view: str, detail: str = "medium", limit: int = 60, only_unpainted: bool = False) -> dict:
        from .session import _inner_pixel

        with self.lock:
            labels = self._parts(detail)
            size, main, share = self._part_colors(labels)
            seen = self._seen(view, np.where(labels > 0, labels, -1))
            values, counts = np.unique(seen[seen >= 0], return_counts=True)
            big = counts >= 60
            if only_unpainted:
                big &= main[values] == 0
            image = np.array(self.picture(view, grid=False), np.float32)
            hues = np.random.default_rng(3).uniform(40, 255, (len(size), 3)).astype(np.float32)
            inside = seen >= 0
            image[inside] = image[inside] * 0.45 + hues[seen[inside]] * 0.55
            edge = np.zeros_like(inside)
            edge[:, 1:] |= seen[:, 1:] != seen[:, :-1]
            edge[1:] |= seen[1:] != seen[:-1]
            image[edge & inside] *= 0.35
            marks, rows = [], []
            for i in np.argsort(-counts, kind="stable"):
                if not big[i] or len(rows) >= limit:
                    continue
                part = int(values[i])
                x, y = _inner_pixel(seen == part)
                rows.append([part, x, y, round(float(size[part]), 1), int(main[part]), round(float(share[part]) * 100)])
                marks.append((x, y, str(part)))
            return {
                "detail": detail, "parts_in_model": int((size[1:] > 1).sum()), "not_listed": int(big.sum()) - len(rows),
                "columns": ["part", "x", "y", "area_mm2", "main_color", "main_color_percent"], "parts": rows,
                "image": views.draw_numbers(Image.fromarray(image.astype(np.uint8)), marks),
            }

    def _alike(self, labels: np.ndarray, wanted: list[int]) -> np.ndarray:
        """Parts with about the same area and the same length, width and thickness as one of ``wanted``."""
        n = int(labels.max()) + 1
        a, c = self.mesh.areas, self.mesh.centers
        size = np.maximum(np.bincount(labels, weights=a, minlength=n), 1e-12)
        middle = np.stack([np.bincount(labels, weights=a * c[:, k], minlength=n) / size for k in range(3)], 1)
        off = c - middle[labels]
        spread = np.zeros((n, 3, 3))
        for i in range(3):
            for j in range(i, 3):
                spread[:, i, j] = spread[:, j, i] = np.bincount(labels, weights=a * off[:, i] * off[:, j], minlength=n) / size
        shape = np.sqrt(np.maximum(np.linalg.eigvalsh(spread), 0)) + 0.05
        shape = np.log(np.concatenate([np.sqrt(size)[:, None], shape], 1))
        near = np.zeros(n, np.bool_)
        for part in wanted:
            near |= np.abs(shape - shape[part]).max(1) < np.log(1.25)
        near[0] = False
        return near

    def _known(self, labels: np.ndarray, numbers, detail: str = "") -> list[int]:
        top = int(labels.max())
        wrong = [p for p in numbers if not 1 <= p <= top]
        if not top:
            raise PaintError("This model has no " + {HOLES: "holes", RAISED: "raised details"}.get(detail, "parts"))
        if wrong or not numbers:
            raise PaintError(f"Parts are numbered 1 to {top}, not {wrong}. Use the numbers of show_parts.")
        return list(numbers)

    def fill_parts(self, colors: dict[int, int], detail="medium", alike=False, only_over=None, preview=False, view=None) -> dict:
        """Paint whole parts, all the way round, also where no view shows them."""
        with self.lock:
            labels = self._parts(detail)
            self._known(labels, colors, detail)
            over = self._over(only_over)
            target = np.full(int(labels.max()) + 1, -1, np.int64)
            for color in sorted(set(colors.values())):
                self._color(color)
                if alike:
                    target[self._alike(labels, [p for p, c in colors.items() if c == color])] = color
            for part, color in colors.items():
                target[part] = color
            wanted = target[labels]
            changes = [self.paint.fill_change(wanted == c, int(c), over) for c in sorted(set(colors.values()))]
            one = next(iter(colors.values())) if len(set(colors.values())) == 1 else -1
            result = self._finish(f"fill {int((target >= 0).sum())} {detail} parts", one, changes, preview, view)
            result["parts"] = int((target >= 0).sum())
            whole = float(self.mesh.areas[wanted >= 0].sum())
            result["parts_mm2"] = round(whole, 2)
            if preview and result["changed_mm2"] < 0.9 * whole:
                result["note"] = "Magenta is only what changes: the rest of these parts has the colour already, or only_over keeps it."
            return result

    def fill_things(self, view: str, spots: list[tuple[float, float, float]], color: int, only_over=None, preview=False) -> dict:
        """Paint the things at some spots (x, y, radius, all in pixels), each up to its own edge."""
        with self.lock:
            self._color(color)
            if not spots:
                raise PaintError("Give at least one spot")
            self._parts(RAISED)
            others = [self._parts(d) for d in ("fine", "medium", "coarse")]
            frame = self.frame(view)
            aims, places, missed = [], [], []
            for x, y, radius in spots:
                try:
                    aims.append((self._hit(view, x, y)[1], radius / frame.camera.scale))
                    places.append([round(x), round(y)])
                except PaintError:
                    missed.append([round(x), round(y)])
            chosen = np.zeros(len(self.mesh.triangles), np.bool_)
            for place, found in zip(places, under(self.mesh, self.part_labels["options"], others, aims, frame.camera.axes()[2])):
                if found is None:
                    missed.append(place)
                else:
                    chosen[found] = True
            change = self.paint.fill_change(chosen, color, self._over(only_over))
            result = self._finish(f"fill {len(spots) - len(missed)} things", color, [change], preview, view)
            result["things"] = len(spots) - len(missed)
            result["nothing_found_at"] = missed
            return result

    def fill_parts_inside(self, view: str, polygon, color: int, detail="medium", only_over=None, preview=False) -> dict:
        """Paint whole parts that have most of their visible surface inside an outline drawn on a view."""
        with self.lock:
            labels = self._parts(detail)
            self._color(color)
            if len(polygon) < 3:
                raise PaintError("An outline needs at least 3 points")
            seen = self._seen(view, labels)
            inside = Image.new("1", (seen.shape[1], seen.shape[0]))
            ImageDraw.Draw(inside).polygon([(float(x), float(y)) for x, y in polygon], fill=1)
            top = int(labels.max()) + 1
            total = np.bincount(seen[seen >= 0], minlength=top)
            held = np.bincount(seen[(seen >= 0) & np.array(inside)], minlength=top)
            chosen = (held > 0.6 * total) & (held > 0)
            chosen[0] = False
            change = self.paint.fill_change(chosen[labels], color, self._over(only_over))
            result = self._finish(f"fill {int(chosen.sum())} {detail} parts inside an outline", color, [change], preview, view)
            result["parts"] = int(chosen.sum())
            return result

    def band_parts(
        self, groups: list[list[int]], colors: list[int], ends: list[float], detail="coarse", start="inside",
        only_over=None, preview=False, view=None,
    ) -> dict:
        """Colour bands across each group of parts, along its own length. ``ends`` are fractions, the last one 1."""
        with self.lock:
            labels = self._parts(detail)
            self._known(labels, [p for g in groups for p in g], detail)
            if len(ends) != len(colors) or not colors or any(b <= a for a, b in zip([0.0, *ends], ends)) or abs(ends[-1] - 1) > 1e-6:
                raise PaintError("Give one end per colour, rising, and 1 for the last, for example [0.5, 0.8, 1]")
            if start not in ("inside", "outside", "bottom", "top"):
                raise PaintError("start is inside, outside, bottom or top")
            for color in colors:
                self._color(color)
            over = self._over(only_over)
            low, high = self.mesh.bounds
            order = np.argsort(labels, kind="stable")
            first = np.searchsorted(labels[order], np.arange(int(labels.max()) + 2))
            inverse = []
            before = self.paint.states.copy()
            changes = []
            try:
                for group in groups:
                    roots = np.sort(np.concatenate([order[first[p] : first[p + 1]] for p in set(group)]))
                    c, a = self.mesh.centers[roots], self.mesh.areas[roots]
                    middle = (c * a[:, None]).sum(0) / a.sum()
                    _, axes = np.linalg.eigh(((c - middle) * a[:, None]).T @ (c - middle))
                    along = axes[:, 2]
                    # Point the axis away from the end where the first colour belongs.
                    away = {"inside": middle - (low + high) / 2, "outside": (low + high) / 2 - middle,
                            "bottom": np.array([0, 0, 1.0]), "top": np.array([0, 0, -1.0])}[start]
                    if along @ away < 0:
                        along = -along
                    used = np.unique(self.mesh.triangles[roots])
                    points = np.zeros_like(self.mesh.vertices)
                    points[used] = (self.mesh.vertices[used] - middle) @ np.stack([along, axes[:, 1], axes[:, 0]], 1)
                    corner = points[self.mesh.triangles[roots]][:, :, 0]
                    lo, hi = corner.min(), corner.max()
                    wide = float(np.abs(points[used, 1]).max()) + 9
                    cut = [lo - 9, *(lo + (hi - lo) * np.array(ends[:-1])), hi + 9]
                    for color, x0, x1 in zip(colors, cut, cut[1:]):
                        box = np.array([[x0, -wide], [x1, -wide], [x1, wide], [x0, wide]])
                        mine = roots[(corner.max(1) > x0) & (corner.min(1) < x1)]
                        change = self.paint.cursor_change(mine, points, kernels.POLYGON, np.zeros(3), 0.0, box, 0.15, color, over)
                        if len(change):
                            changes.append(change)
                            inverse.append(self.paint.apply(change))
            finally:
                for change in reversed(inverse):
                    self.paint.apply(change)
            assert (before == self.paint.states).all()
            if not preview:
                self.banded |= np.isin(labels, [p for g in groups for p in g])
            return self._finish(f"{len(colors)} bands on {len(groups)} parts", -1, changes, preview, view)

    def streak(
        self, colors: list[int], shares: list[float], only_over: list[int], width=1.5, length=15.0, place="anywhere",
        parts: list[int] | None = None, things: list[str] | None = None, detail="medium", ground: int | None = None, variant=1, preview=False, view=None,
    ) -> dict:
        """Ragged streaks along the relief, such as the folds of a coat or the barbs of a feather."""
        with self.lock:
            self._need_project()
            for color in [*colors, *([] if ground is None else [ground])]:
                self._color(color)
            if not colors or len(shares) != len(colors) or min(shares) <= 0 or sum(shares) > 0.95:
                raise PaintError("Give one share per colour, such as 0.2, together at most 0.95: the rest keeps its colour")
            if len(set(colors)) != len(colors) or ground in colors:
                raise PaintError("Give every colour once")
            if not only_over:
                raise PaintError("only_over is needed: the present colours of the surface that gets streaks")
            if not 0.4 <= width <= 20 or not width <= length <= 200:
                raise PaintError("width_mm goes from 0.4 to 20, and length_mm from the width to 200")
            if place not in ("anywhere", "hollows", "ridges"):
                raise PaintError("place is anywhere, hollows or ridges")
            over = self._over(only_over)
            inside = (self.paint.states < 0) | over[np.maximum(self.paint.states, 0)]
            if parts or things:
                wanted = np.zeros(len(inside), np.bool_)
                for thing in things or []:
                    name = " ".join(thing.lower().split())[:40]  # as name_thing keeps it
                    if name not in self.names:
                        raise PaintError(f'There is nothing called "{name}". Known: {", ".join(sorted(self.names)) or "none yet"}. Use parts, or name it with name_thing first.')
                    wanted |= self._inside(self.names[name])[0]
                if parts:
                    labels = self._parts(detail)
                    wanted |= np.isin(labels, self._known(labels, parts, detail))
                inside &= wanted
            if not inside.any():
                raise PaintError("None of that surface has a colour of only_over")
            found = grain.plan(self.mesh, inside, shares, width, length, place, variant)
            changes = [self.paint.fill_change(found == i, c, over) for i, c in enumerate(colors)]
            if ground is not None:
                changes.append(self.paint.fill_change(inside & (found < 0), ground, over))
            result = self._finish(f"{STREAKS} in {len(colors)} colours", -1, changes, preview, view)
            total = float(self.mesh.areas[inside].sum())
            result["shares"] = {c: round(float(self.mesh.areas[found == i].sum()) / total, 3) for i, c in enumerate(colors)}
            # Nothing named: say what was reached. Not when nothing changed, or "undo" would take back something else.
            if not (parts or things) and ("operation" in result or "preview" in result):
                # A split triangle of another colour is inside, but the fill leaves it alone: only what was changed counts.
                streaked = np.zeros(len(inside), np.bool_)
                for change in changes[: len(colors)]:
                    streaked[change.triangles] = True
                result.update(self._reached(streaked))
            return result

    def _reached(self, streaked: np.ndarray) -> dict:
        """The parts that have streaks, when there is more than one: the largest twelve, and a warning."""
        labels = self._parts("medium")
        size = np.bincount(labels, weights=self.mesh.areas)
        held = np.bincount(labels, weights=self.mesh.areas * streaked, minlength=len(size))
        hit = np.flatnonzero(held > 0)
        if len(hit) < 2:
            return {}
        rows = [{"part": int(p), "mm2": round(float(held[p]), 1)} for p in hit[np.argsort(-held[hit], kind="stable")][:12]]
        for name in sorted(self.names):
            thing = np.bincount(labels, weights=self.mesh.areas * self._inside(self.names[name])[0], minlength=len(size))
            for row in rows:
                if thing[row["part"]] > 0.5 * size[row["part"]]:
                    row.setdefault("thing", name)
        return {"reached": rows, "warning": (
            f'These streaks cover everything in that colour, on {len(hit)} parts. "reached" lists the largest, by the numbers of show_parts '
            "with detail medium. Look at all sides with look_around. If anything has streaks that the user did not ask for: undo, then call "
            "streak again with things or parts.")}

    def _made_streaks(self) -> np.ndarray:
        """Triangles in and right beside streaks made here, unless they were painted over later."""
        mask = np.zeros(len(self.mesh.triangles), np.bool_)
        for operation in self.done:
            for change in operation.inverse:
                mask[change.triangles] = operation.text.startswith(STREAKS)
        if mask.any():
            for _ in range(3):
                beside = self.mesh.neighbors[mask]
                mask[beside[beside >= 0]] = True
        return mask

    def half_painted(self, detail="medium", max_area=80.0, min_wrong=0.2, limit=9, go_on=False) -> dict:
        """Parts with more than one colour, worst first, each with a view at the colour that is in the minority.
        Also parts with another colour on a side that is hard to see, by area alone (``hidden_side``)."""
        from .session import FRAMES_KEPT, _sheet

        with self.lock:
            labels = self._parts(detail)
            size, main, share = self._part_colors(labels)
            banded = np.bincount(labels, weights=self.mesh.areas * self.banded, minlength=len(size)) > 0.5 * size
            streaked = np.bincount(labels, weights=self.mesh.areas * self._streaked(), minlength=len(size)) > 0.5 * size
            banded |= streaked
            wrong = size * (1 - share)
            found = np.flatnonzero((size <= max_area) & (wrong >= min_wrong) & (share < 0.97) & ~banded)
            found = found[found > 0]
            leaves = self.paint.leaves()
            root = np.concatenate([np.arange(len(labels)), leaves.root])
            state = np.concatenate([self.paint.states, leaves.state])
            area = np.concatenate([self.mesh.areas, leaves.area])
            # The share of the main colour when every side counts the same: a hidden back shows here and not above.
            same = state == main[labels[root]]
            plain = np.bincount(labels[root[same]], weights=area[same], minlength=len(size)) / np.maximum(size, 1e-12)
            hidden = np.flatnonzero(
                (size <= max(400.0, max_area)) & (size * (1 - plain) >= 2.0) & (plain < 0.90) & ~banded)
            hidden = np.setdiff1d(hidden[hidden > 0], found)
            wrong[hidden] = (size * (1 - plain))[hidden]
            found = np.concatenate([found, hidden])
            found = found[np.argsort(-wrong[found], kind="stable")]
            center = np.concatenate([self.mesh.centers, leaves.corners.reshape(-1, 3, 3).mean(1)])
            odd = np.flatnonzero((state >= 0) & (state != main[labels[root]]))
            keys = [(detail, int(part)) for part in found]
            places, left, _ = self._next_rows("half_painted", keys, min(limit, FRAMES_KEPT), go_on)
            rows, pictures = [], []
            for part in found[places].tolist():
                mine = odd[labels[root[odd]] == part]
                held = np.bincount(state[mine], weights=area[mine])
                facing = (self.mesh.normals[root[mine]] * area[mine, None]).sum(0)
                view, x, y, seen = self._aim(center[mine], area[mine], facing, root[mine])
                rows.append({
                    "part": part, "area_mm2": round(float(size[part]), 1), "main_color": int(main[part]),
                    "main_color_percent": round(float(share[part]) * 100), "other_color": int(held.argmax()),
                    "view": view, "x": round(x), "y": round(y), "visible": seen,
                    "by_area_percent": round(float(plain[part]) * 100),
                })
                if part in hidden:
                    rows[-1]["hidden_side"] = True
                picture = self.picture(view, grid=False)
                edge = self._seen(view, labels) == part
                pixels = np.array(picture)
                line = np.zeros_like(edge)
                line[:, 1:] |= edge[:, 1:] != edge[:, :-1]
                line[1:] |= edge[1:] != edge[:-1]
                line[:, :-1] |= line[:, 1:]
                line[:-1] |= line[1:]
                pixels[line] = (255, 0, 255)
                small = Image.fromarray(pixels).resize((400, 400), Image.Resampling.LANCZOS)
                pictures.append(views.draw_numbers(small, [(50, 16, f"part {part}")]))
            out = {"detail": detail, "found": len(found), "left": left, "wrong_mm2": round(float(wrong[found].sum()), 1), "parts": rows}
            if pictures:
                out["image"] = _sheet(pictures)
            return out

    def odd_parts(self, detail="medium", limit=9, go_on=False) -> dict:
        """Parts whose colour does not fit: the part they run on into, or most of their lookalikes near by, differs."""
        from .session import FRAMES_KEPT, _sheet

        with self.lock:
            labels = self._parts(detail)
            size, main, share = self._part_colors(labels)
            # A streaked part has several colours on purpose: it cannot be the odd one.
            share[np.bincount(labels, weights=self.mesh.areas * self._streaked(), minlength=len(size)) > 0.5 * size] = 0
            if (detail, "links") not in self.part_labels:
                self.part_labels[detail, "links"] = continuations(self.mesh, labels)
            rows = []
            for i, j in self.part_labels[detail, "links"]:
                if i and j and main[i] != main[j] and min(share[i], share[j]) > 0.6:
                    small, large = (i, j) if size[i] < size[j] else (j, i)
                    rows.append((float(size[small]), small, large, "runs on into"))
            told = {r[1] for r in rows}
            for part, other, _ in self._unlike(labels, size, np.where(share > 0.75, main, -1)):
                if part not in told:
                    rows.append((float(size[part]), part, other, "looks like"))
            rows.sort(key=lambda r: (r[3] != "runs on into", -r[0]))  # the surest reason first
            keys = [(detail, int(part), int(other), why) for _, part, other, why in rows]
            places, left, _ = self._next_rows("odd_parts", keys, min(limit, FRAMES_KEPT), go_on)
            out, pictures = [], []
            for _, part, other, why in (rows[i] for i in places):
                mine = np.flatnonzero(labels == part)
                facing = (self.mesh.normals[mine] * self.mesh.areas[mine, None]).sum(0)
                view, x, y, seen = self._aim(self.mesh.centers[mine], self.mesh.areas[mine], facing, mine)
                around = self._seen(view, labels)
                pixels = np.array(self.picture(view, grid=False))
                for p, color in ((part, (255, 0, 255)), (other, (0, 255, 255))):
                    pixels[_outline(around == p)] = color
                small = Image.fromarray(pixels).resize((400, 400), Image.Resampling.LANCZOS)
                pictures.append(views.draw_numbers(small, [(50, 16, f"part {part}")]))
                out.append({
                    "part": int(part), "color": int(main[part]), "area_mm2": round(float(size[part]), 1), "reason": why,
                    "other": int(other), "other_color": int(main[other]), "view": view, "x": round(x), "y": round(y),
                    "visible": seen,
                })
            result = {"detail": detail, "found": len(rows), "left": left, "parts": out}
            if pictures:
                result["image"] = _sheet(pictures)
            return result

    def _unlike(self, labels, size, main):
        """(part, a lookalike, its colour) for parts that differ from at least 3 in 4 of their nearest lookalikes."""
        a, c, n = self.mesh.areas, self.mesh.centers, len(size)
        safe = np.maximum(size, 1e-12)
        middle = np.stack([np.bincount(labels, weights=a * c[:, k], minlength=n) / safe for k in range(3)], 1)
        off = c - middle[labels]
        spread = np.zeros((n, 3, 3))
        for i in range(3):
            for j in range(i, 3):
                spread[:, i, j] = spread[:, j, i] = np.bincount(labels, weights=a * off[:, i] * off[:, j], minlength=n) / safe
        shape = np.sqrt(np.maximum(np.linalg.eigvalsh(spread), 0)) + 0.05
        shape = np.log(np.concatenate([np.sqrt(safe)[:, None], shape], 1))
        usable = np.flatnonzero((size >= 2.0) & (main >= 0))
        usable = usable[usable > 0]
        for part in usable:
            near = usable[(np.abs(shape[usable] - shape[part]).max(1) < np.log(1.25)) & (usable != part)]
            if len(near) < 4:
                continue
            near = near[np.argsort(((middle[near] - middle[part]) ** 2).sum(1), kind="stable")[:6]]
            colors, times = np.unique(main[near], return_counts=True)
            if times.max() >= 0.75 * len(near) and colors[times.argmax()] != main[part]:
                color = colors[times.argmax()]
                yield int(part), int(near[main[near] == color][0]), int(color)

    def inspect(self, start: int | None = None, width_mm: float | None = None) -> dict:
        """The next nine close-ups of a tour that shows all of the surface that can be seen."""
        from .session import _sheet

        with self.lock:
            self._need_project()
            low, high = self.mesh.bounds
            largest = float((high - low).max())
            near = max(largest / 5, NEAR)
            going_on = self.tour[0] if self.tour is not None and self.toured else max(largest / 5, 12.0)
            if self.toured and width_mm == round(self.tour[0], 1):
                width_mm = None  # the width that was told, given back: the same tour
            width = float(min(width_mm or going_on, near))  # a wider one is no error
            if self.tour is None or self.tour[0] != width:
                self.tour = (width, *tour.plan(self.mesh, width))
                self.toured = set()
                self.tour_fixed, self.extra_at = len(self.tour[1]), None
            _, stops, _ = self.tour
            all_shown = all(i in self.toured for i in range(len(stops)))
            # Without a message to say that a new check begins: all was shown, and it was painted since. Never within a
            # message, or a repair would start it again and again.
            if start is None and all_shown and not self.in_message and self.shown_at != (self._place(), self.operations):
                self.begin_tour()
            if not self.toured:
                self._plan_extras(width)
            left = [i for i in range(len(stops)) if i not in self.toured]
            chosen = left[:9] if start is None else list(range(start, min(start + 9, len(stops))))
            rows, pictures = [], []
            for i in chosen:
                stop = stops[i]
                view = self.look("front", stop["azimuth"], stop["elevation"], 1.0, center_mm=stop["center"])
                camera = self.cameras[view]
                self.cameras[view] = type(camera)(
                    camera.azimuth, camera.elevation, camera.target, camera.width / width, camera.width, camera.height
                )
                small = self.picture(view, grid=False).resize((520, 520), Image.Resampling.LANCZOS)
                pictures.append(views.draw_numbers(small, [(24, 16, view)]))
                rows.append({"stop": i, "view": view, "azimuth": round(stop["azimuth"], 1), "elevation": round(stop["elevation"], 1)})
                self.close_ups += i not in self.toured
                self.toured.add(i)
            if left and len(self.toured) == len(stops):
                self.shown_at = (self._place(), self.operations)
            result = {"stops": len(stops), "left": len(stops) - len(self.toured), "looked_at_percent": self.looked_at(), "width_mm": round(width, 1), "views": rows}
            if pictures:
                result["image"] = _sheet(pictures, 520)
            return result

    def begin_tour(self) -> None:
        """Nothing was looked at yet: a new job starts at 0. The planned close-ups stay."""
        with self.lock:
            self.toured = set()
            self.shown_at = None

    def care(self) -> dict:
        """What a detailed job is measured by: what was looked at up close, and what has no paint."""
        with self.lock:
            bare = next((row["percent"] for row in self.stats()["colors"] if row["color"] == 0), 0.0)
            stops = None if self.tour is None else len(self.tour[1])
            # None too while nothing of the tour was shown yet: a new check that has not begun says nothing about what is left.
            left = None if stops is None or (stops and not self.toured) else stops - len(self.toured)
            return {"looked": self.looked_at(), "left": left, "close_ups": self.close_ups, "bare": bare}

    def repainted(self, operation: int, colors: list[str], mixes: list[dict], later=()) -> float:
        """Share of the surface, 0 to 1, on triangles that are painted differently than after ``operation``."""
        with self.lock:
            then = self.as_it_was(operation, colors, mixes, later)[0]
            return float(self.mesh.areas[self.paint.states != then].sum() / self.mesh.areas.sum())

    def looked_at(self) -> float:
        """Share of the surface that can be seen which ``inspect`` has shown."""
        with self.lock:
            if self.tour is None or not self.toured:
                return 0.0
            _, _, first = self.tour
            visible = tour.can_be_seen(self._sights(), len(first))
            shown = np.isin(first, list(self.toured)) & visible
            return round(100 * float(self.mesh.areas[shown].sum() / self.mesh.areas[visible].sum()), 1)

    def finish_unpainted(self, only_small: float = 0.0, preview=False, view=None) -> dict:
        """Give unpainted surface the colour of the part it belongs to, or of its closest painted neighbour part."""
        with self.lock:
            self._parts("fine")
            tree = self.part_tree
            base = tree.base
            leaves = self.paint.leaves()
            whole = np.flatnonzero(self.paint.states > 0)
            painted = leaves.state > 0
            key = np.concatenate([base[whole], base[leaves.root[painted]]]).astype(np.int64) * 256
            key += np.concatenate([self.paint.states[whole], leaves.state[painted]])
            pairs, back = np.unique(key, return_inverse=True)
            held = np.bincount(back, weights=np.concatenate([self.mesh.areas[whole], leaves.area[painted]]))
            tally: list[dict[int, float]] = [{} for _ in range(tree.count)]
            for k, area in zip(pairs.tolist(), held.tolist()):
                tally[k // 256][k % 256] = area
            target = np.array([max(t, key=t.get) if t else 0 for t in tally])
            waiting = [[] if t else [i] for i, t in enumerate(tally)]
            for _, kept, joined in tree.joins:
                a, b = tally[kept], tally[joined]
                if waiting[kept] and b:
                    target[waiting[kept]] = max(b, key=b.get)
                    waiting[kept] = []
                if waiting[joined] and a:
                    target[waiting[joined]] = max(a, key=a.get)
                    waiting[joined] = []
                waiting[kept] += waiting[joined]
                for color, area in b.items():
                    a[color] = a.get(color, 0.0) + area
            over = self._over([0])
            wanted = target[base]
            changes = [self.paint.fill_change(wanted == c, int(c), over) for c in np.unique(target) if c > 0]
            return self._finish("finish unpainted surface", -1, changes, preview, view)

    def look_around(self, zoom: float = 1.0, center=None) -> dict:
        """Twelve pictures around the model on one sheet, each with its own view id."""
        with self.lock:
            tile, wide = 480, 4
            sheet = Image.new("RGB", (tile * wide, tile * 3), "white")
            rows = []
            for i, (azimuth, elevation) in enumerate(LOOK_AROUND):
                view = self.look("front", azimuth, elevation, zoom, center, style="paint")
                rows.append({"view": view, "azimuth": azimuth, "elevation": elevation})
                small = self.picture(view, grid=False).resize((tile, tile), Image.Resampling.LANCZOS)
                sheet.paste(views.draw_numbers(small, [(24, 16, view)]), (tile * (i % wide), tile * (i // wide)))
            return {"views": rows, "image": sheet}
