"""Резервные копии данных пользователя: ``<папка данных>/backup/``.

Дневная копия базы компонентов и проектов: ``reactives_<дата>.db`` и ``saves_<дата>/``.
Повторный вызов в тот же день обновляет копию дня; копия собирается во временной папке и
подменяет старую только целиком. Хранятся последние :data:`KEEP_DAYS` дней.

Модуль без Qt: его вызывают главное окно (при выходе, «Файл → Создать резервную копию») и
окно настроек.
"""
import datetime
import logging
import os
import shutil
from typing import Optional

from common import paths

KEEP_DAYS = 30


def make_backup(now: Optional[datetime.date] = None, keep: int = KEEP_DAYS) -> Optional[str]:
    """Сделать копию за день ``now`` (по умолчанию сегодня). Возвращает None или текст ошибки."""
    from common.settings import get_database_path
    day = (now or datetime.date.today()).isoformat()
    backup = paths.backup_dir()
    db_target = os.path.join(backup, f'reactives_{day}.db')
    saves_target = os.path.join(backup, f'saves_{day}')
    db_tmp, saves_tmp = db_target + ".tmp", saves_target + ".tmp"
    try:
        os.makedirs(backup, exist_ok=True)
        database = get_database_path()
        if os.path.exists(database):
            shutil.copy2(database, db_tmp)
            os.replace(db_tmp, db_target)
        if os.path.isdir(paths.saves_dir()):
            shutil.rmtree(saves_tmp, ignore_errors=True)
            shutil.copytree(paths.saves_dir(), saves_tmp)
            if os.path.isdir(saves_target):
                shutil.rmtree(saves_target)
            os.replace(saves_tmp, saves_target)
    except Exception as error:  # noqa: BLE001 — сообщаем пользователю, а не падаем при выходе
        logging.error("Ошибка при создании бэкапа", exc_info=True)
        for leftover in (db_tmp, saves_tmp):
            if os.path.isdir(leftover):
                shutil.rmtree(leftover, ignore_errors=True)
            elif os.path.exists(leftover):
                os.remove(leftover)
        return str(error)
    prune(backup, keep)
    logging.info("Резервная копия за %s сохранена в %s", day, backup)
    return None


def backup_days(backup: Optional[str] = None) -> list:
    """Даты (ГГГГ-ММ-ДД) имеющихся копий, по возрастанию."""
    backup = backup or paths.backup_dir()
    days = set()
    try:
        names = os.listdir(backup)
    except OSError:
        return []
    for name in names:
        for prefix, suffix in (("reactives_", ".db"), ("saves_", "")):
            if name.startswith(prefix) and name.endswith(suffix):
                day = name[len(prefix):len(name) - len(suffix) if suffix else None]
                if len(day) == 10 and day[4] == "-" and day[7] == "-":
                    days.add(day)
    return sorted(days)


def prune(backup: Optional[str] = None, keep: int = KEEP_DAYS) -> None:
    """Удалить копии старше последних ``keep`` дней (по имени с датой)."""
    backup = backup or paths.backup_dir()
    days = backup_days(backup)
    for day in days[:-keep] if len(days) > keep else []:
        try:
            db = os.path.join(backup, f"reactives_{day}.db")
            if os.path.exists(db):
                os.remove(db)
            shutil.rmtree(os.path.join(backup, f"saves_{day}"), ignore_errors=True)
        except OSError:
            logging.warning("Не удалось удалить старую резервную копию %s", day, exc_info=True)
