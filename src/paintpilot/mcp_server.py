"""The painter as an MCP server. Thin: every tool is one call on the shared Session."""

from __future__ import annotations

import functools
import io
import json
import os
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image as Picture
from pydantic import BaseModel, Field

from . import __version__, example, library, printers, projects, slicer
from .session import PaintError, Session

PRINT_WITH = "Tell the user to use Make the G-code in the Print tab. The PrusaSlicer window deletes the colour changes."

INSTRUCTIONS = """\
PaintPilot paints 3D models for multi-toolhead printing, inside a PrusaSlicer project (.3mf): one of PrusaSlicer 3.0, or one of
the stable 2.9. A 2.9 project (open_project answers slicer 2.9, colour_mixes false) can only change colour: there are no colour
mixes, define_mix is refused and match_color compares the toolheads only. Everything else is the same.

Working order:
1. open_project (or create_project for an STL/OBJ/plain 3MF). list_palette shows the colours: toolheads
   first, then colour mixes. Colour 0 is unpainted.
2. render_view returns a picture and a view id. All paint tools take that view id and pixel positions
   in that picture (x to the right, y down). The grid labels are pixels.
3. Paint with the tool that fits the area:
   - show_parts and fill_parts: START HERE for every object the model is built from (bead, strap, rope, tooth,
     feather, plate). Parts are found by the grooves between them and painted all the way round, also
     where you cannot see them. A part keeps its number in every view. This gives clean results from all
     angles; lasso and brush only paint what one view shows and leave wrong colours at the back.
   - holes: show_parts with detail "holes" numbers eye sockets, nostrils, open mouths and other pits, each up to its
     rim. Fill them with fill_parts and the same detail, AFTER the part around them, because a hole is also a piece
     of that part. Do not outline a hole by hand: from another side the edge is then in the wrong place. Pits between
     strands or feathers can be listed too; leave those alone.
   - fill_things: for small things that sit on a surface: barnacles, coral, warts, buttons, rivets, ornaments on cloth
     or skin. Point at each with its middle and half its width, and it is painted up to its own edge. Zoom in until
     they are at least 20 pixels wide. Never dab such things with the brush: that leaves a round stain on the surface
     around them. show_parts with detail "raised" shows what was recognised; numbers on folds or texture are no things.
   - fill_parts_inside: a rough outline around many small parts paints them all, as whole parts.
   - band_parts: colour bands along the length of each part, such as feather tips.
   - streak: ragged streaks along folds, barbs, strands or wood grain, ONLY when the user asks for streaks, weathering or
     wear. Say which thing: its name in things, or its parts. Other things often have the same colour. When the answer has
     a warning, look, and undo when it went too far. Never make streaks with the brush or the lasso: those become rows of
     round dabs that ignore the shape.
   - finish_unpainted: gives what is left the colour of the part it belongs to.
   - show_regions and fill_regions: areas along bends in any direction; for flat faces and technical models.
   - lasso: outline an area on the picture; paints what is visible inside it. Best for features with
     a shape you can see and that is no part and no hole. Repeat from another side for what was hidden.
     Follow the edge with 10 to 25 points for a natural outline.
   - smart_fill: click a surface, it spreads until a sharp edge. Best for beads, teeth, plates, clean
     parts. On sculpted, smooth models it can run over most of the model: lower the angle, set
     max_distance_mm, or use lasso.
   - brush: spots and lines. bucket_fill: recolour an area that has one colour already.
   - fill_all and height_band: large areas first, details after.
4. Zoom in before small work: render_view with center_view, center_x, center_y and zoom. Positions
   are good to about 5 pixels, so aim at features that are at least 15 pixels wide in the picture.
5. Every paint tool shows the result. Use preview=true when unsure. undo takes back what is wrong.
   only_over limits a tool to certain colours, for example [0] to touch only unpainted surface.
6. Check, repair, check again. This is half of the work, take the calls it needs:
   a. finish_unpainted gives the last bits in grooves a colour.
   b. find_half_painted lists parts with a wrong side or back. Repair twelve at a time with one fill_parts call, then
      call it again with go_on, until left is 0; then once more with detail fine, the first time without go_on. A row
      with hidden_side has the other colour on a side that is hard to see: give the part one colour, unless that side
      belongs to another thing, such as the back of an eyelet behind a belt.
   c. snap_to_parts, clean_up without a colour with max_area_mm2 5, then smooth_edges, once each.
   d. find_odd_parts: go through all with go_on, until left is 0. First come those with reason "runs on into", then the
      lookalikes.
   e. find_patches with min_area_mm2 5 and max_area_mm2 150: loose areas that are too large for clean_up. Go through all
      of them with go_on, twelve at a time, until left is 0. Most are wanted details, such as buttons; repaint the ones
      that are a mistake.
   f. inspect, again and again until left is 0. Look at every close-up for: a rope, strap or edge that changes colour
      half way, spots in gaps and behind other parts, colour of one object on the side of the next, ragged borders,
      sides and backs that were missed. Repair what you find on a sheet before you ask for the next one: show_parts on
      that view, then fill_parts, with a finer detail when a part holds two objects. A
      number can cover more than you think: look at the result of every fill, and undo it when it reached another object.
      Never say the model is finished or
      checked while left is above 0. Tell the user looked_at_percent.
   Use lasso and brush only for features that are no part of their own, such as a painted pattern, and always with
   only_over, so that they do not spill onto finished neighbours. Do not paint something that is not in the shape,
   such as a pupil on the wall of an empty eye socket: it only looks right from one side.
   When something like that is there already, ask or tell the user before you remove it: it may be wanted.
7. save_project, then slice_check.

When the user has painted already and asks you to carry on: first look closely at what is there, and work out which colour
goes on which kind of thing. Then do the same on the rest, with only_over set to the colour of the bare surface, so that
nothing the user painted changes. Check the borders of a few of your things beside a few of the user's.

Colours:
- A mix is printed as alternating layers. On a large area those show as stripes, however even it looks on the screen. So every large surface, such as
  skin, clothes, a bag, a pole or a base, gets ONE plain toolhead: "plain" in match_color, or another toolhead that suits the thing better. Mixes are only for
  details of less than 150 mm2, such as buttons, buckles and eyes. Tell the user when the plain colour differs from what he asked. Two large things
  may get the same filament. Only when he asks for a mix on a large area himself, after you told him about the stripes, do you paint it.
- Before you finish: large_mixes in paint_stats must be 0, except for what he chose himself.
- When the user names a colour, or a colour is to become darker, lighter, warmer and so on: first turn the wish into #RRGGBB, as the
  thing should look, then call match_color. It knows what the loaded filaments can do, alone and mixed, as PrusaSlicer shows it.
  Never guess the shares of a mix yourself, and do not make mixes to try them out.
- An option with a palette_number exists already: use that number. For another one call define_mix with its parts.
- "same" or "close": use it, a mix only on a detail. "visibly off" or "another colour": use the best one when it still serves the wish, and always tell the
  user in one sentence what is different and which filament would solve it. Never call a colour dark brown when it looks purple.
- Another shade of something that is painted already: when its mix is used for nothing else, change that mix (define_mix with
  replace); the whole thing follows, and nothing is painted again. Otherwise make a new mix and recolour only that thing.
- set_toolhead_color says which filament is LOADED. It changes everything painted with that toolhead. Only use it when the user says which
  filament he loads or agrees to swap one.
- Mixes that nothing uses do not change the print. remove_unused_mixes takes them out of the list, only when the user asks. When its answer has kept_as_toolhead, tell the user which mixes stay and why.
- More solid colours than toolheads: a toolhead can print one colour below a height and another above it. The printer stops there and the user changes the
  filament. When a large thing needs a colour that no toolhead has, call color_change_options with the heights of that thing. When a toolhead fits, PROPOSE it in one
  sentence: which toolhead, which two colours, at about what height. Call add_color_change only after he says yes. Never put it in by yourself.
- When a mix is in the way, say which thing that is, and propose a plain colour for it.
- After that, look at color_changes in paint_stats: trouble must be empty.
- When the model has a colour change: Tell the user to use Make the G-code in the Print tab. The PrusaSlicer window deletes the colour changes.
- Colours on the screen are predictions. A mix can look different in plastic; say so once, not every time.

Three kinds of paint:
- Parts: the colour follows the objects. This is what you do, unless the user asks for something else.
- Streaking: two or more colours in ragged streaks along the fine texture inside one part, such as the vanes of a feather
  with a clean quill. ONLY when the user asks for it, and then with the streak tool. When a model has it already, it is there on purpose: clean_up,
  smooth_edges, snap_to_parts and the find tools leave such parts alone, and so do you. fill_parts does paint over it.
- Pattern: the colour ignores the shape, such as stripes on a smooth skin. Only when the user asks for it; use lasso,
  brush and height_band.

Painting like a picture: study_picture shows it. The picture usually shows another object, so take over
its colours and where they sit (large areas, accents, contrasts), not its shapes. First plan: at most as
many filaments as there are toolheads, plain filaments for all large areas, mixes only for details. Set the planned filament colours
with set_toolhead_color and tell the user which filament goes in which toolhead. Then paint from large
to small. Leave the model unpainted at the start instead of using fill_all: grey then shows what you have not
decided yet. Work through the model object by object with show_parts and fill_parts: "coarse" for large
things, "medium" and "fine" where a part holds things that need different colours. Give the same kind of
object the same colours everywhere, and give things that touch different colours.
"""

View = Annotated[str, Field(description="View id from render_view, for example v3")]
Color = Annotated[int, Field(description="Palette number: toolhead, colour mix, or 0 to erase", ge=0, le=255)]
OnlyOver = Annotated[
    list[int] | None, Field(description="Paint only where the present colour is one of these; 0 is unpainted")
]
Preview = Annotated[bool, Field(description="Show the affected area in magenta without painting")]


Thing = Annotated[str, Field(description="What this is on the model, one to three words without an article, in the user's language: belt, left boot, beard. Use the same name for every piece and every repair of it, and the name it has already. Empty when it is no thing of its own")]


Detail = Annotated[
    Literal["finest", "fine", "medium", "coarse", "holes", "raised"],
    Field(description="finest: threads fused with a bead, texture falls apart. fine: every bead and thread. coarse: whole objects. holes: eye sockets, nostrils, cups, up to the rim. raised: small things on a surface, such as barnacles, warts, buttons, rivets, studs, down to their foot"),
]


class Point(BaseModel):
    x: float
    y: float


class Spot(BaseModel):
    x: float
    y: float
    radius: float = Field(gt=0, description="Half the width of the thing in the picture, in pixels")


class RegionFill(BaseModel):
    color: int = Field(ge=0, le=255)
    regions: list[int]


class PartFill(BaseModel):
    thing: Thing
    color: int = Field(ge=0, le=255)
    parts: list[int]


class Recolor(BaseModel):
    to: int | str = Field(description="Palette number, or a wanted colour as #RRGGBB: the best the filaments can do is used, and mixed when he picks it")
    over: int | None = Field(None, description="Recolour what has this palette number now")
    detail: Detail | None = None
    parts: list[int] | None = Field(None, description="Only in these parts of show_parts, at this detail. Without over: all of these parts")


class Variation(BaseModel):
    name: str = Field(description="Short, in the user's language, for example Dark green coat")
    recolor: list[Recolor] = []
    toolheads: dict[int, str] = Field({}, description="Other filament in a toolhead: number to #RRGGBB. Changes everything painted with it, mixes too")


class MixPart(BaseModel):
    toolhead: int
    ratio: float = Field(gt=0, description="Share in the mix; shares are scaled to 100 percent")


def encode(picture: Picture.Image) -> Image:
    data = io.BytesIO()
    picture.save(data, "JPEG", quality=88)
    return Image(data=data.getvalue(), format="jpeg")


def _xy(points: list[Point]) -> list[tuple[float, float]]:
    return [(p.x, p.y) for p in points]


def build(session: Session) -> MCPServer:
    server = MCPServer("paintpilot", instructions=INSTRUCTIONS, version=__version__, log_level="WARNING")

    def tool(function):
        """Register a tool; expected problems reach the caller with their explanation."""

        @functools.wraps(function)
        def guarded(*args: Any, **kwargs: Any):
            try:
                return function(*args, **kwargs)
            except (PaintError, ValueError, OSError, MemoryError, slicer.SlicerError) as error:
                raise ToolError(str(error)) from error

        return server.tool(structured_output=False)(guarded)

    def answer(result: dict, view: str | None = None) -> list:
        picture = result.pop("image", None)
        if picture is None and view and "operation" in result:
            picture = session.picture(view)
        text = json.dumps(result)
        return [text] if picture is None else [text, encode(picture)]

    @tool
    def open_project(path: str) -> str:
        """Open a PrusaSlicer project (.3mf) to paint, of 3.0 or of 2.x. Closes the one that was open; unsaved paint is lost."""
        return json.dumps(session.open(path))

    @tool
    def create_project(mesh_path: str, project_path: str, scale: float = 1.0, printer: str | None = None, layer: str | None = None, filament: str | None = None,
                       slicer: Annotated[Literal["3.0", "2.9"] | None, Field(description="Which PrusaSlicer the project is for. 2.9 is the stable one and has no colour mixes. Without it: the one used last")] = None) -> str:
        """Make a project from an STL, OBJ or plain 3MF, and open it. Without a printer it is the one the user chose last, here or in
        PrusaSlicer; tell him which, and for which PrusaSlicer. list_printers gives the names; they differ between 3.0 and 2.9.
        Other nozzles or own profiles: make the project in PrusaSlicer itself."""
        return json.dumps(session.create(mesh_path, project_path, scale, printer, layer, filament, slicer))

    @tool
    def list_printers(printer: str | None = None, slicer: Literal["3.0", "2.9"] | None = None) -> str:
        """Printers that can change filament, with the layer heights and filaments of one of them, for PrusaSlicer 3.0 or 2.9."""
        return json.dumps(printers.options(printer, slicer))

    @tool
    def list_palette() -> str:
        """Colours to paint with: toolheads with their filament, then colour mixes."""
        return json.dumps(session.info()["palette"])

    @tool
    def define_mix(parts: list[MixPart], color: str | None = None, replace: int | None = None) -> str:
        """Define a colour mix of 2 or 3 toolheads, printed as alternating thin layers. Returns its palette number. Not in a 2.9 project.
        Take the parts from match_color. color (#RRGGBB) overrules the shown colour, not the print. replace changes an existing mix."""
        return json.dumps(session.define_mix([(p.toolhead, p.ratio) for p in parts], color, replace))

    @tool
    def match_color(color: Annotated[str, Field(description="The wanted colour, #RRGGBB")], count: Annotated[int, Field(ge=1, le=10)] = 4) -> str:
        """What the loaded filaments can do for a wanted colour: single toolheads and mixes of 2 or 3, best first, with the
        colour PrusaSlicer shows for them and how it differs. plain is the best single toolhead, for large areas. Use this before
        every define_mix. Paints nothing."""
        return json.dumps(session.match_color(color, count))

    @tool
    def list_filaments(near: Annotated[str | None, Field(description="Only the ones closest to this colour, #RRGGBB")] = None) -> str:
        """The filament spools the user owns, by name and colour. Empty when he never entered them: then any filament can be proposed."""
        return json.dumps(library.nearest(near, 5) if near else library.filaments())

    @tool
    def name_thing(name: Annotated[str, Field(description="What the user calls it, for example belt")], detail: Detail, parts: Annotated[list[int], Field(description="Part numbers of show_parts, all that belong to it; empty forgets the name")]) -> str:
        """Remember which parts a thing consists of. The names stay with the model, and the user can use them in later messages."""
        return json.dumps(session.name_thing(name, detail, parts))

    @tool
    def list_things() -> str:
        """The things on this model that have a name, with their parts and present colour."""
        return json.dumps(session.things())

    @tool
    def show_variations(variations: Annotated[list[Variation], Field(min_length=2, max_length=4)]) -> str:
        """Show the user two to four versions of the model side by side, to pick one. Paints nothing itself. Look at the wishes in the
        answer: when one is "visibly off" or "another colour", choose another colour, or tell the user."""
        return json.dumps(session.propose([v.model_dump() for v in variations]))

    @tool
    def set_toolhead_color(toolhead: int, color: str) -> str:
        """Tell the project which filament colour (#RRGGBB) is loaded in a toolhead."""
        return json.dumps(session.set_toolhead_color(toolhead, color))

    @tool
    def remove_unused_mixes() -> str:
        """Take the colour mixes that nothing uses out of the list. One undo step. Only when the user asks to tidy the colours: a mix that you made and did not paint with yet goes too. A mix that is the toolhead of an object, a part or a print setting stays; kept_as_toolhead in the answer lists those that are not painted."""
        return json.dumps(session.remove_unused_mixes())

    @tool
    def color_change_options(z_from: float, z_to: float) -> str:
        """Which toolheads could print something between these heights (mm) in an extra colour, by changing their filament during the print. Paints nothing."""
        return json.dumps(session.color_change_options(z_from, z_to))

    @tool
    def add_color_change(toolhead: int, color: str, extra: Literal["first", "later"]) -> str:
        """Give a toolhead a second colour. The printer stops once and the user changes the filament. Only after the user agreed. Returns the palette number to paint with."""
        return json.dumps({**session.add_color_change(toolhead, color, extra), "print_with": PRINT_WITH})

    @tool
    def remove_color_change(toolhead: int) -> str:
        """Take the second colour of a toolhead away. Repaint what has it first."""
        return json.dumps(session.remove_color_change(toolhead))

    @tool
    def render_view(
        view: Literal["front", "back", "left", "right", "top", "bottom", "front_left", "front_right", "back_left", "back_right"] = "front",
        azimuth: Annotated[float | None, Field(description="Free orbit in degrees: 0 front, 90 right side, 180 back")] = None,
        elevation: Annotated[float | None, Field(description="Degrees above the horizon, -90 to 90")] = None,
        zoom: Annotated[float, Field(description="1 fits the whole model")] = 1.0,
        center_view: Annotated[str | None, Field(description="Centre on a pixel of this earlier view")] = None,
        center_x: float | None = None,
        center_y: float | None = None,
        style: Annotated[
            Literal["paint", "print", "clay", "flat"],
            Field(description="paint: unpainted is grey. print: unpainted in the colour it prints. clay: shape only. flat: no light"),
        ] = "paint",
        grid: bool = True,
        size: Annotated[int, Field(ge=200, le=1600)] = 1000,
    ) -> list:
        """Picture of the model with a pixel grid. Returns a view id to use in the paint tools."""
        center = None
        if center_view is not None:
            if center_x is None or center_y is None:
                raise PaintError("center_view needs center_x and center_y")
            center = (center_view, center_x, center_y)
        name = session.look(view, azimuth, elevation, zoom, center, None, size, size, style)
        camera = session.cameras[name]
        text = {"view": name, "width": size, "height": size, "pixels_per_mm": round(camera.scale, 2),
                "azimuth": camera.azimuth, "elevation": camera.elevation}
        return [json.dumps(text), encode(session.picture(name, grid))]

    @tool
    def show_parts(
        view: View, detail: Detail = "medium",
        limit: Annotated[int, Field(ge=1, le=150)] = 60,
        only_unpainted: Annotated[bool, Field(description="Number only parts that are mostly unpainted")] = False,
    ) -> list:
        """Number the parts the model is built from: beads, straps, teeth, feathers. Rows give the present main colour
        and its share, so a part with less than 100 percent is half painted. Zoom in when many are not listed. A part
        that covers two objects: use a finer detail. An object in many pieces: use a coarser one."""
        return answer(session.show_parts(view, detail, limit, only_unpainted))

    @tool
    def fill_parts(
        fills: list[PartFill], detail: Detail = "medium",
        alike: Annotated[bool, Field(description="Also paint all parts of about the same size and shape on the whole model")] = False,
        only_over: OnlyOver = None, view: View | None = None, preview: Preview = False,
    ) -> list:
        """Paint whole parts by their numbers from show_parts, all the way round. The detail must be the same as in
        show_parts. Check the picture after alike=true: shapes can match by accident."""
        colors = {number: fill.color for fill in fills for number in fill.parts}
        out = session.fill_parts(colors, detail, alike, only_over, preview, view)
        session.painted_things(out, [(fill.thing, fill.parts) for fill in fills], detail)
        return answer(out, view)

    @tool
    def fill_things(
        view: View, thing: Thing, spots: Annotated[list[Spot], Field(description="One per thing: its middle and half its width", max_length=60)],
        color: Color, only_over: OnlyOver = None, preview: Preview = False,
    ) -> list:
        """Point at small things (barnacles, warts, buttons, rivets, coral, beads) and paint each up to its own edge.
        No numbers needed: say where it is and how large, and the real outline is looked up. Do many in one call.
        nothing_found_at lists spots without an outline: zoom in and point better, or try show_parts."""
        return answer(session.painted_things(session.fill_things(view, [(s.x, s.y, s.radius) for s in spots], color, only_over, preview), [(thing, None)]), view)

    @tool
    def fill_parts_inside(
        view: View, thing: Thing, outline: Annotated[list[Point], Field(description="Corners in order; it closes itself")], color: Color,
        detail: Detail = "medium", only_over: OnlyOver = None, preview: Preview = False,
    ) -> list:
        """Paint all whole parts that lie inside an outline, for areas with many small parts: carvings, a net, a row of
        beads. Parts that are mostly outside stay as they are, so the outline may be rough."""
        return answer(session.painted_things(session.fill_parts_inside(view, _xy(outline), color, detail, only_over, preview), [(thing, None)]), view)

    @tool
    def band_parts(
        groups: Annotated[list[list[int]], Field(description="One list of part numbers per object. Put all pieces of one object in its list, such as the vane and the quill of one feather, or their bands will not line up")],
        colors: Annotated[list[int], Field(description="Colours along the length, first the start")],
        ends: Annotated[list[float], Field(description="Where each colour ends, as a fraction of the length; the last is 1")],
        start: Annotated[Literal["inside", "outside", "bottom", "top"], Field(description="Where the first colour goes; inside is the end nearest to the middle of the model")] = "inside",
        detail: Detail = "coarse", only_over: OnlyOver = None, view: View | None = None, preview: Preview = False,
    ) -> list:
        """Paint colour bands across long parts, each along its own length: feather tips, striped tails, horns."""
        return answer(session.band_parts(groups, colors, ends, detail, start, only_over, preview, view), view)

    @tool
    def streak(
        colors: Annotated[list[int], Field(description="Colours of the streaks, the most important first")],
        shares: Annotated[list[float], Field(description="How much of the surface each colour takes. Subtle: 0.15 in total. Clear: 0.3. As much as the ground: 0.5")],
        only_over: Annotated[list[int], Field(description="Present colours of the surface that gets the streaks. Other colours, such as barnacles on a coat, stay")],
        width_mm: Annotated[float, Field(description="How wide a streak is, near the size of the relief it follows. Feather barbs or hair: 1 to 1.5. Folds of a coat: 2 to 3")],
        length_mm: Annotated[float, Field(description="How long, about 10 times the width")],
        place: Annotated[Literal["anywhere", "hollows", "ridges"], Field(description="hollows: dark colours in folds, as shadow or dirt. ridges: light colours, as wear. anywhere: feathers, or colours that are neither")] = "anywhere",
        things: Annotated[list[str] | None, Field(description="Only these things, by their names in list_things. The safest way when the thing has a name")] = None,
        parts: Annotated[list[int] | None, Field(description="Only these parts, by the numbers of show_parts with the same detail. Leave both empty only when everything in that colour is to get streaks")] = None,
        detail: Detail = "medium",
        ground: Annotated[int | None, Field(description="Colour for the rest of that surface; empty keeps what is there")] = None,
        variant: Annotated[int, Field(description="Another number gives other streaks of the same kind")] = 1,
        view: View | None = None, preview: Preview = False,
    ) -> list:
        """Paint ragged streaks that follow the relief by themselves, on all sides at once: folds of cloth, barbs of a feather,
        hair, bark. One call does a whole coat. To change them, undo first and call it again: a second call streaks what is left.
        Do not touch them up afterwards."""
        return answer(session.streak(colors, shares, only_over, width_mm, length_mm, place, parts, things, detail, ground, variant, preview, view), view)

    @tool
    def finish_unpainted(view: View | None = None, preview: Preview = False) -> list:
        """Give all surface that is still unpainted the colour of the part it lies on, or else of the part it joins
        most smoothly. Meant for the leftovers in grooves and hidden places; paint the visible parts yourself first."""
        return answer(session.finish_unpainted(preview=preview, view=view), view)

    @tool
    def look_around(zoom: float = 1.0, center_view: str | None = None, center_x: float | None = None, center_y: float | None = None) -> list:
        """Twelve sides on one sheet, from above and below too, each with a view id for the other tools (positions
        are those of the full 1000 pixel picture). With zoom and a centre: circle around one detail."""
        center = None if center_view is None else (center_view, center_x or 0, center_y or 0)
        return answer(session.look_around(zoom, center))

    @tool
    def show_regions(
        view: View,
        angle: Annotated[float, Field(ge=1, le=90, description="Low angles (8 to 15) give small smooth parts, high ones (25 to 40) whole objects")] = 30.0,
        limit: Annotated[int, Field(ge=1, le=80)] = 40,
    ) -> list:
        """Split the visible surface into numbered areas along its bends. Paint them by number with fill_regions.
        Try 30, 20 and 10 degrees: each shows other parts of the model."""
        return answer(session.regions(view, angle, limit))

    @tool
    def fill_regions(view: View, angle: float, fills: list[RegionFill], only_over: OnlyOver = None, preview: Preview = False) -> list:
        """Paint many regions at once, by their numbers from show_regions with the same view and angle."""
        colors = {number: fill.color for fill in fills for number in fill.regions}
        return answer(session.fill_regions(view, colors, angle, only_over, preview), view)

    @tool
    def study_picture(path: str) -> list:
        """Look at an inspiration picture (PNG or JPEG file): returns it with its main colours and their share."""
        picture = Picture.open(os.path.expanduser(path)).convert("RGB")
        picture.thumbnail((1000, 1000))
        small = picture.resize((160, 160)).quantize(10, Picture.Quantize.MEDIANCUT)
        table = small.getpalette()
        main = sorted(((n, "#%02X%02X%02X" % tuple(table[3 * i : 3 * i + 3])) for n, i in small.getcolors()), reverse=True)
        return [json.dumps({"main_colors": [{"color": c, "percent": round(n / 256)} for n, c in main]}), encode(picture)]

    @tool
    def preview_smart_fill(view: View, points: list[Point], angle: float = 30.0, max_distance_mm: float = 0.0, only_over: OnlyOver = None) -> list:
        """Show what smart_fill would take, without painting."""
        color = session.palette.tools if session.project else 1
        return answer(session.smart_fill(view, _xy(points), color, angle, max_distance_mm, only_over, True))

    @tool
    def smart_fill(
        view: View, thing: Thing, points: list[Point], color: Color,
        angle: Annotated[float, Field(ge=0, le=90, description="Largest bend between neighbouring triangles to cross")] = 30.0,
        max_distance_mm: Annotated[float, Field(ge=0, description="Stay within this distance of the points; 0 is no limit")] = 0.0,
        only_over: OnlyOver = None, preview: Preview = False,
    ) -> list:
        """Paint from one or more points outwards until the surface bends sharply. Give many points at once to save steps."""
        return answer(session.painted_things(session.smart_fill(view, _xy(points), color, angle, max_distance_mm, only_over, preview), [(thing, None)]), view)

    @tool
    def bucket_fill(view: View, x: float, y: float, color: Color, angle: Annotated[float, Field(description="Below 90 it also stops at bends")] = 180.0, preview: Preview = False) -> list:
        """Recolour the connected area that has the same colour as the clicked point."""
        return answer(session.bucket_fill(view, x, y, color, angle, preview), view)

    @tool
    def brush(
        view: View, points: list[Point], color: Color, radius_mm: Annotated[float, Field(gt=0)] = 1.0,
        shape: Annotated[Literal["sphere", "circle"], Field(description="sphere: all surface within the radius. circle: a disc seen from this view")] = "sphere",
        connect: Annotated[bool, Field(description="Drag along the points as a line; false stamps separate spots")] = True,
        only_over: OnlyOver = None, preview: Preview = False,
    ) -> list:
        """Paint a line or spots with a round brush. Splits triangles for a clean edge."""
        return answer(session.brush(view, _xy(points), color, radius_mm, shape, only_over, connect, preview), view)

    @tool
    def lasso(
        view: View, thing: Thing, outline: list[Point], color: Color, only_over: OnlyOver = None,
        pocket_mm: Annotated[float, Field(ge=0, description="For holes and sockets: continue this far over connected surface that this view cannot see, behind the rim")] = 0.0,
        preview: Preview = False,
    ) -> list:
        """Paint all visible surface inside an outline (3 or more points) drawn on the picture. Splits triangles for a clean edge."""
        return answer(session.painted_things(session.lasso(view, _xy(outline), color, only_over, pocket_mm, preview), [(thing, None)]), view)

    @tool
    def erase(view: View, points: list[Point], radius_mm: Annotated[float, Field(gt=0)] = 1.0, shape: Literal["sphere", "circle"] = "sphere") -> list:
        """Remove paint along the points with a round brush."""
        return answer(session.brush(view, _xy(points), 0, radius_mm, shape, label="erase"), view)

    @tool
    def fill_all(color: Color, only_over: OnlyOver = None, part: Annotated[int | None, Field(description="Part number from open_project; empty is all parts")] = None) -> list:
        """Paint the whole model or one part, optionally only where certain colours are now."""
        return answer(session.fill_all(color, only_over, part))

    @tool
    def height_band(z_min_mm: float, z_max_mm: float, color: Color, only_over: OnlyOver = None) -> list:
        """Paint everything between two heights above the bed."""
        return answer(session.height_band(z_min_mm, z_max_mm, color, only_over))

    @tool
    def clean_up(
        color: Annotated[int | None, Field(description="Only specks inside this colour; leave out for the whole model")] = None,
        max_area_mm2: Annotated[float, Field(gt=0)] = 2.0,
    ) -> list:
        """Give small stray specks the colour around them. Without a colour it does the whole model and keeps small parts
        that have a colour of their own, such as beads. It also removes painted dots of that size."""
        return answer(session.clean_up(color, max_area_mm2))

    @tool
    def smooth_edges(
        radius_mm: Annotated[float, Field(ge=0.1, le=3)] = 0.5, colors: list[int] | None = None,
        view: View | None = None, preview: Preview = False,
    ) -> list:
        """Turn jagged colour borders into even lines on the whole model. Borders on sharp creases stay there.
        Run it once when the painting is done, before save_project. Lines and dots narrower than about radius_mm can
        vanish; use a smaller radius to keep them. colors limits it to borders between those colours."""
        return answer(session.smooth_edges(radius_mm, colors, preview, view), view)

    @tool
    def snap_to_parts(
        max_part_mm2: Annotated[float, Field(gt=1)] = 400.0,
        detail: Detail = "finest",
        colors: Annotated[list[int] | None, Field(description="Only between these colours")] = None,
        view: View | None = None, preview: Preview = False,
    ) -> list:
        """Pull colour borders to the real edges of the shapes, on the whole model: a part that has one colour for more
        than 75 percent of what can be seen gets that colour all over. It takes away colour of a bead on the thread
        next to it, and wrong sides. Straight bands across feathers stay. A pupil or stripe on a small part can vanish:
        look at the result and undo when a detail is gone."""
        return answer(session.snap_to_parts(detail, max_part_mm2, colors=colors, preview=preview, view=view), view)

    @tool
    def find_half_painted(
        detail: Detail = "medium", limit: Annotated[int, Field(ge=1, le=12)] = 12,
        go_on: Annotated[bool, Field(description="Only rows that were not shown since the last call without go_on")] = False,
        max_part_mm2: Annotated[float, Field(gt=0)] = 80.0,
    ) -> list:
        """Check your work: parts that have more than one colour, worst first. Each picture looks straight at the odd
        colour, with the part outlined in magenta. Decide per part: give it one colour with fill_parts (same detail), or
        leave it when the second colour is meant to be there. The most common colour is not always the right one: compare
        with the same kind of part next to it. Parts painted with band_parts are left out. hidden_side: the other colour is on a
        side that is hard to see, such as the back of a belt, or the part is a large one with two colours. by_area_percent
        is the share of the main colour when every side counts the same. visible false means that even the best direction
        shows little of it. Call it again with go_on until left is 0."""
        return answer(session.half_painted(detail, max_part_mm2, limit=limit, go_on=go_on))

    @tool
    def find_odd_parts(
        detail: Detail = "medium", limit: Annotated[int, Field(ge=1, le=12)] = 12,
        go_on: Annotated[bool, Field(description="Only rows that were not shown since the last call without go_on")] = False,
    ) -> list:
        """Check your work: parts (magenta) whose colour does not fit with another part (cyan). "runs on into": the
        surface continues at the other side of something, such as a rope under a ring, so it is nearly always one
        object and needs one colour. "looks like": most of its lookalikes near by have the other colour, such as one bead in
        a row; a pattern can be meant. Repair with fill_parts and the same detail. Call it again with go_on until left is 0."""
        return answer(session.odd_parts(detail, limit, go_on))

    @tool
    def inspect(
        start: Annotated[int | None, Field(ge=0, description="Go to this stop; leave out for the next ones")] = None,
        width_mm: Annotated[float | None, Field(gt=2, description="Width of one close-up. At most 20, or a fifth of a large model: a wider one is made that. Leave out to go on with the width of this tour")] = None,
    ) -> list:
        """Nine close-ups of a tour that shows the surface that can be seen, straight on, from every side. At the end come
        close-ups of colour borders in places that are hard to reach. Each has a view id for the other tools (positions are
        those of the full 1000 pixel picture). Call it again until left is 0. looked_at_percent is the share of the surface
        that can be seen at all; deep gaps keep it below 100. width_mm in the answer is the width that was used. When all
        was shown and something was painted since, a new tour starts."""
        return answer(session.inspect(start, width_mm))

    @tool
    def find_patches(
        color: Annotated[int | None, Field(description="Only patches of this colour; 0 finds unpainted spots")] = None,
        max_area_mm2: Annotated[float, Field(gt=0)] = 20.0, limit: Annotated[int, Field(ge=1, le=12)] = 9,
        go_on: Annotated[bool, Field(description="Only rows that were not shown since the last call without go_on")] = False,
        min_area_mm2: Annotated[float, Field(gt=0)] = 0.05,
    ) -> list:
        """Find separate areas of one colour between two sizes, largest first, such as spots that were missed behind a rim. Each comes with a view that looks at it and its pixel there, ready for bucket_fill, lasso or brush. Wanted details show up too: look at the pictures and repair only the mistakes. Call it again with go_on until left is 0. visible false means that little of it can be seen."""
        if min_area_mm2 > max_area_mm2:
            raise PaintError("min_area_mm2 must be below max_area_mm2")
        return answer(session.patches(color, max_area_mm2, min_area_mm2, limit=limit, go_on=go_on))

    @tool
    def undo(steps: Annotated[int, Field(ge=1)] = 1) -> str:
        """Take back the last paint operations."""
        return json.dumps(session.undo(steps))

    @tool
    def redo(steps: Annotated[int, Field(ge=1)] = 1) -> str:
        """Do undone operations again."""
        return json.dumps(session.redo(steps))

    @tool
    def paint_stats() -> str:
        """Area, share, facet count and height range per colour, large areas that are in a mix, the colour changes during the print, and the list of operations."""
        return json.dumps({**session.stats(), "large_mixes": session.large_mixes(), "color_changes": session.color_changes(), "operations": session.log()[-40:]})

    @tool
    def save_project(path: str | None = None, overwrite_newer: bool = False) -> str:
        """Write the paint, mixes and toolhead colours into the project, or into a copy when path is given.
        The first time a file is replaced, the old one is kept next to it."""
        out = session.save(path, overwrite_newer)
        if any(row["z"] is not None for row in session.color_changes()):
            out["print_with"] = PRINT_WITH
        return json.dumps(out)

    @tool
    def import_v2_paint(path: str, copy_colors: bool = True) -> str:
        """Bring the paint of a PrusaSlicer 2.x project over to the open project of the same mesh. Replaces all paint.
        Only needed to move paint to a 3.0 project: a 2.x project can be opened and painted as it is."""
        return json.dumps(session.import_v2(path, copy_colors))

    @tool
    def slice_check(gcode_path: str | None = None) -> str:
        """Slice the saved project with its own PrusaSlicer (3.0 or 2.9) in the background and report the toolheads the G-code uses.
        Takes from seconds to several minutes. Save first. gcode_path, where the G-code is also written, must be a new file."""
        info = session.info()
        example.not_for_printing(session)
        saved = projects.read(info["path"])  # what is sliced; change_note tells of changes that PaintPilot leaves alone
        return json.dumps(slicer.slice_check(info["path"], gcode_path, as_placed=bool(saved.later or saved.change_note)))

    return server
