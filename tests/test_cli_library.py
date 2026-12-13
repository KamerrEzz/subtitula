import json
import sys
from pathlib import Path

from cli_helpers import Env, env  # noqa: F401
from whisper_studio import __version__
from whisper_studio.diagnostics import CheckResult
from whisper_studio.errors import EngineError


def make_job(root: Path, folder: str, title: str, created_at: str, source: str = "C:/clips/a.wav",
             video_id: str | None = None, segments: bool = False, status: str = "completed") -> Path:
    out = root / folder
    out.mkdir(parents=True)
    meta = {
        "title": title, "source_url": None, "duration": 12.5, "language": "es", "model": "small",
        "created_at": created_at, "status": status, "source": source, "video_id": video_id, "mode": "audio_transcribe",
    }
    if segments:
        meta["segments"] = [{"start": 0.0, "end": 1.0, "text": "Hola"}]
    (out / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    (out / "transcripcion.txt").write_text(f"Texto de {title}", encoding="utf-8")
    (out / "transcripcion.srt").write_text("1", encoding="utf-8")
    return out


def test_list_sorts_newest_first_and_skips_incomplete(env: Env, capsys) -> None:
    make_job(env.out, "old", "Antigua", "2026-01-01T10:00:00")
    make_job(env.out, "group/new", "Nueva Reunión", "2026-03-01T10:00:00", video_id="abc",
             source="https://youtu.be/abc")
    make_job(env.out, "broken", "Rota", "2026-04-01T10:00:00", status="error")
    (env.out / "junk").mkdir()
    (env.out / "junk" / "metadata.json").write_text("not json", encoding="utf-8")
    code, payload, _ = env.run(capsys, "list")
    assert code == 0 and payload["ok"] is True
    assert [i["title"] for i in payload["items"]] == ["Nueva Reunión", "Antigua"]
    first = payload["items"][0]
    assert first["kind"] == "youtube" and first["video_id"] == "abc"
    assert first["duration"] == 12.5 and first["language"] == "es" and first["model"] == "small"
    assert first["output_dir"] == str(env.out / "group" / "new")
    assert set(first["files"]) == {"txt", "srt"}
    assert payload["items"][1]["kind"] == "local"
    assert payload["total"] == 2


def test_list_filters_and_limits(env: Env, capsys) -> None:
    make_job(env.out, "a", "Reunión de ventas", "2026-01-01T10:00:00")
    make_job(env.out, "b", "Clase de Python", "2026-02-01T10:00:00", source="https://youtu.be/zzz")
    make_job(env.out, "c", "Otra", "2026-03-01T10:00:00")
    _, payload, _ = env.run(capsys, "list", "--query", "REUNIÓN")
    assert [i["title"] for i in payload["items"]] == ["Reunión de ventas"]
    _, payload, _ = env.run(capsys, "list", "--query", "zzz")
    assert [i["title"] for i in payload["items"]] == ["Clase de Python"]
    _, payload, _ = env.run(capsys, "list", "--limit", "1")
    assert [i["title"] for i in payload["items"]] == ["Otra"] and payload["total"] == 3


def test_list_missing_output_dir_is_empty(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys, "list")
    assert code == 0 and payload["ok"] is True and payload["items"] == [] and payload["total"] == 0


def test_list_sees_what_transcribe_produced(env: Env, capsys) -> None:
    env.run(capsys, "transcribe", str(env.media("standup")))
    _, payload, _ = env.run(capsys, "list")
    assert [i["title"] for i in payload["items"]] == ["standup"]


def test_show_accepts_dir_metadata_and_transcript_paths(env: Env, capsys) -> None:
    out = make_job(env.out, "job", "Charla", "2026-01-01T10:00:00", segments=True)
    for target in (out, out / "metadata.json", out / "transcripcion.srt"):
        code, payload, _ = env.run(capsys, "show", str(target))
        assert code == 0 and payload["title"] == "Charla"
        assert payload["text"] == "Texto de Charla"
        assert payload["output_dir"] == str(out) and set(payload["files"]) == {"txt", "srt"}
        assert payload["metadata"]["language"] == "es" and "segments" not in payload["metadata"]
        assert "segments" not in payload


def test_show_flags_control_text_and_segments(env: Env, capsys) -> None:
    out = make_job(env.out, "job", "Charla", "2026-01-01T10:00:00", segments=True)
    _, payload, _ = env.run(capsys, "show", str(out), "--no-text", "--segments")
    assert "text" not in payload
    assert payload["segments"] == [{"start": 0.0, "end": 1.0, "text": "Hola"}]
    plain = make_job(env.out, "plain", "Sin segmentos", "2026-01-02T10:00:00")
    _, payload, _ = env.run(capsys, "show", str(plain), "--segments")
    assert payload["segments"] is None


def test_show_not_found(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys, "show", str(env.tmp / "nowhere"))
    assert code == 2 and payload["error"]["code"] == "not_found"
    (env.tmp / "empty").mkdir()
    code, payload, _ = env.run(capsys, "show", str(env.tmp / "empty"))
    assert code == 2 and payload["error"]["code"] == "not_found"


def test_models_lists_installed_from_the_data_dir(env: Env, capsys, tmp_path: Path) -> None:
    snap = tmp_path / "data" / "models" / "models--Systran--faster-whisper-tiny" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "model.bin").write_bytes(b"x")
    (tmp_path / "data" / "models" / "models--Systran--faster-whisper-base").mkdir()
    code, payload, _ = env.run(capsys, "models")
    assert code == 0
    by_name = {m["name"]: m for m in payload["models"]}
    assert list(by_name) == ["tiny", "base", "small", "medium", "large-v3"]
    assert by_name["tiny"]["installed"] is True
    assert by_name["base"]["installed"] is False
    assert by_name["tiny"]["path"].endswith("models--Systran--faster-whisper-tiny")
    assert payload["data_dir"] == str(tmp_path / "data")
    assert payload["default_model"] == "small"


def test_models_download_uses_the_injected_downloader(env: Env, capsys) -> None:
    code, payload, err = env.run(capsys, "models", "--download", "tiny")
    assert code == 0 and env.downloaded == ["tiny"]
    assert payload["downloaded"] == {"name": "tiny", "path": str(env.tmp / "data" / "models" / "tiny")}
    assert "tiny" in err


def test_models_download_failure(env: Env, capsys) -> None:
    def boom(name: str) -> str:
        raise RuntimeError("offline")

    env.ctx.model_downloader = boom
    code, payload, _ = env.run(capsys, "models", "--download", "tiny")
    assert code == 1 and payload["error"]["code"] == "download_failed"
    code, payload, _ = env.run(capsys, "models", "--download", "huge")
    assert code == 2 and payload["error"]["code"] == "usage_error"


def test_doctor_reports_checks_and_paths(env: Env, capsys) -> None:
    env.checks = [CheckResult("Python", True, "ok"), CheckResult("GPU", None, "none", "install drivers")]
    code, payload, _ = env.run(capsys, "doctor", "--deep-cuda")
    assert code == 0 and payload["ok"] is True and env.deep_cuda is True
    assert payload["checks"][1] == {"name": "GPU", "ok": None, "detail": "none", "fix": "install drivers"}
    assert payload["paths"]["data_dir"] == str(env.tmp / "data")
    assert {"output_dir", "settings"} <= set(payload["paths"])
    assert payload["platform"] == sys.platform and payload["frozen"] is False and "ffmpeg" in payload


def test_doctor_fails_when_a_check_fails(env: Env, capsys) -> None:
    env.checks = [CheckResult("FFmpeg", False, "missing", "install it")]
    code, payload, _ = env.run(capsys, "doctor")
    assert code == 1 and payload["ok"] is False and payload["error"]["code"] == "checks_failed"
    assert payload["checks"][0]["ok"] is False


def test_version(env: Env, capsys) -> None:
    code, payload, _ = env.run(capsys, "version")
    assert code == 0 and payload["version"] == __version__
    assert payload["python"].startswith("3.") and payload["platform"] == sys.platform
    assert payload["frozen"] is False and payload["executable"] == sys.executable


def test_list_limit_zero_means_unlimited_and_negative_is_rejected(env: Env, capsys) -> None:
    make_job(env.out, "a", "A", "2026-01-01T10:00:00")
    make_job(env.out, "b", "B", "2026-01-02T10:00:00")
    _, payload, _ = env.run(capsys, "list", "--limit", "0")
    assert len(payload["items"]) == 2
    code, payload, _ = env.run(capsys, "list", "--limit", "-1")
    assert code == 2 and payload["error"]["code"] == "usage_error"
