"""common/paths.py: где лежат ресурсы и данные пользователя, первый запуск и миграция.

Без PyQt5: только файловая логика во временных папках.
"""
import sys
import unicodedata
from pathlib import Path

import pytest

from common import paths


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(d))
    return d


def make_defaults(root: Path) -> Path:
    (root / "saves" / paths.EXAMPLES_PROJECT).mkdir(parents=True)
    (root / "saves" / paths.EXAMPLES_PROJECT / "params").write_bytes(b"example-params")
    (root / "saves" / paths.CURVES_PROJECT).mkdir(parents=True)
    (root / "saves" / paths.CURVES_PROJECT / "params").write_bytes(b"curves-params")
    (root / "reactives.db").write_bytes(b"default-db")
    (root / "import.xlsx").write_bytes(b"xlsx")
    return root


def test_env_override(data_dir):
    assert paths.user_data_dir() == data_dir.resolve()
    assert paths.config_path() == str(data_dir.resolve() / "configuration")
    assert paths.saves_dir() == str(data_dir.resolve() / "saves")


def test_platform_dir_without_override(monkeypatch):
    monkeypatch.delenv(paths.ENV_DATA_DIR, raising=False)
    d = paths.user_data_dir()
    assert d.name == paths.APP_NAME
    if sys.platform == "darwin":
        assert d.parent == Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        assert "AppData" in str(d) or "APPDATA" in str(d).upper()


def test_saves_path(data_dir):
    root = data_dir.resolve() / "saves"
    assert paths.saves_path() == str(root)
    assert paths.saves_path("Проект") == str(root / "Проект")
    assert paths.saves_path("Проект", "Итерация 1") == str(root / "Проект" / "Итерация 1")
    assert paths.project_params_path("Проект") == str(root / "Проект" / "params")
    assert paths.curve_path("Кривая") == str(root / paths.CURVES_PROJECT / "Кривая")
    with pytest.raises(ValueError):
        paths.saves_path(iteration="x")


def test_resolve_database_path(data_dir, tmp_path):
    base = data_dir.resolve()
    assert paths.resolve_database_path(None) == str(base / "reactives.db")
    assert paths.resolve_database_path("reactives.db") == str(base / "reactives.db")
    other = tmp_path / "other.db"
    assert paths.resolve_database_path(str(other)) == str(other)


def test_resources_exist():
    assert Path(paths.resource_path("images", "icon.png")).is_file()
    assert Path(paths.resource_path("files", "Roboto-Regular.ttf")).is_file()
    assert "\\" not in paths.image_path("icon.png")


def test_no_side_effects_on_import(tmp_path, monkeypatch):
    """Импорт settings не создаёт файл configuration (ни в cwd, ни в папке данных)."""
    import importlib
    pytest.importorskip("sqlitedict")
    pytest.importorskip("Crypto")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    import common.settings as settings
    importlib.reload(settings)
    assert not (tmp_path / "configuration").exists()
    assert not (tmp_path / "data").exists()


def test_first_run_seeds_defaults(data_dir, tmp_path, monkeypatch):
    defaults = make_defaults(tmp_path / "bundle")
    monkeypatch.setattr(paths, "defaults_dir", lambda: defaults)
    empty_cwd = tmp_path / "cwd"
    empty_cwd.mkdir()

    result = paths.ensure_user_data(legacy=[empty_cwd])

    assert result == data_dir.resolve()
    assert (data_dir / "reactives.db").read_bytes() == b"default-db"
    assert (data_dir / "import.xlsx").exists()
    assert (data_dir / "saves" / paths.EXAMPLES_PROJECT / "params").read_bytes() == b"example-params"
    assert (data_dir / "saves" / paths.CURVES_PROJECT / "params").exists()
    assert (data_dir / "backup").is_dir()
    assert (data_dir / paths.SEED_MARKER).exists()
    assert set(paths.list_projects()) == {paths.EXAMPLES_PROJECT, paths.CURVES_PROJECT}


def test_migrates_legacy_data_without_overwriting(data_dir, tmp_path, monkeypatch):
    defaults = make_defaults(tmp_path / "bundle")
    monkeypatch.setattr(paths, "defaults_dir", lambda: defaults)
    legacy = tmp_path / "old"
    (legacy / "saves" / "Мой проект").mkdir(parents=True)
    (legacy / "saves" / "Мой проект" / "params").write_bytes(b"mine")
    (legacy / "saves" / "Мой проект" / "Итерация").write_bytes(b"iter")
    (legacy / "reactives.db").write_bytes(b"my-db")
    (legacy / "configuration").write_bytes(b"cfg")

    paths.ensure_user_data(legacy=[tmp_path / "nothing-here", legacy])

    assert paths.last_migration_source == legacy
    assert (data_dir / "reactives.db").read_bytes() == b"my-db"  # не затёрто данными по умолчанию
    assert (data_dir / "configuration").read_bytes() == b"cfg"
    assert paths.list_iterations("Мой проект") == ["Итерация"]
    # недостающее доложено из поставки
    assert (data_dir / "saves" / paths.EXAMPLES_PROJECT / "params").exists()
    # исходные данные не тронуты
    assert (legacy / "reactives.db").read_bytes() == b"my-db"


def test_seed_only_once(data_dir, tmp_path, monkeypatch):
    defaults = make_defaults(tmp_path / "bundle")
    monkeypatch.setattr(paths, "defaults_dir", lambda: defaults)
    paths.ensure_user_data(legacy=[])
    # пользователь удалил проект с примерами — повторный запуск не возвращает его
    import shutil
    shutil.rmtree(data_dir / "saves" / paths.EXAMPLES_PROJECT)
    (data_dir / "reactives.db").write_bytes(b"changed")
    paths.ensure_user_data(legacy=[])
    assert not (data_dir / "saves" / paths.EXAMPLES_PROJECT).exists()
    assert (data_dir / "reactives.db").read_bytes() == b"changed"


def test_data_dir_is_not_its_own_legacy_source(data_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "defaults_dir", lambda: tmp_path / "no-defaults")
    data_dir.mkdir()
    (data_dir / "reactives.db").write_bytes(b"db")
    paths.ensure_user_data(legacy=[data_dir])
    assert paths.last_migration_source != data_dir
    assert (data_dir / "reactives.db").read_bytes() == b"db"


def test_listing_skips_hidden_and_service_files(data_dir):
    project = data_dir / "saves" / "П"
    project.mkdir(parents=True)
    for name in ("params", "итерация", ".DS_Store", "итерация-journal", "Thumbs.db"):
        (project / name).write_bytes(b"")
    (data_dir / "saves" / ".DS_Store").write_bytes(b"")
    (data_dir / "saves" / "файл-не-проект").write_bytes(b"")
    assert paths.list_projects() == ["П"]
    assert paths.list_iterations("П") == ["итерация"]
    assert paths.list_iterations("нет такого") == []


def test_listing_normalizes_to_nfc(data_dir):
    nfd = unicodedata.normalize("NFD", "Новый")  # «й» в NFD — две кодовые точки
    project = data_dir / "saves" / nfd
    project.mkdir(parents=True)
    assert paths.list_projects() == [unicodedata.normalize("NFC", "Новый")]
