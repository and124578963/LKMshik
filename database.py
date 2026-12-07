"""Доступ к базе компонентов (SQLite): своя база (reactives.db) и общая (global_reactives.gdb).

Безопасность SQL: значения передаются только параметрами ``?``. Имена таблиц и столбцов
нельзя передать параметром, поэтому они проверяются:

* таблица — по белому списку :data:`TABLES` (регистр не важен);
* столбцы — по фактическому списку столбцов таблицы (``PRAGMA table_info``);
* условие WHERE в :meth:`DB.search_records` — разбирается на токены; разрешены только
  столбцы таблицы, ``?``, скобки, ``=``/``<>``/``!=``, ``LIKE``/``AND``/``OR``/``NOT``/``IS``/``NULL``
  и функции ``LOWER``/``DECODE``. Кавычки, ``;``, комментарии и литералы отклоняются.

Нарушение — :class:`ValueError`. Ошибки SQLite пробрасываются вызывающему (как и раньше,
только теперь с исходным исключением), соединение всегда закрывается, транзакция откатывается.

Транзакции (C-44): один публичный метод = одно соединение = одна транзакция. Многошаговые
операции — :meth:`DB.update_warehouses` (списание остатков), :meth:`DB.import_rows` (импорт),
:meth:`DB.insert_data_glob` (компонент + поставщик) — либо выполняются целиком, либо откатываются.

Миграции своей базы (``PRAGMA user_version``, см. :func:`migrate`): выполняются один раз при
первом открытии файла этой версией программы.
"""
import logging
import os
import re
import sqlite3
import tempfile
import urllib.request
from functools import wraps
from pathlib import Path

from common import paths
from common.settings import get_database_path

# Таблицы базы компонентов (каноническое написание).
TABLES = ('Solvents', 'Pigments', 'PigmPast', 'Fillers', 'Films', 'Additives', 'Hardener', 'Producer')
REACTIVE_TABLES = TABLES[:-1]
_TABLES_LOWER = {t.lower(): t for t in TABLES}

# Общая база: сначала HTTPS; HTTP — запасной вариант, пока не подтверждено, что сервер
# отдаёт HTTPS (проверить из офлайн-окружения не удалось). Скачанный файл проверяется
# (заголовок SQLite и набор таблиц) до того, как заменит текущий.
GLOBAL_BASE_URLS = ('https://and124xw.beget.tech/export', 'http://and124xw.beget.tech/export')
NETWORK_TIMEOUT = 20  # секунд
MAX_GLOBAL_BASE_SIZE = 200 * 1024 * 1024
_SQLITE_HEADER = b'SQLite format 3\x00'
_GLOBAL_OLD_TABLES = ('reactives_solvents', 'reactives_additives', 'reactives_fillers', 'reactives_films',
                      'reactives_hardeners', 'reactives_pigments', 'reactives_pigmpast', 'reactives_producer')
_GLOBAL_NEW_TABLES = ('Solvents', 'Additives', 'Fillers', 'Films', 'Hardener', 'Pigments', 'PigmPast', 'Producer')

_IDENT_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_WHERE_TOKEN_RE = re.compile(r'\s*(\?|\(|\)|<>|!=|=|[A-Za-z_][A-Za-z0-9_]*)')
_WHERE_KEYWORDS = {'AND', 'OR', 'NOT', 'LIKE', 'IS', 'NULL'}
_WHERE_FUNCTIONS = {'LOWER', 'DECODE'}


# Версия схемы своей базы (PRAGMA user_version) и миграции к ней.
SCHEMA_VERSION = 1
# Значения списков с опечатками (C-49): (таблица, столбец, было, стало)
_VALUE_FIXES = (
    ('Solvents', 'type', 'Ароматическй', 'Ароматический'),
    ('Fillers', 'form', 'Сферическа', 'Сферическая'),
    ('Films', 'type', 'Изоционат', 'Изоцианат'),
)


def migrate(conn: sqlite3.Connection) -> int:
    """Довести свою базу до :data:`SCHEMA_VERSION` (одна транзакция). Возвращает старую версию.

    1: исправить сохранённые значения списков с опечатками (``_VALUE_FIXES``).
    """
    version = conn.execute('PRAGMA user_version').fetchone()[0]
    if version >= SCHEMA_VERSION:
        return version
    with conn:
        if version < 1:
            tables = {r[0].lower() for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table, column, old, new in _VALUE_FIXES:
                if table.lower() not in tables:
                    continue
                columns = {r[1].lower() for r in conn.execute(f'PRAGMA table_info("{table}")')}
                if column in columns:
                    conn.execute(f'UPDATE {table} SET {column} = ? WHERE {column} = ?', (new, old))
        conn.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
    logging.info('База компонентов обновлена до версии %s (была %s)', SCHEMA_VERSION, version)
    return version


def check_table(group: str) -> str:
    """Каноническое имя таблицы из белого списка или ValueError."""
    table = _TABLES_LOWER.get(str(group).lower())
    if table is None:
        raise ValueError(f'Недопустимая таблица: {group!r}')
    return table


def _split_columns(spec) -> list:
    """'a, b=?, c' или ['a', 'b'] -> ['a', 'b', 'c'] (без проверки)."""
    if isinstance(spec, str):
        parts = spec.split(',')
    else:
        parts = list(spec)
    result = []
    for part in parts:
        name = str(part).strip()
        if name.endswith('?'):
            name = name[:-1].rstrip()
            if not name.endswith('='):
                raise ValueError(f'Недопустимый столбец: {part!r}')
            name = name[:-1].rstrip()
        result.append(name)
    return result


def connect_db_decorator(func):
    """Открыть соединение на время вызова метода (``self.conn``/``self.c``) и гарантированно закрыть."""
    @wraps(func)
    def _impl(self, *args, **kwargs):
        conn = self._connect()
        try:
            self.conn = conn
            self.c = conn.cursor()
            try:
                return func(self, *args, **kwargs)
            except Exception:
                conn.rollback()
                logging.error('Ошибка работы с базой в %s', func.__name__, exc_info=True)
                raise
            finally:
                self.c.close()
        finally:
            conn.close()

    return _impl


class DB:
    def __init__(self, global_check=False):
        self.global_check = global_check

    # ------------------------------------------------------------ соединение

    def _db_path(self) -> str:
        return paths.global_database_path() if self.global_check else get_database_path()

    def _connect(self, path=None) -> sqlite3.Connection:
        """Соединение с существующим файлом базы (mode=rw: несуществующий путь — ошибка,
        а не новый пустой файл)."""
        path = Path(path or self._db_path()).absolute()
        conn = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=10)
        conn.create_function('LOWER', 1, self.sqlite_lower)
        conn.create_function('DECODE', 1, self.sqlite_decode)
        if path != Path(paths.global_database_path()).absolute():
            try:
                migrate(conn)
            except Exception:
                conn.close()
                raise
        return conn

    # ------------------------------------------------ проверка идентификаторов

    @staticmethod
    def _table_columns(cursor, table: str) -> dict:
        cursor.execute(f'PRAGMA table_info("{check_table(table)}")')
        return {row[1].lower(): row[1] for row in cursor.fetchall()}

    def _columns(self, table: str, spec, cursor=None) -> list:
        """Проверенный список столбцов таблицы."""
        known = self._table_columns(cursor or self.c, table)
        columns = _split_columns(spec)
        if not columns:
            raise ValueError('Пустой список столбцов')
        for name in columns:
            if not _IDENT_RE.match(name) or name.lower() not in known:
                raise ValueError(f'Недопустимый столбец {name!r} для таблицы {table}')
        return columns

    def _columns_sql(self, table: str, spec, cursor=None) -> str:
        return ', '.join(self._columns(table, spec, cursor))

    def _set_sql(self, table: str, spec) -> str:
        """'a = ?, b = ?' из 'a = ?, b=?' или 'a, b'."""
        return ', '.join(f'{c} = ?' for c in self._columns(table, spec))

    def _where_sql(self, table: str, clause: str) -> str:
        """Проверить условие WHERE (см. описание модуля) и вернуть его нормализованным."""
        known = self._table_columns(self.c, table)
        tokens = []
        pos = 0
        clause = str(clause)
        while pos < len(clause):
            m = _WHERE_TOKEN_RE.match(clause, pos)
            if m is None or m.end() == pos:
                if clause[pos:].strip() == '':
                    break
                raise ValueError(f'Недопустимое условие: {clause!r}')
            tokens.append(m.group(1))
            pos = m.end()
        depth = 0
        for token in tokens:
            upper = token.upper()
            if token == '(':
                depth += 1
            elif token == ')':
                depth -= 1
                if depth < 0:
                    raise ValueError(f'Недопустимое условие: {clause!r}')
            elif token in ('?', '=', '<>', '!='):
                pass
            elif upper in _WHERE_KEYWORDS or upper in _WHERE_FUNCTIONS:
                pass
            elif token.lower() in known:
                pass
            else:
                raise ValueError(f'Недопустимое условие: {clause!r}')
        if depth != 0 or not tokens:
            raise ValueError(f'Недопустимое условие: {clause!r}')
        return ' '.join(tokens)

    # ------------------------------------------------------------ строки
    # Значения в базе хранятся открытым текстом (шифрование компонентов так и не было включено,
    # C-46). DECODE оставлена как SQL-функция-тождество: её используют условия поиска в окнах.

    @staticmethod
    def _rows(rows) -> list:
        """Строки выборки своей базы — списками (как ожидают окна)."""
        return [list(row) for row in rows]

    @staticmethod
    def sqlite_lower(value_):
        if value_ is None:
            value_ = ""
        return str(value_).lower()

    @staticmethod
    def sqlite_decode(value_):
        return value_

    # ------------------------------------------------------------ чтение

    @connect_db_decorator
    def load_reactives(self, group, name_params):
        table = check_table(group)
        self.c.execute(f'SELECT {self._columns_sql(table, name_params)} FROM {table}')
        fetchall = self.c.fetchall()
        if self.global_check:
            return fetchall
        return self._rows(fetchall)

    @connect_db_decorator
    def search_records(self, columns, group, search, requests):
        """SELECT columns FROM group WHERE requests; значения условия — в ``search``."""
        table = check_table(group)
        sql = f'SELECT {self._columns_sql(table, columns)} FROM {table} WHERE {self._where_sql(table, requests)}'
        self.c.execute(sql, tuple(search))
        fetchall = self.c.fetchall()
        if self.global_check:
            return fetchall
        return self._rows(fetchall)

    @connect_db_decorator
    def check_group_reactives(self, group, search1):
        table = check_table(group)
        self.c.execute(f'SELECT Name FROM {table} WHERE LOWER(DECODE(Name)) LIKE LOWER(?)', [search1])
        return self._rows(self.c.fetchall())

    @connect_db_decorator
    def search(self, search):
        search = '%' + search.lower() + '%'
        sql = ' UNION '.join(f'SELECT Name FROM {t} WHERE LOWER(DECODE(Name)) LIKE ?' for t in
                             ('Solvents', 'Pigments', 'Fillers', 'Films', 'Additives', 'PigmPast', 'Hardener'))
        self.c.execute(sql, [search] * 7)
        return [row[0] for row in self._rows(self.c.fetchall())]

    @connect_db_decorator
    def get_info_reactive(self, group, name, values):
        table = check_table(group)
        self.c.execute(f'SELECT {self._columns_sql(table, values)} FROM {table} '
                       f'WHERE LOWER(DECODE(Name)) LIKE LOWER(?)', [name])
        return self._rows(self.c.fetchall())

    # ------------------------------------------------------------ запись

    def _placeholders(self, n: int) -> str:
        return ', '.join('?' * n)

    def _insert(self, table: str, columns: list, values: list) -> None:
        if len(columns) != len(values):
            raise ValueError('Число столбцов не совпадает с числом значений')
        self.c.execute(f'INSERT INTO {table} ({", ".join(columns)}) VALUES ({self._placeholders(len(values))})',
                       list(values))

    @connect_db_decorator
    def new_insert_data(self, group: str, name_params: str, args: list):
        """Добавить компонент (поставщика). False — шифр/название уже заняты."""
        table = check_table(group)
        if not self.check_unique(list(args[0:2]), table):
            return False
        self._insert(table, self._columns(table, name_params), args)
        self.conn.commit()
        return True

    @connect_db_decorator
    def import_rows(self, group: str, name_params: str, rows) -> list:
        """Импорт строк одной транзакцией (C-44).

        Строки с занятым шифром/названием пропускаются; возвращается список их номеров (с 0).
        Ошибка SQL или неверное число значений откатывает **весь** импорт и пробрасывается.
        """
        table = check_table(group)
        columns = self._columns(table, name_params)
        skipped = []
        for i, args in enumerate(rows):
            args = list(args)
            if not self.check_unique(list(args[0:2]), table):
                skipped.append(i)
                continue
            self._insert(table, columns, args)
        self.conn.commit()
        return skipped

    def insert_data_glob(self, group, name_params, id, args):
        """Скопировать компонент из общей базы в свою вместе с поставщиком, если его нет.

        Поставщик и компонент добавляются одной транзакцией: если компонент добавить нельзя
        (занято название или ошибка), поставщик тоже не появляется.
        """
        table = check_table(group)
        conn_global = self._connect(paths.global_database_path())
        try:
            c_global = conn_global.cursor()
            conn = self._connect(get_database_path())
            try:
                self.conn = conn
                self.c = conn.cursor()
                try:
                    result = self._insert_data_glob(table, name_params, id, args, c_global)
                    if result:
                        conn.commit()
                    else:
                        conn.rollback()
                    return result
                except Exception:
                    conn.rollback()
                    logging.error('Ошибка копирования из общей базы', exc_info=True)
                    raise
                finally:
                    self.c.close()
            finally:
                conn.close()
                c_global.close()
        finally:
            conn_global.close()

    def _insert_data_glob(self, table, name_params, id, args, c_global):
        """Без commit: транзакцию завершает :meth:`insert_data_glob`."""
        c_global.execute(f'SELECT provider FROM {table} WHERE name = ?', (id,))
        name = c_global.fetchall()
        producer_cols = 'provider, manager, phone, site, email, note'
        company_info = []
        if name:
            c_global.execute(f'SELECT {producer_cols} FROM Producer WHERE provider = ?', (name[0][0],))
            company_info = c_global.fetchall()
        if table != 'Producer' and company_info:
            if self.check_unique([company_info[0][0], company_info[0][1]], 'Producer'):
                self._insert('Producer', _split_columns(producer_cols), list(company_info[0]))

        if not self.check_unique(list(args[0:2]), table):
            return False
        values = list(args)
        c_global.execute(f'SELECT note FROM {table} WHERE name = ?', (id,))
        notes = c_global.fetchone()
        values.append(notes[0] if notes else ' ')
        self._insert(table, self._columns(table, _split_columns(name_params) + ['note']), values)
        return True

    def _check_update_unique(self, table, args, where_column, id):
        """Можно ли сохранить новые code/name (provider) для записи ``where_column = id``."""
        if table != 'Producer':
            code_name = [args[0].lower(), args[1].lower()]
            self.c.execute(f'SELECT code, name FROM {table} WHERE {where_column}=?', (id,))
            fetched = self.c.fetchone()
            if fetched is None:
                raise LookupError(f'Запись {id!r} не найдена в {table}')
            old = [str(i or '') for i in fetched]
            same_code = code_name[0] == old[0].lower() or code_name[0] in ('', ' ')
            same_name = code_name[1] == old[1].lower()
            if same_code and same_name:
                return True
            if same_name:
                return self.check_unique([code_name[0], code_name[0]], 'reactives')
            if code_name[0] == old[0].lower():
                return self.check_unique([code_name[1], code_name[1]], 'reactives')
            return self.check_unique(list(args[0:2]), table)
        self.c.execute(f'SELECT provider FROM {table} WHERE {where_column}=?', (id,))
        fetched = self.c.fetchone()
        if fetched is None:
            raise LookupError(f'Запись {id!r} не найдена в {table}')
        if args[0].lower() == str(fetched[0] or '').lower():
            return True
        return self.check_unique(list(args[0:2]), table)

    @connect_db_decorator
    def new_update_record(self, group, params, id, args):
        """Изменить компонент (по названию) или поставщика (по provider). False — неуникально."""
        table = check_table(group)
        key_column = 'provider' if table == 'Producer' else 'name'
        if not self._check_update_unique(table, args, key_column, id):
            return False
        set_sql = self._set_sql(table, params)
        self.c.execute(f'UPDATE {table} SET {set_sql} WHERE {key_column}=?', [*args, id])
        self.conn.commit()
        return True

    @connect_db_decorator
    def delete_records(self, group, name):
        table = check_table(group)
        # NB: для поставщиков вызывающий код передаёт значение столбца manager (newReactives.py, C-32).
        column = 'NAME' if table != 'Producer' else 'manager'
        self.c.execute(f'DELETE FROM {table} WHERE {column}=?', (name,))
        self.conn.commit()

    @connect_db_decorator
    def update_warehouse(self, group, name, warehouse):
        table = check_table(group)
        self.c.execute(f'UPDATE {table} SET warehouse=? WHERE name=?', (warehouse, name))
        self.conn.commit()

    @connect_db_decorator
    def update_warehouses(self, items) -> None:
        """Записать остатки нескольких компонентов одной транзакцией (списание, C-03/C-44).

        ``items`` — тройки ``(категория, название, остаток)``. Название сравнивается без учёта
        регистра; если какой-то компонент не найден — LookupError и ничего не меняется.
        """
        for group, name, warehouse in items:
            table = check_table(group)
            self.c.execute(f'UPDATE {table} SET warehouse=? WHERE LOWER(name)=LOWER(?)', (warehouse, name))
            if self.c.rowcount == 0:
                raise LookupError(f'Компонент «{name}» не найден в {table}')
        self.conn.commit()

    # ------------------------------------------------------------ уникальность

    def check_unique(self, code_name, category):
        """Нет ли уже компонента с таким шифром/названием (или поставщика). Использует ``self.c``.

        ``code_name`` — [шифр, название] (у общей базы и поставщика первым идёт название);
        список изменяется (приводится к нижнему регистру) — как и раньше.
        """
        if category == 'Producer':
            code_name[0] = code_name[0].lower()
            self.c.execute('SELECT 1 FROM Producer WHERE LOWER(DECODE(provider))=?', (code_name[0],))
            return self.c.fetchone() is None

        code_name[0] = code_name[0].lower()
        if not self.global_check:
            code_name[1] = code_name[1].lower()
        name_given = code_name[1] not in ('', ' ')
        code_given = code_name[0] not in ('', ' ')
        for table in REACTIVE_TABLES:
            if self.global_check:
                value = code_name[0] if code_given else code_name[1]
                self.c.execute(f'SELECT 1 FROM {table} WHERE LOWER(DECODE(name))=?', (value,))
            elif code_given:
                self.c.execute(f'SELECT 1 FROM {table} WHERE LOWER(DECODE(code))=? OR LOWER(DECODE(name))=?',
                               (code_name[0], code_name[1]))
            else:
                self.c.execute(f'SELECT 1 FROM {table} WHERE LOWER(DECODE(name))=?', (code_name[1],))
            if self.c.fetchone() is not None:
                return False
        return name_given

    # ------------------------------------------------------------ общая база

    def update_reactives_base(self):
        """Скачать общую базу компонентов и привести её таблицы к формату приложения.

        Скачивание — во временный файл с тайм-аутом; файл проверяется и **преобразуется во
        временном файле** (C-47: раньше ALTER TABLE выполнялся в той базе, к которой подключён
        объект, — при ``global_check=False`` это была своя база пользователя), и только потом
        атомарно заменяет текущий. Ошибка сети/формата — исключение, текущая база не трогается.
        """
        _download_global_base(paths.global_database_path(), prepare=_convert_global_base)


def _convert_global_base(path: str) -> None:
    """Переименовать таблицы выгрузки сайта в таблицы приложения (одна транзакция)."""
    conn = sqlite3.connect(Path(path).absolute().as_uri() + '?mode=rw', uri=True)
    try:
        with conn:  # commit или rollback
            for new, old in zip(_GLOBAL_NEW_TABLES, _GLOBAL_OLD_TABLES):
                conn.execute(f'ALTER TABLE {old} RENAME TO {new}')
                if new != 'Producer':
                    conn.execute(f'ALTER TABLE {new} ADD COLUMN Provider text')
            for table in _GLOBAL_NEW_TABLES[:7]:
                conn.execute(f'UPDATE {table} SET provider = '
                             f'(SELECT p.provider FROM Producer p WHERE p.id = {table}.provider_id) '
                             f'WHERE provider_id IN (SELECT id FROM Producer)')
            conn.execute('DELETE FROM Producer WHERE active = 0')
    finally:
        conn.close()


def _validate_global_base(path: str) -> None:
    with open(path, 'rb') as f:
        if f.read(len(_SQLITE_HEADER)) != _SQLITE_HEADER:
            raise ValueError('Скачанный файл — не база SQLite')
    conn = sqlite3.connect(Path(path).absolute().as_uri() + '?mode=ro', uri=True)
    try:
        names = {r[0].lower() for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()
    missing = [t for t in _GLOBAL_OLD_TABLES if t not in names]
    if missing:
        raise ValueError(f'В скачанной базе нет таблиц: {", ".join(missing)}')


def _download_global_base(target: str, urls=GLOBAL_BASE_URLS, timeout=NETWORK_TIMEOUT, prepare=None) -> str:
    """Скачать общую базу в ``target`` (атомарно). ``prepare(tmp_path)`` — обработка скачанного
    файла до замены. Возвращает URL, с которого скачано."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    last_error = None
    for url in urls:
        fd, tmp = tempfile.mkstemp(prefix='.global-', suffix='.part', dir=os.path.dirname(target))
        try:
            with os.fdopen(fd, 'wb') as out, urllib.request.urlopen(url, timeout=timeout) as resp:
                size = 0
                while chunk := resp.read(64 * 1024):
                    size += len(chunk)
                    if size > MAX_GLOBAL_BASE_SIZE:
                        raise ValueError('Скачанная база слишком велика')
                    out.write(chunk)
            _validate_global_base(tmp)
            if prepare is not None:
                prepare(tmp)
            os.replace(tmp, target)
            if url.startswith('http://'):
                logging.warning('Общая база скачана по HTTP (без шифрования): %s', url)
            return url
        except Exception as e:  # сеть, TLS, формат — пробуем следующий адрес
            last_error = e
            logging.info('Не удалось скачать общую базу с %s: %s', url, e)
            try:
                os.unlink(tmp)
            except OSError:
                pass
    raise ConnectionError(f'Не удалось скачать общую базу: {last_error}')
