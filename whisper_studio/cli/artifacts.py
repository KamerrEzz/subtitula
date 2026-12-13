import json
from pathlib import Path
from typing import Any

from whisper_studio import media
from whisper_studio.exporters import FILENAMES
from whisper_studio.job_queue import METADATA_NAME


def read_metadata(out_dir: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((out_dir / METADATA_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def existing_files(out_dir: Path) -> dict[str, str]:
    """Transcript files by format; metadata.json is always written, so it is reported apart."""
    return {
        fmt: str(out_dir / name)
        for fmt, name in FILENAMES.items()
        if fmt != "json" and (out_dir / name).is_file()
    }


def metadata_path(out_dir: Path) -> str | None:
    path = out_dir / METADATA_NAME
    return str(path) if path.is_file() else None


def media_files(out_dir: Path) -> list[str]:
    try:
        return sorted(str(p) for p in out_dir.iterdir() if p.is_file() and media.is_media_file(p))
    except OSError:
        return []


def read_transcript(out_dir: Path) -> str | None:
    try:
        return (out_dir / FILENAMES["txt"]).read_text(encoding="utf-8")
    except OSError:
        return None
