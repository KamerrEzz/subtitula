import logging
import os
import sys
from collections.abc import Iterable
from pathlib import Path

from whisper_studio.cuda_setup import register_nvidia_dll_dirs
from whisper_studio.logging_setup import setup_logging
from whisper_studio.paths import bundled_bin_dir


def tool_dirs() -> list[Path]:
    """Directories that can hold deno, which yt-dlp needs to solve YouTube JavaScript challenges."""
    candidates = [bundled_bin_dir(), Path(sys.executable).parent]
    prefix = Path(sys.prefix)
    candidates += [prefix / "Scripts", prefix / "bin"]
    return [d for d in candidates if d is not None and d.is_dir()]


def path_with(path: str, directories: Iterable[Path]) -> str:
    present = {os.path.normcase(p) for p in path.split(os.pathsep) if p}
    missing: list[str] = []
    for directory in directories:
        text = str(directory)
        if os.path.normcase(text) not in present and text not in missing:
            missing.append(text)
    return os.pathsep.join([*missing, path]) if missing else path


def bootstrap_environment() -> None:
    # Must run before anything imports faster_whisper or ctranslate2.
    register_nvidia_dll_dirs()
    os.environ["PATH"] = path_with(os.environ.get("PATH", ""), tool_dirs())
    try:
        setup_logging(level=logging.WARNING)
    except OSError:
        pass
