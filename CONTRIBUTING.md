# Contributing

Thanks for helping improve Audible Renamer!

## Development setup

Requires Python 3.11+.

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -e ".[dev]"
```

On macOS/Linux use `source .venv/bin/activate` instead.

## Running the app and tests

```powershell
audible-renamer        # start the desktop app
python -m pytest       # run the test suite
```

The Qt tests run headless offscreen; no display is required.

## Project layout

See the *Project layout* section of the [README](README.md). The rule of thumb:

- core logic (scanning, matching, templates, planning, execution) lives in
  top-level modules and must stay GUI-free and testable,
- everything UI-specific lives in `audible_renamer/gui/`,
- tests for core logic go in `tests/`.

## Pull requests

- Keep changes focused and describe **what** and **why**.
- Add tests for behaviour changes.
- Run `python -m pytest` before pushing.
- Never commit credentials. `auth.json`, `settings.json` (API keys), journals,
  caches and `.env` files are gitignored - keep it that way.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/) (`feat: …`,
`fix: …`, `docs: …`) are appreciated but not enforced.

## Reporting bugs and security issues

- Bugs and feature ideas: open a GitHub issue (templates are provided).
- Security problems: follow [SECURITY.md](SECURITY.md) - please do not open a
  public issue for those.
