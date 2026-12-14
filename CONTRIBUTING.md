# Contributing to Windcros

Thanks for helping build a friendlier open-source browser.

## Setup

```bash
python -m pip install -r requirements-dev.txt
python src/main.py
python -m pytest tests -q
```

Python 3.11+ is supported (3.12 in CI). All application code lives in `src/windcros/`; keep new behaviour in the appropriate module (UI chrome in `main_window.py`, internal pages in `pages.py`/`internal.py`, storage in `database.py`/`settings.py`).

## Guidelines

- No placeholder buttons or fake functionality — every control must work or not ship.
- Test UI changes with `python build/smoke_test.py` (add `QT_QPA_PLATFORM=offscreen` for headless runs) and include a screenshot in the PR when visuals change.
- Packaging changes (`windcros.spec`, `build/`) must keep Windows, Linux and macOS builds green — CI runs a packaging smoke build per platform on every PR.
- Releases are automatic: merging to `main` publishes a uniquely tagged GitHub Release. Bump `VERSION` and `src/windcros/__init__.py` together for a version change.

## Reporting bugs

Use the issue templates; include your OS, Windcros version (from `windcros://settings`), steps to reproduce, and — for page problems — the URL and any error page text.
