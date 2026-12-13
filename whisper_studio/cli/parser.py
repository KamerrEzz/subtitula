import argparse
from typing import Any, NoReturn

from whisper_studio.cli.context import UsageError


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise UsageError(message)


def common_options() -> argparse.ArgumentParser:
    parent = JsonArgumentParser(add_help=False)
    # SUPPRESS keeps a value given before the subcommand from being overwritten by the subparser default.
    parent.add_argument("--pretty", action="store_true", default=argparse.SUPPRESS, help="indent the JSON output")
    return parent


def build_parser() -> JsonArgumentParser:
    from whisper_studio.cli import library, runner, skill

    common = common_options()
    parser = JsonArgumentParser(
        prog="subtitula-cli",
        parents=[common],
        description="Transcribe local media and YouTube videos. Every command prints one JSON object on stdout.",
    )
    sub: Any = parser.add_subparsers(dest="command", metavar="COMMAND")
    for module in (runner, library, skill):
        module.register(sub, common)
    parser.command_names = tuple(sub.choices)  # type: ignore[attr-defined]
    return parser
