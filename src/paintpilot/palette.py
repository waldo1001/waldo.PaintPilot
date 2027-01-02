"""Toolheads, colour mixes and second colours, by the number PrusaSlicer uses as paint state."""

from __future__ import annotations

import re

import numpy as np

MAX_COMPONENTS = 3
NO_MIXES = ("This project is for PrusaSlicer 2.9, which cannot mix colours: paint with the toolheads. "
            "For mixes, make the project for PrusaSlicer 3.0.")
_FLOOR = 0.002


def rgb(hex_color: str) -> tuple[int, int, int]:
    text = hex_color.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        raise ValueError(f"{hex_color!r} is not a colour like #FF8000")
    return tuple(int(text[i : i + 2], 16) for i in (0, 2, 4))


def hexa(color) -> str:
    return "#" + "".join(f"{int(round(c)):02X}" for c in color)


def later_number(toolhead: int) -> int:
    """The paint number of the colour that is loaded during the print. From 255 down, so it stays clear of the mixes."""
    return 256 - toolhead


def blend(colors: list[str], ratios: list[float]) -> str:
    """Estimate how thin alternating layers look: a weighted geometric mean of the reflectances.

    PrusaSlicer computes its own colour when it saves the project; that value wins when present.
    """
    s = np.array([rgb(c) for c in colors], np.float64) / 255
    linear = np.maximum(np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4), _FLOOR)
    weight = np.array(ratios, np.float64) / sum(ratios)
    mixed = np.exp((np.log(linear) * weight[:, None]).sum(0))
    out = np.where(mixed <= 0.0031308, mixed * 12.92, 1.055 * mixed ** (1 / 2.4) - 0.055)
    return hexa(np.clip(out * 255, 0, 255))


class Palette:
    def __init__(self, colors: list[str], filaments: list[str], mixes: list[dict], later: list[dict] | None = None, can_mix: bool = True):
        self.can_mix = can_mix  # PrusaSlicer 2.x only changes colour, it does not mix
        self.colors = list(colors)
        self.filaments = list(filaments) + [""] * (len(colors) - len(filaments))
        self.mixes = [dict(m) for m in mixes]
        # A second colour per toolhead at most: {"toolhead", "color", "z"}. z is None while there is no height for it.
        self.later = [dict(row) for row in later or []]

    @property
    def tools(self) -> int:
        return len(self.colors)

    def mix_color(self, mix: dict) -> str:
        color = mix.get("color", "")
        if re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            return color.upper()
        parts = mix["components"]
        if mix.get("kind") == "gradient":
            at = [p["position"] for p in parts]
            edges = [0.0] + [(a + b) / 2 for a, b in zip(at, at[1:])] + [1.0]
            ratios = [max(b - a, 0.0) for a, b in zip(edges, edges[1:])]
        else:
            from .mixing import color_of

            return color_of(self.colors, [(p["extruder"], p["ratio"]) for p in parts])
        return blend([self.colors[p["extruder"] - 1] for p in parts], ratios)

    def entries(self) -> list[dict]:
        out = [
            {"id": i + 1, "kind": "toolhead", "color": c, "filament": self.filaments[i]}
            for i, c in enumerate(self.colors)
        ]
        for mix in sorted(self.mixes, key=lambda m: m["id"]):
            out.append({"id": mix["id"], "kind": mix.get("kind", "fullspectrum"), "color": self.mix_color(mix),
                        "components": mix["components"]})
        for row in sorted(self.later, key=lambda r: r["toolhead"]):
            out.append({"id": later_number(row["toolhead"]), "kind": "later", "color": row["color"], "toolhead": row["toolhead"], "z": row["z"]})
        return out

    def table(self) -> dict[int, tuple[int, int, int]]:
        return {e["id"]: rgb(e["color"]) for e in self.entries()}

    def recipes(self) -> list:
        """The blends whose colour is not set by hand."""
        return [tuple((p["extruder"], p["ratio"]) for p in m["components"]) for m in self.mixes
                if m.get("kind", "fullspectrum") == "fullspectrum" and not m.get("color")]

    def remove_mixes(self, numbers) -> None:
        self.mixes = [m for m in self.mixes if m["id"] not in numbers]

    def define_mix(self, components: list[tuple[int, float]], color: str | None = None, mix_id: int | None = None) -> int:
        """Add a blend, or replace the one with ``mix_id``. Ratios are rounded to whole percents."""
        if not self.can_mix:
            raise ValueError(NO_MIXES)
        if not 2 <= len(components) <= MAX_COMPONENTS:
            raise ValueError(f"a mix needs 2 to {MAX_COMPONENTS} toolheads")
        tools = [int(t) for t, _ in components]
        if len(set(tools)) != len(tools):
            raise ValueError("every toolhead can be used once in a mix")
        for tool in tools:
            if not 1 <= tool <= self.tools:
                raise ValueError(f"toolhead {tool} does not exist, the printer has {self.tools}")
        if any(not r > 0 for _, r in components):
            raise ValueError("ratios must be above 0")
        total = sum(r for _, r in components)
        percent = [round(100 * r / total) for _, r in components[:-1]]
        percent.append(100 - sum(percent))
        if min(percent) < 1:
            raise ValueError("every toolhead needs at least 1 percent of the mix")
        used = {m["id"] for m in self.mixes}
        if mix_id is None:
            mix_id = next(i for i in range(self.tools + 1, 257) if i not in used)
            if mix_id >= later_number(self.tools):
                raise ValueError("no free number left for a mix")
        elif mix_id not in used:
            raise ValueError(f"there is no mix {mix_id}")
        mix = {"id": mix_id, "kind": "fullspectrum",
               "components": [{"extruder": t, "ratio": p / 100} for t, p in zip(tools, percent)]}
        if color:
            mix["color"] = hexa(rgb(color))
        self.mixes = [m for m in self.mixes if m["id"] != mix_id] + [mix]
        return mix_id
