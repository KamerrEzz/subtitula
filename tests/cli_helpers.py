import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from whisper_studio import cli
from whisper_studio.cli.context import CliContext
from whisper_studio.downloader import DownloadProgress, DownloadResult, ProbeEntry, ProbeResult
from whisper_studio.diagnostics import CheckResult
from whisper_studio.errors import CancelledError
from whisper_studio.models import Segment, TranscriptResult
from whisper_studio.transcriber import EngineInfo


class FakeEngine:
    def __init__(self) -> None:
        self.loads: list[tuple[str, str]] = []
        self.sources: list[str] = []
        self.flags: list[tuple[str | None, bool, bool]] = []
        self.failing: dict[str, Exception] = {}
        self.chatter = False
        self.hold = False
        self.on_start: Callable[[], None] | None = None

    def ensure_loaded(self, model: str, device: str, on_status: Callable[[str], None]) -> EngineInfo:
        self.loads.append((model, device))
        on_status("loading")
        return EngineInfo(model, "cpu", "int8", fallback_reason="no gpu")

    def transcribe(self, source, language, word_timestamps, vad_filter, on_segment, cancel_event):
        name = Path(str(source)).stem
        self.sources.append(name)
        self.flags.append((language, word_timestamps, vad_filter))
        if self.chatter:
            print("noise from a third party library")
        if self.on_start:
            self.on_start()
        if name in self.failing:
            raise self.failing[name]
        for seg in (Segment(0.0, 1.0, "Hola."), Segment(1.0, 2.0, "Mundo.")):
            on_segment(seg, seg.end / 2.0)
            if cancel_event.is_set():
                raise CancelledError()
        while self.hold and not cancel_event.wait(0.05):
            pass
        if cancel_event.is_set():
            raise CancelledError()
        return TranscriptResult(
            [Segment(0.0, 1.0, "Hola."), Segment(1.0, 2.0, "Mundo.")], "es", 0.99, 2.0, "small", "cpu", "int8"
        )


class FakeDownloader:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def download(self, url, mode, quality, out_dir, on_progress, cancel_event) -> DownloadResult:
        self.calls.append((url, mode))
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        media = out_dir / f"{url.rsplit('=', 1)[-1]}.m4a"
        media.write_bytes(b"audio")
        on_progress(DownloadProgress(1.0, False, "", "", 5, 5))
        return DownloadResult(media, {})


VIDEO = ProbeResult(
    kind="video", id="abc", title="Una charla", duration=12.0, webpage_url="https://www.youtube.com/watch?v=abc"
)
PLAYLIST = ProbeResult(
    kind="playlist",
    id="PL1",
    title="Curso",
    webpage_url="https://www.youtube.com/playlist?list=PL1",
    entries=[
        ProbeEntry("v1", "Uno", "https://www.youtube.com/watch?v=v1", 5.0),
        ProbeEntry("v2", "Dos", "https://www.youtube.com/watch?v=v2", 6.0),
    ],
    unavailable_count=1,
)


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.engine = FakeEngine()
        self.downloader = FakeDownloader()
        self.probes: dict[str, Any] = {}
        self.out = tmp_path / "out"
        self.ctx = CliContext(
            bootstrap=lambda: None,
            engine_factory=lambda: self.engine,
            downloader_factory=lambda: self.downloader,
            probe=self._probe,
            duration_probe=lambda path: 10.0,
            ffmpeg_available=True,
            diagnostics=self._diagnostics,
            model_downloader=self._download_model,
        )
        self.checks: list[CheckResult] = [CheckResult("Python", True, "Python 3.12")]
        self.downloaded: list[str] = []

    def _diagnostics(self, config, deep_cuda=False):
        self.deep_cuda = deep_cuda
        return self.checks

    def _download_model(self, name: str) -> str:
        self.downloaded.append(name)
        return str(self.tmp / "data" / "models" / name)

    def _probe(self, url: str) -> ProbeResult:
        result = self.probes[url]
        if isinstance(result, Exception):
            raise result
        return result

    def media(self, name: str = "clip", folder: str = "src") -> Path:
        path = self.tmp / folder / f"{name}.wav"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"RIFF" + name.encode())
        return path

    def run(self, capsys: pytest.CaptureFixture[str], *argv: str, output: bool = True) -> tuple[int, Any, str]:
        args = list(argv)
        if output and args and args[0] in ("transcribe", "list"):
            args += ["--output-dir", str(self.out)]
        code = cli.main(args, self.ctx)
        captured = capsys.readouterr()
        text = captured.out
        try:
            payload = json.loads(text)
        except ValueError:
            payload = text
        return code, payload, captured.err


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    monkeypatch.setenv("SUBTITULA_DATA_DIR", str(tmp_path / "data"))
    return Env(tmp_path)
