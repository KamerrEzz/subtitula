import _thread
import json
import subprocess
import sys
from pathlib import Path

import pytest

from cli_helpers import PLAYLIST, VIDEO, Env, env  # noqa: F401
from whisper_studio import __version__
from whisper_studio.errors import DownloadFailed, EngineError

URL = "https://www.youtube.com/watch?v=abc"


def test_usage_error_is_json_on_stdout_with_exit_2(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys, "transcribe", "--model", "huge", "x.wav", output=False)
    assert code == 2
    assert payload["ok"] is False
    assert payload["error"]["code"] == "usage_error"
    assert "huge" in payload["error"]["message"]


def test_missing_command_is_usage_error(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys)
    assert code == 2 and payload["error"]["code"] == "usage_error"


def test_invalid_format_is_usage_error(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys, "transcribe", str(env.media()), "--formats", "txt,pdf")
    assert code == 2 and payload["error"]["code"] == "usage_error"


def test_transcribe_local_file_reports_files_and_summary(env: Env, capsys) -> None:
    code, payload, err = env.run(capsys, "transcribe", str(env.media()), "--model", "tiny", "--device", "cpu")
    assert code == 0
    assert payload["ok"] is True
    assert payload["command"] == "transcribe"
    assert payload["version"] == __version__
    assert payload["summary"] == {"total": 1, "completed": 1, "skipped": 0, "failed": 0, "cancelled": 0}
    job = payload["jobs"][0]
    assert job["status"] == "completed" and job["kind"] == "local" and job["language"] == "es"
    assert job["duration"] == 10.0
    assert set(job["files"]) == {"txt", "srt", "vtt", "md"}
    assert all(Path(p).is_absolute() and Path(p).exists() for p in job["files"].values())
    assert Path(job["metadata"]).name == "metadata.json"
    assert "text" not in job
    assert payload["engine"] == {
        "model": "tiny", "device": "cpu", "compute_type": "int8", "fallback_reason": "no gpu"
    }
    assert env.engine.loads == [("tiny", "cpu")]
    assert err == ""


def test_stdout_is_a_single_json_even_when_libraries_print(env: Env, capsys) -> None:
    env.engine.chatter = True
    code, payload, err = env.run(capsys, "transcribe", str(env.media()))
    assert code == 0 and isinstance(payload, dict)
    assert "noise from a third party library" in err


def test_include_text_embeds_transcript(env: Env, capsys) -> None:
    _, payload, _ = env.run(capsys, "transcribe", str(env.media()), "--include-text")
    assert "Hola." in payload["jobs"][0]["text"]


def test_formats_flag_limits_outputs(env: Env, capsys) -> None:
    _, payload, _ = env.run(capsys, "transcribe", str(env.media()), "--formats", "txt,srt")
    assert set(payload["jobs"][0]["files"]) == {"txt", "srt"}


def test_second_run_skips_and_force_regenerates(env: Env, capsys) -> None:
    media = str(env.media())
    env.run(capsys, "transcribe", media)
    code, payload, _ = env.run(capsys, "transcribe", media)
    assert code == 0 and payload["jobs"][0]["status"] == "skipped"
    assert payload["summary"]["skipped"] == 1
    _, payload, _ = env.run(capsys, "transcribe", media, "--force")
    assert payload["jobs"][0]["status"] == "completed"


def test_flags_override_defaults_and_settings_are_never_written(env: Env, capsys, tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"model": "base", "language": "en", "vad_filter": True}), encoding="utf-8")
    before = settings.read_text(encoding="utf-8")
    env.run(capsys, "transcribe", str(env.media()), "--settings", str(settings))
    assert env.engine.loads == [("base", "auto")]
    assert env.engine.flags[0][0] == "en"
    env.run(capsys, "transcribe", str(env.media("other")), "--settings", str(settings), "--model", "tiny",
            "--language", "es", "--no-vad", "--word-timestamps")
    assert env.engine.loads[-1] == ("tiny", "auto")
    assert env.engine.flags[-1] == ("es", True, False)
    assert settings.read_text(encoding="utf-8") == before
    assert not (tmp_path / "data" / "settings.json").exists()


def test_folder_is_scanned_recursively_and_mirrored(env: Env, capsys) -> None:
    env.media("a", "lessons")
    env.media("b", "lessons/part2")
    (env.tmp / "lessons" / "notes.txt").write_text("x", encoding="utf-8")
    code, payload, _ = env.run(capsys, "transcribe", str(env.tmp / "lessons"))
    assert code == 0 and payload["summary"]["completed"] == 2
    dirs = {Path(j["output_dir"]).relative_to(env.out).parts[:-1] for j in payload["jobs"]}
    assert dirs == {("lessons",), ("lessons", "part2")}


def test_nonexistent_path_is_an_input_error(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys, "transcribe", "nonexistent.mp4")
    assert code == 2 and payload["error"]["code"] == "invalid_input"
    assert env.engine.loads == []


def test_unsupported_url_and_extension_are_input_errors(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys, "transcribe", "https://example.com/video")
    assert code == 2 and payload["error"]["code"] == "invalid_input"
    text = env.tmp / "notes.txt"
    text.write_text("x", encoding="utf-8")
    code, payload, _ = env.run(capsys, "transcribe", str(text))
    assert code == 2 and payload["error"]["code"] == "invalid_input"


def test_empty_folder_is_an_input_error(env: Env, capsys) -> None:
    (env.tmp / "empty").mkdir()
    code, payload, _ = env.run(capsys, "transcribe", str(env.tmp / "empty"))
    assert code == 2 and payload["error"]["code"] == "invalid_input"


def test_failed_job_exits_1_and_keeps_the_others(env: Env, capsys) -> None:
    env.engine.failing["bad"] = EngineError("El motor falló.")
    code, payload, _ = env.run(capsys, "transcribe", str(env.media("bad")), str(env.media("good")))
    assert code == 1 and payload["ok"] is False
    assert payload["error"]["code"] == "jobs_failed"
    assert payload["summary"]["failed"] == 1 and payload["summary"]["completed"] == 1
    failed = next(j for j in payload["jobs"] if j["status"] == "error")
    assert failed["error"] == "El motor falló." and failed["files"] == {}


def test_duplicate_inputs_are_added_once(env: Env, capsys) -> None:
    media = str(env.media())
    _, payload, _ = env.run(capsys, "transcribe", media, media)
    assert payload["summary"]["total"] == 1


def test_youtube_video_is_probed_and_transcribed(env: Env, capsys) -> None:
    env.probes[URL] = VIDEO
    code, payload, _ = env.run(capsys, "transcribe", URL)
    assert code == 0
    job = payload["jobs"][0]
    assert job["kind"] == "youtube" and job["title"] == "Una charla" and job["status"] == "completed"
    assert env.downloader.calls == [(URL, "audio_transcribe")]


def test_youtube_mode_and_download_only(env: Env, capsys) -> None:
    env.probes[URL] = VIDEO
    code, payload, _ = env.run(capsys, "transcribe", URL, "--mode", "download_only")
    assert code == 0 and env.engine.loads == []
    job = payload["jobs"][0]
    assert job["status"] == "completed" and job["files"] == {}
    assert [Path(p).name for p in job["media"]] == ["abc.m4a"]


def test_playlist_creates_one_job_per_entry_in_a_group_folder(env: Env, capsys) -> None:
    url = "https://www.youtube.com/playlist?list=PL1"
    env.probes[url] = PLAYLIST
    code, payload, _ = env.run(capsys, "transcribe", url)
    assert code == 0 and payload["summary"]["completed"] == 2
    assert {Path(j["output_dir"]).parent.name for j in payload["jobs"]} == {"Curso-[PL1]"}
    assert [Path(j["output_dir"]).name for j in payload["jobs"]] == ["01 - Uno-[v1]", "02 - Dos-[v2]"]


def test_probe_failure_on_transcribe_is_download_failed(env: Env, capsys) -> None:
    env.probes[URL] = DownloadFailed("Sin conexión.")
    code, payload, _ = env.run(capsys, "transcribe", URL)
    assert code == 1 and payload["error"] == {"code": "download_failed", "message": "Sin conexión."}


def test_probe_command_returns_metadata(env: Env, capsys) -> None:
    url = "https://www.youtube.com/playlist?list=PL1"
    env.probes[url] = PLAYLIST
    code, payload, _ = env.run(capsys, "probe", url)
    assert code == 0 and payload["kind"] == "playlist" and payload["unavailable_count"] == 1
    assert payload["entries"][0] == {
        "id": "v1", "title": "Uno", "url": "https://www.youtube.com/watch?v=v1", "duration": 5.0
    }


def test_probe_command_failure_and_bad_url(env: Env, capsys) -> None:
    env.probes[URL] = DownloadFailed("Privado.")
    code, payload, _ = env.run(capsys, "probe", URL)
    assert code == 1 and payload["error"]["code"] == "download_failed"
    code, payload, _ = env.run(capsys, "probe", "not a url")
    assert code == 2 and payload["error"]["code"] == "invalid_input"


def test_progress_streams_ndjson_on_stderr(env: Env, capsys) -> None:
    code, payload, err = env.run(capsys, "transcribe", str(env.media()), "--progress")
    events = [json.loads(line) for line in err.splitlines()]
    assert code == 0 and isinstance(payload, dict)
    kinds = [e["event"] for e in events]
    assert kinds[0] == "job_added" and kinds[-1] == "job_finished"
    assert {"job_updated", "engine", "segment", "notice"} <= set(kinds)
    segment = next(e for e in events if e["event"] == "segment")
    assert (segment["start"], segment["end"], segment["text"]) == (0.0, 1.0, "Hola.")
    assert segment["id"] == payload["jobs"][0]["id"]
    finished = events[-1]
    assert finished["status"] == "completed" and finished["progress"] == 1.0


def test_pretty_indents_output(env: Env, capsys) -> None:
    from whisper_studio import cli

    cli.main(["probe", "x", "--pretty"], env.ctx)
    assert capsys.readouterr().out.startswith("{\n  ")


def test_interrupt_cancels_and_reports_130(env: Env, capsys) -> None:
    env.engine.on_start = _thread.interrupt_main
    env.engine.hold = True
    code, payload, _ = env.run(capsys, "transcribe", str(env.media("a")), str(env.media("b")))
    assert code == 130
    assert payload["ok"] is False and payload["error"]["code"] == "interrupted"
    assert payload["summary"]["cancelled"] == 2


def test_cli_import_never_loads_the_gui() -> None:
    code = (
        "import sys, whisper_studio.cli;"
        "assert not any(m.split('.')[0] in ('tkinter','customtkinter','tkinterdnd2') or m.startswith('whisper_studio.ui') "
        "for m in sys.modules), 'gui imported'"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_path_with_prepends_only_missing_directories(tmp_path: Path) -> None:
    import os

    from whisper_studio.cli.bootstrap import path_with

    a, b = tmp_path / "a", tmp_path / "b"
    existing = os.pathsep.join(["/usr/bin", str(a)])
    assert path_with(existing, [a, b, b]) == os.pathsep.join([str(b), existing])
    assert path_with(existing, [a]) == existing


def test_root_entry_script_runs_the_cli() -> None:
    script = Path(__file__).resolve().parent.parent / "subtitula_cli.py"
    proc = subprocess.run([sys.executable, str(script), "version"], capture_output=True, text=True, check=False)
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["command"] == "version"


class Fatal(BaseException):
    """Escapes the queue's `except Exception` handlers and kills the worker thread."""


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_dead_worker_does_not_hang_and_marks_unfinished_jobs(env: Env, capsys) -> None:
    env.engine.failing["a"] = Fatal()
    code, payload, _ = env.run(capsys, "transcribe", str(env.media("a")), str(env.media("b")))
    assert code == 1 and payload["error"]["code"] == "jobs_failed"
    assert [j["status"] for j in payload["jobs"]] == ["error", "error"]
    assert "stopped unexpectedly" in payload["jobs"][1]["error"]
    assert payload["summary"]["failed"] == 2


def test_interrupt_with_a_stuck_worker_forces_the_exit(env: Env, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    from whisper_studio.cli import runner

    release = threading.Event()
    monkeypatch.setattr(runner, "_INTERRUPT_GRACE_S", 0.3)
    monkeypatch.setattr(runner, "_SHUTDOWN_TIMEOUT_S", 0.1)
    exits: list[int] = []
    env.ctx.hard_exit = exits.append

    def stuck() -> None:
        _thread.interrupt_main()
        release.wait(5)

    env.engine.on_start = stuck
    env.engine.hold = True
    try:
        code, payload, _ = env.run(capsys, "transcribe", str(env.media("a")))
    finally:
        release.set()
    assert code == 130 and exits == [130]
    assert payload["error"]["code"] == "interrupted"


def test_lone_surrogates_in_titles_do_not_break_the_json(env: Env, capsys) -> None:
    from cli_helpers import VIDEO
    from dataclasses import replace

    env.probes[URL] = replace(VIDEO, title="Bad \udcff title")
    code, payload, _ = env.run(capsys, "probe", URL)
    assert code == 0 and payload["title"] == "Bad \udcff title"


def test_usage_error_names_the_subcommand(env: Env, capsys) -> None:
    _, payload, _ = env.run(capsys, "transcribe", "--model", "huge", "x.wav", output=False)
    assert payload["command"] == "transcribe"
    _, payload, _ = env.run(capsys, "--bogus", output=False)
    assert payload["command"] is None


def test_progress_keeps_stderr_pure_ndjson_for_log_records(env: Env, capsys) -> None:
    import logging

    from whisper_studio.logging_setup import get_logger

    root = logging.getLogger("whisper_studio")
    plain = logging.StreamHandler(sys.stderr)
    root.addHandler(plain)
    env.engine.on_start = lambda: get_logger("t").warning("careful")
    try:
        _, _, err = env.run(capsys, "transcribe", str(env.media()), "--progress")
    finally:
        root.removeHandler(plain)
    events = [json.loads(line) for line in err.splitlines()]
    assert {"event": "log", "level": "WARNING", "message": "careful"} in events
