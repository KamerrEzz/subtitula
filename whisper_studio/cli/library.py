import argparse
import platform as _platform
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from whisper_studio import __version__, media
from whisper_studio.cli import artifacts
from whisper_studio.cli.context import CliContext, CliError, CommandResult
from whisper_studio.config import MODELS, default_settings_path, load_config
from whisper_studio.job_queue import METADATA_NAME
from whisper_studio.paths import data_dir, is_frozen

_MODEL_REPO = "models--Systran--faster-whisper-{}"


def _non_negative(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = -1
    if value < 0:
        raise argparse.ArgumentTypeError(f"invalid value {text!r} (expected an integer >= 0)")
    return value


def _settings(args: argparse.Namespace) -> tuple[Path, Any]:
    path = Path(args.settings) if args.settings else default_settings_path()
    return path, load_config(path)


def _created_at(meta: dict[str, Any], metadata_file: Path) -> str:
    value = meta.get("created_at")
    if isinstance(value, str) and value:
        return value
    return datetime.fromtimestamp(metadata_file.stat().st_mtime).isoformat(timespec="seconds")


def _item(out_dir: Path, meta: dict[str, Any]) -> dict[str, Any]:
    is_youtube = bool(meta.get("video_id") or meta.get("source_url"))
    return {
        "title": meta.get("title"),
        "source": meta.get("source") or meta.get("source_url"),
        "kind": "youtube" if is_youtube else "local",
        "video_id": meta.get("video_id"),
        "duration": meta.get("duration"),
        "language": meta.get("language"),
        "model": meta.get("model"),
        "created_at": _created_at(meta, out_dir / METADATA_NAME),
        "output_dir": str(out_dir),
        "files": artifacts.existing_files(out_dir),
    }


def _matches(item: dict[str, Any], query: str) -> bool:
    needle = query.casefold()
    return any(needle in str(item[key] or "").casefold() for key in ("title", "source"))


def cmd_list(args: argparse.Namespace, ctx: CliContext) -> CommandResult:
    _, cfg = _settings(args)
    root = Path(args.output_dir or cfg.output_dir).expanduser().resolve()
    items: list[dict[str, Any]] = []
    if root.is_dir():
        for metadata_file in root.rglob(METADATA_NAME):
            meta = artifacts.read_metadata(metadata_file.parent)
            if meta is not None and meta.get("status") == "completed":
                items.append(_item(metadata_file.parent, meta))
    if args.query:
        items = [i for i in items if _matches(i, args.query)]
    items.sort(key=lambda i: i["created_at"], reverse=True)
    total = len(items)
    return CommandResult(
        {"output_dir": str(root), "total": total, "items": items[: args.limit] if args.limit else items}
    )


def _resolve_job_dir(target: str) -> Path:
    path = Path(target).expanduser()
    if path.is_file():
        path = path.parent
    if path.is_dir() and (path / METADATA_NAME).is_file():
        return path.resolve()
    raise CliError("not_found", f"No transcription found at: {target}")


def cmd_show(args: argparse.Namespace, ctx: CliContext) -> CommandResult:
    out_dir = _resolve_job_dir(args.target)
    meta = artifacts.read_metadata(out_dir)
    if meta is None:
        raise CliError("not_found", f"Unreadable metadata.json in: {out_dir}")
    segments = meta.pop("segments", None)
    payload: dict[str, Any] = {
        "title": meta.get("title"),
        "output_dir": str(out_dir),
        "files": artifacts.existing_files(out_dir),
        "metadata": meta,
    }
    if args.text:
        payload["text"] = artifacts.read_transcript(out_dir)
    if args.segments:
        payload["segments"] = segments
    return CommandResult(payload)


def _model_dir(name: str) -> Path:
    return data_dir() / "models" / _MODEL_REPO.format(name)


def _is_installed(name: str) -> bool:
    return any(_model_dir(name).glob("snapshots/*/model.bin"))


def cmd_models(args: argparse.Namespace, ctx: CliContext) -> CommandResult:
    _, cfg = _settings(args)
    payload: dict[str, Any] = {}
    if args.download:
        sys.stderr.write(f"Downloading model {args.download} (this can take a while)...\n")
        try:
            path = ctx.model_downloader(args.download)
        except Exception as exc:
            raise CliError("download_failed", f"Could not download model {args.download}: {exc}", 1) from exc
        payload["downloaded"] = {"name": args.download, "path": str(path)}
    payload["models"] = [
        {"name": name, "installed": _is_installed(name), "path": str(_model_dir(name))} for name in MODELS
    ]
    payload["data_dir"] = str(data_dir())
    payload["default_model"] = cfg.model
    return CommandResult(payload)


def cmd_doctor(args: argparse.Namespace, ctx: CliContext) -> CommandResult:
    settings_path, cfg = _settings(args)
    results = ctx.diagnostics(cfg, deep_cuda=args.deep_cuda)
    checks = [{"name": c.name, "ok": c.ok, "detail": c.detail, "fix": c.fix} for c in results]
    payload = {
        "checks": checks,
        "paths": {"data_dir": str(data_dir()), "output_dir": cfg.output_dir, "settings": str(settings_path)},
        "platform": sys.platform,
        "frozen": is_frozen(),
        "ffmpeg": media.which_ffmpeg(),
    }
    failed = [c.name for c in results if c.ok is False]
    if failed:
        return CommandResult(payload, 1, {"code": "checks_failed", "message": f"Failed checks: {', '.join(failed)}"})
    return CommandResult(payload)


def cmd_version(args: argparse.Namespace, ctx: CliContext) -> CommandResult:
    return CommandResult(
        {
            "version": __version__,
            "python": _platform.python_version(),
            "platform": sys.platform,
            "frozen": is_frozen(),
            "executable": sys.executable,
        }
    )


def _with_settings(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--settings", metavar="PATH", help="settings.json to read defaults from (never written)")


def register(sub: Any, common: argparse.ArgumentParser) -> None:
    ls = sub.add_parser("list", parents=[common], help="list finished transcriptions, newest first")
    ls.add_argument("--output-dir", metavar="DIR")
    ls.add_argument("--limit", type=_non_negative, metavar="N", help="maximum items; 0 means no limit")
    ls.add_argument("--query", metavar="TEXT", help="case-insensitive filter on title and source")
    _with_settings(ls)
    ls.set_defaults(handler=cmd_list)

    show = sub.add_parser("show", parents=[common], help="show one transcription and its text")
    show.add_argument("target", help="job folder, its metadata.json or a transcript file inside it")
    show.add_argument("--text", action=argparse.BooleanOptionalAction, default=True)
    show.add_argument("--segments", action="store_true", help="include timed segments (needs the json format)")
    show.set_defaults(handler=cmd_show)

    models = sub.add_parser("models", parents=[common], help="list Whisper models and download one")
    models.add_argument("--download", choices=MODELS, metavar="NAME")
    _with_settings(models)
    models.set_defaults(handler=cmd_models)

    doctor = sub.add_parser("doctor", parents=[common], help="check ffmpeg, GPU and folders")
    doctor.add_argument("--deep-cuda", action="store_true", help="run a real GPU inference")
    _with_settings(doctor)
    doctor.set_defaults(handler=cmd_doctor)

    version = sub.add_parser("version", parents=[common], help="print version and environment")
    version.set_defaults(handler=cmd_version)
