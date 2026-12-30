---
issue: 12
title: Install PaintPilot with uvx paintpilot app
status: built
approved: 2026-12-30, by waldo in the chat with Claude, who asked "Shall I approve spec 0012, so that PaintPilot goes on PyPI from the next release?": "yes, approve 0012"
depends: []
---

# 0012 Install PaintPilot with uvx paintpilot app

## 1. Why

PyPI is the public place where Python programs are published, free of charge; `uvx` looks there by itself. PaintPilot is not there, so a new user has to copy a command of more than 100
characters with an address in it, and again another one for each version. Afterwards the command is `uvx paintpilot app`.

## 2. Scope

**In:** the release workflow publishes each new release on PyPI too; a short text for the page there; the commands in the README.
**Out:** the versions up to 0.2.0; `PaintPilot.bat`, which keeps the address of its own release; an update message in the app; conda, Homebrew and others.

## 3. Safety

- Change or delete a file? No.
- Network or address? Not in the app. GitHub sends the package to PyPI at a release.
- New reach? No.
- Dependency? Not in the package. The workflow gets one more action, `pypa/gh-action-pypi-publish` (BSD-3-Clause), fixed at one commit.
- Stored format? No.
- **Secrets:** none. PyPI trusts this workflow of this repository ("trusted publishing"), so no password or token is stored. Only the job that publishes may ask for that proof.
- **It cannot be taken back:** a version on PyPI can be hidden, but its number can never be used again.

## 4. Verified

| Fact | Evidence |
|---|---|
| The name `paintpilot` is free | https://pypi.org/pypi/paintpilot/json gives 404, 2026-12-30 |
| A "pending publisher" makes the project at the first release. It does not reserve the name before that | https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/, read 2026-12-30 |
| It asks for the project name, owner, repository, the file name of the workflow, and optionally an environment | same page |
| The action is at v1.14.3, commit `7245906fb61fa33a13554f9d5fb856fe61758086` | GitHub API, 2026-12-30 |
| `uvx NAME` takes the newest version the first time and then keeps using that one; `uvx NAME@latest` looks for a newer one | https://docs.astral.sh/uv/concepts/tools/, read 2026-12-30 |
| The release is built, tried on three systems and only then published | `.github/workflows/release.yml` |
| The workflow checks that `README.md` and `PaintPilot.bat` hold the address of the release | same file; the README links to `PaintPilot.bat` with it |
| `README.md` is the text of the package now, and has a picture and many links that only work on GitHub | `pyproject.toml`, `README.md` |
| A test wants the command with the address in the README | `tests/test_tools.py`, line 65 |

## 5. Contract

**`.github/workflows/release.yml`.** A new job `pypi` between `try` and `publish`: `needs: try`, `ubuntu-latest`, 10 minutes, `environment: pypi`, `permissions: id-token: write` and nothing else. Steps: download the artefact `package`
as `publish` does; `mkdir pypi && cp got/dist/*.whl got/dist/*.tar.gz pypi/`; `pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086 # v1.14.3` with `packages-dir: pypi/`. `publish` gets `needs: pypi`. So the page on GitHub,
with the short command, only appears when the command works. When `publish` fails, *Re-run failed jobs* finishes the release.

**`docs/PYPI.md`**, the text on PyPI; `readme` in `pyproject.toml` points to it:

```
# PaintPilot

Paint 3D models for multicolour printing by saying what you want, inside a PrusaSlicer 3.0 project.

    uvx paintpilot app

Your browser opens with PaintPilot. It runs on your own computer: Windows, Linux, or a Mac with Apple silicon. The chat uses your own Claude Code.

This is a preview, as long as PrusaSlicer 3.0 is a beta.

- [How it works and how to install it](https://github.com/waldo1001/waldo.PaintPilot#readme)
- [Try it in your browser](https://waldo1001.github.io/waldo.PaintPilot/)
- [What is new](https://github.com/waldo1001/waldo.PaintPilot/blob/main/CHANGELOG.md)
```

**`README.md`.** `uvx paintpilot check`, `uvx paintpilot app`, and `claude mcp add --scope user paintpilot -- uvx paintpilot mcp` take the place of the three commands with an address. Under the command that starts it:
`For a newer version later: uvx paintpilot@latest app`, the command as code. The link to `PaintPilot.bat` stays, and so does the check on it in the workflow.

**When.** The commands only work after the first release on PyPI. So the pull request of this spec changes everything here except `README.md` and the test at line 65; those two change in the pull request of that first release.
The release skill gets that as a step, marked "only the first time after spec 0012", with a link to this section. That test then wants the link to `PaintPilot.bat` with the version of that file, and `uvx paintpilot app`, in the README.

**`.claude/skills/paintpilot-release/SKILL.md`.** Step 4, from that first release on: only the link to `PaintPilot.bat` and that file hold the version. Step 7: `UV_CACHE_DIR=<new folder> uvx paintpilot@X.Y.Z --help`. A new sentence at the end: a number that reached
PyPI is used up, also when the release was wrong.

**`docs/DECISIONS.md`.** Nothing to do: D18 came with the approval of this spec.

## 6. Acceptance criteria

1. Given a new release, when somebody types `uvx paintpilot app` on a computer that never saw PaintPilot, then it starts with that version.
2. Given a package that does not start on one of the three systems, then nothing is published, on PyPI and on GitHub.
3. Given PyPI refuses it, then there is no release on GitHub.
4. Given the page on PyPI, then every link on it works.
5. Given the repository and its settings, then there is no PyPI password or token.

## 7. Tests

In `tests/test_tools.py`:

- `test_the_release_goes_to_pypi_first`: in the text of the workflow, `pypi` needs `try`, `publish` needs `pypi`, `id-token: write` is there once, and the action has a commit of 40 characters.
- `test_the_text_on_pypi`: `readme` in `pyproject.toml` is `docs/PYPI.md`, and every link in it starts with `https://`.

**Named mutation:** `publish` needs `try` again: `test_the_release_goes_to_pypi_first` fails.

## 8. Smoke

`uv build`, and look at the metadata in the wheel: the text of `docs/PYPI.md` is the description. The job itself can only be tried with a real release; then step 7 of the release skill.

## 9. Decisions

- From the next release, and not only after PrusaSlicer 3.0 is final: waldo in the chat with Claude, 2026-12-30: "yes, approve 0012". See D18.

Proposed by Claude, approved with the spec:

- PyPI before GitHub in the workflow, so that the page never shows a command that does not work.
- PyPI and not npm: npm is for JavaScript, and PaintPilot is Python. A package there could only be a shell that fetches the Python one from somewhere else, and the user would need Node.js besides uv.
- No try on the test site of PyPI: that needs a second account.

**Untried:** the whole job, until the first release with it.

## 10. Left for the maintainer

1. An account on https://pypi.org, with two-step sign-in.
2. There, under *Your account*, *Publishing*, a pending publisher for GitHub: project `paintpilot`, owner `waldo1001`, repository `waldo.PaintPilot`, workflow `release.yml`, environment `pypi`.
3. In the GitHub repository, the environment `pypi`, for tags `v*` only. A session with his `gh` can do this after his yes.

## 11. Built

As written, with these notes.

- `README.md` and its test are unchanged, as section 5, "When" says. They are a step in the release skill, for the first release on PyPI.
- The spec missed a sentence of the README: for the newest code, put `git+https://...` "in the place of the address". The same step now
  gives it the whole command, `uvx --from git+https://github.com/waldo1001/waldo.PaintPilot paintpilot app`.
- The release skill also says what to do when `pypi` or `publish` fails.
- Section 10 is done by the maintainer (2026-12-30).
- Not tested: the `pypi` job, which is untried until the first release with it, and so trusted publishing, *Re-run failed jobs*,
  `uvx paintpilot app` from PyPI and the look of the page there.
