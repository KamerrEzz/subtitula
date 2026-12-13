from pathlib import Path

import pytest

from whisper_studio import paths
from whisper_studio.models import PlaylistSlot


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('a<b>c:d"e/f\\g|h?i*j', "abcdefghij"),
        ("  hola   mundo  ", "hola mundo"),
        ("video...", "video"),
        ("name. . ", "name"),
        ("CON", "_CON"),
        ("con", "_con"),
        ("LPT3", "_LPT3"),
        ("com1.txt", "_com1.txt"),
        ("", "sin-titulo"),
        ("???", "sin-titulo"),
        ("a\x00b\x1fc", "abc"),
    ],
)
def test_sanitize_filename(raw: str, expected: str) -> None:
    assert paths.sanitize_filename(raw) == expected


def test_sanitize_truncates_and_strips_trailing() -> None:
    out = paths.sanitize_filename("x" * 50 + " " + "y" * 100, max_len=51)
    assert len(out) <= 51
    assert not out.endswith(" ")


def test_job_output_dir(tmp_path: Path) -> None:
    d = paths.job_output_dir(tmp_path, "Mi: video?", "abc123")
    assert d == tmp_path / "Mi video-[abc123]"


def test_job_output_dir_groups_playlist_videos_in_one_numbered_folder(tmp_path: Path) -> None:
    slot = PlaylistSlot(id="PL1", title="Curso: Sivod", index=3, total=12)
    d = paths.job_output_dir(tmp_path, "Mi video", "abc", slot)
    assert d == tmp_path / "Curso Sivod-[PL1]" / "03 - Mi video-[abc]"


def test_job_output_dir_mirrors_the_added_folder_for_local_files(tmp_path: Path) -> None:
    d = paths.job_output_dir(tmp_path, "M0S1-intro", "f1", folder=("git", "modulo:1"))
    assert d == tmp_path / "git" / "modulo1" / "M0S1-intro-[f1]"


def test_job_output_dir_pads_the_number_to_the_playlist_size(tmp_path: Path) -> None:
    slot = PlaylistSlot(id="PL1", title="Curso", index=7, total=120)
    assert paths.job_output_dir(tmp_path, "V", "x", slot).name == "007 - V-[x]"


def test_unique_path(tmp_path: Path) -> None:
    p = tmp_path / "a.txt"
    assert paths.unique_path(p) == p
    p.write_text("x")
    assert paths.unique_path(p) == tmp_path / "a (2).txt"
    (tmp_path / "a (2).txt").write_text("x")
    assert paths.unique_path(p) == tmp_path / "a (3).txt"


def test_atomic_write_text(tmp_path: Path) -> None:
    p = tmp_path / "sub" / "f.txt"
    paths.atomic_write_text(p, "héllo")
    assert p.read_text(encoding="utf-8") == "héllo"
    paths.atomic_write_text(p, "new")
    assert p.read_text(encoding="utf-8") == "new"
    assert [x.name for x in p.parent.iterdir()] == ["f.txt"]


def test_app_dirs() -> None:
    assert paths.data_dir() == paths.app_root() / "data"
    assert paths.default_output_dir() == paths.app_root() / "outputs"
    assert (paths.app_root() / "pyproject.toml").exists()


def test_dev_dirs_stay_inside_the_repo() -> None:
    assert paths.data_dir(frozen=False) == paths.app_root() / "data"
    assert paths.default_output_dir(frozen=False) == paths.app_root() / "outputs"


def test_frozen_data_dir_uses_localappdata(tmp_path: Path) -> None:
    env = {"LOCALAPPDATA": str(tmp_path / "Local")}
    assert paths.data_dir(frozen=True, env=env) == tmp_path / "Local" / "Subtitula"


def test_frozen_data_dir_falls_back_to_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda cls: tmp_path))
    assert paths.data_dir(frozen=True, env={}) == tmp_path / "AppData" / "Local" / "Subtitula"


def test_frozen_output_dir_is_under_user_videos(tmp_path: Path) -> None:
    env = {"USERPROFILE": str(tmp_path)}
    out = paths.default_output_dir(frozen=True, env=env)
    assert out == tmp_path / "Videos" / "Subtitula"
    assert not out.exists()


def test_frozen_output_dir_falls_back_to_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda cls: tmp_path))
    assert paths.default_output_dir(frozen=True, env={}) == tmp_path / "Videos" / "Subtitula"


def test_is_frozen_reads_sys_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(paths.sys, "frozen", raising=False)
    assert paths.is_frozen() is False
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    assert paths.is_frozen() is True


def test_bundled_bin_dir_only_when_frozen(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "bin").mkdir()
    monkeypatch.setattr(paths.sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.bundled_bin_dir(frozen=False) is None
    assert paths.bundled_bin_dir(frozen=True) == tmp_path / "bin"


def test_bundled_bin_dir_missing_returns_none(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(paths.sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.bundled_bin_dir(frozen=True) is None


def test_package_version_matches_pyproject() -> None:
    import tomllib

    from whisper_studio import __version__

    pyproject = tomllib.loads((paths.app_root() / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == __version__


def _legacy_env(tmp_path: Path) -> dict[str, str]:
    return {"LOCALAPPDATA": str(tmp_path / "Local")}


def test_migration_moves_legacy_dir_with_its_content(tmp_path: Path) -> None:
    legacy = tmp_path / "Local" / "YouTubeWhisperStudio"
    (legacy / "models").mkdir(parents=True)
    (legacy / "models" / "tiny.bin").write_bytes(b"model")
    (legacy / "settings.json").write_text("{}", encoding="utf-8")

    outcome = paths.migrate_legacy_data_dir(frozen=True, env=_legacy_env(tmp_path))

    assert outcome == "migrated"
    assert not legacy.exists()
    assert (tmp_path / "Local" / "Subtitula" / "models" / "tiny.bin").read_bytes() == b"model"
    assert (tmp_path / "Local" / "Subtitula" / "settings.json").exists()


def test_migration_is_noop_when_new_dir_exists(tmp_path: Path) -> None:
    legacy = tmp_path / "Local" / "YouTubeWhisperStudio"
    legacy.mkdir(parents=True)
    (legacy / "keep.txt").write_text("x", encoding="utf-8")
    (tmp_path / "Local" / "Subtitula").mkdir()

    assert paths.migrate_legacy_data_dir(frozen=True, env=_legacy_env(tmp_path)) == "not_needed"
    assert (legacy / "keep.txt").exists()


def test_migration_is_noop_without_legacy_dir(tmp_path: Path) -> None:
    (tmp_path / "Local").mkdir()
    assert paths.migrate_legacy_data_dir(frozen=True, env=_legacy_env(tmp_path)) == "not_needed"
    assert not (tmp_path / "Local" / "Subtitula").exists()


def test_migration_is_skipped_when_not_frozen(tmp_path: Path) -> None:
    legacy = tmp_path / "Local" / "YouTubeWhisperStudio"
    legacy.mkdir(parents=True)
    assert paths.migrate_legacy_data_dir(frozen=False, env=_legacy_env(tmp_path)) == "not_needed"
    assert legacy.exists()


def test_migration_failure_never_deletes_old_data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    legacy = tmp_path / "Local" / "YouTubeWhisperStudio"
    legacy.mkdir(parents=True)
    (legacy / "keep.txt").write_text("x", encoding="utf-8")

    def locked(self: Path, target: Path) -> Path:
        raise PermissionError("in use")

    monkeypatch.setattr(paths.Path, "rename", locked)

    assert paths.migrate_legacy_data_dir(frozen=True, env=_legacy_env(tmp_path)) == "failed"
    assert (legacy / "keep.txt").exists()
    assert not (tmp_path / "Local" / "Subtitula").exists()


LONG_PLAYLIST = PlaylistSlot(id="PLV4N6aVC6wjc", title="Curso de OpenCode — Agentes de IA para Programar", index=31, total=40)
LONG_TITLE = "M10S3 - MakeFile con IA comandos para todo el equipo | Opencode y mucho texto más largo todavía"
BASE = "C:/Users/kamer/Videos/Subtitula"


def test_job_output_dir_stays_within_the_path_budget() -> None:
    d = paths.job_output_dir(BASE, LONG_TITLE, "_KoJ_fs0GhU", LONG_PLAYLIST)
    assert len(str(d)) <= paths.MAX_OUTPUT_DIR_LEN
    assert d.name.startswith("31 - M10S3") and d.name.endswith("-[_KoJ_fs0GhU]")


def test_long_titles_never_change_the_shared_group_folder() -> None:
    short = paths.job_output_dir(BASE, "Intro", "a", LONG_PLAYLIST)
    long = paths.job_output_dir(BASE, LONG_TITLE, "b", LONG_PLAYLIST)
    assert short.parent == long.parent
    groups = ("x" * 70, "y" * 70)
    assert paths.job_output_dir(BASE, LONG_TITLE, "c", folder=groups).parent == paths.job_output_dir(BASE, "v", "d", folder=groups).parent


def test_a_typical_playlist_keeps_its_folder_name() -> None:
    d = paths.job_output_dir(BASE, LONG_TITLE, "x", LONG_PLAYLIST)
    assert d.parent.name == "Curso de OpenCode — Agentes de IA para Programar-[PLV4N6aVC6wjc]"


def test_env_overrides_win_in_every_mode(tmp_path: Path) -> None:
    env = {"SUBTITULA_DATA_DIR": str(tmp_path / "d"), "SUBTITULA_OUTPUT_DIR": str(tmp_path / "o")}
    for frozen in (True, False):
        assert paths.data_dir(frozen=frozen, env=env) == tmp_path / "d"
        assert paths.default_output_dir(frozen=frozen, env=env) == tmp_path / "o"


def test_blank_env_override_is_ignored(tmp_path: Path) -> None:
    env = {"SUBTITULA_DATA_DIR": "  ", "LOCALAPPDATA": str(tmp_path)}
    assert paths.data_dir(frozen=True, env=env) == tmp_path / "Subtitula"


@pytest.fixture
def installed_package(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(paths, "app_root", lambda: tmp_path / "site-packages")
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    return tmp_path


def test_package_install_on_windows_uses_localappdata(installed_package: Path) -> None:
    env = {"LOCALAPPDATA": str(installed_package / "Local"), "USERPROFILE": str(installed_package / "profile")}
    assert paths.data_dir(frozen=False, env=env, platform="win32") == installed_package / "Local" / "Subtitula"
    assert (
        paths.default_output_dir(frozen=False, env=env, platform="win32")
        == installed_package / "profile" / "Videos" / "Subtitula"
    )


def test_package_install_on_linux_follows_xdg(installed_package: Path) -> None:
    env = {"XDG_DATA_HOME": str(installed_package / "xdg")}
    assert paths.data_dir(frozen=False, env=env, platform="linux") == installed_package / "xdg" / "subtitula"
    assert (
        paths.default_output_dir(frozen=False, env=env, platform="linux")
        == installed_package / "home" / "Videos" / "Subtitula"
    )


def test_package_install_on_linux_without_xdg_uses_local_share(installed_package: Path) -> None:
    assert (
        paths.data_dir(frozen=False, env={}, platform="linux")
        == installed_package / "home" / ".local" / "share" / "subtitula"
    )


def test_package_install_on_macos_uses_application_support(installed_package: Path) -> None:
    assert (
        paths.data_dir(frozen=False, env={}, platform="darwin")
        == installed_package / "home" / "Library" / "Application Support" / "Subtitula"
    )


def test_repo_checkout_keeps_local_dirs_on_every_platform() -> None:
    for platform in ("win32", "linux", "darwin"):
        assert paths.data_dir(frozen=False, env={}, platform=platform) == paths.app_root() / "data"
        assert paths.default_output_dir(frozen=False, env={}, platform=platform) == paths.app_root() / "outputs"


def test_env_overrides_expand_the_home_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    env = {"SUBTITULA_DATA_DIR": "~/d", "SUBTITULA_OUTPUT_DIR": "~/o"}
    assert paths.data_dir(frozen=False, env=env) == tmp_path / "d"
    assert paths.default_output_dir(frozen=False, env=env) == tmp_path / "o"


def test_migration_is_skipped_when_the_data_dir_is_overridden(tmp_path: Path) -> None:
    legacy = tmp_path / "Local" / "YouTubeWhisperStudio"
    legacy.mkdir(parents=True)
    env = {**_legacy_env(tmp_path), "SUBTITULA_DATA_DIR": str(tmp_path / "custom")}
    assert paths.migrate_legacy_data_dir(frozen=True, env=env) == "not_needed"
    assert legacy.exists()
