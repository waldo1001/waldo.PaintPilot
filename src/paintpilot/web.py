"""Viewer on localhost: shows the paint appear, paints by hand through the same operations, and holds the chat."""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import cases, check, claude_setup, example, folders, library, packing, printers, projects, slicer, strip, views_of_spots
from .errors import Needs
from .session import PaintError, Session
from .view import Camera

STATIC = Path(__file__).parent / "static"
LOCAL = {"127.0.0.1", "localhost", "[::1]"}
NEEDED = {"PrusaSlicer 3.0": "prusaslicer", "Claude Code": "claude", "Data folder": "folder"}  # the rows of check, for the page


class OnlyLocal:
    """Refuse requests that a website in the browser sends here (CSRF, DNS rebinding)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
            host = headers.get("host", "")
            origin = headers.get("origin")
            wrong = host.rsplit(":", 1)[0] not in LOCAL or (origin and origin != f"http://{host}")
            if not wrong and scope["method"] == "POST":
                wrong = not headers.get("content-type", "").startswith("application/json")
            if wrong:
                await JSONResponse({"error": "only for this computer"}, 403)(scope, receive, send)
                return

        async def fresh(message):
            # Without this the browser keeps showing the viewer of an older version.
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"cache-control", b"no-cache")]
            await send(message)

        await self.app(scope, receive, fresh)


def camera_from(data: dict) -> Camera:
    width, height, scale = int(data["width"]), int(data["height"]), float(data["scale"])
    if not (0 < width <= 6000 and 0 < height <= 6000 and 0 < scale < 1e5):
        raise PaintError("impossible camera")
    return Camera(float(data["azimuth"]), float(data["elevation"]), tuple(float(v) for v in data["target"]), scale, width, height)


RECENT = library.FOLDER / "recent.json"


def recent(add: str | None = None) -> list[str]:
    """The last projects that were opened, newest first."""
    try:
        paths = [p for p in json.loads(RECENT.read_text(encoding="utf-8")) if isinstance(p, str)]
    except (OSError, ValueError):
        paths = []
    if add:
        paths = [add, *(p for p in paths if p != add)][:8]
        try:
            RECENT.parent.mkdir(parents=True, exist_ok=True)
            RECENT.write_text(json.dumps(paths), encoding="utf-8")
        except OSError:
            pass  # only a convenience
    return [p for p in paths if os.path.exists(p)]


def choose_file() -> dict:
    """The normal open window of macOS; a web page may not see where a file is. Elsewhere, or when that window fails,
    the page shows its own (``browse``)."""
    ours = {"path": None, "browse": True}
    if sys.platform != "darwin":
        return ours
    script = 'tell application "System Events"\nactivate\nPOSIX path of (choose file with prompt "Open a model (STL, OBJ) or a PrusaSlicer project" of type {"3mf", "public.3mf", "com.prusa3d.3mf", "stl", "obj", "public.standard-tesselated-geometry-format", "public.geometry-definition-format"})\nend tell'
    try:
        done = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return ours
    if done.returncode:
        return {"path": None} if "-128" in done.stderr else ours  # -128: cancelled
    return {"path": done.stdout.strip()}


def look_around(path: str | None) -> dict:
    """The file window starts where the last project is, when that folder still opens."""
    if not path and (done := recent()):
        try:
            return folders.look(os.path.dirname(done[0]))
        except (PaintError, OSError):
            pass
    return folders.look(path)


def project_of(path: str, setup: dict | None) -> tuple[str | None, bool]:
    """A model file has no place for paint, so it gets a project beside it, once. Opening the model again opens that project.
    Nothing back: the user first has to say for which printer."""
    path = os.path.abspath(os.path.expanduser(path))
    stem, kind = os.path.splitext(path)
    if kind.lower() not in (".stl", ".obj"):
        return path, False
    project = stem + "-painted.3mf"
    if os.path.exists(project):
        return project, False
    if not os.path.exists(path):
        raise PaintError(f"{path} does not exist")
    if not os.path.getsize(path):
        raise PaintError(f"{path} is empty. In Dropbox: make the file available offline first.")
    generation = printers.generation_for((setup or {}).get("slicer"))
    if not slicer.has(generation):
        raise Needs("prusaslicer", slicer.why_not(generation))
    if setup is None:
        return None, False
    printers.create(path, project, setup.get("printer"), setup.get("layer"), setup.get("filament"), slicer_version=generation)
    return project, True


def refused(error: Exception) -> JSONResponse:
    needs = {"needs": error.what} if isinstance(error, Needs) else {}
    return JSONResponse({"error": str(error) or type(error).__name__, **needs}, 400)


def _right(wanted: list[dict] | None, found: list[dict]) -> bool | None:
    """Each colour change once, at its height and with its own toolhead active. None when there is nothing to say."""
    if wanted is None or not (wanted or found):
        return None
    return len(found) == len(wanted) and all(
        sum(f["toolhead"] == f["active"] == w["toolhead"] and f["z"] is not None and abs(f["z"] - w["z"]) < 1e-3 for f in found) == 1
        for w in wanted)


def _beside(gcode: str, project: str) -> str:
    """Put the G-code beside the project, as <name>.gcode or with a number. Gives the path."""
    stem = os.path.splitext(project)[0]
    names = (f"{stem}.gcode" if number == 1 else f"{stem} {number}.gcode" for number in itertools.count(1))
    return slicer.put_new(gcode, os.path.dirname(project), names)


def _wanted(session: Session) -> list[dict] | None:
    """The colour changes the G-code must have. None for a project whose changes PaintPilot leaves alone: nothing to compare with."""
    return None if session.project.can_change else [r for r in session.color_changes() if r["z"] is not None]


class PrintCheck:
    """Slices a copy of the project in the background, unsaved paint included. With ``keep`` the G-code of a saved
    project with colour changes is put beside it, when the changes are right in it."""

    def __init__(self, session: Session):
        self.session, self.lock = session, threading.Lock()
        self.busy, self.result, self.error, self.of = False, None, None, None
        self.made: str | None = None  # the last G-code put beside a project

    def state(self) -> dict:
        busy = self.busy  # first: a run that ends now is then still busy, and the page asks again
        result = self.result
        if result and result.get("keep") and self.of[0] != self.session.opened:  # the page shows another model now
            result = {k: v for k, v in result.items() if k not in ("keep", "file")}
        return {"busy": busy, "result": result, "error": self.error, "old": self.of != (self.session.opened, self.session.version)}

    def start(self, keep: bool = False) -> dict:
        example.not_for_printing(self.session)
        with self.lock:
            if self.busy:
                return self.state()
            self.session._need_project()
            if keep:
                with self.session.lock:
                    if self.session.unsaved():
                        raise PaintError("Save first.")
                    if not _wanted(self.session):
                        # A file whose changes PaintPilot leaves alone has some: the note says so.
                        raise PaintError(self.session.project.change_note or "This project has no colour changes. Slice it in PrusaSlicer.")
            self.busy, self.error, self.result = True, None, None
        threading.Thread(target=self._run, args=(keep,), daemon=True).start()
        return self.state()

    def _run(self, keep: bool = False) -> None:
        try:
            with tempfile.TemporaryDirectory() as folder:
                copy = os.path.join(folder, "check.3mf")
                with self.session.lock:
                    self.session.write_copy(copy)
                    self.of = (self.session.opened, self.session.version)
                    path = self.session.project.path
                    saved = projects.same_content(copy, path)  # else the check is not of his file
                    wanted = _wanted(self.session)
                gcode = os.path.join(folder, "kept.gcode") if keep else None
                # With changes to check, the object must stay where it is: on the bed their heights would be other places.
                options = {"keep": gcode} if keep else {"as_placed": True} if wanted else {}
                report = slicer.print_report(copy, **options)
                right = _right(wanted, report.get("changes_of_colour", []))
                if keep:
                    saved = projects.same_content(copy, path)  # he may have saved something else meanwhile
                result = report if right is None else {**report, "changes_right": right, "changes_saved": saved}
                if keep:
                    result = {**result, "keep": True}
                    if right and saved:  # only a checked G-code of the saved file
                        result["file"] = self.made = _beside(gcode, path)
                self.result = result
        except Exception as error:  # shown to the user
            self.error = str(error) or type(error).__name__
        finally:
            self.busy = False


def build(session: Session, chat=None, keeper=None, asked: str | None = None) -> Starlette:
    printing = PrintCheck(session)
    last_case: list[str] = []  # the last learning case of this run, for "Show in folder"

    def sentences() -> dict | None:
        if not example.is_open(session):
            return None
        try:
            return {"sentences": [step["say"] for step in example.recording()["steps"]]}
        except PaintError:
            return None  # without its recording the chest is a model like any other

    def state() -> dict:
        with session.lock:
            if session.project is None:
                return {"version": session.version, "project": None, "chat": chat is not None, "recent": recent(), "asked": asked}
            info = session.info()
            last = next(reversed(session.cameras.values()), None) if session.cameras else None
            return {
                "version": session.version,
                "project": {k: info[k] for k in ("path", "printer", "size_mm", "parts", "warnings")},
                "mesh": f"{info['path']}:{session.opened}",
                "palette": info["palette"],
                "colour_mixes": info["colour_mixes"],  # false in a project of PrusaSlicer 2.9
                "changes": session.color_changes(),
                "change_notes": session.change_notes,
                "log": session.log(),
                "chat": chat is not None,
                "example": sentences(),
                "names": sorted(session.names),
                "variations": [{"name": v["name"], "colors": sorted({e["color"] for e in v["palette"]} - {e["color"] for e in session.palette.entries()})}
                               for v in session.open_variations()],
                "unsaved": session.unsaved(),
                "stats": session.stats()["colors"],
                "unused_mixes": session.unused_mixes(),
                "toolhead_mixes": session.toolhead_mixes(),
                "camera": None if last is None else {
                    "azimuth": last.azimuth, "elevation": last.elevation, "target": last.target,
                    "scale": last.scale, "width": last.width, "height": last.height,
                },
            }

    cache: dict = {"version": None, "state": None}

    async def get_state(request: Request):
        if request.query_params.get("since") == str(session.version) and session.project:
            return JSONResponse({"version": session.version, "same": True})
        if cache["version"] != session.version or session.project is None:
            cache["state"] = await run_in_threadpool(state)
            cache["version"] = cache["state"]["version"]
        return JSONResponse(cache["state"])

    def mesh_bytes() -> bytes:
        with session.lock:
            session._need_project()
            return packing.mesh_bytes(session.mesh)

    def packed(states, leaves) -> bytes:
        return packing.paint_bytes(session.version, states, leaves)

    def paint_bytes() -> bytes:
        with session.lock:
            session._need_project()
            return packed(session.paint.states, session.paint.leaves())

    def old_paint(since: str) -> Response:
        """The paint as it was when the file was opened, or before a message, with the colours of that moment."""
        with session.lock:
            session._need_project()
            moment = session.as_opened
        if since != "open":
            if chat is None:
                raise PaintError("There is no chat here.")
            moment = chat.before(int(since))
        with session.lock:
            states, leaves, palette = session.as_it_was(**moment)
            colors = json.dumps({e["id"]: e["color"] for e in palette})
            return Response(packed(states, leaves), media_type="application/octet-stream", headers={"x-colors": colors, "x-operation": str(moment["operation"])})

    def variation(number: int) -> Response:
        with session.lock:
            ready = session.open_variations()
            if not 0 <= number < len(ready):
                raise PaintError("That variation is not there any more.")
            one = ready[number]
            colors = json.dumps({e["id"]: e["color"] for e in one["palette"]})
            return Response(packed(one["states"], one["leaves"]), media_type="application/octet-stream", headers={"x-colors": colors})

    async def get_mesh(_):
        return Response(await run_in_threadpool(mesh_bytes), media_type="application/octet-stream")

    async def get_paint(request: Request):
        since, number = (request.query_params.get(k) for k in ("before", "variation"))
        if since is not None or number is not None:
            try:
                return await run_in_threadpool(old_paint, since) if since is not None else await run_in_threadpool(variation, int(number))
            except ValueError as error:
                return JSONResponse({"error": str(error)}, 400)
        return Response(await run_in_threadpool(paint_bytes), media_type="application/octet-stream")

    def operate(body: dict) -> dict:
        name = body.get("op")
        if name in ("open", "example"):
            if session.unsaved() and not body.get("leave"):
                raise PaintError("There is paint that is not saved.")
            path, made = project_of(body["path"], body.get("setup")) if name == "open" else (example.ready(), False)
            if path is None:
                return {"choose_printer": body["path"], **printers.options()}
            if chat is not None and chat.busy:
                chat.stop()
            out = keeper.open(path) if keeper else session.open(path)
            if not example.is_open(session):
                recent(out["path"])
            return {**out, "made": made}
        if name in ("pick_variation", "drop_variations"):
            out = session.pick_variation(int(body["number"])) if name == "pick_variation" else session.drop_variations()
            if chat is not None:
                chat.picked(out["picked"])
            return out
        if name == "colour_test":
            example.not_for_printing(session)
            made = strip.make(session)
            trouble = _shown(made["file"])
            return {**made, "opened": not trouble, "trouble": trouble}
        if name == "printer_options":
            return printers.options(body.get("printer") or None, body.get("slicer"))
        if name == "library":
            return {"filaments": library.filaments(), "looks": library.looks()}
        if name in ("add_filament", "remove_filament"):
            rows = library.add_filament(body["name"], body["color"]) if name == "add_filament" else library.remove_filament(body["name"])
            return {"filaments": rows}
        if name in ("save_look", "remove_look"):
            return {"looks": library.save_look(session, body["name"]) if name == "save_look" else library.remove_look(body["name"])}
        with session.lock:
            if name == "large_mixes":
                return session.large_mixes()
            if name == "thin_details":
                return session.thin_details()
            if name == "change_thin_details":
                return session.change_thin_details(bool(body.get("widen")))
            if name == "fix_doubts":
                return session.fix_doubts(list(body["doubts"])[:50])
            if name == "forget_name":
                return session.name_thing(body["name"], "medium", [])
            if name in ("smart_fill", "bucket_fill", "brush", "lasso"):
                session._need_project()
                view = "web"
                session.cameras[view] = camera_from(body["camera"])
                session.styles[view] = "paint"
                session.frames.pop(view, None)
                try:
                    points = [(float(p[0]), float(p[1])) for p in body["points"]]
                    color = int(body["color"])
                    over = body.get("only_over")
                    if name == "smart_fill":
                        return session.smart_fill(view, points, color, float(body.get("angle", 30)), float(body.get("max_distance", 0)), over)
                    if name == "bucket_fill":
                        return session.bucket_fill(view, *points[0], color)
                    if name == "lasso":
                        return session.lasso(view, points, color, over)
                    return session.brush(view, points, color, float(body.get("radius", 1)), body.get("shape", "sphere"), over)
                finally:
                    session.cameras.pop(view, None)
                    session.frames.pop(view, None)
            if name == "undo":
                return session.undo()
            if name == "redo":
                return session.redo()
            if name == "save":
                return session.save(body.get("path") or None)
            if name == "match_color":
                return session.match_color(body["color"], 6)
            if name == "set_toolhead_color":
                return session.set_toolhead_color(int(body["toolhead"]), body["color"])
            if name == "remove_unused_mixes":
                return session.remove_unused_mixes()
            if name == "mark":
                return views_of_spots.mark(session, camera_from(body["camera"]), *(float(v) for v in body["points"][0]))
            if name == "define_mix":
                return session.define_mix([(int(t), float(r)) for t, r in body["parts"]])
            raise PaintError(f"unknown operation {name!r}")

    def _shown(path: str) -> str:
        """Open it in PrusaSlicer; what went wrong, or nothing."""
        try:
            slicer.show(path)
            return ""
        except slicer.ByHand as error:
            return f"{error} Open {path} in PrusaSlicer with File, Open project.".strip()
        except (slicer.SlicerError, subprocess.SubprocessError) as error:
            return str(error)

    async def post_op(request: Request):
        try:
            return JSONResponse(await run_in_threadpool(operate, await request.json()))
        except (ValueError, KeyError, TypeError, OSError, MemoryError, slicer.SlicerError) as error:
            return refused(error)

    async def answer(work, *arguments):
        try:
            return JSONResponse(await run_in_threadpool(work, *arguments))
        except (ValueError, KeyError, TypeError, OSError, MemoryError, subprocess.SubprocessError) as error:
            return refused(error)

    async def get_chat(_):
        return JSONResponse(chat.state())

    def talk(body: dict) -> dict:
        name = body.get("do")
        if name == "send":
            camera = camera_from(body["camera"]) if body.get("camera") else None
            return chat.send(str(body.get("text", "")), list(body.get("spots", []))[:8], camera, body.get("model"),
                             [str(p) for p in body.get("pictures", [])], body.get("look"), body.get("pace"), bool(body.get("whole")))
        if name == "stop":
            return chat.stop()
        if name == "pace":
            return chat.set_pace(body.get("pace"))
        if name == "play":
            return chat.play(int(body["step"]))
        if name == "doubts":
            return chat.look_at(int(body["message"]), [int(i) for i in body["which"]], bool(body["fix"]))
        if name == "back":
            return chat.back(int(body["message"]))
        raise PaintError(f"unknown request {name!r}")

    async def post_chat(request: Request):
        return await answer(talk, await request.json())

    async def post_choose(_):
        return await answer(choose_file)

    async def post_folder(request: Request):
        body = await request.json()
        return await answer(look_around, body.get("path"))

    def checked() -> dict:
        rows = check.look(chat is not None, chat.agent if chat else None)
        return {"missing": [r["text"] for r in rows if not r["ok"]], "rows": [{**r, "what": NEEDED[r["what"]]} for r in rows]}

    async def post_check(_):
        return await answer(checked)

    def setup_state() -> dict:
        system = {"darwin": "mac", "win32": "windows"}.get(sys.platform, "linux")
        return {"state": check.claude_state(chat.agent), "command": claude_setup.install_command(), "system": system}

    def set_up(body) -> dict:
        if body != {"do": "sign in"}:  # nothing from the page gets into what is started
            raise PaintError("unknown request")
        claude_setup.sign_in(chat.agent)
        return {}

    async def get_setup(_):
        return await answer(setup_state)

    async def post_setup(request: Request):
        try:
            body = await request.json()
        except ValueError as error:
            return refused(error)
        return await answer(set_up, body)

    opening = threading.Lock()

    def in_slicer() -> dict:
        """PrusaSlicer reads the file, so what is new goes into the file first."""
        if not opening.acquire(blocking=False):
            raise PaintError("PrusaSlicer is being opened already.")
        try:
            with session.lock:
                session._need_project()
                example.not_for_printing(session)
                saved = session.save() if session.unsaved() else None
                path = session.project.path
            try:
                return {**slicer.show(path), "saved": bool(saved)}
            except slicer.ByHand as error:  # the page says how, so this is no error
                system = {"darwin": "mac", "win32": "windows"}.get(sys.platform, "linux")
                return {"by_hand": True, "path": path, "saved": bool(saved), "trouble": str(error), "system": system, **({"slicer": "2.9"} if slicer.generation_of(path) == 2 else {})}
            except (slicer.SlicerError, subprocess.SubprocessError) as error:
                raise PaintError(("The paint is saved. " if saved else "") + str(error)) from error
        finally:
            opening.release()

    def save_case() -> dict:
        cases.ready(session, chat)  # at once, also while the keeper waits for long work
        # The keeper writes the same memory file in the background.
        with keeper.busy if keeper else contextlib.nullcontext():
            made = cases.save(session, chat)
        last_case[:] = [made.pop("path")]
        return made

    async def post_case(_):
        return await answer(save_case)

    def reveal(what) -> dict:
        """Show the open project, the last G-code or the last learning case made here, in the file manager.
        The page gives no path."""
        if what == "gcode":
            if not (path := printing.made):
                raise PaintError("No G-code has been made yet.")
        elif what == "case":
            if not last_case:
                raise PaintError("No learning case has been saved yet.")
            path = last_case[0]
        else:
            with session.lock:
                session._need_project()
                path = session.project.path
        try:
            slicer.reveal(path)
        except slicer.SlicerError as error:
            raise PaintError(str(error)) from error
        return {}

    async def told_by_page(request: Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    async def post_reveal(request: Request):
        return await answer(reveal, (await told_by_page(request)).get("what"))

    async def get_print(_):
        return JSONResponse(printing.state())

    async def post_print(request: Request):
        return await answer(printing.start, (await told_by_page(request)).get("keep") is True)

    async def post_slicer(_):
        return await answer(in_slicer)

    async def missing(_, error):
        return JSONResponse({"error": str(error)}, 400)

    talking, lifespan = [], None
    if chat is not None:
        from . import mcp_server

        # The agent paints in this very process, over MCP on the same local address.
        tools = mcp_server.build(session).streamable_http_app(stateless_http=True, json_response=True)
        lifespan = lambda _: tools.router.lifespan_context(tools)  # noqa: E731
        talking = [Route("/api/chat", get_chat), Route("/api/chat", post_chat, methods=["POST"]),
                   Route("/api/setup", get_setup), Route("/api/setup", post_setup, methods=["POST"]),
                   Route("/api/case", post_case, methods=["POST"]), *tools.routes]

    app = Starlette(
        lifespan=lifespan,
        routes=[
            *talking,
            Route("/api/choose", post_choose, methods=["POST"]),
            Route("/api/check", post_check, methods=["POST"]),
            Route("/api/folder", post_folder, methods=["POST"]),
            Route("/api/print", get_print),
            Route("/api/print", post_print, methods=["POST"]),
            Route("/api/slicer", post_slicer, methods=["POST"]),
            Route("/api/reveal", post_reveal, methods=["POST"]),
            Route("/", lambda _: FileResponse(STATIC / "index.html")),
            Route("/api/state", get_state),
            Route("/api/mesh", get_mesh),
            Route("/api/paint", get_paint),
            Route("/api/op", post_op, methods=["POST"]),
            Mount("/static", StaticFiles(directory=STATIC)),
        ],
        exception_handlers={PaintError: missing},
    )
    app.add_middleware(OnlyLocal)
    return app


def _socket(port: int) -> socket.socket:
    """The wanted port, or the next free one."""
    for number in [*range(port, port + 20), 0]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "posix":  # keep the same address after a restart; on Windows this would allow two servers
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", number))
            return s
        except OSError:
            s.close()
    raise OSError("no free port")


def _server(session: Session, chat=None, keeper=None, asked: str | None = None) -> uvicorn.Server:
    return uvicorn.Server(uvicorn.Config(build(session, chat, keeper, asked), log_level="warning", access_log=False, timeout_graceful_shutdown=2))


def serve(session: Session, port: int, chat=None, show: bool = False, keeper=None, asked: str | None = None) -> None:
    s = _socket(port)
    address = f"http://127.0.0.1:{s.getsockname()[1]}/"
    print(f"PaintPilot{'' if chat else ' viewer'}: {address}", flush=True)
    if chat is not None:
        chat.tools_at = address + "mcp"
    if show:
        import webbrowser

        threading.Timer(1.0, webbrowser.open, [address]).start()
    try:
        _server(session, chat, keeper, asked).run(sockets=[s])
    finally:
        if chat is not None:
            chat.stop()
        if keeper is not None:
            keeper.end()


def start(session: Session, port: int) -> str:
    """Run beside the MCP server, in a thread that ends with the process."""
    s = _socket(port)
    server = _server(session)
    server.install_signal_handlers = lambda: None
    threading.Thread(target=server.run, kwargs={"sockets": [s]}, daemon=True).start()
    session.viewer = f"http://127.0.0.1:{s.getsockname()[1]}/"
    return session.viewer
