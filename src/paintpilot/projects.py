"""One door for both kinds of project: PrusaSlicer 3.0, and 2.x (2.9 is the stable one), which has no colour mixes."""

from __future__ import annotations

import zipfile

from . import project2, project3
from .project3 import Project, ProjectError

NAMES = {3: "3.0", 2: "2.9"}
GENERATIONS = {name: generation for generation, name in NAMES.items()}


def generation(path: str) -> int:
    """3 for a PrusaSlicer 3.0 project, 2 for a 2.x project, 0 for anything else."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, OSError):
        return 0
    return 3 if project3.PROJECT in names else 2 if project2.CONFIG in names else 0


def read(path: str) -> Project:
    return project2.read(path) if generation(path) == 2 else project3.read(path)


def write(project: Project, target: str, paint: dict, mixes: list[dict] | None = None, colors: list[str] | None = None,
          later: list[dict] | None = None) -> None:
    if project.generation == 2:
        if mixes or later:
            raise ProjectError("A PrusaSlicer 2.9 project cannot hold colour mixes or colour changes during the print")
        project2.write(project.path, target, project.parts, paint, colors)
    else:
        project3.write(project.path, target, paint, mixes, colors, later)


def same_content(one: str, other: str) -> bool:
    """Whether two projects say the same."""
    if generation(one) != 2:
        return project3.same_content(one, other)
    with zipfile.ZipFile(one) as a, zipfile.ZipFile(other) as b:
        return sorted(a.namelist()) == sorted(b.namelist()) and all(
            (a.getinfo(n).CRC, a.getinfo(n).file_size) == (b.getinfo(n).CRC, b.getinfo(n).file_size) or a.read(n) == b.read(n) for n in a.namelist())
