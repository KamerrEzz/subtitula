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


def _default_engine() -> Any:
    from whisper_studio.transcriber import WhisperEngine

    return WhisperEngine()


def _default_downloader() -> Any:
    from whisper_studio.downloader import YtDlpDownloader

    return YtDlpDownloader()


def _default_probe(url: str) -> Any:
    from whisper_studio.downloader import probe

    return probe(url)


@dataclass
class CliContext:
    """Collaborators the commands build on; tests replace them so nothing touches models or network."""

    bootstrap: Callable[[], None] = bootstrap_environment
    engine_factory: Callable[[], Any] = _default_engine
    downloader_factory: Callable[[], Any] = _default_downloader
    probe: Callable[[str], Any] = _default_probe
    duration_probe: Callable[[Any], float | None] = media.probe_duration
    ffmpeg_available: bool | None = None
