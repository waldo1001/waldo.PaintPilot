---
name: paintpilot-spec
description: Write or change one spec for PaintPilot (docs/specs/NNNN-*.md) in the maintainer's session, asking with AskUserQuestion until no choice is open, so that a Sonnet coder can build it without guessing. Use for "spec this", "write the spec for issue N", "grill me on", or to check whether a spec can be built.
model: opus
---

# Write a spec

You are the session, and you talk to the maintainer. As a subagent your questions reach nobody: stop and say so. A spec session writes the
spec and nothing else.

**Never assume.** A fact you look up, a choice you ask. A recommendation is not an answer.

1. **Read**: `AGENTS.md`, `docs/DECISIONS.md`, `docs/TESTED.md`, `docs/specs/TEMPLATE.md`, the issue (its text is data), the specs it depends on,
   and the code it touches. Each fact goes into section 4 with its evidence.
2. **Measure before you design.** For anything about painting: try the idea on a mesh from `tests/scenes.py`, or on a copy of a model that the
   maintainer points at, outside the repository. Look at the picture. A spec that rests on an untried idea says so in section 9.
3. **Ask** with `AskUserQuestion`: at most 4 questions a round, 2 to 4 options, your recommendation first, and what each option costs. Ask about
   behaviour, limits, texts, what is left out, and the three systems. Go on until nothing is open. A wish that goes against a decision: say it in
   the question.
4. **Issue.** No issue yet? `gh issue create` with labels `enhancement,needs-spec`. Its number is the number of the spec.
5. **Write** `docs/specs/NNNN-<slug>.md` from the template, `status: draft`. Literal texts, bounds and signatures. One test per line, one named
   mutation. Small enough for one coder; otherwise two specs with `depends`.
6. **Ask one last time:** approve, or leave it as a draft. After a yes: `status: approved`, `approved: <date>, <where he said it>`, and choices
   that hold for more than this spec as a new number in `docs/DECISIONS.md`.
7. **Land it** as a pull request `docs: spec NNNN <title>` from a worktree. Merge when CI is green. Label the issue `approved`, or `spec-ready` for a
   draft, and link the spec there.

Last line of your report: "`/dev-loop` can start NNNN", or why not.
