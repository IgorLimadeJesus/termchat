# Repository Guidelines

## Project Structure & Module Organization

`termchat.py` contains the terminal client, TLS relay server, and group protocol. `client_windows.py` is the preconfigured Windows entry point; `build_windows.ps1` packages it. `tests/test_termchat.py` covers identities, invitations, groups, messaging, authentication, and shutdown. `deploy/` holds the systemd unit and certificate renewal hook. `README.md` explains local use and VPS setup. Runtime identities and SQLite databases stay outside version control; see `.gitignore`.

## Build, Test, and Development Commands

Use Python 3.10 or newer; there are no external dependencies. Run `python termchat.py server` to start a local relay and `python termchat.py chat --insecure-local` to connect locally. Run `python -m unittest discover -s tests -v` for the test suite. For internet use, follow the TLS and VPS instructions in `README.md`.

## Coding Style & Naming Conventions

Use four spaces for Python indentation, `snake_case` for functions and variables, and `PascalCase` for classes. Keep protocol event names short and consistent (for example, `invite`, `connected`, `message`). Prefer Python's standard library unless a dependency has a clear benefit. No formatter or linter is configured yet.

## Testing Guidelines

Tests use `unittest` and `test_*.py` filenames. Add a focused test for each protocol change or bug fix. Run `python -m unittest discover -s tests -v` before submitting changes. No coverage threshold is configured; include manual verification steps for terminal or VPS behavior that automated tests do not cover.

## Commit & Pull Request Guidelines

There is no established commit history yet. Use short, imperative subjects (for example, `Add invitation timeout`). Pull requests should explain the behavior changed, list tests run, and link relevant issues. Include terminal output for changes to user-facing prompts.

## Security & Configuration

Never commit `identity.json`, SQLite databases, TLS private keys, or passwords. Keep TLS enabled for connections outside localhost. Treat protocol input as untrusted and enforce size limits on messages and packets.
