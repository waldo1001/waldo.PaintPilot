"""Build the demo page of GitHub Pages: fixed files only, with a recorded chat on the example chest.

    build_site.py OUT
"""

from __future__ import annotations

import argparse
import base64
import json
import shutil
from pathlib import Path

import numpy as np

from paintpilot import example, mesh, packing
from paintpilot.paint import PaintState

ROOT = Path(__file__).parent.parent
STATIC = ROOT / "src/paintpilot/static"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    recording = example.recording()
    chest = mesh.build(*example.mesh())
    out.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "demo.js"):
        shutil.copyfile(ROOT / "site" / name, out / name)
    shutil.copyfile(STATIC / "scene.js", out / "scene.js")
    shutil.copytree(STATIC / "three", out / "three", dirs_exist_ok=True)
    (out / "chest.mesh").write_bytes(packing.mesh_bytes(chest))
    paint = PaintState(chest)
    (out / "step-0.paint").write_bytes(packing.paint_bytes(0, paint.states, paint.leaves()))
    steps = []
    for number, step in enumerate(recording["steps"], 1):
        paint = PaintState(chest)
        paint.states[:] = np.frombuffer(base64.b64decode(step["states"]), "<i2")
        paint.trees = {int(i): np.array(tokens, np.int16) for i, tokens in step["trees"].items()}
        (out / f"step-{number}.paint").write_bytes(packing.paint_bytes(number, paint.states, paint.leaves()))
        steps.append({key: step[key] for key in ("say", "answer", "seconds", "tools", "doing", "palette")})
    (out / "steps.json").write_text(json.dumps(steps, ensure_ascii=False), encoding="utf-8")
    print(f"site: {out}")


if __name__ == "__main__":
    main()
