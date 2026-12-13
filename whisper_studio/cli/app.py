import contextlib
import sys
from collections.abc import Sequence
from typing import Any

from whisper_studio import __version__
from whisper_studio.cli import output
from whisper_studio.cli.context import CliContext, CliError, CommandResult
from whisper_studio.cli.parser import build_parser
from whisper_studio.logging_setup import get_logger

log = get_logger("cli")

EXIT_INTERRUPTED = 130


def _document(command: str | None, result: CommandResult) -> dict[str, Any]:
    document: dict[str, Any] = {
        "ok": result.error is None,
        "command": command,
        "version": __version__,
        **result.payload,
    }
    if result.error is not None:
        document["error"] = result.error
    return document


def _failure(code: str, message: str, exit_code: int) -> CommandResult:
    return CommandResult(exit_code=exit_code, error={"code": code, "message": message})


def _run(handler: Any, args: Any, ctx: CliContext) -> CommandResult:
    # Third-party code (yt-dlp, model downloads) prints to stdout; the JSON document must stay alone there.
    with contextlib.redirect_stdout(sys.stderr):
        try:
            ctx.bootstrap()
            return handler(args, ctx)
        except CliError as exc:
            return _failure(exc.code, exc.message, exc.exit_code)
        except KeyboardInterrupt:
            return _failure("interrupted", "Interrupted by the user.", EXIT_INTERRUPTED)
        except Exception as exc:
            log.exception("Unhandled error in command")
            return _failure("internal_error", f"{type(exc).__name__}: {exc}", 1)


def main(argv: Sequence[str] | None = None, ctx: CliContext | None = None) -> int:
    output.use_utf8_streams()
    argv = list(sys.argv[1:] if argv is None else argv)
    ctx = ctx or CliContext()
    pretty = "--pretty" in argv
    stdout = sys.stdout
    command: str | None = None
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except CliError as exc:
        command = next((token for token in argv if token in parser.command_names), None)
        result = _failure(exc.code, exc.message, exc.exit_code)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 0
    else:
        command = args.command
        if command is None:
            result = _failure("usage_error", "a command is required (try: subtitula-cli skill --raw)", 2)
        else:
            result = _run(args.handler, args, ctx)
    text = result.raw if result.raw is not None else output.dumps(_document(command, result), pretty)
    stdout.write(text if text.endswith("\n") else text + "\n")
    stdout.flush()
    if result.force_exit:
        # A worker stuck in native code would hang or crash interpreter finalization.
        sys.stderr.flush()
        ctx.hard_exit(result.exit_code)
    return result.exit_code
