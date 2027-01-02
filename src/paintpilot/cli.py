from __future__ import annotations

import argparse
import os
import sys
from typing import NoReturn

from .errors import Needs
from .session import Session


def _stop(sentence: str) -> NoReturn:
    print(sentence, file=sys.stderr)
    sys.exit(1)


def _open(viewer, opener, given: str | None) -> str | None:
    """Open the file of the command line. Gives its full path back when the page has to ask something first."""
    if not given:
        return None
    full = os.path.abspath(os.path.expanduser(given))
    if not os.path.exists(full):
        _stop(f"{full} does not exist")
    if os.path.isdir(full):
        _stop(f"{full} is a folder. Give a model or a project.")
    try:
        path = viewer.project_of(full, None)[0]
        if path is None:
            return full
        viewer.recent(opener.open(path)["path"])
    except Needs:
        return full
    except (ValueError, OSError) as error:
        _stop(str(error))
    return None


def main() -> None:
    parser = argparse.ArgumentParser(prog="paintpilot", description=sys.modules["paintpilot"].__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    mcp = commands.add_parser("mcp", help="MCP server on stdio, with the viewer on localhost")
    mcp.add_argument("--no-web", action="store_true", help="without the viewer")
    model = "model or project to open: STL, OBJ or a PrusaSlicer project (3.0 or 2.9)"
    web = commands.add_parser("web", help="only the viewer, for painting by hand")
    web.add_argument("project", nargs="?", help=model)
    app = commands.add_parser("app", help="paint by chatting, beside the model (needs Claude Code)")
    app.add_argument("project", nargs="?", help=model)
    app.add_argument("--no-browser", action="store_true", help="only print the address")
    commands.add_parser("check", help="say what is installed and what is missing")
    for command in (mcp, web, app):
        command.add_argument("--port", type=int, default=8737)
    options = parser.parse_args()

    if options.command == "check":
        from . import check

        if hasattr(sys.stdout, "reconfigure"):  # a folder name can hold a letter that the code page of Windows has not
            sys.stdout.reconfigure(errors="replace")
        rows = check.look()
        for row in rows:
            print(f"{'ok' if row['ok'] else 'missing':<7}  {row['what']}: {row['text']}")
        sys.exit(0 if all(row["ok"] for row in rows) else 1)

    session = Session()
    if options.command in ("web", "app"):
        from . import web as viewer

        if options.command == "app":
            from .chat import Chat
            from .memory import Keeper

            chat = Chat(session)
            keeper = Keeper(session, chat)
            asked = _open(viewer, keeper, options.project)
            keeper.start()
            viewer.serve(session, options.port, chat, not options.no_browser, keeper, asked)
            return
        viewer.serve(session, options.port, asked=_open(viewer, session, options.project))
        return
    if not options.no_web:
        from . import web as viewer

        address = viewer.start(session, options.port)
        print(f"PaintPilot viewer: {address}", file=sys.stderr)
    from . import mcp_server

    mcp_server.build(session).run()

if __name__ == "__main__":
    main()
