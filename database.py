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
from common.secrets import Secrets
from common.settings import ENCRYPT_REACTIVES, get_database_path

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

    # ------------------------------------------------------------ шифрование
    # Обёртки сохранены ради совместимости; реализация — common.secrets.

    def transform_password(self, password_str):
        return Secrets.transform_password(password_str)

    def symmetric_encrypt(self, message, key):
        return Secrets().symmetric_encrypt(message, key)

    def symmetric_decrypt(self, encr_message, key):
        return Secrets().symmetric_decrypt(encr_message, key)

    def _encode(self, value):
        if ENCRYPT_REACTIVES:
            return self.symmetric_encrypt(str(value).encode(), Secrets.password)
        return value

    def _decode(self, value):
        if ENCRYPT_REACTIVES and not isinstance(value, int) and value is not None:
            return self.symmetric_decrypt(bytes(value), Secrets.password).decode()
        return value

    def _decode_rows(self, rows) -> list:
        return [[self._decode(v) for v in row] for row in rows]

    def sqlite_lower(self, value_):
        if value_ is None:
            value_ = ""
        return str(value_).lower()

    def sqlite_decode(self, value_):
        if ENCRYPT_REACTIVES and value_ is not None:
            return self.symmetric_decrypt(bytes(value_), Secrets.password).decode()
        return value_

    # ------------------------------------------------------------ чтение

    @connect_db_decorator
    def load_reactives(self, group, name_params):
        table = check_table(group)
        self.c.execute(f'SELECT {self._columns_sql(table, name_params)} FROM {table}')
        fetchall = self.c.fetchall()
        if self.global_check:
            return fetchall
        return self._decode_rows(fetchall)

    @connect_db_decorator
    def default_data(self, group, name_params, id):
        table = check_table(group)
        self.c.execute(f'SELECT {self._columns_sql(table, name_params)} FROM {table} WHERE ID = ?', (id,))
        fetchall = self.c.fetchall()[0]
        if self.global_check:
            return fetchall
        return [item if item == ' ' else self._decode(item) for item in fetchall]

    @connect_db_decorator
    def search_records(self, columns, group, search, requests):
        """SELECT columns FROM group WHERE requests; значения условия — в ``search``."""
        table = check_table(group)
        sql = f'SELECT {self._columns_sql(table, columns)} FROM {table} WHERE {self._where_sql(table, requests)}'
        self.c.execute(sql, tuple(search))
        fetchall = self.c.fetchall()
        if self.global_check:
            return fetchall
        return self._decode_rows(fetchall)

    @connect_db_decorator
    def check_group_reactives(self, group, search1):
        table = check_table(group)
        self.c.execute(f'SELECT Name FROM {table} WHERE LOWER(DECODE(Name)) LIKE LOWER(?)', [search1])
        return self._decode_rows(self.c.fetchall())

    @connect_db_decorator
    def search(self, search):
        search = '%' + search.lower() + '%'
        sql = ' UNION '.join(f'SELECT Name FROM {t} WHERE LOWER(DECODE(Name)) LIKE ?' for t in
                             ('Solvents', 'Pigments', 'Fillers', 'Films', 'Additives', 'PigmPast', 'Hardener'))
        self.c.execute(sql, [search] * 7)
        return [row[0] for row in self._decode_rows(self.c.fetchall())]

    @connect_db_decorator
    def get_info_reactive(self, group, name, values):
        table = check_table(group)
        self.c.execute(f'SELECT {self._columns_sql(table, values)} FROM {table} '
                       f'WHERE LOWER(DECODE(Name)) LIKE LOWER(?)', [name])
        return self._decode_rows(self.c.fetchall())

    # ------------------------------------------------------------ запись

    def _placeholders(self, n: int) -> str:
        return ', '.join('?' * n)

    @connect_db_decorator
    def insert_data(self, group: str, name_params: list, args: list):
        table = check_table(group)
        if not self.check_unique(args[0:2], table):
            return False
        columns = self._columns(table, _split_columns(name_params) + ['note'])
        values = [self._encode(i) for i in args] + [self._encode(' ')]
        if len(columns) != len(values):
            raise ValueError('Число столбцов не совпадает с числом значений')
        self.c.execute(f'INSERT INTO {table} ({", ".join(columns)}) VALUES ({self._placeholders(len(values))})',
                       values)
        self.conn.commit()
        return True

    @connect_db_decorator
    def new_insert_data(self, group: str, name_params: str, args: list):
        table = check_table(group)
        if not self.check_unique(args[0:2], table):
            return False
        columns = self._columns(table, name_params)
        if len(columns) != len(args):
            raise ValueError('Число столбцов не совпадает с числом значений')
        self.c.execute(f'INSERT INTO {table} ({", ".join(columns)}) VALUES ({self._placeholders(len(args))})',
                       list(args))
        self.conn.commit()
        return True

    def insert_data_glob(self, group, name_params, id, args):
        """Скопировать компонент из общей базы в свою (вместе с поставщиком, если его нет)."""
        table = check_table(group)
        conn_global = self._connect(paths.global_database_path())
        try:
            c_global = conn_global.cursor()
            conn = self._connect(get_database_path())
            try:
                self.conn = conn
                self.c = conn.cursor()
                try:
                    return self._insert_data_glob(table, name_params, id, args, c_global)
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
        c_global.execute(f'SELECT provider FROM {table} WHERE name = ?', (id,))
        name = c_global.fetchall()
        producer_cols = 'provider, manager, phone, site, email, note'
        c_global.execute(f'SELECT {producer_cols} FROM Producer WHERE provider = ?', (name[0][0],))
        company_info = c_global.fetchall()
        if table != 'Producer' and company_info:
            company_info_for_check = [company_info[0][0], company_info[0][1]]
            if self.check_unique(company_info_for_check, 'Producer'):
                values = [self._encode(info) for info in company_info[0]]
                self.c.execute(f'INSERT INTO Producer ({producer_cols}) VALUES ({self._placeholders(6)})', values)
                self.conn.commit()

        if not self.check_unique(args[0:2], table):
            return False
        values = [self._encode(i) for i in args]
        c_global.execute(f'SELECT note FROM {table} WHERE name = ?', (id,))
        notes = c_global.fetchone()
        values.append(self._encode(notes[0] if notes else ' '))
        columns = self._columns(table, _split_columns(name_params) + ['note'])
        if len(columns) != len(values):
            raise ValueError('Число столбцов не совпадает с числом значений')
        self.c.execute(f'INSERT INTO {table} ({", ".join(columns)}) VALUES ({self._placeholders(len(values))})',
                       values)
        self.conn.commit()
        return True

    def _check_update_unique(self, table, args, where_column, id):
        """Можно ли сохранить новые code/name (provider) для записи ``where_column = id``."""
        if table != 'Producer':
            code_name = [args[0].lower(), args[1].lower()]
            self.c.execute(f'SELECT code, name FROM {table} WHERE {where_column}=?', (id,))
            fetched = self.c.fetchone()
            if fetched is None:
                raise LookupError(f'Запись {id!r} не найдена в {table}')
            old = [str(self._decode(i) or '') for i in fetched]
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
        if args[0].lower() == str(self._decode(fetched[0]) or '').lower():
            return True
        return self.check_unique(list(args[0:2]), table)

    @connect_db_decorator
    def update_record(self, group, params, id, args):
        table = check_table(group)
        if not self._check_update_unique(table, args, 'id', id):
            raise ValueError('Название или шифр неуникальны')
        set_sql = self._set_sql(table, params)
        values = [self._encode(i) for i in args]
        self.listargs = [*values, id]
        self.c.execute(f'UPDATE {table} SET {set_sql} WHERE ID=?', self.listargs)
        self.conn.commit()

    @connect_db_decorator
    def new_update_record(self, group, params, id, args):
        table = check_table(group)
        key_column = 'provider' if table == 'Producer' else 'name'
        if not self._check_update_unique(table, args, key_column, id):
            return False
        set_sql = self._set_sql(table, params)
        values = [self._encode(i) for i in args]
        self.listargs = [*values, id]
        self.c.execute(f'UPDATE {table} SET {set_sql} WHERE {key_column}=?', self.listargs)
        self.conn.commit()
        return True

    @connect_db_decorator
    def delete_records(self, group, name):
        table = check_table(group)
        # NB: для поставщиков вызывающий код передаёт значение столбца manager (newReactives.py).
        column = 'NAME' if table != 'Producer' else 'manager'
        self.c.execute(f'DELETE FROM {table} WHERE {column}=?', (name,))
        self.conn.commit()

    @connect_db_decorator
    def insert_note(self, group, id, note):
        table = check_table(group)
        note = note.rstrip('\n')
        if not self.global_check:
            note = self._encode(note)
        self.c.execute(f'UPDATE {table} SET note=? WHERE ID=?', [note, id])
        self.conn.commit()

    @connect_db_decorator
    def update_warehouse(self, group, name, warehouse):
        table = check_table(group)
        self.c.execute(f'UPDATE {table} SET warehouse=? WHERE DECODE(name)=?', (self._encode(warehouse), name))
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

        Скачивание — во временный файл с тайм-аутом; файл проверяется и только потом
        атомарно заменяет текущий. Ошибка сети/формата — исключение, текущая база не трогается.
        """
        target = paths.global_database_path()
        _download_global_base(target)
        self._convert_global_base()

    @connect_db_decorator
    def _convert_global_base(self):
        for new, old in zip(_GLOBAL_NEW_TABLES, _GLOBAL_OLD_TABLES):
            self.c.execute(f'ALTER TABLE {old} RENAME TO {new}')
            if new != 'Producer':
                self.c.execute(f'ALTER TABLE {new} ADD COLUMN Provider text')
        self.conn.commit()

        for table in _GLOBAL_NEW_TABLES[:7]:
            self.c.execute(f'SELECT id, provider_id FROM {table}')
            for data_id_reactive, data_id_producer in self.c.fetchall():
                self.c.execute('SELECT provider FROM Producer WHERE id = ?', (data_id_producer,))
                row = self.c.fetchone()
                if row is not None:
                    self.c.execute(f'UPDATE {table} SET provider = ? WHERE id = ?', (row[0], data_id_reactive))
        self.c.execute('DELETE FROM Producer WHERE active = 0')
        self.conn.commit()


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


def _download_global_base(target: str, urls=GLOBAL_BASE_URLS, timeout=NETWORK_TIMEOUT) -> str:
    """Скачать общую базу в ``target`` (атомарно). Возвращает URL, с которого скачано."""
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
