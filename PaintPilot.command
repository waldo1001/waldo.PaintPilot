#!/bin/zsh -l
# Double-click in Finder: starts PaintPilot and opens it in the browser. Close this window to stop it.
cd "$(dirname "$0")" && exec uv run --quiet paintpilot app
