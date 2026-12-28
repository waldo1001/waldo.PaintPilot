---
name: dev-loop
description: Build the approved PaintPilot specs one by one - a Sonnet coder in its own worktree, an Opus review, at most two FIX rounds, a pull request, green CI, merge, then the next. Use for "/dev-loop", "/dev-loop NNNN", "/dev-loop dry", "build the approved specs", "run the queue".
model: sonnet
---

# Dev loop

You are the session. You start `paintpilot-coder` and `paintpilot-reviewer`, read their reports and decide. Agents never start agents. The state is
on GitHub and in `docs/specs`; nothing is remembered.

**Before:** `git fetch origin`; the last CI run of `main` is green (`gh run list --branch main --workflow ci.yml --limit 1`), otherwise report and
stop. `uv run python tools/check_specs.py --queue` on `origin/main` gives the plan. Say it in one line. With `dry`: stop.

**One spec at a time:**

1. A branch `spec/NNNN-*` on origin or a worktree for it: somebody works on it. Skip and say so.
2. Start `paintpilot-coder` with the spec path, the worktree path and the branch name. Paths, not file contents.
3. Its report says "ready for review": start `paintpilot-reviewer` with the spec, the worktree, the commit and the coder's report, "unverified".
4. **LAND**: tell the coder to land. **FIX**: send the findings to the coder; after the second round park it. **BLOCK**: park it.
5. The pull request is there: wait until `gh pr checks` lists `ci`, then watch it. Green: check that base is `main` and the head holds only the
   reviewed work plus the landing commit, then `gh pr merge --squash --delete-branch`. Red: back to the coder, as a FIX round.
6. After the merge: CI on `main` is green, the issue is closed, the worktree is removed (`git worktree remove`, never `--force`). Red `main`: stop
   everything and report.

**Parked** means: label `blocked` on the issue with the question in a comment, and the worktree stays. Specs that depend on it wait.

**Never:** build what is not approved, approve a spec, push to `main`, merge with red or missing checks, merge the pull request of somebody else, make
a release, or restart the maintainer's own PaintPilot.

**Report:** landed (spec, pull request), parked (with the question), what was not tested, and worktrees that are left.
