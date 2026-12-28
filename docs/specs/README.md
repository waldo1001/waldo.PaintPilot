# Specs

One file per change of behaviour: `NNNN-<slug>.md`, NNNN is the number of its issue. [TEMPLATE.md](TEMPLATE.md) has the sections.

| Status | Means | Who sets it |
|---|---|---|
| `draft` | choices may be open; not to be built | the writer |
| `approved` | ready to build; `approved:` says when and where the maintainer said yes | the maintainer, or an agent right after his yes |
| `built` | on `main`; section 11 is filled in | the coder, in the same pull request as the code |
| `dropped` | not going to happen; the reason is in section 9 | the maintainer |

What is being worked on is in the issues and pull requests, not here. `uv run python tools/check_specs.py --queue` lists what can be built now.
