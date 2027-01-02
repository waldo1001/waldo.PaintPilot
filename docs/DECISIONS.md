# Decisions

Choices that hold until the maintainer changes them. A new one gets the next number and the date. A changed one stays, with a pointer.

| Nr | Decision | Why |
|---|---|---|
| D1 | PaintPilot reads and writes PrusaSlicer 3.0 projects itself. It does not need a running PrusaSlicer to paint | The beta changes; its own server is limited |
| D2 | PrusaSlicer is only started as a separate program: to make a project, to look up mixes and to slice | It is AGPL, this is MIT |
| D3 | It is a page in the browser, served on 127.0.0.1 by a Python package. No Mac or Windows app, no hosted website. **One exception: D17** | One version for every system. Hosting means paying for everyone, and uploading paid models |
| D4 | The chat runs the user's own Claude Code. No API keys. Other AI programs can use the same tools over MCP | Nobody's keys pass through this project |
| D5 | Parts of the shape come first: every tool paints up to an edge of the model. Brush and lasso are for what has no edge | Paint that follows one view is wrong from the other sides |
| D6 | After a message the app repairs what was certainly missed, and shows what is doubtful | Silent guesses look like mistakes |
| D7 | Streaks only when asked. They follow the relief, and clean-up tools leave them alone | They are on purpose |
| D8 | An STL never changes. Its paint goes to `<name>-painted.3mf` beside it | An STL has no place for colours |
| D9 | The user chooses the printer for a new project; the last choice is filled in | Not everybody has the same printer |
| D10 | Only PrusaSlicer 3.0 for now, no other slicers. **Dropped 2026-12-29, see D16** | One slicer that works well first |
| D11 | Licence MIT. Public on GitHub (2026-12-29) | Simple, and it fits the libraries |
| D12 | Behaviour changes need an approved spec. The number of a spec is the number of its issue | No second numbering to keep in step |
| D13 | Agents of the maintainer may merge an approved spec or a fix after a LAND verdict and green CI. Pull requests by others wait for the maintainer (2026-12-29) | Work goes on while he is away |
| D14 | Releases are GitHub releases, marked as preview until PrusaSlicer 3.0 is final. PyPI later. **PyPI: see D18** | It needs an account of the maintainer |
| D15 | CI runs on GitHub's machines only, never on a runner of the maintainer | In a public repository anybody can send code to CI |
| D16 | PaintPilot may also support Bambu Studio and OrcaSlicer (2026-12-29, waldo in the chat with Claude: "yes, drop D10"). Replaces D10 | Far more people print in colour with those, and they store paint nearly the same way |
| D17 | The demo is a static page on GitHub Pages with a recording: no AI, no upload, no counting (2026-12-29, waldo in the chat with Claude: "yes, approve all three"). The one exception to D3 | People see it work before they install anything, and neither reason of D3 applies |
| D18 | From the first release after 0.2.0, releases go to PyPI too, by trusted publishing, without a stored password (2026-12-30, waldo in the chat with Claude: "yes, approve 0012"). Changes the last part of D14 | `uvx paintpilot app` is all a new user has to type |
| D19 | Large surfaces get a plain filament; colour mixes are for details only. PaintPilot warns about a large mixed area, it does not refuse or swap by itself (2026-12-31, waldo in the chat with Claude: "yes, approve 0060") | A mix prints as alternating layers, which show as stripes |
| D20 | PaintPilot may use a colour change during the print to get more solid colours than toolheads. It proposes one and never adds it by itself (2026-12-31, waldo in the chat with Claude: "yes, approve 0063") | Each change is a stop at which somebody has to be at the printer |
| D21 | A bar for a check that finds flaws says on how many learning cases it was measured, and of what kind. A spec measured on fewer than three says so in its section 9. A case holds the shape of a model and stays on the computer of whoever made it: never in the repository, a test, an issue or CI (2027-01-01, waldo in the chat with Claude: "yes, approve 0093") | Every number of 0085 to 0088 comes from one model, and most good models are paid |
| D22 | PaintPilot also reads, writes and makes PrusaSlicer 2.x projects, for the stable 2.9: colour changes between toolheads only, no colour mixes. A project stays the kind it is. Adds to D1 and D2, which hold for 2.9 too (2027-01-01, waldo in the chat with Claude: "yes, write the design and implement it") | 3.0 is a beta, and most people print with the stable version |
