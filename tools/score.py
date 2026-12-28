"""How well do the parts that PaintPilot finds match paint by hand?

    uv run python tools/score.py FOLDER... [--src OTHER/src] [--json OUT]

Every .3mf in a folder is a PrusaSlicer 2.x project painted by a person. Reported per model: the share of the painted
surface that comes out right when every part gets its most common colour. Smaller parts always score higher, so the same
number is also given at fixed numbers of parts (--src measures another version of the code with the same script).
A streaked part (ragged streaks of two or more colours, on purpose) may keep its set of colours.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np

COUNTS = (100, 300, 1000, 3000)
GROOVES = (0.0, 0.03, 0.05, 0.08, 0.12, 0.2, 0.3, 0.4, 0.55, 0.8, 1.1, 1.5, 2.2, 3.2, 5.0)


def load(path):
    """Mesh and paint of all objects together; unpainted surface gets the colour of its extruder."""
    from paintpilot import mesh as meshes
    from paintpilot import modelxml, paint

    with zipfile.ZipFile(path) as z:
        tree, found = modelxml.parse_model(z.read("3D/3dmodel.model"))
        config = "Metadata/Slic3r_PE_model.config"
        volumes = {}
        if config in z.namelist():
            for o in ET.fromstring(z.read(config)).iter("object"):
                whole = {k.get("key"): k.get("value") for k in o.findall("metadata")}
                for v in o.iter("volume"):
                    d = {k.get("key"): k.get("value") for k in v.findall("metadata")}
                    extruder = int(d.get("extruder") or 0) or int(whole.get("extruder") or 0) or 1
                    row = int(v.get("firstid")), int(v.get("lastid")), d.get("volume_type", "ModelPart"), extruder
                    volumes.setdefault(int(o.get("id")), []).append(row)
    items = [
        (int(i.get("objectid")), modelxml.matrix(i.get("transform")))
        for i in tree.iter() if modelxml.local(i.tag) == "item" and int(i.get("objectid")) in found
    ]
    seen, points, tris, base, strings = set(), [], [], [], {}
    np_, nt = 0, 0
    for number, matrix in items or [(k, np.eye(4)) for k in found]:
        if number in seen:
            continue
        seen.add(number)
        g = found[number]
        for first, last, kind, extruder in volumes.get(number) or [(0, len(g.triangles) - 1, "ModelPart", 1)]:
            t = g.triangles[first : last + 1]
            if kind != "ModelPart" or not len(t):
                continue
            tris.append(t + np_)
            base.append(np.full(len(t), extruder))
            strings.update({i - first + nt: s for i, s in g.paint.items() if first <= i <= last})
            nt += len(t)
        points.append(g.vertices @ matrix[:3, :3].T + matrix[:3, 3])
        np_ += len(g.vertices)
    mesh = meshes.build(np.concatenate(points), np.concatenate(tris))
    state = paint.PaintState(mesh)
    state.load(strings)
    base = np.concatenate(base)
    bare = state.states == 0
    state.states[bare] = base[bare]
    for i, tokens in state.trees.items():
        state.trees[i] = np.where(tokens == 0, base[i], tokens).astype(tokens.dtype)
    state._changed()
    return mesh, state


def pieces(mesh, state):
    """(root triangle, colour, area) of every painted piece."""
    leaves = state.leaves()
    whole = np.flatnonzero(state.states >= 0)
    return (
        np.concatenate([whole, leaves.root]), np.concatenate([state.states[whole], leaves.state]).astype(np.int64),
        np.concatenate([mesh.areas[whole], leaves.area]),
    )


def right(labels, root, color, area, streaked=None):
    """Area that keeps its colour when every part gets its most common one, and the number of parts
    over a hundred thousandth of the surface (the same at every print size)."""
    many = int(color.max()) + 1
    part = labels[root]
    held = np.bincount(part * many + color, weights=area, minlength=(int(labels.max()) + 1) * many).reshape(-1, many)
    size = held.sum(1)
    good = held.max(1)
    if streaked is not None:
        # In a streaked part each colour of the set is right; what counts is that no other object is in the part.
        inside = np.bincount(part[streaked[root]], weights=area[streaked[root]], minlength=len(size))
        mine = np.bincount(
            (part * many + color)[~streaked[root]], weights=area[~streaked[root]], minlength=held.size
        ).reshape(-1, many).max(1)
        good = np.maximum(good, np.maximum(inside, mine))
    return good.sum() / size.sum(), int((size > 1e-5 * size.sum()).sum())


def score(path, scale=1.0):
    from paintpilot.parts import Parts

    mesh, state = load(path)
    if scale != 1:
        from paintpilot import mesh as meshes

        mesh = meshes.build(mesh.vertices * scale, mesh.triangles)
    root, color, area = pieces(mesh, state)
    area = area * (scale * scale if len(area) and scale != 1 else 1)
    whole = root[: int((state.states >= 0).sum())]
    area[: len(whole)] = mesh.areas[whole]
    streaked = streaks(path)
    start = time.time()
    tree = Parts(mesh)
    out = {"file": Path(path).name, "height_mm": round(float(np.ptp(mesh.vertices[:, 2]))), "seconds": round(time.time() - start, 1)}
    out["one_colour"] = float(np.bincount(color, weights=area).max() / area.sum())
    for name, groove in (("fine", 0.2), ("medium", 0.4), ("coarse", 0.8)):
        out[name], out[f"parts_{name}"] = right(tree.labels(groove), root, color, area, streaked)
    curve = [right(tree.labels(g), root, color, area, streaked) for g in GROOVES]
    n = np.log([max(c[1], 1) for c in curve])[::-1]
    fit = np.array([c[0] for c in curve])[::-1]
    for count in COUNTS:
        inside = n[0] <= np.log(count) <= n[-1]
        out[f"at_{count}"] = float(np.interp(np.log(count), n, fit)) if inside else None
    out["streaked"] = float(mesh.areas[streaked].sum() / mesh.areas.sum()) if streaked is not None else 0.0
    return out


def streaks(path):
    """Streaked triangles of the paint, always found with the code of this repo so that versions are compared fairly."""
    found = STREAKS / (Path(path).name + ".npy")
    return np.load(found) if STREAKS and found.exists() else None


STREAKS = Path()


def main():
    global STREAKS
    say = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    say.add_argument("folders", nargs="+")
    say.add_argument("--src", help="src folder of another version of PaintPilot")
    say.add_argument("--streaks", help="folder with a mask of streaked triangles per model (file name + .npy)")
    say.add_argument("--find-streaks", action="store_true", help="write those masks first, with this version of the code")
    say.add_argument("--scale", type=float, default=1.0, help="measure as if the model were printed at this size")
    say.add_argument("--json")
    a = say.parse_args()
    if a.src:
        sys.path.insert(0, a.src)
    STREAKS = Path(a.streaks) if a.streaks else Path("/nonexistent")
    if a.find_streaks:
        from paintpilot import parts
        from paintpilot import streaks as finder

        if str(STREAKS) == "/nonexistent":
            raise SystemExit("--find-streaks also needs --streaks DIR, where the masks are written")
        STREAKS.mkdir(parents=True, exist_ok=True)
        for path in (p for folder in a.folders for p in sorted(Path(folder).glob("*.3mf"))):
            mesh, state = load(path)
            tree = parts.Parts(mesh)
            mask = finder.find(mesh, state, tree.labels(0.2), tree.labels(0.4), tree.labels(0.8))
            np.save(STREAKS / (path.name + ".npy"), mask)
            print(f"{path.name[:45]:46}{100 * mesh.areas[mask].sum() / mesh.areas.sum():6.1f}% streaked", flush=True)
        return
    columns = ["one_colour", "fine", "medium", "coarse", *(f"at_{c}" for c in COUNTS)]
    everything = {}
    for folder in a.folders:
        rows = [score(p, a.scale) for p in sorted(Path(folder).glob("*.3mf"))]
        everything[Path(folder).name] = rows
        print(f"\n{folder}\n{'file':38}{'mm':>5}" + "".join(f"{c:>11}" for c in columns) + f"{'parts f/m/c':>20}")
        for r in rows:
            cells = "".join(f"{100 * r[c]:>10.1f}%" if r[c] is not None else f"{'-':>11}" for c in columns)
            print(f"{r['file'][:37]:38}{r['height_mm']:>5}{cells}{r['parts_fine']:>8}/{r['parts_medium']}/{r['parts_coarse']}")
        means = [np.mean([r[c] for r in rows if r[c] is not None] or [np.nan]) for c in columns]
        print(f"{'mean':43}" + "".join(f"{100 * m:>10.1f}%" for m in means), flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps(everything, indent=1))


if __name__ == "__main__":
    main()
