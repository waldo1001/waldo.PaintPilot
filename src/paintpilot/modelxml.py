"""Fast reading of 3MF model XML: meshes to numpy, the rest to ElementTree."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import numpy as np

_VERTEX = re.compile(rb"<vertex\b([^>]*)>")
_TRIANGLE = re.compile(rb"<triangle\b([^>]*)>")
_ATTR = re.compile(rb'([\w:]+)\s*=\s*"([^"]*)"')
_PAINT = re.compile(rb'\s(?:\w+:)?mmu_segmentation="([^"]*)"')
PAINT_ATTRIBUTE = re.compile(rb'\s(?:\w+:)?mmu_segmentation="[^"]*"')


@dataclass
class RawMesh:
    vertices: np.ndarray  # float64 (n, 3)
    triangles: np.ndarray  # int32 (m, 3)
    paint: dict[int, str]  # inline multimaterial paint (2.x), by triangle index


def _numbers(section: bytes, replacements: list[tuple[bytes, bytes]], count: int, dtype) -> np.ndarray | None:
    """Parse a section that has nothing but the expected attributes, or return None."""
    for old, new in replacements:
        section = section.replace(old, new)
    if b"<" in section or b'"' in section or b"=" in section:
        return None
    values = np.array(section.split(), dtype=np.float64)
    if len(values) != count * 3:
        return None
    return values.reshape(-1, 3).astype(dtype)


def _attributes_table(section: bytes, element: re.Pattern, names: tuple[bytes, ...], dtype) -> np.ndarray:
    rows = []
    for match in element.finditer(section):
        attributes = dict(_ATTR.findall(match.group(1)))
        rows.append([float(attributes[name]) for name in names])
    return np.array(rows, np.float64).reshape(-1, 3).astype(dtype)


def _parse_mesh(block: bytes) -> RawMesh:
    v0, v1 = block.find(b"<vertices"), block.find(b"</vertices>")
    t0, t1 = block.find(b"<triangles"), block.find(b"</triangles>")
    if min(v0, v1, t0, t1) < 0:
        raise ValueError("mesh without vertices or triangles")
    vsec = block[block.find(b">", v0) + 1 : v1]
    tsec = block[block.find(b">", t0) + 1 : t1]

    vertices = _numbers(
        vsec, [(b"<vertex x=\"", b""), (b"\" y=\"", b" "), (b"\" z=\"", b" "), (b"\"/>", b""), (b"\" />", b"")],
        vsec.count(b"<vertex "), np.float64,
    )
    if vertices is None:
        vertices = _attributes_table(vsec, _VERTEX, (b"x", b"y", b"z"), np.float64)

    paint: dict[int, str] = {}
    plain = tsec
    if b"mmu_segmentation" in tsec:
        for index, match in enumerate(_TRIANGLE.finditer(tsec)):
            found = _PAINT.search(match.group(1))
            if found and found.group(1):
                paint[index] = found.group(1).decode("ascii")
        plain = PAINT_ATTRIBUTE.sub(b"", tsec)
    triangles = _numbers(
        plain, [(b"<triangle v1=\"", b""), (b"\" v2=\"", b" "), (b"\" v3=\"", b" "), (b"\"/>", b""), (b"\" />", b"")],
        plain.count(b"<triangle "), np.int32,
    )
    if triangles is None:
        triangles = _attributes_table(tsec, _TRIANGLE, (b"v1", b"v2", b"v3"), np.int32)
    if len(triangles) and (triangles.min() < 0 or triangles.max() >= len(vertices)):
        raise ValueError("mesh refers to vertices that do not exist")
    return RawMesh(vertices, triangles, paint)


def parse_model(xml: bytes) -> tuple[ET.Element, dict[int, RawMesh]]:
    """Return the XML tree without mesh contents, and the meshes by object id."""
    meshes: dict[int, RawMesh] = {}
    skeleton: list[bytes] = []
    pos = 0
    while (start := xml.find(b"<mesh>", pos)) >= 0:
        end = xml.find(b"</mesh>", start)
        if end < 0:
            raise ValueError("mesh element is not closed")
        header = xml[xml.rfind(b"<object", 0, start) : start]
        object_id = int(dict(_ATTR.findall(header[: header.find(b">")]))[b"id"])
        meshes[object_id] = _parse_mesh(xml[start:end])
        skeleton.append(xml[pos:start])
        pos = end + len(b"</mesh>")
    skeleton.append(xml[pos:])
    return ET.fromstring(b"".join(skeleton)), meshes


def matrix(text: str | None) -> np.ndarray:
    """3MF transform attribute to a 4x4 matrix for column vectors."""
    out = np.eye(4)
    if text:
        out[:3, :] = np.array(text.split(), np.float64).reshape(4, 3).T
    return out


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
