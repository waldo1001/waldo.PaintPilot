---
issue: 33
title: Backers unlock their edition with a code
status: draft
approved:
depends: [29]
---

# 0033 Backers unlock their edition with a code

**Advice of the writer: do not build this yet.** It only makes sense after a yes from MakerWorld, and after the choice between private and public.

## 1. Why

Backers of a crowdfunding campaign pay for access. Other tools on MakerWorld give every backer a code. PaintPilot runs on the user's own computer without a server, so the code has to
work offline.

## 2. Scope

**In:** a code that PaintPilot checks by itself, a window to enter it, one paid function behind it, and a script for the maintainer that makes codes.
**Out:** a server, accounts, payments, a limit on the number of computers, taking a code back, and protection against somebody who changes the program.

## 3. Safety

- Change or delete a file? No. Models and projects open and save without a code, always.
- Network or address? No. Nothing is reported.
- New reach? No.
- Dependency? `cryptography` (Apache 2.0 or BSD) becomes a direct one. It is installed already, through `mcp` and `pyjwt`.
- Stored format? A new file `access.json` in the data folder.
- **Secret:** the private key is never in the repository, in CI or in a log.

## 4. Verified

| Fact | Evidence |
|---|---|
| Campaigns that sell access to a program with a code exist: Brick Maker and SnapFrames | their pages on makerworld.com, read 2026-12-29 |
| In both, the code is in the campaign's *Updates* | same pages. Whether all backers share one code there was not checked |
| The written rules of MakerWorld allow only 3D model files with their profiles and licences | makerworld.com/en/crowdfunding-prohibited-campaigns, read 2026-12-29 |
| PaintPilot is public under MIT. Whoever has v0.1.1 may use, change and share it for ever | `LICENSE`, D11 |
| It is Python source on the user's computer: a check can be taken out in a minute | the package itself |
| `cryptography` 51.0.1 is in `uv.lock` and has Ed25519 | `uv.lock`; imported in the project's environment |

## 5. Contract

**New `access.py`.**

- A code is `PP1-` plus base32 without padding, in groups of 5 with `-`, of a payload and its Ed25519 signature. Payload: 1 byte kind (1 personal, 2 commercial), 4 bytes number. Lower case, spaces and
  missing dashes are accepted.
- `check(code: str) -> dict`: `{"kind": "personal" | "commercial", "number": int}`, or `PaintError("This code is not right. Copy it once more from the campaign page.")`.
- `keep(code)`, `mine() -> dict | None`. A damaged `access.json` counts as no code.
- `need(what: str)`: without a code `PaintError("{what} is part of the backer edition. Enter your code under By hand, colours.")`.
- `PUBLIC_KEY`: a constant.

**Behind it:** only `export_bambu` (spec 0029). All that is free today stays free.

**`tools/make_codes.py`**, for the maintainer: `--key FILE --kind personal --from 1 --count 500` writes a CSV. `--new-key FILE` makes a key with mode 0600 and refuses to write over a file or inside the repository.

**Page.** Under *By hand, colours*: `Backer code [........] Unlock`, then `Unlocked: personal use, number 123. Thank you!` The export button is always visible; without a code it opens
this field.

## 6. Acceptance criteria

1. Given a right code, without internet, then the export works, also after a restart.
2. Given one wrong character, then the text of `check`, and nothing is kept.
3. Given no code, then all that v0.1.1 could do still works.
4. Given a new version, then an old code still works.

## 7. Tests

In `tests/test_access.py`, with a key made in the test:

- `test_code_there_and_back`: both kinds, lower case, spaces, no dashes.
- `test_every_changed_character_is_refused`.
- `test_signed_by_somebody_else`.
- `test_only_the_export_is_closed`: opening, painting, saving and the chat without a code.
- `test_damaged_file`.
- `test_no_key_in_the_repository`: the tool refuses a path inside it.

**Named mutation:** `check` skips the signature: `test_signed_by_somebody_else` fails.

## 8. Smoke

Make a key and three codes in a temporary folder, unlock with one, restart, export.

## 9. Decisions

None yet.

**Open, for the maintainer. The first two decide whether this spec lives:**

1. **What do backers pay for?** (a) Access with a code, this spec. (b) Recommended: PaintPilot stays free and open, and backers pay for the *making* of Bambu support, and get early
   versions, painted model packs or their name in the README. Then this spec is dropped, and nobody can get around anything.
2. **Private or public?** With (a) the paid part cannot be in the public MIT repository. It needs a private one and another licence, which changes D11, and D15 and the download of
   `PaintPilot.bat` with it.
3. One code for all backers (simple, will be shared) or one each (needs a way to hand them out)?
4. Is the Bambu export the right thing to close? It is what that audience comes for.

## 10. Left for the maintainer

- Ask MakerWorld whether a program is allowed as a reward, before anything is built.
- Tax and VAT on the income, with an accountant.
- Keep the private key safe, with a copy. When it is lost, no new codes can be made; when it leaks, anybody can make them.

## 11. Built
