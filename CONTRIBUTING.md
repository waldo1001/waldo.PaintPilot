# Contributing

Thanks for wanting to help. One person maintains this, so review time is the bottleneck. These rules keep that manageable.

**Very welcome:** bug reports, and photos of what you printed. Tell which system, which printer and which PrusaSlicer version you use.
Only share pictures of a paid model when its maker allows it, and never attach the model itself.

**Bug fixes:** a pull request with a test that fails without the fix. For something bigger than a few lines, open an issue first.

**New features** start as an issue. After the choices are made, they are written down in a spec in [docs/specs](docs/specs/README.md), and
only then built. A feature pull request without an approved spec is closed; the idea stays open as an issue.

**Agents** are fine. You are responsible for what yours sends. Point it at [AGENTS.md](AGENTS.md), which has the rules and the checks.

- Fork, branch from `main`, one change per pull request, at most three open at a time.
- The title starts with `fix:`, `docs:`, `test:`, `ci:`, `chore:` or `spec NNNN:`.
- Run the checks in [AGENTS.md](AGENTS.md#checks) first. CI runs them on macOS, Windows and Linux.
- Your contribution is under the [MIT licence](LICENSE) of this project.
