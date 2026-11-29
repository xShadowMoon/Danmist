# Contributing to Danmist

Thank you for your interest in contributing to **Danmist**!

## Commit Convention (Conventional Commits)

All commits MUST follow [Conventional Commits](https://www.conventionalcommits.org/) in **English** so commit history and changelogs remain clean and machine-readable:

```text
<type>(<scope>): <short imperative summary>
```

Allowed types:
- `feat`: new user-facing feature (e.g. `feat(jukebox): add vote-to-skip and blacklist rules`)
- `fix`: bug fix (e.g. `fix(webview): use python.exe for IPC pipes on Windows`)
- `refactor`: code restructure without changing external behavior (e.g. `refactor(layout): adopt src/danmist layout`)
- `docs`: documentation-only changes (e.g. `docs(readme): split bilingual READMEs`)
- `test`: adding or updating tests
- `build`: build scripts, packaging, dependencies
- `ci`: GitHub Actions workflows
- `chore`: routine maintenance

## Project Structure (`src/` layout)

```text
Danmist/
├── src/danmist/          # Core Python backend & desktop window modules
├── static/               # Frontend dashboard, OBS overlays, fonts, icons
├── third_party/blivedm/  # Vendored blivedm client (MIT)
├── scripts/              # Windows packaging, installer, C launcher
├── tests/                # Offline unit tests & UI checks
├── docs/                 # Layered documentation (zh/ and en/)
├── server.py             # Thin CLI/module entrypoint -> src/danmist/server.py
└── desktop.py            # Thin desktop entrypoint -> src/danmist/desktop.py
```

## Documentation Language Policy

- Keep Chinese and English documentation in **separate files** (`README.md` vs `README.en.md`, `docs/zh/` vs `docs/en/`).
- Keep root `README.md` / `README.en.md` concise and user-focused (out-of-the-box usage); place advanced configuration, build instructions, and developer internals inside `docs/`.

## Before Opening a Pull Request

1. Run the offline unit test suite:
   ```sh
   python -m unittest discover -s tests
   ```
2. Verify frontend JS syntax (if you modified `static/app/*.js`):
   ```sh
   node --check static/app/*.js
   ```
3. Ensure `tests/test_frontend_globals.py` passes (scripts under `static/app/` share one global scope).
4. Keep `requirements.txt` minimal — avoid adding heavy third-party dependencies unless strictly necessary.
