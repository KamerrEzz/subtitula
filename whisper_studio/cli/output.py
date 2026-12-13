import json
import logging
import sys
from typing import Any

from whisper_studio import job_queue as jq
from whisper_studio.models import Job, JobStatus

STATUS_TOKENS = {
    JobStatus.PENDING: "pending",
    JobStatus.DOWNLOADING: "downloading",
    JobStatus.PREPARING: "preparing",
    JobStatus.TRANSCRIBING: "transcribing",
    JobStatus.COMPLETED: "completed",
    JobStatus.ERROR: "error",
    JobStatus.CANCELLED: "cancelled",
    JobStatus.SKIPPED: "skipped",
}


def use_utf8_streams() -> None:
    # The Windows console defaults to a legacy code page that cannot encode transcripts.
    for stream in (sys.stdout, sys.stderr):
        try:
            # Titles from yt-dlp or undecodable Linux filenames can hold lone surrogates.
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass


def dumps(document: dict[str, Any], pretty: bool) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2 if pretty else None)


class ProgressReporter:
    """Writes NDJSON events to stderr; stays silent unless enabled."""

    def __init__(self, enabled: bool) -> None:
        self._enabled = enabled

    def emit(self, event: str, **fields: Any) -> None:
        if not self._enabled:
            return
        sys.stderr.write(dumps({"event": event, **fields}, False) + "\n")
        sys.stderr.flush()

    @staticmethod
    def _job_fields(job: Job) -> dict[str, Any]:
        return {
            "id": job.id,
            "source": job.source,
            "title": job.title,
            "status": STATUS_TOKENS[job.status],
            "progress": job.progress,
            "stage": job.stage_text,
        }

    def handle(self, event: jq.QueueEvent) -> None:
        if isinstance(event, jq.JobAdded):
            self.emit("job_added", **self._job_fields(event.job))
        elif isinstance(event, jq.JobUpdated):
            self.emit("job_updated", **self._job_fields(event.job))
        elif isinstance(event, jq.JobFinished):
            fields = self._job_fields(event.job)
            out_dir = event.job.output_dir
            self.emit("job_finished", **fields, error=event.job.error or None,
                      output_dir=str(out_dir) if out_dir else None)
        elif isinstance(event, jq.SegmentEvent):
            seg = event.segment
            self.emit("segment", id=event.job_id, start=seg.start, end=seg.end, text=seg.text.strip())
        elif isinstance(event, jq.EngineStatus):
            info = event.info
            self.emit(
                "engine",
                text=event.text,
                model=info.model if info else None,
                device=info.device if info else None,
                compute_type=info.compute_type if info else None,
                fallback_reason=info.fallback_reason if info else None,
            )
        elif isinstance(event, jq.Notice):
            self.emit("notice", level=event.level, message=event.message)


class ProgressLogHandler(logging.Handler):
    """Keeps stderr pure NDJSON while --progress is on by turning log records into events."""

    def __init__(self, reporter: ProgressReporter) -> None:
        super().__init__(level=logging.WARNING)
        self._reporter = reporter

    def emit(self, record: logging.LogRecord) -> None:
        self._reporter.emit("log", level=record.levelname, message=record.getMessage())
