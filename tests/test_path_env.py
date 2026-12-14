import shutil
import subprocess
import sys
import uuid
import winreg
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "packaging" / "path_env.ps1"
NSI = ROOT / "packaging" / "installer.nsi"
POWERSHELL = shutil.which("powershell.exe") if sys.platform == "win32" else None

pytestmark_ps = pytest.mark.skipif(
    POWERSHELL is None, reason="needs Windows PowerShell"
)


@pytest.fixture
def scratch_key():
    sub = rf"Software\SubtitulaPathEnvTest-{uuid.uuid4().hex}"
    winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub).Close()
    yield sub
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)


def seed(sub, value, kind=winreg.REG_EXPAND_SZ):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "Path", 0, kind, value)


def read(sub):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
        try:
            return winreg.QueryValueEx(k, "Path")
        except FileNotFoundError:
            return None


def run(sub, action, directory):
    return subprocess.run(
        [
            POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(SCRIPT), "-Action", action, "-Dir", directory,
            "-KeyPath", f"HKCU:\\{sub}",
        ],
        capture_output=True, text=True,
    )


BASE = r"%SystemRoot%\system32;C:\Tools"
APP = r"C:\Program Files\Subtitula"


@pytestmark_ps
def test_add_appends_once_and_keeps_expand_kind(scratch_key):
    seed(scratch_key, BASE)
    assert run(scratch_key, "Add", APP).returncode == 0
    value, kind = read(scratch_key)
    assert value == f"{BASE};{APP}"
    assert kind == winreg.REG_EXPAND_SZ


@pytestmark_ps
def test_add_is_idempotent(scratch_key):
    seed(scratch_key, BASE)
    run(scratch_key, "Add", APP)
    run(scratch_key, "Add", APP)
    assert read(scratch_key)[0] == f"{BASE};{APP}"


@pytestmark_ps
def test_add_treats_case_and_trailing_backslash_as_same(scratch_key):
    seed(scratch_key, BASE + ";" + APP.upper() + "\\")
    assert run(scratch_key, "Add", APP).returncode == 0
    assert read(scratch_key)[0] == BASE + ";" + APP.upper() + "\\"


@pytestmark_ps
def test_add_does_not_create_empty_entries(scratch_key):
    seed(scratch_key, BASE + ";")
    run(scratch_key, "Add", APP)
    assert read(scratch_key)[0] == f"{BASE};{APP}"


@pytestmark_ps
def test_add_creates_value_when_missing(scratch_key):
    assert run(scratch_key, "Add", APP).returncode == 0
    value, kind = read(scratch_key)
    assert value == APP
    assert kind == winreg.REG_EXPAND_SZ


@pytestmark_ps
def test_remove_deletes_all_matches_and_keeps_order(scratch_key):
    seed(scratch_key, rf"%SystemRoot%\system32;{APP};C:\Tools;{APP.lower()}\;C:\Last")
    assert run(scratch_key, "Remove", APP).returncode == 0
    value, kind = read(scratch_key)
    assert value == r"%SystemRoot%\system32;C:\Tools;C:\Last"
    assert kind == winreg.REG_EXPAND_SZ


@pytestmark_ps
def test_remove_without_entry_changes_nothing(scratch_key):
    seed(scratch_key, BASE)
    assert run(scratch_key, "Remove", APP).returncode == 0
    assert read(scratch_key)[0] == BASE


@pytestmark_ps
def test_variables_are_not_expanded(scratch_key):
    seed(scratch_key, BASE)
    run(scratch_key, "Add", APP)
    assert "%SystemRoot%" in read(scratch_key)[0]


def test_installer_removes_cli_exe_and_uses_path_script():
    text = NSI.read_text(encoding="utf-8")
    uninstall = text[text.index('Section "Uninstall"'):]
    assert "subtitula-cli.exe" in text
    assert "CLI_EXE" in uninstall
    assert "path_env.ps1" in text
    assert "RunPathEnv \"\" Remove" in uninstall
