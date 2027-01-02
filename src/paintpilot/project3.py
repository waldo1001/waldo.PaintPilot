"""The PrusaSlicer 3.0 project file. Everything that knows this format lives here.

Tested against PrusaSlicer 3.0.0-beta1. The painter changes two things in a project made by
PrusaSlicer: the multimaterial paint and the list of colour mixes. All other archive entries are
copied byte for byte (still compressed).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass, field

import numpy as np

from .modelxml import PAINT_ATTRIBUTE, local, matrix, parse_model

TESTED_WITH = "PrusaSlicer-3.0.0-beta1"
MODEL = "3D/3dmodel.model"
PROJECT = "Metadata/PrusaSlicer3_project.json"
FACETS = "Metadata/Slic3r_facets_annotation.json"
PAINT_KEY = "mmSegmentationFacets"
VERSION_KEY = "mmSegmentationFacetsVersion"
MAX_PAINTING_VERSION = 2
# What a file with unexpected content makes Python raise. Not OSError: a file that cannot be opened is not damaged.
# RuntimeError: zipfile raises it for an entry marked as encrypted or packed in an unknown way.
BROKEN = (ValueError, LookupError, TypeError, AttributeError, OverflowError, RuntimeError, ET.ParseError,
          zlib.error, zipfile.BadZipFile, EOFError)


class ProjectError(ValueError):
    """The file cannot be used, with a reason a person can act on."""


@dataclass
class Part:
    volume_id: int  # object id in the 3MF, the "id" of the paint entry
    object_id: int
    name: str
    vertices: np.ndarray
    triangles: np.ndarray
    matrix: np.ndarray  # mesh to world
    paint: dict[int, str] = field(default_factory=dict)
    extruder: int = 1  # prints everything that is not painted
    first: int = 0  # 2.x: where its triangles start in the mesh of the object


@dataclass
class Project:
    path: str
    application: str
    parts: list[Part]
    colors: list[str]
    filaments: list[str]
    printer: str
    mixes: list[dict]
    warnings: list[str]
    later: list[dict] = field(default_factory=list)  # colour changes: {"toolhead", "color", "z"}
    can_change: str = ""  # empty when colour changes are possible, else why not
    layer_height: float = 0.2
    first_layer: list[float] = field(default_factory=list)  # per toolhead, in mm
    other_heights: list[float] = field(default_factory=list)  # of other custom G-code, such as a pause
    change_note: str = ""  # a colour change of the file that is not shown; also in warnings
    named: list[int] = field(default_factory=list)  # every number a setting has as its toolhead
    generation: int = 3  # 3: PrusaSlicer 3.0. 2: PrusaSlicer 2.x, which has no colour mixes


def _path_attribute(element: ET.Element) -> str | None:
    for key, value in element.attrib.items():
        if local(key) == "path":
            return value.lstrip("/")
    return None


def damaged(path: str, error: Exception) -> ProjectError:
    return ProjectError(f"{path} is damaged and cannot be read ({type(error).__name__}). Is there a copy?")


def _number(value) -> int:
    """An id or a toolhead. Text would not be found or would fail much later, so it is refused while reading."""
    if not isinstance(value, int):
        raise TypeError(f"{value!r} is not a whole number")
    return value


COLOR_CHANGE = 0  # the "type" of custom G-code
MODE_TOOLHEADS = 3  # a print with more toolheads; with another mode PrusaSlicer ignores a colour change
ONE_NOZZLE = "This printer feeds one nozzle; colour changes are only supported with separate toolheads."
RAFT = "Not with a raft."
MORE_BEDS = "Not with more than one print bed."  # only the first bed would get the change
COPIES = "Not with copies at different heights."  # they share the paint and the change
UNEVEN = "Not with different layer heights in one print."
UNKNOWN_CHANGES = "The project has colour changes that PaintPilot does not know. They stay as they are."


def _millimetres(value, layer: float) -> float:
    """A height setting: a number, or {"is_percent", "value"} as a percentage of the layer height."""
    if isinstance(value, dict):
        return float(value["value"]) * (layer / 100 if value.get("is_percent") else 1)
    return float(value)


def _layers(configuration: dict, tools: int) -> tuple[float, list[float]]:
    """Layer height and first layer height per toolhead. PrusaSlicer takes the tool settings over the print settings."""
    printing = configuration.get("print_settings", {})
    layer = float(printing.get("layer_height") or 0.2)
    if not layer > 0:
        raise ValueError(f"a layer height of {layer}")
    common = _millimetres(printing.get("first_layer_height") or layer, layer)
    own = configuration.get("toolprint_settings", {}).get("first_layer_height") or []
    return layer, [_millimetres(own[i], layer) if i < len(own) else common for i in range(tools)]


def _custom_gcode(bed: dict) -> tuple[int, list[dict]]:
    found = bed.get("custom_gcode")
    return (found.get("mode", 0), [row["gcode"] for row in found.get("gcodes", [])]) if found else (0, [])


def _changes(containers: list[dict], tools: int) -> tuple[list[dict], bool]:
    """The colour changes of the first bed, and whether there are any that cannot be worked with."""
    found = [(c, b, mode, item) for c, container in enumerate(containers) for b, bed in enumerate(container.get("beds") or [])
             for mode, items in [_custom_gcode(bed)] for item in items if item["type"] == COLOR_CHANGE]
    rows = []
    for _, _, _, item in found:
        color = str(item.get("color", ""))
        rows.append({"toolhead": _number(item["extruder"]), "color": color.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#808080",
                     "z": float(item["print_z"])})
    unknown = (any((c, b) != (0, 0) or mode != MODE_TOOLHEADS for c, b, mode, _ in found)
               or len({row["toolhead"] for row in rows}) < len(rows) or any(not 1 <= row["toolhead"] <= tools for row in rows))
    return ([] if unknown else sorted(rows, key=lambda row: row["toolhead"])), unknown


def _own_settings(objects: list[dict]) -> list[dict]:
    """What the objects, their volumes and their height ranges set for themselves."""
    return [found for thing in objects
            for found in (thing.get("object_settings"), *(v.get("volume_settings") for v in thing.get("volumes") or []),
                          *(r.get("configuration") for r in thing.get("ranges") or [])) if found]


def _named(configuration: dict, objects: list[dict]) -> list[int]:
    """Every number that a setting has as its toolhead: of the print, a print mode, an object, a part or a height range."""
    modes = [(mode or {}).get("overrides") for mode in (configuration.get("macro_overrides") or {}).values()]
    return sorted({value for found in (configuration.get("print_settings"), *modes, *_own_settings(objects)) if found
                   for key, value in found.items()
                   if (key == "extruder" or key.endswith("_extruder")) and type(value) is int and value > 0})


def _cannot_change(configuration: dict, tools: int, unknown: bool, beds: int, uneven_copies: bool, objects: list[dict], layer: float) -> str:
    """The first reason why this project cannot have colour changes, or nothing."""
    printing = configuration.get("print_settings", {})
    if configuration.get("printer_settings", {}).get("single_extruder_multi_material") or tools < 2:
        return ONE_NOZZLE
    own = _own_settings(objects)
    if any((found.get("raft_layers") or 0) > 0 for found in (printing, *own)):
        return RAFT
    if printing.get("complete_objects"):
        return "Not when objects are printed one by one."
    if beds > 1:
        return MORE_BEDS
    if uneven_copies:
        return COPIES
    heights = [float(found["layer_height"]) for found in own if found.get("layer_height")]
    heights += [float(height) for thing in objects for _, height in thing.get("layerHeightProfile") or []]  # variable layer height
    if any(abs(height - layer) > 1e-6 for height in heights):
        return UNEVEN
    return UNKNOWN_CHANGES if unknown else ""


def read(path: str) -> Project:
    try:
        return _read(path)
    except ProjectError:  # says already what is wrong
        raise
    except BROKEN as error:
        raise damaged(path, error) from error


def _read(path: str) -> Project:
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ProjectError(f"{path} is not a 3MF file") from None
    warnings: list[str] = []
    with archive:
        names = set(archive.namelist())
        if PROJECT not in names:
            if "Metadata/Slic3r_PE.config" in names:
                raise ProjectError(
                    f"{path} is a PrusaSlicer 2.x project. Create a 3.0 project from its mesh "
                    "(create_project) and use import_v2_paint to bring the paint over."
                )
            raise ProjectError(f"{path} is not a PrusaSlicer 3.0 project")
        root, meshes = parse_model(archive.read(MODEL))
        by_file = {MODEL: meshes}
        project = json.loads(archive.read(PROJECT))
        facets = json.loads(archive.read(FACETS)) if FACETS in names else []

        application = next(
            (m.text or "" for m in root if local(m.tag) == "metadata" and m.get("name") == "Application"), ""
        )
        if application != TESTED_WITH:
            warnings.append(f"Saved by {application or 'an unknown program'}, tested with {TESTED_WITH}.")

        def mesh_of(component: ET.Element):
            file = _path_attribute(component) or MODEL
            if file not in by_file:
                by_file[file] = parse_model(archive.read(file))[1]
            return by_file[file].get(int(component.get("objectid")))

        objects = {int(o.get("id")): o for o in root.iter() if local(o.tag) == "object"}

        def components(object_id: int) -> list[ET.Element]:
            return [c for c in objects[object_id].iter() if local(c.tag) == "component"]

        placed: dict[int, np.ndarray] = {}
        uneven = set()  # objects with copies that are not all at the same heights
        for item in (i for i in root.iter() if local(i.tag) == "item"):
            object_id = int(item.get("objectid"))
            if object_id in placed:
                if not np.allclose(matrix(item.get("transform"))[2], placed[object_id][2], rtol=0, atol=1e-4):
                    uneven.add(object_id)
                warnings.append(f"Object {object_id} has more copies; they share the paint, one is shown.")
            else:
                placed[object_id] = matrix(item.get("transform"))

        if not isinstance(facets, list):
            raise TypeError("the paint file is not a list")
        paint_by_id = {}
        for entry in facets:
            _number(entry["id"])  # saving needs it, also for an entry without multimaterial paint
            if PAINT_KEY not in entry:
                continue
            if entry.get(VERSION_KEY, 1) > MAX_PAINTING_VERSION:
                raise ProjectError(f"Painting version {entry[VERSION_KEY]} is newer than this program knows")
            paint_by_id[entry["id"]] = {f["triangle"]: f["dividing"] for f in entry[PAINT_KEY]}

        parts = []
        for description in project.get("objects", []):
            object_id = _number(description["id"])
            if object_id not in placed:
                continue
            volumes = {_number(v["id"]): v for v in description.get("volumes", [])}
            object_extruder = description.get("object_settings", {}).get("extruder", 0)
            for component in components(object_id):
                volume_id = int(component.get("objectid"))
                if volumes.get(volume_id, {}).get("type", "ModelPart") != "ModelPart":
                    continue
                world = placed[object_id] @ matrix(component.get("transform"))
                mesh = None
                for inner in components(volume_id):
                    mesh = mesh_of(inner)
                    world = world @ matrix(inner.get("transform"))
                if mesh is None:
                    mesh = meshes.get(volume_id)
                if mesh is None:
                    raise ProjectError(f"No mesh found for part {volume_id}")
                own = volumes.get(volume_id, {}).get("volume_settings", {}).get("extruder", 0)
                parts.append(
                    Part(volume_id, object_id, objects[volume_id].get("name", f"part {volume_id}"),
                         mesh.vertices, mesh.triangles, world, paint_by_id.get(volume_id, {}),
                         _number(own or object_extruder or 1))
                )
        if not any(len(p.triangles) for p in parts):
            raise ProjectError("The project has no model parts to paint")

        containers = project.get("config_containers", [])
        if not containers:
            raise ProjectError("The project has no printer configuration")
        if len(containers) > 1:
            warnings.append("The project has more printers; toolheads and mixes of the first are used.")
        first = containers[0]
        configuration = first.get("configuration", {})
        filament_colors = configuration.get("filament_settings", {}).get("filament_colour", [])
        colors = [
            c or (filament_colors[i] if i < len(filament_colors) else "") or "#808080"
            for i, c in enumerate(configuration.get("project_settings", {}).get("extruder_colour", []))
        ]
        preset = first.get("preset", {})
        mixes = first.get("virtual_extruders", [])
        for mix in mixes:
            _number(mix["id"])
        changes, unknown = _changes(containers, len(colors))
        unknown = unknown or bool({256 - row["toolhead"] for row in changes} & {mix["id"] for mix in mixes})
        layer_height, first_layer = _layers(configuration, len(colors))
        shown = {part.object_id for part in parts}
        can_change = _cannot_change(configuration, len(colors), unknown, sum(len(c.get("beds") or []) for c in containers), bool(uneven & shown),
                                    [thing for thing in project.get("objects", []) if thing["id"] in shown], layer_height)
        note = ""
        if can_change and (changes or unknown):
            note = can_change if can_change == UNKNOWN_CHANGES else (
                f"The file has a colour change that PaintPilot does not show. {can_change} It stays in the file as it is.")
            warnings.append(note)
        beds = first.get("beds") or []
        other = [float(i["print_z"]) for i in (_custom_gcode(beds[0])[1] if beds else []) if i["type"] != COLOR_CHANGE]
        return Project(
            path=path,
            application=application,
            parts=parts,
            colors=colors,
            filaments=[m.get("name", "") for m in preset.get("materials", [])],
            printer=preset.get("hw_config", {}).get("config_name", ""),
            mixes=mixes,
            warnings=warnings,
            later=[] if can_change else changes,
            can_change=can_change,
            layer_height=layer_height,
            first_layer=first_layer,
            other_heights=other,
            change_note=note,
            named=_named(configuration, project.get("objects", [])),
        )


def same_content(one: str, other: str) -> bool:
    """Whether two projects say the same, however their JSON is written."""
    with zipfile.ZipFile(one) as a, zipfile.ZipFile(other) as b:
        if sorted(a.namelist()) != sorted(b.namelist()):
            return False
        for name in a.namelist():
            if name not in (PROJECT, FACETS):
                if (a.getinfo(name).CRC, a.getinfo(name).file_size) != (b.getinfo(name).CRC, b.getinfo(name).file_size):
                    return False
                continue
            first, second = a.read(name), b.read(name)
            if first != second and json.loads(first) != json.loads(second):
                return False
    return True


def _facets_json(old: list[dict], paint: dict[int, tuple[dict[int, str], int]]) -> bytes:
    """Paint file with the multimaterial lists replaced; supports, seams and fuzzy skin stay."""
    entries = {e["id"]: {k: v for k, v in e.items() if k not in (PAINT_KEY, VERSION_KEY)} for e in old}
    out = []
    for volume_id in sorted(set(entries) | set(paint)):
        rest = entries.get(volume_id, {"id": volume_id})
        pieces = []
        strings, version = paint.get(volume_id, ({}, 1))
        if strings:
            rows = ",\n".join(f'{{"triangle":{i},"dividing":"{strings[i]}"}}' for i in sorted(strings))
            pieces.append(f'"{PAINT_KEY}":[\n{rows}\n],"{VERSION_KEY}":{version}')
        pieces += [f"{json.dumps(k)}:{json.dumps(v, separators=(',', ':'))}" for k, v in rest.items()]
        if strings or len(rest) > 1:
            out.append("{" + ",".join(pieces) + "}")
    return ("[" + ",\n".join(out) + "]").encode() if out else b""


def _put_changes(container: dict, later: list[dict]) -> None:
    """The colour changes of the first bed; a row without a height is no change."""
    if not container.get("beds"):
        container["beds"] = [{}]
    bed = container["beds"][0]
    items = [item for item in _custom_gcode(bed)[1] if item["type"] != COLOR_CHANGE]
    items += [{"type": COLOR_CHANGE, "print_z": row["z"], "extruder": row["toolhead"], "color": row["color"], "extra": ""}
              for row in later if row["z"] is not None]
    items.sort(key=lambda item: item["print_z"])
    bed["custom_gcode"] = {"mode": MODE_TOOLHEADS, "gcodes": [{"gcode": item} for item in items]} if items else None


def _copy_entry(source: zipfile.ZipFile, target: zipfile.ZipFile, info: zipfile.ZipInfo) -> None:
    """Copy one archive member without recompressing it."""
    handle = source.fp
    handle.seek(info.header_offset)
    header = handle.read(30)
    skip = int.from_bytes(header[26:28], "little") + int.from_bytes(header[28:30], "little")
    handle.seek(info.header_offset + 30 + skip)
    new = zipfile.ZipInfo(info.filename, info.date_time)
    new.compress_type, new.external_attr = info.compress_type, info.external_attr
    new.CRC, new.compress_size, new.file_size = info.CRC, info.compress_size, info.file_size
    out = target.fp
    out.seek(target.start_dir)
    new.header_offset = out.tell()
    out.write(new.FileHeader())
    left = info.compress_size
    while left:
        chunk = handle.read(min(left, 1 << 20))
        if not chunk:
            raise ProjectError("The project file is truncated")
        out.write(chunk)
        left -= len(chunk)
    target.filelist.append(new)
    target.NameToInfo[new.filename] = new
    target.start_dir = out.tell()
    target._didModify = True


def write(
    source: str,
    target: str,
    paint: dict[int, tuple[dict[int, str], int]],
    mixes: list[dict] | None = None,
    colors: list[str] | None = None,
    later: list[dict] | None = None,
) -> None:
    """Write ``source`` to ``target`` with new paint and, when given, new mixes, toolhead colours or colour changes.

    ``later`` replaces the colour changes of the first bed; other custom G-code stays.

    ``paint`` maps volume id to (string per triangle, painting version). The target is replaced
    in one step, so a crash never leaves half a project.
    """
    folder = os.path.dirname(os.path.abspath(target))
    handle, temporary = tempfile.mkstemp(suffix=".3mf", dir=folder)
    os.close(handle)
    try:
        with zipfile.ZipFile(source) as old, zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as new:
            names = set(old.namelist())
            facets = json.loads(old.read(FACETS)) if FACETS in names else []
            for info in old.infolist():
                if info.filename == FACETS:
                    continue
                if info.filename == PROJECT and (mixes is not None or colors is not None or later is not None):
                    project = json.loads(old.read(PROJECT))
                    container = project["config_containers"][0]
                    if mixes is not None:
                        container.pop("virtual_extruders", None)
                    if mixes:
                        container["virtual_extruders"] = mixes
                    if colors is not None:
                        container["configuration"]["project_settings"]["extruder_colour"] = colors
                    if later is not None:
                        _put_changes(container, later)
                    new.writestr(PROJECT, json.dumps(project, indent=2, ensure_ascii=False))
                    continue
                if info.filename == MODEL:
                    # PrusaSlicer 3 also writes the paint inline for 2.x readers. Drop that copy,
                    # it would show the old paint there. 3.0 itself ignores it.
                    model = old.read(MODEL)
                    if b"mmu_segmentation=" in model:
                        new.writestr(MODEL, PAINT_ATTRIBUTE.sub(b"", model), compresslevel=3)
                        continue
                _copy_entry(old, new, info)
            data = _facets_json(facets, paint)
            if data:
                new.writestr(FACETS, data, compresslevel=5)
        shutil.copymode(source, temporary)
        os.replace(temporary, target)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
