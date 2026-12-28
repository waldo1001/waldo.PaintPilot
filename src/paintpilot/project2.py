"""Reader for the paint in PrusaSlicer 2.x projects (inline mmu_segmentation attributes)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

import numpy as np

from .modelxml import parse_model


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
