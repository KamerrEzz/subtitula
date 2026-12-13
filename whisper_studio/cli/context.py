import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from whisper_studio import media
from whisper_studio.cli.bootstrap import bootstrap_environment


class CliError(Exception):
    def __init__(self, code: str, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code


class UsageError(CliError):
    def __init__(self, message: str) -> None:
        super().__init__("usage_error", message, 2)


@dataclass
class CommandResult:
    payload: dict[str, Any] = field(default_factory=dict)
    exit_code: int = 0
    error: dict[str, str] | None = None
    raw: str | None = None
    force_exit: bool = False


def _default_engine() -> Any:
    from whisper_studio.transcriber import WhisperEngine

    return WhisperEngine()


def _default_downloader() -> Any:
    from whisper_studio.downloader import YtDlpDownloader

    return YtDlpDownloader()


def _default_probe(url: str) -> Any:
    from whisper_studio.downloader import probe

    return probe(url)


def _default_diagnostics(config: Any, deep_cuda: bool = False) -> Any:
    from whisper_studio.diagnostics import run_diagnostics

    return run_diagnostics(config, deep_cuda)


def _default_model_downloader(name: str) -> str:
    from whisper_studio.transcriber import _default_downloader

    return _default_downloader(name)


@dataclass
class CliContext:
    """Collaborators the commands build on; tests replace them so nothing touches models or network."""

    bootstrap: Callable[[], None] = bootstrap_environment
    engine_factory: Callable[[], Any] = _default_engine
    downloader_factory: Callable[[], Any] = _default_downloader
    probe: Callable[[str], Any] = _default_probe
    duration_probe: Callable[[Any], float | None] = media.probe_duration
    ffmpeg_available: bool | None = None
    diagnostics: Callable[..., Any] = _default_diagnostics
    model_downloader: Callable[[str], str] = _default_model_downloader
    hard_exit: Callable[[int], Any] = os._exit
