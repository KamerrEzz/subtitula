# PyInstaller spec: onedir with a windowed GUI exe and a console CLI exe sharing one _internal folder. Run from the repo root (see packaging/build.ps1).
import importlib.util
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent

datas, binaries, hiddenimports = [], [], []

# The CLI never shows a window, so it skips the GUI toolkits and their data files.
GUI_ONLY_PACKAGES = ("customtkinter", "tkinterdnd2")
cli_datas, cli_binaries, cli_hiddenimports = [], [], []

for package in (
    "customtkinter",
    "tkinterdnd2",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "yt_dlp",
    "yt_dlp_ejs",
    "certifi",
    "av",
):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden
    if package not in GUI_ONLY_PACKAGES:
        cli_datas += pkg_datas
        cli_binaries += pkg_binaries
        cli_hiddenimports += pkg_hidden

# ctranslate2 only needs cuBLAS (+cuBLASLt); nvblas and nvrtc are never loaded, so they are left out.
cublas_bin = Path(importlib.util.find_spec("nvidia.cublas").submodule_search_locations[0]) / "bin"
for dll in ("cublas64_12.dll", "cublasLt64_12.dll"):
    binaries.append((str(cublas_bin / dll), "nvidia/cublas/bin"))
    cli_binaries.append((str(cublas_bin / dll), "nvidia/cublas/bin"))

# yt-dlp runs deno as a subprocess to solve YouTube JS challenges, so it ships as data, not as a binary.
deno = (str(ROOT / ".venv" / "Scripts" / "deno.exe"), "bin")
datas.append(deno)
cli_datas.append(deno)

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "_pytest", "IPython", "tkinter.test", "test", "unittest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Subtitula",
    console=False,
    icon=str(ROOT / "packaging" / "app.ico"),
    upx=False,
)

cli_a = Analysis(
    [str(ROOT / "subtitula_cli.py")],
    pathex=[str(ROOT)],
    binaries=cli_binaries,
    datas=cli_datas,
    hiddenimports=cli_hiddenimports,
    excludes=[
        "pytest", "_pytest", "IPython", "tkinter", "customtkinter", "tkinterdnd2", "PIL.ImageTk", "test", "unittest",
    ],
    noarchive=False,
)
cli_pyz = PYZ(cli_a.pure)
cli_exe = EXE(
    cli_pyz,
    cli_a.scripts,
    [],
    exclude_binaries=True,
    name="subtitula-cli",
    console=True,
    icon=str(ROOT / "packaging" / "app.ico"),
    upx=False,
)

# One COLLECT puts both executables next to the same _internal folder, so the runtime is shipped once.
coll = COLLECT(
    exe, a.binaries, a.datas,
    cli_exe, cli_a.binaries, cli_a.datas,
    name="Subtitula", upx=False,
)
