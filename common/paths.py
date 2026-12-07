"""Где лежат файлы программы и данные пользователя.

Два вида путей:

* **ресурсы** (images/, files/) — только для чтения, лежат рядом с кодом,
  а в собранном PyInstaller-приложении — в ``sys._MEIPASS``;
* **данные пользователя** (configuration, reactives.db, saves/, backup/,
  errors.log, import.xlsx, global_reactives.gdb) — в папке, стандартной для ОС:

  - Windows: ``%APPDATA%\\LKMshik``
  - macOS:   ``~/Library/Application Support/LKMshik``
  - Linux:   ``$XDG_DATA_HOME/LKMshik`` (обычно ``~/.local/share/LKMshik``)

  Переменная окружения ``LKMSHIK_DATA_DIR`` переопределяет эту папку
  (тесты, переносная установка, несколько баз).

Раньше всё читалось из текущей папки (cwd). При первом запуске
:func:`ensure_user_data` переносит (копирует) такие данные в новую папку,
а если их нет — кладёт туда данные по умолчанию из поставки.

Модуль не зависит от PyQt5 и при импорте ничего не создаёт на диске.
"""
import logging
import os
import shutil
import sys
import unicodedata
from pathlib import Path
from typing import Iterable, List, Optional

APP_NAME = "LKMshik"
ENV_DATA_DIR = "LKMSHIK_DATA_DIR"

CONFIG_NAME = "configuration"
DATABASE_NAME = "reactives.db"
GLOBAL_DATABASE_NAME = "global_reactives.gdb"
IMPORT_XLSX_NAME = "import.xlsx"
SAVES_NAME = "saves"
BACKUP_NAME = "backup"
LOG_NAME = "errors.log"
PARAMS_NAME = "params"
CURVES_PROJECT = "Тарировочные_кривые"
EXAMPLES_PROJECT = "Примеры"

# Файл-метка: папка данных уже заполнена (миграцией или данными по умолчанию).
SEED_MARKER = ".seeded"

# Что кладём в новую папку данных из поставки.
DEFAULT_FILES = (DATABASE_NAME, IMPORT_XLSX_NAME)
DEFAULT_PROJECTS = (EXAMPLES_PROJECT, CURVES_PROJECT)
# Что переносим из старого расположения (cwd / папка с exe).
LEGACY_FILES = (CONFIG_NAME, DATABASE_NAME, IMPORT_XLSX_NAME, GLOBAL_DATABASE_NAME)
LEGACY_DIRS = (SAVES_NAME,)

_log = logging.getLogger(__name__)

# Откуда при последнем вызове ensure_user_data были перенесены данные (для лога).
last_migration_source: Optional[Path] = None

# Служебные файлы, которые не являются проектами/итерациями.
_SQLITE_SUFFIXES = ("-journal", "-wal", "-shm")


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


# ---------------------------------------------------------------- ресурсы

def resource_dir() -> Path:
    """Папка с images/ и files/ (только чтение)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> str:
    return str(resource_dir().joinpath(*parts))


def image_path(name: str) -> str:
    """Путь к картинке из images/ с прямыми слешами (годится и для QSS ``url()``)."""
    return resource_dir().joinpath("images", name).as_posix()


def defaults_dir() -> Path:
    """Данные по умолчанию (reactives.db, import.xlsx, saves/Примеры...).

    В сборке PyInstaller они лежат в ``defaults/`` (см. main.spec),
    при запуске из исходников — в корне репозитория.
    """
    bundled = resource_dir() / "defaults"
    if bundled.is_dir():
        return bundled
    return resource_dir()


# ---------------------------------------------------------- данные пользователя

def _platform_data_dir() -> Path:
    try:
        from platformdirs import user_data_dir
        return Path(user_data_dir(APP_NAME, appauthor=False, roaming=True))
    except ImportError:  # platformdirs не установлен — та же логика вручную
        if sys.platform == "win32":
            base = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
            return Path(base) / APP_NAME
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / APP_NAME
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
        return Path(base) / APP_NAME


def user_data_dir() -> Path:
    """Папка данных пользователя. Не создаётся — см. :func:`ensure_user_data`."""
    override = os.environ.get(ENV_DATA_DIR)
    if override:
        return Path(override).expanduser().resolve()
    return _platform_data_dir()


def _in_data_dir(*parts: str) -> str:
    return str(user_data_dir().joinpath(*parts))


def config_path() -> str:
    return _in_data_dir(CONFIG_NAME)


def default_database_path() -> str:
    return _in_data_dir(DATABASE_NAME)


def resolve_database_path(value: Optional[str]) -> str:
    """Путь к базе из настроек: относительный (как раньше 'reactives.db') — от папки данных."""
    if not value:
        return default_database_path()
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = user_data_dir() / path
    return str(path)


def global_database_path() -> str:
    return _in_data_dir(GLOBAL_DATABASE_NAME)


def import_xlsx_path() -> str:
    return _in_data_dir(IMPORT_XLSX_NAME)


def log_path() -> str:
    return _in_data_dir(LOG_NAME)


def backup_dir() -> str:
    return _in_data_dir(BACKUP_NAME)


def saves_dir() -> str:
    return _in_data_dir(SAVES_NAME)


def saves_path(project: Optional[str] = None, iteration: Optional[str] = None) -> str:
    """saves/, saves/<проект> или saves/<проект>/<итерация> (файл sqlitedict).

    Замена для ``'saves/' + project + '/' + iteration``.
    """
    parts = [SAVES_NAME]
    if project is not None:
        parts.append(project)
        if iteration is not None:
            parts.append(iteration)
    elif iteration is not None:
        raise ValueError("iteration без project")
    return _in_data_dir(*parts)


def project_params_path(project: str) -> str:
    """saves/<проект>/params — параметры проекта."""
    return saves_path(project, PARAMS_NAME)


def curves_dir() -> str:
    """saves/Тарировочные_кривые."""
    return saves_path(CURVES_PROJECT)


def curve_path(name: str) -> str:
    return saves_path(CURVES_PROJECT, name)


def _visible_entries(folder: str) -> List[str]:
    """Имена в папке без скрытых (.DS_Store, Thumbs.db...) и служебных файлов SQLite.

    Имена приводятся к NFC: macOS может вернуть их в NFD («й» = «и» + «̆»),
    а сравниваем мы их с литералами в коде.
    """
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    result = []
    for name in names:
        if name.startswith(".") or name in ("Thumbs.db", "desktop.ini"):
            continue
        if name.endswith(_SQLITE_SUFFIXES):
            continue
        result.append(unicodedata.normalize("NFC", name))
    return result


def list_projects() -> List[str]:
    """Проекты: подпапки saves/."""
    root = saves_dir()
    return [n for n in _visible_entries(root) if os.path.isdir(os.path.join(root, n))]


def list_iterations(project: str) -> List[str]:
    """Итерации проекта: файлы в saves/<проект>/ кроме params."""
    root = saves_path(project)
    return [n for n in _visible_entries(root)
            if n != PARAMS_NAME and os.path.isfile(os.path.join(root, n))]


def list_curves() -> List[str]:
    return list_iterations(CURVES_PROJECT)


# --------------------------------------------------- первый запуск и миграция

def legacy_dirs() -> List[Path]:
    """Где программа раньше хранила данные: текущая папка и папка с exe/скриптом."""
    candidates = [Path.cwd()]
    if is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir)
        # macOS: ЛКМщик.app/Contents/MacOS/ЛКМщик -> папка, где лежит .app
        if exe_dir.name == "MacOS" and exe_dir.parent.name == "Contents":
            candidates.append(exe_dir.parent.parent.parent)
    result = []
    for c in candidates:
        try:
            c = c.resolve()
        except OSError:
            continue
        if c not in result:
            result.append(c)
    return result


def has_legacy_data(folder: Path) -> bool:
    """В папке есть данные старой версии (настройки, база или сохранения)."""
    folder = Path(folder)
    return ((folder / CONFIG_NAME).is_file()
            or (folder / DATABASE_NAME).is_file()
            or (folder / SAVES_NAME).is_dir())


def _copy_missing(src: Path, dst: Path) -> bool:
    """Скопировать файл или папку, не затирая то, что уже есть."""
    if not src.exists():
        return False
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        copied = False
        for child in src.iterdir():
            if child.name.startswith(".") or child.name == "__pycache__":
                continue
            copied |= _copy_missing(child, dst / child.name)
        return copied
    if dst.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def migrate_legacy(src: Path, dst: Optional[Path] = None) -> bool:
    """Скопировать данные старой версии из src в папку данных. Исходник не трогаем."""
    dst = Path(dst) if dst is not None else user_data_dir()
    src = Path(src)
    copied = False
    for name in LEGACY_FILES:
        copied |= _copy_missing(src / name, dst / name)
    for name in LEGACY_DIRS:
        copied |= _copy_missing(src / name, dst / name)
    return copied


def seed_defaults(dst: Optional[Path] = None, source: Optional[Path] = None) -> bool:
    """Положить данные по умолчанию (только недостающие)."""
    dst = Path(dst) if dst is not None else user_data_dir()
    source = Path(source) if source is not None else defaults_dir()
    copied = False
    for name in DEFAULT_FILES:
        copied |= _copy_missing(source / name, dst / name)
    for project in DEFAULT_PROJECTS:
        copied |= _copy_missing(source / SAVES_NAME / project, dst / SAVES_NAME / project)
    return copied


def ensure_user_data(legacy: Optional[Iterable[Path]] = None) -> Path:
    """Создать и при первом запуске заполнить папку данных. Безопасно вызывать повторно.

    1. Если папка ещё не заполнялась (нет метки ``.seeded``):
       копируем данные старой версии из первой найденной legacy-папки,
       затем докладываем недостающее из данных по умолчанию.
    2. В любом случае гарантируем наличие saves/ и backup/.
    """
    global last_migration_source
    last_migration_source = None
    data = user_data_dir()
    data.mkdir(parents=True, exist_ok=True)
    marker = data / SEED_MARKER
    if not marker.exists():
        sources = legacy_dirs() if legacy is None else [Path(p) for p in legacy]
        for src in sources:
            try:
                same = src.resolve() == data.resolve()
            except OSError:
                same = False
            if not same and has_legacy_data(src):
                if migrate_legacy(src, data):
                    last_migration_source = src
                    _log.info("Данные перенесены из %s в %s", src, data)
                break
        seed_defaults(data)
        marker.write_text("1\n", encoding="utf-8")
    (data / SAVES_NAME).mkdir(exist_ok=True)
    (data / BACKUP_NAME).mkdir(exist_ok=True)
    return data
