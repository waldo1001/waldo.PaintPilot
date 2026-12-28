---
issue: NNNN
title: <what changes, in the user's words>
status: draft
approved:
depends: []
---

# NNNN <title>

> Copy to `docs/specs/NNNN-<slug>.md`; NNNN is the issue number, four digits. The bar: a coder with only this spec, `AGENTS.md` and
> `docs/DECISIONS.md` builds it test first, without making one choice. Delete this note.

## 1. Why

Two to four sentences: the problem, for whom, and what is better afterwards.

## 2. Scope

**In:** exactly what this does. **Out:** the things next to it that it does not do.

## 3. Safety

Answer each; "no" needs no explanation, "yes" names the decision or the maintainer's answer that allows it.

- Can it change or delete a file of the user, other than what he asked to save?
- Does it add a network call, or listen on another address than 127.0.0.1?
- Does it let a web page or the AI reach files or programs that it could not reach before?
- Does it add a dependency? Its licence:
- Does it change a stored format (memory, library, project file)? How does the old one load?

## 4. Verified

Every fact this builds on, with file and line or the command that proved it. Nothing from memory.

| Fact | Evidence |
|---|---|

## 5. Contract

Files and signatures, tool names and their descriptions, API fields, literal texts, bounds, defaults, errors. Per system (macOS, Windows,
Linux) where it differs.

## 6. Acceptance criteria

Numbered, Given / When / Then, observable.

## 7. Tests

One line each: file, name, setup, call, assertion. Temporary folders and made-up meshes only; no PrusaSlicer unless marked `slicer`.

**Named mutation:** one change to the implementation that makes a named test fail.

## 8. Smoke

What to run and see after Green, beyond `tools/smoke.py`. For painting: which picture to look at, and what is right.

## 9. Decisions

Every choice, with who made it and when.

## 10. Left for the maintainer

What only he can do, such as looking at a real print. "None" is an answer.

## 11. Built

Filled in when it lands: deviations, measured results, what was not tested.
