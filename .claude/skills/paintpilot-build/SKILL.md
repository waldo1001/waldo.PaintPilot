---
name: paintpilot-build
description: Build one approved PaintPilot spec, or fix one bug, test first - Red, Green, the named mutation, smoke, a picture when paint changes - on a branch in its own worktree, then stop for review. Use for "build spec NNNN", "implement NNNN", "fix issue N". The agent paintpilot-coder follows it.
---

# Build one spec, or fix one bug

The spec is the contract. Where it is unclear or wrong you stop; you never guess.

## Start

Read `AGENTS.md`, `docs/DECISIONS.md`, your spec, and the code it names. Check section 4 of the spec against the code you have. Then:

```
git fetch origin
git worktree add -b spec/NNNN-<slug> ../waldo.PaintPilot-wt/spec-NNNN origin/main      # or fix/<slug>
cd ../waldo.PaintPilot-wt/spec-NNNN && uv sync
```

The spec must be `status: approved` on `origin/main`. **Fix lane:** a bug needs no spec when it restores what the docs or a spec promise, changes no
text or behaviour elsewhere, and starts with a failing test.

## Red, Green, Mutate

1. **Red:** the tests of section 7 first. Run them; they fail for the reason you expect, not on a typing mistake. Keep the lines.
2. **Green:** the smallest change that passes them. Only the files the spec names. Then `uv run ruff check .`,
   `uv run pytest -m "not slicer"`, `uv run python tools/check_text.py`, `uv run python tools/check_specs.py`.
3. **Mutate:** apply the named mutation, see the named test fail, restore, everything green. For a fix: undo the fix, see the test fail.
4. **Smoke:** `uv run python tools/smoke.py` and section 8. A change of the page: open it in a browser on another port with `PAINTPILOT_DATA` on a
   temporary folder, use it, and look at a screenshot. A change of the paint: look at pictures from two sides.

Code for all systems: paths with `pathlib` or `os.path`, text files with `encoding="utf-8"`, no shell, programs by their full path.

## Stop and report instead of choosing

A choice that the spec and the decisions do not cover; a fact in the spec that is wrong; a new dependency; a file outside the spec that needs more
than a line; anything of section 3 that the spec does not allow. Commit what you have, push the branch, and report the question with options.

## Finish

1. Update the docs: `README.md`, `CHANGELOG.md` under Unreleased (for users), `docs/TESTED.md` when something was measured.
2. Commit, push the branch, and **stop for review**. Report: branch, commit, the Red lines, the mutation and what it broke, the test totals,
   what you looked at, what was not tested.
3. After FIX: repair, push, stop again.
4. After LAND: fill in section 11 of the spec, `status: built`. `git fetch && git rebase origin/main`, the checks once more, push
   (`--force-with-lease`, your own branch only). `gh pr create --base main` with the title of `AGENTS.md` and "Closes #N". Stop; the session merges.
