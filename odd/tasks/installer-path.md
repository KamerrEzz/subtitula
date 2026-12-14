# installer-path

Objective: the Windows installer offers a checkbox (on by default) that adds the install dir to the machine PATH so `subtitula-cli` works from any terminal; uninstall removes the entry and fixes the leftover `subtitula-cli.exe`. Version 0.3.1.

## Constraints
- TDD: strict, runner `uv run pytest` (source: project config).
- Route: delegated direct (single writer).
- PATH edits must keep REG_EXPAND_SZ and unexpanded `%VARS%`; tests only touch an HKCU scratch key.
- No build, tag or push.

## Tasks
- [x] T1 `packaging/path_env.ps1` Add/Remove with tests (`tests/test_path_env.py`)
- [x] T2 `installer.nsi`: SecPath section, remove when unselected, broadcast, uninstall Remove
- [x] T3 Fix uninstall leaving `subtitula-cli.exe` (static test)
- [x] T4 README and skill wording
- [x] T5 Bump 0.3.1 + `uv lock`

## Evidence
- 8f79c3d feat, 1aa572b fix; pytest 331 passed (baseline 322 + 9 new); RED observed first (8 failed, 1 passed).
