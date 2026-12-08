"""Корзина: удалённое можно восстановить (U-05).

Корзина лежит в папке данных пользователя: ``<папка данных>/trash/``.
Вместо ``shutil.rmtree`` / ``os.remove`` / ``del sqlitedict[key]`` вызывайте:

    from common import trash

    # проект (папка saves/<проект>)
    item = trash.move_to_trash(paths.saves_path(name), kind=trash.KIND_PROJECT, label=name)
    # итерация (файл sqlitedict saves/<проект>/<итерация>)
    item = trash.move_to_trash(paths.saves_path(project, it), kind=trash.KIND_ITERATION,
                               label=f"{project} / {it}")
    # рецептура (ключ внутри файла итерации)
    item = trash.delete_key(paths.saves_path(project, it), recipe_name, kind=trash.KIND_RECIPE,
                            label=f"{project} / {it} / {recipe_name}")
    # «Отменить» в тосте:
    restored = trash.restore(item)        # -> TrashItem: где оказалось восстановленное

Устройство::

    trash/
      index.json                 # сводный список (пишется атомарно)
      <id>/item.json             # метаданные элемента (источник истины для index.json)
      <id>/payload/<имя>         # перемещённый файл или папка (+ -wal/-shm/-journal)
      <id>/value.sqlite          # для удалённого ключа SqliteDict: значение под ключом "value"

Модуль без Qt. Имена приводятся к NFC (macOS может отдавать NFD).
Операции атомарны настолько, насколько позволяет ФС: сначала пишутся метаданные,
затем переносится содержимое (``os.replace``/``shutil.move``); при ошибке всё откатывается.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import shutil
import tempfile
import threading
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import List, Optional, Union

from common import paths

TRASH_NAME = "trash"
INDEX_NAME = "index.json"
ITEM_META = "item.json"
PAYLOAD_DIR = "payload"
VALUE_FILE = "value.sqlite"
VALUE_KEY = "value"
DEFAULT_KEEP_DAYS = 30

KIND_PROJECT = "project"
KIND_ITERATION = "iteration"
KIND_RECIPE = "recipe"
KIND_COMPONENT = "component"
KIND_FILE = "file"

# Служебные файлы SQLite, которые переносятся вместе с файлом базы.
_SQLITE_SIDECARS = ("-journal", "-wal", "-shm")
_INDEX_VERSION = 1
_lock = threading.RLock()
_log = logging.getLogger(__name__)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _now() -> _dt.datetime:
    return _dt.datetime.now().astimezone()


@dataclass(frozen=True)
class TrashItem:
    """Элемент корзины.

    ``original_path`` — откуда удалено (для ключа — путь к файлу SqliteDict);
    ``key`` — ключ SqliteDict, если удалялся ключ, иначе None.
    После :func:`restore` возвращается копия, где ``original_path``/``key`` указывают,
    куда фактически восстановлено (может отличаться при совпадении имён).
    """
    id: str
    kind: str
    label: str
    original_path: str
    deleted_at: str                     # ISO 8601 с часовым поясом
    is_dir: bool = False
    key: Optional[str] = None
    stored_name: Optional[str] = None   # имя внутри payload/ (для файлов и папок)
    sidecars: List[str] = field(default_factory=list)

    @property
    def is_key(self) -> bool:
        return self.key is not None

    @property
    def deleted_datetime(self) -> _dt.datetime:
        return _dt.datetime.fromisoformat(self.deleted_at)

    @property
    def name(self) -> str:
        """Короткое имя: ключ или последний компонент пути."""
        return self.key if self.key is not None else Path(self.original_path).name

    @classmethod
    def from_dict(cls, data: dict) -> "TrashItem":
        known = {f for f in cls.__dataclass_fields__}
        data = {k: v for k, v in data.items() if k in known}
        data["sidecars"] = list(data.get("sidecars") or [])
        return cls(**data)


class TrashError(Exception):
    pass


# ------------------------------------------------------------------ пути

def trash_dir() -> Path:
    return paths.user_data_dir() / TRASH_NAME


def _item_dir(item_id: str) -> Path:
    if not item_id or "/" in item_id or "\\" in item_id or item_id.startswith("."):
        raise TrashError(f"Некорректный id элемента корзины: {item_id!r}")
    return trash_dir() / item_id


def item_path(item: Union[TrashItem, str]) -> Path:
    """Где в корзине лежит содержимое элемента (файл/папка или value.sqlite)."""
    item = _resolve(item)
    base = _item_dir(item.id)
    if item.is_key:
        return base / VALUE_FILE
    return base / PAYLOAD_DIR / (item.stored_name or Path(item.original_path).name)


# ------------------------------------------------------- атомарная запись

def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ индекс

def _scan_items() -> List[TrashItem]:
    """Собрать элементы по item.json в подпапках (источник истины)."""
    root = trash_dir()
    items = []
    if not root.is_dir():
        return items
    for child in root.iterdir():
        if not child.is_dir() or child.name.startswith("."):
            continue
        meta = child / ITEM_META
        try:
            item = TrashItem.from_dict(_read_json(meta))
        except (OSError, ValueError, TypeError):
            continue
        if _payload_exists(item):
            items.append(item)
    return items


def _payload_exists(item: TrashItem) -> bool:
    try:
        return item_path(item).exists()
    except TrashError:
        return False


def _write_index(items: List[TrashItem]) -> None:
    _atomic_write_json(trash_dir() / INDEX_NAME,
                       {"version": _INDEX_VERSION, "items": [asdict(i) for i in items]})


def _load_index() -> List[TrashItem]:
    """Элементы из index.json, сверенные с содержимым папки; индекс чинится при расхождении."""
    index_file = trash_dir() / INDEX_NAME
    try:
        raw = _read_json(index_file)
        indexed = [TrashItem.from_dict(d) for d in raw.get("items", [])]
    except (OSError, ValueError, TypeError, AttributeError):
        indexed = None
    scanned = _scan_items()
    if indexed is not None:
        scanned_ids = {i.id for i in scanned}
        indexed_ids = {i.id for i in indexed}
        if scanned_ids == indexed_ids:
            return indexed
    if trash_dir().is_dir():
        try:
            _write_index(scanned)
        except OSError:
            _log.warning("Не удалось обновить индекс корзины", exc_info=True)
    return scanned


def _add_to_index(item: TrashItem) -> None:
    items = [i for i in _load_index() if i.id != item.id]
    items.append(item)
    _write_index(items)


def _remove_from_index(item_id: str) -> None:
    items = [i for i in _load_index() if i.id != item_id]
    _write_index(items)


def _resolve(item: Union[TrashItem, str]) -> TrashItem:
    if isinstance(item, TrashItem):
        return item
    for i in _load_index():
        if i.id == item:
            return i
    raise TrashError(f"В корзине нет элемента {item!r}")


def _fresh(item: Union[TrashItem, str]) -> TrashItem:
    """Запись из индекса по id: у объекта, сохранённого раньше (например, в кнопке «Отменить»),
    путь мог устареть после :func:`relocate`."""
    item_id = item.id if isinstance(item, TrashItem) else item
    for i in _load_index():
        if i.id == item_id:
            return i
    return _resolve(item)


def _new_id() -> str:
    return _now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]


# ------------------------------------------------------------------ API

def move_to_trash(path: Union[str, os.PathLike], kind: str = KIND_FILE,
                  label: Optional[str] = None) -> TrashItem:
    """Переместить файл или папку в корзину. Для файла SQLite переносятся и -wal/-shm/-journal.

    :raises FileNotFoundError: если пути нет.
    :raises TrashError: если путь — сама корзина или внутри неё.
    """
    src = Path(os.fspath(path))
    if not src.exists() and not src.is_symlink():
        raise FileNotFoundError(str(src))
    src_abs = Path(os.path.abspath(src))
    root = Path(os.path.abspath(trash_dir()))
    if src_abs == root or root in src_abs.parents:
        raise TrashError("Нельзя переместить в корзину саму корзину или её содержимое")

    with _lock:
        item_id = _new_id()
        base = _item_dir(item_id)
        stored_name = _nfc(src_abs.name)
        is_dir = src_abs.is_dir() and not src_abs.is_symlink()
        sidecars = [] if is_dir else [s for s in _SQLITE_SIDECARS
                                      if Path(str(src_abs) + s).exists()]
        item = TrashItem(id=item_id, kind=kind, label=_nfc(label if label is not None else src_abs.name),
                         original_path=str(src_abs), deleted_at=_now().isoformat(timespec="seconds"),
                         is_dir=is_dir, stored_name=stored_name, sidecars=sidecars)
        payload = base / PAYLOAD_DIR
        payload.mkdir(parents=True)
        moved = []
        try:
            _atomic_write_json(base / ITEM_META, asdict(item))
            dst = payload / stored_name
            shutil.move(str(src_abs), str(dst))
            moved.append((src_abs, dst))
            for s in sidecars:
                s_src = Path(str(src_abs) + s)
                s_dst = Path(str(dst) + s)
                if s_src.exists():
                    shutil.move(str(s_src), str(s_dst))
                    moved.append((s_src, s_dst))
            _add_to_index(item)
        except BaseException:
            for orig, dst in reversed(moved):
                try:
                    shutil.move(str(dst), str(orig))
                except OSError:
                    _log.error("Откат корзины: не удалось вернуть %s", orig, exc_info=True)
            shutil.rmtree(base, ignore_errors=True)
            raise
    _log.info("В корзину: %s (%s)", item.original_path, item.kind)
    return item


def delete_key(sqlite_path: Union[str, os.PathLike], key: str, kind: str = KIND_RECIPE,
               label: Optional[str] = None, tablename: str = "unnamed") -> TrashItem:
    """Удалить ключ из файла SqliteDict с возможностью отмены (рецептура в файле итерации).

    Значение сначала сохраняется в корзину, потом ключ удаляется из файла.
    Ключ ищется как есть, затем в NFC/NFD-формах.

    :raises KeyError: если ключа нет.
    """
    from sqlitedict import SqliteDict

    sqlite_path = os.path.abspath(os.fspath(sqlite_path))
    if not os.path.isfile(sqlite_path):
        raise FileNotFoundError(sqlite_path)
    with _lock:
        with SqliteDict(sqlite_path, tablename=tablename) as db:
            real_key = _find_key(db, key)
            value = db[real_key]
        item_id = _new_id()
        base = _item_dir(item_id)
        base.mkdir(parents=True)
        item = TrashItem(id=item_id, kind=kind,
                         label=_nfc(label if label is not None else real_key),
                         original_path=sqlite_path, deleted_at=_now().isoformat(timespec="seconds"),
                         key=real_key, stored_name=tablename)
        try:
            with SqliteDict(str(base / VALUE_FILE)) as store:
                store[VALUE_KEY] = value
                store.commit()
            _atomic_write_json(base / ITEM_META, asdict(item))
            _add_to_index(item)
        except BaseException:
            shutil.rmtree(base, ignore_errors=True)
            raise
        try:
            with SqliteDict(sqlite_path, tablename=tablename) as db:
                del db[real_key]
                db.commit()
        except BaseException:
            _discard(item)
            raise
    _log.info("В корзину: ключ %r из %s", real_key, sqlite_path)
    return item


def _find_key(db, key: str) -> str:
    for candidate in dict.fromkeys((key, _nfc(key), unicodedata.normalize("NFD", key))):
        if candidate in db:
            return candidate
    raise KeyError(key)


def _unique_path(path: Path) -> Path:
    """«Имя», затем «Имя (восстановлено)», «Имя (восстановлено 2)» … — чтобы ничего не затереть."""
    if not path.exists() and not path.is_symlink():
        return path
    # Суффикс не выделяем: у итераций нет расширения, а точка бывает в имени («Итерация 1.2»).
    n = 1
    while True:
        tag = " (восстановлено)" if n == 1 else f" (восстановлено {n})"
        candidate = path.with_name(f"{path.name}{tag}")
        if not candidate.exists() and not any(Path(str(candidate) + s).exists() for s in _SQLITE_SIDECARS):
            return candidate
        n += 1


def _unique_key(db, key: str) -> str:
    if key not in db:
        return key
    n = 1
    while True:
        candidate = f"{key} (восстановлено)" if n == 1 else f"{key} (восстановлено {n})"
        if candidate not in db:
            return candidate
        n += 1


def restore(item: Union[TrashItem, str]) -> TrashItem:
    """Вернуть элемент на место. Если имя занято — рядом под именем «… (восстановлено)».

    Недостающие родительские папки создаются (например, итерация удалённого проекта).
    Возвращает копию элемента, где ``original_path``/``key`` — фактическое место восстановления.
    """
    from sqlitedict import SqliteDict

    with _lock:
        item = _fresh(item)
        base = _item_dir(item.id)
        if item.is_key:
            src = base / VALUE_FILE
            if not src.exists():
                raise TrashError(f"Содержимое элемента {item.id} потеряно")
            with SqliteDict(str(src)) as store:
                value = store[VALUE_KEY]
            os.makedirs(os.path.dirname(item.original_path), exist_ok=True)
            with SqliteDict(item.original_path, tablename=item.stored_name or "unnamed") as db:
                new_key = _unique_key(db, item.key)
                db[new_key] = value
                db.commit()
            result = replace(item, key=new_key)
        else:
            src = item_path(item)
            if not src.exists() and not src.is_symlink():
                raise TrashError(f"Содержимое элемента {item.id} потеряно")
            dst = _unique_path(Path(item.original_path))
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            for s in item.sidecars:
                s_src = Path(str(src) + s)
                if s_src.exists():
                    shutil.move(str(s_src), str(dst) + s)
            result = replace(item, original_path=str(dst))
        _discard(item)
    _log.info("Восстановлено из корзины: %s", result.original_path)
    return result


def _discard(item: TrashItem) -> None:
    """Убрать элемент из корзины (без восстановления)."""
    base = _item_dir(item.id)
    # Сначала item.json — тогда даже если папку не удалось стереть целиком,
    # элемент больше не всплывёт при пересборке индекса.
    try:
        (base / ITEM_META).unlink()
    except FileNotFoundError:
        pass
    shutil.rmtree(base, ignore_errors=True)
    _remove_from_index(item.id)


def delete_permanently(item: Union[TrashItem, str]) -> None:
    """Удалить элемент из корзины навсегда. Вызывать только после явного подтверждения."""
    with _lock:
        _discard(_resolve(item))


def relocate(old_dir: str, new_dir: str) -> int:
    """Папку переименовали (например, проект): поправить ``original_path`` у элементов внутри неё.

    Без этого «Отменить»/«Восстановить» после переименования воссоздавали бы папку со старым именем.
    Возвращает число исправленных элементов.
    """
    old_abs = os.path.abspath(old_dir)
    new_abs = os.path.abspath(new_dir)
    changed = 0
    with _lock:
        items = _load_index()
        updated = []
        for item in items:
            path = os.path.abspath(item.original_path)
            if path == old_abs or path.startswith(old_abs + os.sep):
                item = replace(item, original_path=new_abs + path[len(old_abs):])
                _atomic_write_json(_item_dir(item.id) / ITEM_META, asdict(item))
                changed += 1
            updated.append(item)
        if changed:
            _write_index(updated)
    return changed


def list_items(kind: Optional[str] = None) -> List[TrashItem]:
    """Элементы корзины, новые сверху; ``kind`` — фильтр по виду."""
    with _lock:
        items = _load_index()
    if kind is not None:
        items = [i for i in items if i.kind == kind]
    return sorted(items, key=lambda i: (i.deleted_at, i.id), reverse=True)


def purge(older_than_days: float = DEFAULT_KEEP_DAYS) -> int:
    """Окончательно удалить элементы старше ``older_than_days`` дней (0 — очистить всё).

    Возвращает число удалённых элементов. Безопасно вызывать при каждом запуске.
    """
    limit = _now() - _dt.timedelta(days=older_than_days)
    removed = 0
    with _lock:
        for item in _load_index():
            try:
                deleted = item.deleted_datetime
                if deleted.tzinfo is None:
                    deleted = deleted.astimezone()
            except ValueError:
                deleted = limit  # битая дата — считаем старым
            if older_than_days <= 0 or deleted <= limit:
                _discard(item)
                removed += 1
    return removed
