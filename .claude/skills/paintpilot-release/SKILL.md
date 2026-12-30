---
name: paintpilot-release
description: Make a PaintPilot release on PyPI and GitHub - version, changelog, pull request, tag, and a check that the published package installs and starts. Only when the maintainer asks for a release.
---

# Make a release

Only on a clear yes of the maintainer for this version. A release cannot be taken back: people may have it.

1. `main` is green on all three systems, and run `uv run pytest` with PrusaSlicer on a Mac.
2. Version: while it is 0.x, a new feature raises the middle number and fixes the last. Set it with `uv version X.Y.Z`, and in `src/paintpilot/__init__.py`.
3. `CHANGELOG.md`: rename "Unreleased" to `X.Y.Z (YYYY-MM-DD)`. Written for users: what can they do now, what works better, what is not tested. Put
   an empty "Unreleased" above it.
4. The version in the link to `PaintPilot.bat` in `README.md` (once in the address), and in that file (twice). The other install commands hold no version.
   - **Only the first time after spec 0012**, in this same pull request, as
     [section 5 of the spec, "When"](../../../docs/specs/0012-install-from-pypi.md#5-contract) says: in `README.md`, `uvx paintpilot check`,
     `uvx paintpilot app` and `claude mcp add --scope user paintpilot -- uvx paintpilot mcp` take the place of the three commands with an
     address, and under the command that starts it comes: For a newer version later: `uvx paintpilot@latest app`. The sentence about the newest
     code speaks of "the address", which is then gone: give it the whole command,
     `uvx --from git+https://github.com/waldo1001/waldo.PaintPilot paintpilot app`. In `tests/test_tools.py`,
     `test_the_click_file_fits_the_release` then wants in the README the link to `PaintPilot.bat` with the version of that file, and
     `uvx paintpilot app`.
5. Pull request `release: vX.Y.Z`, green, merge.
6. On the merged commit of `origin/main`: `git tag -a vX.Y.Z -m "PaintPilot X.Y.Z" <commit>` and `git push origin vX.Y.Z`. The workflow builds the package,
   installs it on macOS, Windows and Linux, and publishes only when it starts there: first on PyPI, then on GitHub.
7. Check as a user would, with an empty cache folder: `UV_CACHE_DIR=<new folder> uvx paintpilot@X.Y.Z --help`.

When the job `build` or `try` failed, nothing was published: repair it with a pull request, and use the next number.

When `pypi` or `publish` failed, look first at `https://pypi.org/pypi/paintpilot/X.Y.Z/json`. 404 means that nothing of this number is on PyPI;
otherwise `urls` lists which of the two files are there. Whatever it shows: when the cause is outside the package (a setting on PyPI such as the
publisher, a network fault), solve that and then *Re-run failed jobs*. It uses the same built files, finishes a half upload and also runs
`publish`. Never *Re-run all jobs*: that builds again. Only a fault in the package or the workflow needs a pull request and the next number.

A number that reached PyPI is used up, also when the release was wrong: new files never get it. Never move or reuse a tag.
