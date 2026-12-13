import json
import re
import sys
from pathlib import Path

from cli_helpers import Env, env  # noqa: F401
from whisper_studio.cli import skill
from whisper_studio.cli.parser import build_parser
from whisper_studio.config import FORMATS, MODELS


def frontmatter(markdown: str) -> dict[str, str]:
    match = re.match(r"---\n(.*?)\n---\n", markdown, re.DOTALL)
    assert match, "missing frontmatter"
    return dict(line.split(": ", 1) for line in match.group(1).splitlines())


def test_raw_prints_markdown_without_json(env: Env, capsys) -> None:
    code, out, _ = env.run(capsys, "skill", "--raw")
    assert code == 0 and isinstance(out, str)
    meta = frontmatter(out)
    assert meta["name"] == "subtitula-cli"
    assert "\n" not in meta["description"] and len(meta["description"]) > 60
    for trigger in ("transcribe", "YouTube", "subtitles", "meeting"):
        assert trigger in meta["description"]
    assert "{{" not in out


def test_json_mode_embeds_the_markdown(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys, "skill")
    assert code == 0 and payload["ok"] is True
    assert payload["skill_markdown"].startswith("---\nname: subtitula-cli\n")
    assert payload["command"] == "skill"


def test_skill_documents_every_command_flag_and_contract(env: Env) -> None:
    text = skill.render("subtitula-cli")
    parser = build_parser()
    commands = next(a for a in parser._actions if a.dest == "command").choices
    for name, sub in commands.items():
        assert f"subtitula-cli {name}" in text, name
        for action in sub._actions:
            for flag in action.option_strings:
                if flag.startswith("--") and flag not in ("--help", "--pretty"):
                    assert flag in text, f"{name} {flag}"
    for token in ("usage_error", "jobs_failed", "interrupted", "transcripcion.txt", "metadata.json", "130"):
        assert token in text
    assert all(model in text for model in MODELS) and all(fmt in text for fmt in FORMATS)


def test_resolve_command_by_install_kind() -> None:
    assert skill.resolve_command(True, lambda name: None, "C:/Program Files/Subtitula/subtitula-cli.exe") == (
        '"C:/Program Files/Subtitula/subtitula-cli.exe"'
    )
    assert skill.resolve_command(False, lambda name: "/home/u/.local/bin/subtitula-cli", "/usr/bin/python") == (
        "/home/u/.local/bin/subtitula-cli"
    )
    assert skill.resolve_command(False, lambda name: None, "/usr/bin/python") == (
        "/usr/bin/python -m whisper_studio.cli"
    )


def test_install_writes_the_skill_with_the_absolute_command(env: Env, capsys, tmp_path: Path) -> None:
    target = tmp_path / "skills"
    code, payload, _ = env.run(capsys, "skill", "--install", str(target))
    path = target / "subtitula-cli" / "SKILL.md"
    assert code == 0 and payload["installed"] == str(path)
    assert path.read_text(encoding="utf-8").startswith("---\nname: subtitula-cli\n")
    assert list(path.parent.iterdir()) == [path]
    path.write_text("old", encoding="utf-8")
    env.run(capsys, "skill", "--install", str(target))
    assert path.read_text(encoding="utf-8") != "old"


def test_rendered_command_is_executable_guidance(env: Env) -> None:
    text = skill.render(skill.resolve_command(False, lambda name: None, sys.executable))
    assert f"{sys.executable} -m whisper_studio.cli transcribe" in text
    json.dumps(text)


def test_skill_documents_the_payload_keys_of_every_command(env: Env, capsys) -> None:
    from cli_helpers import PLAYLIST
    from test_cli_library import make_job

    text = skill.render("subtitula-cli")
    out = make_job(env.out, "job", "Charla", "2026-01-01T10:00:00", segments=True)
    env.probes["https://www.youtube.com/playlist?list=PL1"] = PLAYLIST
    runs = [
        ("probe", "https://www.youtube.com/playlist?list=PL1"), ("list",), ("show", str(out), "--segments"),
        ("models",), ("doctor",), ("version",), ("transcribe", str(env.media())),
    ]
    for argv in runs:
        _, payload, _ = env.run(capsys, *argv)
        for key in payload:
            assert f"`{key}`" in text or f"{key}[" in text or f"{key}{{" in text, f"{argv[0]}: {key}"
        for nested in ("items", "jobs"):
            for entry in payload.get(nested, [])[:1]:
                for key in entry:
                    assert key in text, f"{argv[0]}.{nested}: {key}"


def test_skill_explains_help_and_stderr_behaviour() -> None:
    text = skill.render("subtitula-cli")
    assert "-h" in text and "not JSON" in text
    assert '"event": "log"' in text or "`log`" in text
