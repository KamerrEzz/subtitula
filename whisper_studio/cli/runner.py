import argparse
import logging
import queue
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from whisper_studio import media
from whisper_studio.cli import artifacts
from whisper_studio.cli.context import CliContext, CliError, CommandResult, UsageError
from whisper_studio.cli.output import STATUS_TOKENS, ProgressLogHandler, ProgressReporter
from whisper_studio.config import (
    DEVICES,
    DOWNLOAD_MODES,
    FORMATS,
    LANGUAGES,
    MODELS,
    VIDEO_QUALITIES,
    AppConfig,
    default_settings_path,
    load_config,
)
from whisper_studio.downloader import ProbeResult, is_supported_url
from whisper_studio.errors import DownloadFailed
from whisper_studio.job_queue import EngineStatus, JobQueue, QueueFinished
from whisper_studio.models import Job, JobStatus, PlaylistSlot
from whisper_studio.transcriber import EngineInfo

_POLL_S = 0.2
_INTERRUPT_GRACE_S = 15.0
_SHUTDOWN_TIMEOUT_S = 5.0


@dataclass(frozen=True)
class LocalInput:
    path: Path
    folder: tuple[str, ...]


@dataclass(frozen=True)
class YoutubeInput:
    url: str
    probe: ProbeResult


def parse_formats(text: str) -> list[str]:
    chosen = [part.strip() for part in text.split(",") if part.strip()]
    unknown = [f for f in chosen if f not in FORMATS]
    if not chosen or unknown:
        raise argparse.ArgumentTypeError(
            f"invalid format {', '.join(unknown) or repr(text)} (choose from {', '.join(FORMATS)})"
        )
    return [f for f in FORMATS if f in chosen]


def _looks_like_url(text: str) -> bool:
    return urlparse(text).scheme in ("http", "https")


def resolve_inputs(inputs: list[str], probe: Any) -> list[LocalInput | YoutubeInput]:
    resolved: list[LocalInput | YoutubeInput] = []
    for text in inputs:
        if _looks_like_url(text):
            if not is_supported_url(text):
                raise CliError("invalid_input", f"Unsupported URL (only YouTube links are supported): {text}")
            try:
                result = probe(text)
            except DownloadFailed as exc:
                raise CliError("download_failed", exc.user_message, 1) from exc
            if result.kind == "playlist" and not result.entries:
                raise CliError("invalid_input", f"The playlist has no available videos: {text}")
            resolved.append(YoutubeInput(text, result))
            continue
        path = Path(text).expanduser()
        if path.is_dir():
            found = media.discover_media(path)
            if not found:
                raise CliError("invalid_input", f"No audio or video files found in folder: {text}")
            resolved.extend(LocalInput(file, media.folder_parts(file, path)) for file in found)
        elif path.is_file():
            if not media.is_media_file(path):
                raise CliError("invalid_input", f"Unsupported media extension: {text}")
            resolved.append(LocalInput(path, ()))
        else:
            raise CliError("invalid_input", f"Path does not exist: {text}")
    return resolved


def build_config(args: argparse.Namespace) -> AppConfig:
    cfg = load_config(Path(args.settings) if args.settings else None)
    overrides: dict[str, Any] = {
        "model": args.model,
        "language": args.language,
        "device": args.device,
        "formats": args.formats,
        "download_mode": args.mode,
        "video_quality": args.quality,
    }
    cfg = replace(cfg, **{k: v for k, v in overrides.items() if v is not None})
    if args.keep_media:
        cfg = replace(cfg, keep_media=True)
    if args.word_timestamps:
        cfg = replace(cfg, word_timestamps=True)
    if args.no_vad:
        cfg = replace(cfg, vad_filter=False)
    if args.force:
        cfg = replace(cfg, existing_policy="regenerate")
    output_dir = args.output_dir or cfg.output_dir
    return replace(cfg, output_dir=str(Path(output_dir).expanduser().resolve()))


def _enqueue(q: JobQueue, items: list[LocalInput | YoutubeInput], mode: str) -> None:
    for item in items:
        if isinstance(item, LocalInput):
            q.add_local(item.path, item.folder)
            continue
        result = item.probe
        if result.kind == "playlist":
            total = len(result.entries)
            slot_id = result.id or "lista"
            for index, entry in enumerate(result.entries, start=1):
                q.add_youtube(
                    entry.url, entry.id, entry.title, mode, entry.duration, None,
                    PlaylistSlot(slot_id, result.title, index, total),
                )
        else:
            q.add_youtube(
                result.webpage_url or item.url, result.id, result.title, mode, result.duration, result.thumbnail
            )


def _drain(q: JobQueue, reporter: ProgressReporter) -> tuple[bool, EngineInfo | None]:
    """Returns (interrupted, engine). Also returns when the worker died without announcing the end."""
    interrupted = False
    deadline = 0.0
    engine: EngineInfo | None = None
    while True:
        try:
            event = q.events.get(timeout=_POLL_S)
            reporter.handle(event)
        except queue.Empty:
            if interrupted and time.monotonic() > deadline:
                break
            if not q.worker_alive and q.events.empty():
                break
            continue
        except KeyboardInterrupt:
            if interrupted:
                break
            interrupted = True
            deadline = time.monotonic() + _INTERRUPT_GRACE_S
            q.cancel_all()
            continue
        if isinstance(event, EngineStatus) and event.info is not None:
            engine = event.info
        if isinstance(event, QueueFinished):
            break
    return interrupted, engine


def _job_payload(job: Job, include_text: bool) -> dict[str, Any]:
    out_dir = job.output_dir
    meta = artifacts.read_metadata(out_dir) if out_dir else None
    files = artifacts.existing_files(out_dir) if out_dir else {}
    payload: dict[str, Any] = {
        "id": job.id,
        "kind": job.kind.value,
        "source": job.source,
        "title": job.title,
        "status": STATUS_TOKENS[job.status],
        "error": job.error or None,
        "output_dir": str(out_dir) if out_dir else None,
        "files": files,
        "metadata": artifacts.metadata_path(out_dir) if out_dir else None,
        "duration": (meta or {}).get("duration") or job.duration,
        "language": (meta or {}).get("language"),
    }
    if out_dir and (found := artifacts.media_files(out_dir)):
        payload["media"] = found
    if include_text:
        text = artifacts.read_transcript(out_dir) if out_dir else None
        payload["text"] = text if text is not None else (job.transcript_text or None)
    return payload


def _summary(jobs: list[Job]) -> dict[str, int]:
    count = lambda status: sum(1 for j in jobs if j.status == status)  # noqa: E731
    return {
        "total": len(jobs),
        "completed": count(JobStatus.COMPLETED),
        "skipped": count(JobStatus.SKIPPED),
        "failed": count(JobStatus.ERROR),
        "cancelled": count(JobStatus.CANCELLED),
    }


def _route_logs_to_progress(reporter: ProgressReporter) -> logging.Handler:
    logger = logging.getLogger("whisper_studio")
    for existing in list(logger.handlers):
        if type(existing) is logging.StreamHandler:
            logger.removeHandler(existing)
    handler = ProgressLogHandler(reporter)
    logger.addHandler(handler)
    return handler


def _close_orphans(jobs: list[Job], interrupted: bool) -> list[Job]:
    """Jobs left unfinished once the worker is gone can never complete."""
    for job in jobs:
        if job.is_finished:
            continue
        if interrupted:
            job.status = JobStatus.CANCELLED
        else:
            job.status = JobStatus.ERROR
            job.error = "The transcription worker stopped unexpectedly."
    return jobs


def cmd_transcribe(args: argparse.Namespace, ctx: CliContext) -> CommandResult:
    cfg = build_config(args)
    items = resolve_inputs(args.inputs, ctx.probe)
    engine = ctx.engine_factory()
    q = JobQueue(engine, ctx.downloader_factory(), ctx.duration_probe, ctx.ffmpeg_available)
    _enqueue(q, items, cfg.download_mode)
    reporter = ProgressReporter(args.progress)
    q.start(cfg)
    handler = _route_logs_to_progress(reporter) if args.progress else None
    try:
        interrupted, info = _drain(q, reporter)
    finally:
        if q.worker_alive:
            q.shutdown(_SHUTDOWN_TIMEOUT_S)
        if handler is not None:
            logging.getLogger("whisper_studio").removeHandler(handler)
    force_exit = interrupted and q.worker_alive
    jobs = _close_orphans(q.jobs(), interrupted)
    summary = _summary(jobs)
    payload = {
        "jobs": [_job_payload(j, args.include_text) for j in jobs],
        "summary": summary,
        "engine": None
        if info is None
        else {
            "model": info.model, "device": info.device,
            "compute_type": info.compute_type, "fallback_reason": info.fallback_reason,
        },
    }
    if interrupted:
        error = {"code": "interrupted", "message": "Interrupted; pending jobs were cancelled."}
        return CommandResult(payload, 130, error, force_exit=force_exit)
    bad = summary["failed"] + summary["cancelled"]
    if bad:
        message = f"{bad} of {summary['total']} jobs did not complete."
        return CommandResult(payload, 1, {"code": "jobs_failed", "message": message})
    return CommandResult(payload)


def cmd_probe(args: argparse.Namespace, ctx: CliContext) -> CommandResult:
    (item,) = resolve_inputs([args.url], ctx.probe)
    if not isinstance(item, YoutubeInput):
        raise CliError("invalid_input", f"Not a YouTube URL: {args.url}")
    result = item.probe
    return CommandResult(
        {
            "kind": result.kind,
            "id": result.id,
            "title": result.title,
            "duration": result.duration,
            "webpage_url": result.webpage_url,
            "entries": [
                {"id": e.id, "title": e.title, "url": e.url, "duration": e.duration} for e in result.entries
            ],
            "unavailable_count": result.unavailable_count,
        }
    )


def register(sub: Any, common: argparse.ArgumentParser) -> None:
    t = sub.add_parser(
        "transcribe", parents=[common], help="transcribe files, folders or YouTube links",
        description="Transcribe media files, folders (recursive) or YouTube videos/playlists.",
    )
    t.add_argument("inputs", nargs="+", metavar="INPUT", help="media file, folder or YouTube URL")
    t.add_argument("--model", choices=MODELS)
    t.add_argument("--language", choices=LANGUAGES)
    t.add_argument("--device", choices=DEVICES)
    t.add_argument("--formats", type=parse_formats, metavar="LIST", help=f"comma list from: {', '.join(FORMATS)}")
    t.add_argument("--output-dir", metavar="DIR")
    t.add_argument("--mode", choices=DOWNLOAD_MODES, help="what to do with YouTube links")
    t.add_argument("--quality", choices=VIDEO_QUALITIES, help="video quality when the video is kept")
    t.add_argument("--keep-media", action="store_true", help="keep the downloaded audio")
    t.add_argument("--word-timestamps", action="store_true", help="include word timings in metadata.json")
    t.add_argument("--no-vad", action="store_true", help="disable voice activity detection")
    t.add_argument("--force", action="store_true", help="regenerate transcripts that already exist")
    t.add_argument("--include-text", action="store_true", help="embed the transcript text in the result")
    t.add_argument("--progress", action="store_true", help="stream NDJSON progress events on stderr")
    t.add_argument("--settings", metavar="PATH", help="settings.json to read defaults from (never written)")
    t.set_defaults(handler=cmd_transcribe)

    p = sub.add_parser("probe", parents=[common], help="inspect a YouTube URL without downloading")
    p.add_argument("url")
    p.set_defaults(handler=cmd_probe)
