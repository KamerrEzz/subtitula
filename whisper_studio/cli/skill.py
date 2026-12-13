import argparse
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from whisper_studio.cli.context import CliContext, CommandResult
from whisper_studio.paths import atomic_write_text, is_frozen

SKILL_NAME = "subtitula-cli"

_TEMPLATE = """---
name: subtitula-cli
description: Transcribe video, meeting recordings, audio files and YouTube links to text and subtitles (txt, srt, vtt, md, json) locally with Whisper, and find or read past transcripts. Use when asked to transcribe a video, meeting or audio, get a YouTube transcript, generate subtitles, or summarize what was said in a recording.
---

# Subtitula CLI

Local, offline-capable transcription (faster-whisper) of media files, folders and YouTube videos or playlists. Every command prints exactly ONE JSON object on stdout; use it instead of parsing text.

## When to use

- The user gives a video, audio file, folder or YouTube link and wants the transcript, subtitles or a summary of it.
- The user asks about a transcript made earlier: use `list` and `show` before transcribing again.

## Invocation

Always run this exact command (absolute, no PATH assumptions):

```
{{COMMAND}} <command> [options]
```

## Commands

| Command | Purpose |
|---|---|
| `{{COMMAND}} transcribe INPUT...` | Transcribe files, folders (recursive) or YouTube URLs (playlists give one job per video). |
| `{{COMMAND}} probe URL` | Title, duration and entries of a YouTube video or playlist, without downloading. |
| `{{COMMAND}} list` | Finished transcriptions, newest first. |
| `{{COMMAND}} show TARGET` | One transcription: metadata, files and text. |
| `{{COMMAND}} models` | Whisper models and whether they are installed. |
| `{{COMMAND}} doctor` | Checks ffmpeg, GPU and folders. |
| `{{COMMAND}} skill` | Prints this skill. |
| `{{COMMAND}} version` | Version and environment. |

### transcribe options

- `--model {tiny,base,small,medium,large-v3}`: default comes from the app settings. Use `small` on CPU and `medium` or `large-v3` on an NVIDIA GPU. The first use of a model downloads it (75 MB to 3 GB), so the first run is slow.
- `--language {es,en,auto}`: spoken language; `auto` detects it.
- `--device {auto,cuda,cpu}`
- `--formats txt,srt,vtt,md,json`: comma list of files to write. `json` adds timed segments to metadata.json.
- `--output-dir DIR`: where results go (default from settings or the per-user folder).
- `--mode {audio_transcribe,video_transcribe,download_only}`: for YouTube links; `download_only` just downloads.
- `--quality {best,1080,720,480,360}`: video quality when the video is kept.
- `--keep-media`: keep the downloaded audio.
- `--word-timestamps`: word timings inside metadata.json.
- `--no-vad`: disable voice activity detection (use if speech is cut off).
- `--force`: redo transcripts that already exist (otherwise they are skipped).
- `--include-text`: embed the transcript text in each job of the result.
- `--progress`: NDJSON events on stderr while working.
- `--settings PATH`: read defaults from another settings.json (never modified).

### list / show / models / doctor options

- `list [--output-dir DIR] [--limit N] [--query TEXT] [--settings PATH]`: `--query` matches title and source, case-insensitive.
- `show TARGET [--text|--no-text] [--segments]`: TARGET is a job folder, its metadata.json or a transcript file; `--segments` needs the `json` format.
- `models [--download NAME] [--settings PATH]`
- `doctor [--deep-cuda] [--settings PATH]`
- `skill [--raw] [--install DIR]`: `--raw` prints the markdown only; `--install DIR` writes `DIR/subtitula-cli/SKILL.md`.
- Every command accepts `--pretty` for indented JSON.

## Output contract

stdout is one JSON object: `{"ok": bool, "command": str, "version": str, ...payload}`. On failure `ok` is false and `error` is `{"code": str, "message": str}`.

| Exit | Meaning | `error.code` |
|---|---|---|
| 0 | success (completed or skipped jobs) | none |
| 1 | a job failed or was cancelled; a download, model or check failed | `jobs_failed`, `download_failed`, `checks_failed`, `internal_error` |
| 2 | bad usage or input (missing path, unsupported URL, invalid option, nothing found) | `usage_error`, `invalid_input`, `not_found` |
| 130 | interrupted (Ctrl+C); pending jobs were cancelled | `interrupted` |

### Payloads

Every payload also carries `ok`, `command` and `version`.

- `transcribe`: `jobs[]`, `summary{total, completed, skipped, failed, cancelled}`, `engine{model, device, compute_type, fallback_reason}` (null if no model was loaded). Each job: `id, kind, source, title, status, error, output_dir, files{fmt: path}, metadata, duration, language`, plus `text` with `--include-text` and `media[]` when media files were kept. `status` is `completed`, `skipped`, `error` or `cancelled`. A `skipped` job already had a transcript: read its `files`.
- `probe`: `kind` (video or playlist), `id`, `title`, `duration`, `webpage_url`, `entries[]` (`id, title, url, duration`), `unavailable_count`.
- `list`: `output_dir`, `total` (matches before `--limit`), `items[]` newest first. Each item: `title, source, kind, video_id, duration, language, model, created_at, output_dir, files`. `--limit N` keeps N items; `0` or no flag means all.
- `show`: `title`, `output_dir`, `files`, `metadata{...}`, `text` (omitted with `--no-text`) and `segments` (only with `--segments`; null when the job was made without the `json` format).
- `models`: `models[]` (`name, installed, path`), `data_dir`, `default_model`, and `downloaded{name, path}` after `--download`.
- `doctor`: `checks[]` (`name, ok, detail, fix`; `ok` null is a warning), `paths{data_dir, output_dir, settings}`, `platform`, `frozen`, `ffmpeg` (path or null). Exit 1 if any check has `ok` false.
- `version`: `version`, `python`, `platform`, `frozen`, `executable`.
- `skill`: `skill_markdown`, or `installed` (the written path) with `--install`.

`-h` or `--help` prints plain help text, not JSON.

With `--progress`, stderr carries one JSON object per line: `job_added`, `job_updated`, `engine`, `segment` (`start`, `end`, `text`), `job_finished`, `notice`, and `log` (`level`, `message`; warnings from the tool itself). Parse only lines that start with `{`: third-party libraries can still write progress bars to stderr. stdout is still only the final result.

## Workflows

1. Transcribe and read: run `{{COMMAND}} transcribe "<file or URL>" --include-text`, then use `jobs[0].text`, or read `jobs[0].files.txt` for long transcripts. Use `files.srt` or `files.vtt` for subtitles.
2. Long jobs (a long video, a playlist, a first model download): start it in the background with `--progress`, redirect stderr to a file, and poll that file; do not block on it. The result JSON arrives on stdout when it ends.
3. Find a past transcript: `{{COMMAND}} list --query "<words>"`, then `{{COMMAND}} show "<output_dir>"`.
4. Playlists: `{{COMMAND}} probe "<url>"` first to see how many videos it has, then `transcribe` it; results are grouped in one folder named after the playlist.
5. Something fails: run `{{COMMAND}} doctor`; each failing check has a `fix`.

## Output layout

Each job writes to `<output_dir>/[<folder or playlist>/]<title>-[<id>]/` with `transcripcion.txt`, `transcripcion.srt`, `transcripcion.vtt`, `transcripcion.md` and `metadata.json`. metadata.json is written last and marks the job as complete.

Without `--output-dir` or settings, results go to the app's default output folder; the paths in the JSON are always absolute.
"""


def resolve_command(frozen: bool, which: Callable[[str], str | None], executable: str) -> str:
    if frozen:
        return f'"{executable}"'
    script = which(SKILL_NAME)
    if script:
        return f'"{script}"' if " " in script else script
    return f'"{executable}" -m whisper_studio.cli' if " " in executable else f"{executable} -m whisper_studio.cli"


def render(command: str) -> str:
    return _TEMPLATE.replace("{{COMMAND}}", command)


def cmd_skill(args: argparse.Namespace, ctx: CliContext) -> CommandResult:
    markdown = render(resolve_command(is_frozen(), shutil.which, sys.executable))
    if args.install:
        target = Path(args.install).expanduser().resolve() / SKILL_NAME / "SKILL.md"
        atomic_write_text(target, markdown)
        return CommandResult({"installed": str(target)})
    if args.raw:
        return CommandResult(raw=markdown)
    return CommandResult({"skill_markdown": markdown})


def register(sub: Any, common: argparse.ArgumentParser) -> None:
    parser = sub.add_parser("skill", parents=[common], help="print or install the agent skill (SKILL.md)")
    parser.add_argument("--raw", action="store_true", help="print the markdown alone, not JSON")
    parser.add_argument("--install", metavar="DIR", help="write DIR/subtitula-cli/SKILL.md")
    parser.set_defaults(handler=cmd_skill)
