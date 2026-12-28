"""Orthographic cameras and pictures of the painted model, on the CPU.

A software rasteriser keeps this free of OpenGL contexts, and it gives the one thing the paint
tools need: which triangle is under a pixel, at which depth.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import kernels
from .mesh import Mesh
from .paint import PaintState

SUPERSAMPLE = 2
BACKGROUND = (236, 238, 241)
UNPAINTED = (150, 154, 160)
HIGHLIGHT = np.array([255, 0, 255], np.float32)

# name: azimuth, elevation. Azimuth 0 looks at the front (from -Y), 90 looks from +X.
NAMED = {
    "front": (0, 0), "right": (90, 0), "back": (180, 0), "left": (270, 0), "top": (0, 90), "bottom": (0, -90),
    "front_left": (-45, 20), "front_right": (45, 20), "back_left": (225, 20), "back_right": (135, 20),
}


@dataclass(frozen=True)
class Camera:
    azimuth: float
    elevation: float
    target: tuple[float, float, float]
    scale: float  # pixels per millimetre
    width: int
    height: int

    def axes(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """right, up, forward (away from the viewer)"""
        a, e = np.radians(self.azimuth), np.radians(self.elevation)
        right = np.array([np.cos(a), np.sin(a), 0.0])
        forward = np.array([-np.sin(a) * np.cos(e), np.cos(a) * np.cos(e), -np.sin(e)])
        return right, np.cross(right, forward), forward

    def project(self, points: np.ndarray, supersample: int = 1) -> np.ndarray:
        """x and y in pixels, z = depth in mm (larger is further)."""
        right, up, forward = self.axes()
        q = points - np.array(self.target)
        s = self.scale * supersample
        return np.ascontiguousarray(
            np.stack(
                [q @ right * s + self.width * supersample / 2, -(q @ up) * s + self.height * supersample / 2, q @ forward],
                axis=-1,
            )
        )

    def plane(self, points: np.ndarray) -> np.ndarray:
        """Camera coordinates in millimetres: right, up, forward, relative to the target."""
        return np.ascontiguousarray((points - np.array(self.target)) @ np.stack(self.axes(), axis=1))

    def plane_of_pixel(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.width / 2) / self.scale, -(y - self.height / 2) / self.scale

    def world(self, x: float, y: float, depth: float) -> np.ndarray:
        right, up, forward = self.axes()
        u, v = self.plane_of_pixel(x, y)
        return np.array(self.target) + right * u + up * v + forward * depth


@dataclass
class Frame:
    """What a camera sees: node ids and depth per (supersampled) pixel."""

    camera: Camera
    ids: np.ndarray  # -1 nothing, 0..n-1 whole triangle, n + k leaf k
    depth: np.ndarray

    def hit(self, x: float, y: float) -> tuple[int, np.ndarray] | None:
        """Node and world point at an image pixel."""
        col, row = int(x * SUPERSAMPLE), int(y * SUPERSAMPLE)
        if not (0 <= row < self.ids.shape[0] and 0 <= col < self.ids.shape[1]) or self.ids[row, col] < 0:
            return None
        point = self.camera.world((col + 0.5) / SUPERSAMPLE, (row + 0.5) / SUPERSAMPLE, float(self.depth[row, col]))
        return int(self.ids[row, col]), point


def fit(mesh: Mesh, azimuth: float, elevation: float, width: int, height: int, zoom: float = 1.0, target=None) -> Camera:
    low, high = mesh.bounds
    middle = tuple(((low + high) / 2).tolist())
    probe = Camera(azimuth, elevation, middle, 1.0, width, height)
    corners = np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])
    flat = probe.plane(corners)
    size = np.maximum(np.ptp(flat[:, :2], axis=0), 1e-6)
    scale = 0.94 * min(width / size[0], height / size[1]) * zoom
    return Camera(azimuth, elevation, middle if target is None else tuple(map(float, target)), float(scale), width, height)


def rasterize(mesh: Mesh, paint: PaintState, camera: Camera) -> Frame:
    shape = camera.height * SUPERSAMPLE, camera.width * SUPERSAMPLE
    ids = np.full(shape, -1, np.int32)
    depth = np.full(shape, np.inf, np.float32)
    kernels.raster_indexed(camera.project(mesh.vertices, SUPERSAMPLE), mesh.triangles, paint.states < 0, ids, depth)
    leaves = paint.leaves()
    if len(leaves.root):
        kernels.raster_corners(camera.project(leaves.corners, SUPERSAMPLE), len(mesh.triangles), ids, depth)
    return Frame(camera, ids, depth)


def _lookup(colors: dict[int, tuple[int, int, int]]) -> np.ndarray:
    table = np.tile(np.array([255, 0, 255], np.float32), (256, 1))
    table[0] = UNPAINTED
    for state, color in colors.items():
        table[state] = color
    return table


def shade(
    mesh: Mesh, paint: PaintState, frame: Frame, colors: dict[int, tuple[int, int, int]],
    highlight: np.ndarray | None = None, clay: bool = False, flat: bool = False,
) -> Image.Image:
    """Picture of a frame. ``highlight`` flags nodes to mark, ``flat`` leaves out the lighting."""
    n = len(mesh.triangles)
    leaves = paint.leaves()
    ids = frame.ids
    seen = ids >= 0
    node = ids[seen]
    root = np.where(node < n, node, 0)
    state = np.maximum(paint.states[root], 0)
    if len(leaves.root):
        split = node >= n
        root[split] = leaves.root[node[split] - n]
        state[split] = leaves.state[node[split] - n]
    base = np.full((len(node), 3), 178, np.float32) if clay else _lookup(colors)[state]
    if flat:
        lit = base
    else:
        right, up, forward = frame.camera.axes()
        light = -forward * 0.8 + up * 0.5 - right * 0.35
        light /= np.linalg.norm(light)
        normals = mesh.normals[root]
        diffuse = np.clip(normals @ light, 0, 1).astype(np.float32)
        half = light - forward
        half /= np.linalg.norm(half)
        gloss = np.clip(normals @ half, 0, 1).astype(np.float32) ** 24
        crease = kernels.occlusion(frame.depth, SUPERSAMPLE, 1.0 / (frame.camera.scale * SUPERSAMPLE))[seen]
        strength = (0.38 + 0.68 * diffuse) * (1 - 0.6 * crease)
        # A dark filament still has to show its shape: lift it a little and give it a shine.
        lift = 26 * diffuse * (1 - crease)
        lit = base * strength[:, None] + (lift + 45 * gloss * (1 - crease))[:, None]
    if highlight is not None:
        marked = highlight[node]
        lit = lit.copy()
        lit[marked] = lit[marked] * 0.35 + HIGHLIGHT * 0.65
    image = np.empty(ids.shape + (3,), np.float32)
    image[:] = BACKGROUND
    image[seen] = np.clip(lit, 0, 255)
    h, w = frame.camera.height, frame.camera.width
    image = image.reshape(h, SUPERSAMPLE, w, SUPERSAMPLE, 3).mean((1, 3))
    return Image.fromarray(image.astype(np.uint8))


def _font(size: int):
    return ImageFont.load_default(size)


def _label(draw: ImageDraw.ImageDraw, xy, text: str, font, anchor="mm") -> None:
    draw.text(xy, text, font=font, fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0), anchor=anchor)


def draw_grid(image: Image.Image, step: int = 100) -> Image.Image:
    """Pixel coordinate grid, so positions can be read from the picture."""
    out = image.convert("RGBA")
    layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    font = _font(13)
    w, h = out.size
    for x in range(step, w, step):
        draw.line([(x, 0), (x, h)], fill=(0, 0, 0, 90))
        draw.line([(x + 1, 0), (x + 1, h)], fill=(255, 255, 255, 90))
    for y in range(step, h, step):
        draw.line([(0, y), (w, y)], fill=(0, 0, 0, 90))
        draw.line([(0, y + 1), (w, y + 1)], fill=(255, 255, 255, 90))
    for x in range(step, w, step):
        for y in (9, h - 9):
            _label(draw, (x, y), str(x), font)
    for y in range(step, h, step):
        _label(draw, (3, y), str(y), font, "lm")
        _label(draw, (w - 3, y), str(y), font, "rm")
    return Image.alpha_composite(out, layer).convert("RGB")


def draw_marks(image: Image.Image, marks: list[tuple[float, float, str]]) -> Image.Image:
    out = image.copy()
    draw = ImageDraw.Draw(out)
    font = _font(15)
    for x, y, text in marks:
        for width, color in ((5, (0, 0, 0)), (2, (255, 255, 0))):
            draw.line([(x - 9, y), (x + 9, y)], fill=color, width=width)
            draw.line([(x, y - 9), (x, y + 9)], fill=color, width=width)
        if text:
            _label(draw, (x + 12, y - 10), text, font, "lm")
    return out


def draw_numbers(image: Image.Image, marks: list[tuple[float, float, str]]) -> Image.Image:
    """Numbers only, centred on their point: for many small parts."""
    out = image.copy()
    draw = ImageDraw.Draw(out)
    font = _font(13)
    for x, y, text in marks:
        _label(draw, (x, y), text, font, "mm")
    return out
