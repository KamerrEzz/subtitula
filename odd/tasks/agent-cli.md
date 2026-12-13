# Agent-first CLI (`subtitula-cli`) and Linux support

## Objective
Let AI agents drive Subtitula without the GUI: a headless CLI with JSON on stdout, NDJSON
progress on stderr, stable exit codes, a self-describing agent skill, and a working install on
Linux (`uv tool install` / pipx) besides the Windows installer.

## Why
The user wants their agent to transcribe videos and meetings and then work with the transcripts.
The GUI is human-only; the frozen `Subtitula.exe` is windowed (`console=False`) so it cannot write
to stdout, and `main.py` imports tkinter at module level.

## Decisions
- New package `whisper_studio/cli/` reusing `JobQueue`, `WhisperEngine`, `YtDlpDownloader`; never
  imports tkinter. Entry points: `subtitula-cli` script, `python -m whisper_studio.cli`, and a
  second console EXE `subtitula-cli.exe` in the same PyInstaller bundle.
- Output contract: one JSON document on stdout per command (`ok`, `command`, payload, `error`);
  anything third-party prints is diverted to stderr. `--progress` streams NDJSON events to stderr.
- Exit codes: 0 ok, 1 some job failed, 2 usage/input error, 130 interrupted.
- Commands: `transcribe`, `probe`, `list`, `show`, `models` (+ `--download`), `doctor`, `skill`
  (print / `--install DIR`), `version`.
- Settings: reads the app's `settings.json` as defaults, never writes it; flags override.
- Status tokens in English (`completed`, `skipped`, `error`, `cancelled`); user error messages
  stay as the app produces them.
- Data dirs: env overrides `SUBTITULA_DATA_DIR` / `SUBTITULA_OUTPUT_DIR`; a package install
  outside the repo uses per-user dirs (Windows `%LOCALAPPDATA%`, Linux `$XDG_DATA_HOME`/
  `~/.local/share`, macOS `~/Library/Application Support`). Repo checkout keeps `data/` and
  `outputs/`.
- No PATH editing in the installer (NSIS 1024-char string limit truncates PATH); `skill --install`
  writes the absolute executable path into the skill instead.
- Version 0.3.0 (new feature, backwards compatible).

## Tasks
- [x] T1 Per-user data/output dirs for package installs + env overrides; `[build-system]` and `subtitula-cli` script entry.
- [x] T2 CLI core: parser, output contract, `transcribe` (files, folders, YouTube videos/playlists) and `probe`.
- [x] T3 Library and environment commands: `list`, `show`, `models`, `doctor`, `version`.
- [x] T4 Agent skill: `skill` prints SKILL.md with the resolved executable; `--install DIR` writes it.
- [x] T5 Packaging and docs: `subtitula-cli.exe` console target, README CLI + Linux sections.
- [x] T6 Bump to 0.3.0, build installer, tag `v0.3.0`.

## Constraints
- TDD strict (RED → GREEN → REFACTOR), source: user global config, runner `uv run pytest`.
- Route: T1–T5 delegated direct (one writer, 2+ non-trivial files); T6 inline.
- RDD: off (global) — ordinary checks only.
- Delivery: work-unit commits on `feat/agent-cli`; push/release are the user's decision.

## Evidence
- T1: RED 6 failed (new paths tests), GREEN full suite 266 passed (baseline 259), commit 7ace35a.
- T2: RED collection error (no whisper_studio.cli.context), GREEN 26 CLI tests; full suite 292 passed, commit 6fe76c0.
- T3: RED 13 errors (CliContext lacked diagnostics/model_downloader, commands missing), GREEN 13 library tests; full suite 305 passed, commit 119e5cd.
- T4: RED collection error (no whisper_studio.cli.skill), GREEN 6 skill tests; full suite 311 passed, commit 7c60e4c.
- T5: RED test_root_entry_script_runs_the_cli (exit 2, script missing), GREEN; spec parses (ast), not built. installer.nsi unchanged: `File /r` copies the whole dist folder, so subtitula-cli.exe ships with no NSIS change.
- T5 commit: c4b7c2f.
- Review fixes: worker-liveness in drain, forced exit after a stuck interrupt, backslashreplace on std streams, command name in usage errors, NDJSON-only stderr under --progress (log events), env path expanduser and migration skip, skill payload docs, `list --limit` validation, README Linux GPU note; full suite 322 passed.
- T6: version 0.3.0 (`4cf142e`); `packaging/build.ps1` with tests: 322 passed, `dist/Subtitula-Setup-0.3.0.exe`
  (570 MB, SHA-256 `5613b2221ac8ca9056d1b9a0a9ac3c79a8647f4e50130d40fb99bfba2400f613`).
- Frozen `subtitula-cli.exe`: `version`, `models` (uses `%LOCALAPPDATA%\Subtitula`), real `transcribe`
  (tiny/cpu, NDJSON progress on stderr, exit 0), `probe` of a public YouTube video (deno resolved), `skill --raw`.
- Not run for real: Linux install, YouTube download+transcribe end-to-end, `models --download`.

## Next step
Push `feat/agent-cli` + tag `v0.3.0` and publish the GitHub release with the installer (user decision).
