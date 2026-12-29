---
name: paintpilot-release
description: Make a PaintPilot release on GitHub - version, changelog, pull request, tag, and a check that the published package installs and starts. Only when the maintainer asks for a release.
---

# Make a release

Only on a clear yes of the maintainer for this version. A release cannot be taken back: people may have it.

1. `main` is green on all three systems, and run `uv run pytest` with PrusaSlicer on a Mac.
2. Version: while it is 0.x, a new feature raises the middle number and fixes the last. Set it with `uv version X.Y.Z`, and in `src/paintpilot/__init__.py`.
3. `CHANGELOG.md`: rename "Unreleased" to `X.Y.Z (YYYY-MM-DD)`. Written for users: what can they do now, what works better, what is not tested. Put
   an empty "Unreleased" above it.
4. The version in the install commands of `README.md` (three times, twice in each address) and in its link to `PaintPilot.bat`, and in that file.
5. Pull request `release: vX.Y.Z`, green, merge.
6. On the merged commit of `origin/main`: `git tag -a vX.Y.Z -m "PaintPilot X.Y.Z" <commit>` and `git push origin vX.Y.Z`. The workflow builds the package,
   installs it on macOS, Windows and Linux, and publishes only when it starts there.
7. Check as a user would, with an empty cache folder: `UV_CACHE_DIR=<new folder> uvx --from <wheel address of the release> paintpilot --help`.

A failed workflow published nothing: repair it with a pull request, and use the next number. Never move or reuse a tag.
