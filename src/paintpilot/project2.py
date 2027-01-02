"""The PrusaSlicer 2.x project file: paint as mmu_segmentation attributes of the triangles, no colour mixes.

``read_v2`` gives only the paint, for bringing it over to a 3.0 project. ``read`` and ``write`` make a 2.x project a
project to paint in. Tested against PrusaSlicer 2.9.8.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

import numpy as np

from .modelxml import PAINT_ATTRIBUTE, local, matrix, parse_model


@dataclass
class PartV2:
    name: str
    vertices: np.ndarray
    triangles: np.ndarray
    paint: dict[int, str]


@dataclass
class ProjectV2:
    parts: list[PartV2]
    colors: list[str]


def read_v2(path: str) -> ProjectV2:
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        if "3D/3dmodel.model" not in names:
            raise ValueError(f"{path} is not a 3MF project")
        _, meshes = parse_model(archive.read("3D/3dmodel.model"))
        volumes: dict[int, list[tuple[str, str, int, int]]] = {}
        if "Metadata/Slic3r_PE_model.config" in names:
            root = ET.fromstring(archive.read("Metadata/Slic3r_PE_model.config"))
            for obj in root.iter("object"):
                for volume in obj.iter("volume"):
                    meta = {m.get("key"): m.get("value", "") for m in volume.iter("metadata")}
                    volumes.setdefault(int(obj.get("id")), []).append(
                        (meta.get("name", ""), meta.get("volume_type", "ModelPart"),
                         int(volume.get("firstid")), int(volume.get("lastid")))
                    )
        colors: list[str] = []
        if "Metadata/Slic3r_PE.config" in names:
            for line in archive.read("Metadata/Slic3r_PE.config").decode("utf-8", "replace").splitlines():
                if line.startswith("; extruder_colour = "):
                    colors = line.split(" = ", 1)[1].split(";")

    parts = []
    for object_id, mesh in meshes.items():
        ranges = volumes.get(object_id) or [(f"object {object_id}", "ModelPart", 0, len(mesh.triangles) - 1)]
        for name, kind, first, last in ranges:
            if kind != "ModelPart":
                continue
            triangles = mesh.triangles[first : last + 1]
            if len(ranges) == 1:
                paint = mesh.paint
            else:
                paint = {i - first: s for i, s in mesh.paint.items() if first <= i <= last}
            parts.append(PartV2(name, mesh.vertices, triangles, paint))
    return ProjectV2(parts, colors)


# ---------------------------------------------------------------- 2.x as a project to paint in

CONFIG = "Metadata/Slic3r_PE.config"
VOLUMES = "Metadata/Slic3r_PE_model.config"
MODEL = "3D/3dmodel.model"
TESTED_WITH = "PrusaSlicer-2.9.8"
NO_CHANGES = "Not in a PrusaSlicer 2.9 project."  # a colour change during the print; PaintPilot only writes those into 3.0 projects
MAX_PAINTING_VERSION = 1
_NAMESPACE = rb'xmlns:(\w+)="http://schemas.slic3r.org/3mf/2017/06"'
_VERSION = re.compile(rb'(<metadata name="(?:\w+:)?MmPaintingVersion">)(\d+)(</metadata>)')
_TRIANGLE = re.compile(rb"(<triangle\b[^>]*?)(\s*/?>)")
_COLOUR_LINE = re.compile(rb"^; extruder_colour = [^\r\n]*", re.M)
_LISTED = re.compile(r'"((?:[^"\\]|\\.)*)"|([^;]+)')


def _settings(text: str, *keys: str) -> dict[str, str]:
    """Values of the printer settings, which are an .ini file with every line as a comment."""
    out = {}
    for line in text.splitlines():
        if line.startswith("; ") and " = " in line:
            key, value = line[2:].split(" = ", 1)
            if key in keys:
                out[key] = value.strip()
    return out


def _list(value: str) -> list[str]:
    return [quoted if quoted or not bare else bare.strip() for quoted, bare in _LISTED.findall(value)]


def _colours(value: str) -> list[str]:
    """The colours of a setting, one per toolhead. 2.9 writes an empty one as two quotes."""
    return [c.strip().strip('"') for c in value.split(";")] if value.strip() else []


def _extruder(element: ET.Element, kind: str) -> int:
    for meta in element.findall("metadata"):
        if meta.get("type") == kind and meta.get("key") == "extruder":
            try:
                return int(meta.get("value") or 0)
            except ValueError:
                return 0
    return 0


def read(path: str):
    """A 2.x project as a project to paint in: the same shape as ``project3.read`` gives, without colour mixes."""
    from . import project3

    try:
        return _read(path)
    except project3.ProjectError:  # says already what is wrong
        raise
    except project3.BROKEN as error:
        raise project3.damaged(path, error) from error


def _read(path: str):
    from . import project3

    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise project3.ProjectError(f"{path} is not a 3MF file") from None
    warnings: list[str] = []
    with archive:
        names = set(archive.namelist())
        if MODEL not in names or CONFIG not in names:
            raise project3.ProjectError(f"{path} is not a PrusaSlicer project: it has no printer settings. Make a project from it with create_project.")
        data = archive.read(MODEL)
        root, meshes = parse_model(data)
        found = _VERSION.search(data[:20000])
        if found and int(found.group(2)) > MAX_PAINTING_VERSION:
            raise project3.ProjectError(f"Painting version {int(found.group(2))} is newer than this program knows")
        application = next((m.text or "" for m in root if local(m.tag) == "metadata" and m.get("name") == "Application"), "")
        if not application.startswith("PrusaSlicer-2."):
            warnings.append(f"Saved by {application or 'an unknown program'}, tested with {TESTED_WITH}.")

        placed: dict[int, np.ndarray] = {}
        for item in (i for i in root.iter() if local(i.tag) == "item"):
            object_id = int(item.get("objectid"))
            if object_id in placed:
                warnings.append(f"Object {object_id} has more copies; they share the paint, one is shown.")
            else:
                placed[object_id] = matrix(item.get("transform"))

        volumes: dict[int, list[tuple[str, str, int, int, int]]] = {}
        if VOLUMES in names:
            for obj in ET.fromstring(archive.read(VOLUMES)).iter("object"):
                whole = _extruder(obj, "object")
                for volume in obj.iter("volume"):
                    meta = {m.get("key"): m.get("value", "") for m in volume.iter("metadata")}
                    volumes.setdefault(int(obj.get("id")), []).append(
                        (meta.get("name", ""), meta.get("volume_type", "ModelPart"), int(volume.get("firstid")), int(volume.get("lastid")),
                         _extruder(volume, "volume") or whole or 1))
        told = _settings(archive.read(CONFIG).decode("utf-8", "replace"),
                         "extruder_colour", "filament_colour", "filament_settings_id", "printer_settings_id", "nozzle_diameter")

    parts = []
    for object_id, mesh in meshes.items():
        if object_id not in placed:
            continue
        ranges = volumes.get(object_id) or [(f"object {object_id}", "ModelPart", 0, len(mesh.triangles) - 1, 1)]
        for name, kind, first, last, extruder in ranges:
            if kind != "ModelPart":
                continue
            vertices, triangles = mesh.vertices, mesh.triangles[first : last + 1]
            paint = mesh.paint
            if len(ranges) > 1:  # the parts of an object share one list of points; each keeps its own
                used, index = np.unique(triangles, return_inverse=True)
                vertices, triangles = vertices[used], index.reshape(-1, 3).astype(np.int32)
                paint = {i - first: s for i, s in mesh.paint.items() if first <= i <= last}
            parts.append(project3.Part(len(parts), object_id, name or f"part {len(parts) + 1}", vertices, triangles,
                                       placed[object_id], paint, extruder, first))
    if not parts:
        raise project3.ProjectError("The project has no model parts to paint")

    own, loaded = _colours(told.get("extruder_colour", "")), _colours(told.get("filament_colour", ""))
    tools = max(len(own) if any(own) else 0, len(loaded) if any(loaded) else 0, len(told.get("nozzle_diameter", "").split(",")))
    colors = [(own[i] if i < len(own) else "") or (loaded[i] if i < len(loaded) else "") or "#808080" for i in range(tools)]
    return project3.Project(
        path=path, application=application, parts=parts, colors=colors, filaments=_list(told.get("filament_settings_id", "")),
        printer=told.get("printer_settings_id", "").strip('"'), mixes=[], warnings=warnings, can_change=NO_CHANGES, generation=2,
    )


def _repainted(model: bytes, paint: dict[int, dict[int, str]], owned: dict[int, list[tuple[int, int]]]) -> bytes:
    """The model with the paint of the opened parts replaced. ``paint`` has, per object, a string per triangle;
    ``owned`` the first and last triangle of each opened part. Every other triangle, such as those of a modifier or
    of an object that is not on the bed, keeps what it has."""
    found = re.search(_NAMESPACE, model[:20000])
    prefix = found.group(1) if found else b"slic3rpe"
    out: list[bytes] = []
    pos = 0
    while (start := model.find(b"<mesh>", pos)) >= 0:
        end = model.find(b"</mesh>", start)
        header = model[model.rfind(b"<object", 0, start) : start]
        object_id = int(re.search(rb'\bid\s*=\s*"(\d+)"', header).group(1))
        first = model.find(b"<triangles", start, end)
        last = model.find(b"</triangles>", start, end)
        if first < 0 or last < 0:
            raise ValueError("mesh without triangles")
        section = model[first:last]
        strings, ranges = paint.get(object_id, {}), owned.get(object_id)
        if ranges and (strings or b"mmu_segmentation" in section):
            mine = np.zeros(max(end for _, end in ranges) + 1, dtype=bool)
            for a, b in ranges:
                mine[a : b + 1] = True
            number = iter(range(1 << 62))
            later = b" " + prefix + b":fuzzy_skin="

            def one(match, strings=strings, number=number, later=later, mine=mine):
                n = next(number)
                if n >= len(mine) or not mine[n]:
                    return match.group(0)
                head, rest = match.group(1), b""
                if b"mmu_segmentation" in head:
                    head = PAINT_ATTRIBUTE.sub(b"", head)
                string = strings.get(n)
                if string is None:
                    return head + match.group(2)
                skin = head.find(later)  # PrusaSlicer writes fuzzy skin after the paint; keep its order
                if skin >= 0:
                    head, rest = head[:skin], head[skin:]
                return b'%s %s:mmu_segmentation="%s"%s%s' % (head, prefix, string.encode("ascii"), rest, match.group(2))

            section = _TRIANGLE.sub(one, section)
        out += [model[pos:first], section]
        pos = last
    out.append(model[pos:])
    model = b"".join(out)
    if any(paint.values()):
        if _VERSION.search(model[:20000]):
            model = _VERSION.sub(rb"\g<1>1\g<3>", model, count=1)
        else:
            head = model.find(b">", model.find(b"<model")) + 1
            declared = b"" if found else b' xmlns:slic3rpe="http://schemas.slic3r.org/3mf/2017/06"'
            model = (model[: head - 1] + declared + b">\n <metadata name=\"" + prefix + b":MmPaintingVersion\">1</metadata>" + model[head:])
    return model


def write(source: str, target: str, parts: list, paint: dict[int, tuple[dict[int, str], int]], colors: list[str] | None = None) -> None:
    """Write ``source`` to ``target`` with new paint and, when given, new toolhead colours.

    In 2.x the paint is part of the triangle list, so the model is written again; the other entries are copied as they
    are. ``paint`` maps the number of a part (its ``volume_id``) to (string per triangle, painting version).
    """
    from . import project3

    by_object: dict[int, dict[int, str]] = {}
    owned: dict[int, list[tuple[int, int]]] = {}
    for part in parts:
        owned.setdefault(part.object_id, []).append((part.first, part.first + len(part.triangles) - 1))
        strings, version = paint.get(part.volume_id, ({}, 1))
        if version > MAX_PAINTING_VERSION:
            raise project3.ProjectError("PrusaSlicer 2.9 cannot hold this paint: it uses a colour number above 16")
        mine = by_object.setdefault(part.object_id, {})
        mine.update({part.first + i: s for i, s in strings.items()})
    folder = os.path.dirname(os.path.abspath(target))
    handle, temporary = tempfile.mkstemp(suffix=".3mf", dir=folder)
    os.close(handle)
    try:
        with zipfile.ZipFile(source) as old, zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as new:
            for info in old.infolist():
                if info.filename == MODEL:
                    new.writestr(MODEL, _repainted(old.read(MODEL), by_object, owned), compresslevel=3)
                elif info.filename == CONFIG and colors is not None:
                    data = old.read(CONFIG)  # only that one line changes; the rest stays byte for byte
                    line = ("; extruder_colour = " + ";".join(colors)).encode("utf-8")
                    data, found = _COLOUR_LINE.subn(lambda _: line, data, count=1)
                    if not found:
                        data += (b"" if not data or data.endswith(b"\n") else b"\n") + line + b"\n"
                    new.writestr(CONFIG, data)
                else:
                    project3._copy_entry(old, new, info)
        shutil.copymode(source, temporary)
        os.replace(temporary, target)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
