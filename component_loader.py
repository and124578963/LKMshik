"""Загрузка компонентов рецептуры из базы реактивов в объекты calc.components.

Цены в валюте пересчитываются в рубли по курсу ЦБ (HTTPS); курс кэшируется на час.
Окно рецептуры включает фоновую загрузку курса (``use_background_rates(True)``): тогда
расчёт не ждёт сеть, компонент без курса получает ``price_missing = True``, а по готовности
курса вызываются слушатели ``add_rates_listener`` (из фонового потока!).

Поиск компонента по названию — точное совпадение без учёта регистра (C-14), список
названий всех категорий для окна рецептуры — :class:`ComponentCatalog` (один запрос к базе
на окно вместо запросов на каждое нажатие клавиши, C-11).
"""
import logging
import threading
import time
import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import Callable, Dict, List, Optional, Tuple

import requests

from calc.components import Additive, Component, Film, Filler, Hardener, Pigment, PigmentPaste, Solvent
from calc.numbers import to_decimal
from database import DB

# Категория в базе → (класс, {поле компонента: колонка базы}, текстовые поля)
_NUMERIC = {
    "Solvents": (Solvent, {"density": "density"}),
    "Pigments": (Pigment, {"density": "density", "oil_absorption": "maslo", "hiding": "hiding"}),
    "Fillers": (Filler, {"density": "density", "oil_absorption": "maslo"}),
    "Films": (Film, {"solids_fraction": "suhoi", "density": "density", "density_dry": "density_dry",
                     "density_solvent": "density_solvent", "equivalent_weight": "func_groups"}),
    "Additives": (Additive, {"solids_fraction": "suhoi", "density": "density",
                             "density_solvent": "density_solvent"}),
    "PigmPast": (PigmentPaste, {"solids_fraction": "suhoi", "pigment_fraction": "suhoi_pigm",
                                "film_fraction": "suhoi_film", "oil_absorption": "maslo", "density": "density",
                                "density_dry": "density_dry", "density_pigment": "density_pigm",
                                "hiding": "hiding", "density_solvent": "density_solvent"}),
    "Hardener": (Hardener, {"solids_fraction": "suhoi", "density": "density", "density_dry": "density_dry",
                            "density_solvent": "density_solvent"}),
}
_TEXT = {
    "Additives": {"kind": "type", "dosage": "dosage"},
    "Hardener": {"equivalent_weights": "func_groups", "in_film_params": "countable"},
}

CATEGORIES = tuple(_NUMERIC)

_db: Optional[DB] = None


def _get_db() -> DB:
    global _db
    if _db is None:
        _db = DB()
    return _db


# Точное совпадение названия без учёта регистра (LIKE считал «%» и «_» шаблонами — C-14)
EXACT_NAME = "LOWER(DECODE(Name)) = LOWER(?)"


def find_rows(category: str, name: str, columns: List[str]) -> list:
    return _get_db().search_records(", ".join(columns), category, [name.strip()], EXACT_NAME)


def load_component(category: str, name: str, mass="0") -> Optional[Component]:
    """Компонент из базы реактивов; None, если категории нет или компонент не найден."""
    if category not in _NUMERIC:
        return None
    cls, numeric = _NUMERIC[category]
    text = _TEXT.get(category, {})
    columns = ["price", "valuta"] + list(numeric.values()) + list(text.values())
    rows = find_rows(category, name, columns)
    if not rows:
        logging.error(f"Компонент «{name}» не найден в категории {category}")
        return None
    values = dict(zip(columns, rows[0]))

    params = {field: to_decimal(str(values[column])) for field, column in numeric.items()}
    for field, column in text.items():
        value = str(values[column] or "")
        params[field] = value.strip().lower() == "да" if field == "in_film_params" else value
    currency = str(values["valuta"] or "Руб")
    price = convert_to_rub(to_decimal(str(values["price"])), currency)
    component = cls(name=name, mass=to_decimal(mass), price=price, **params)
    component.currency = currency
    component.price_missing = price is None
    if price is None:
        component.price = Decimal(0)
    return component


class ComponentCatalog:
    """Названия компонентов всех категорий: один запрос на категорию при создании.

    ``lookup(name)`` → (категория, название как в базе) или None; без учёта регистра и пробелов
    по краям. Если название есть в нескольких категориях — первая по порядку CATEGORIES (как раньше).
    """

    def __init__(self, loader: Optional[Callable[[str], List[str]]] = None):
        if loader is None:
            def loader(category):
                return [row[0] for row in _get_db().load_reactives(category, "name")]
        self._by_key: Dict[str, Tuple[str, str]] = {}
        self.names: List[str] = []
        self.by_category: Dict[str, List[str]] = {}
        for category in CATEGORIES:
            try:
                names = [str(n) for n in loader(category) if n]
            except Exception:
                logging.error("Не удалось загрузить названия категории %s", category, exc_info=True)
                names = []
            self.by_category[category] = names
            for name in names:
                key = self.key(name)
                if key not in self._by_key:
                    self._by_key[key] = (category, name)
                    self.names.append(name)

    @staticmethod
    def key(name: str) -> str:
        return str(name).strip().lower()

    def lookup(self, name: str) -> Optional[Tuple[str, str]]:
        if not name or not str(name).strip():
            return None
        return self._by_key.get(self.key(name))

    def category(self, name: str) -> str:
        found = self.lookup(name)
        return found[0] if found else ""


# --- Курсы валют ЦБ -------------------------------------------------------------------------------

_CBR_URL = "https://www.cbr.ru/scripts/XML_daily.asp"   # C-20: только HTTPS
_CBR_IDS = {"$": "R01235", "€": "R01239"}
_RATES_TTL = 60 * 60          # курс обновляется раз в час
_FAILURE_TTL = 10 * 60        # после неудачи не ходим в сеть 10 минут
_rates: Dict[str, Decimal] = {}
_rates_time = 0.0
_failure_time = -_FAILURE_TTL
rates_date = ""                 # дата курса из ответа ЦБ («08.12.2026»)
_background = False
_fetch_thread: Optional[threading.Thread] = None
_listeners: List[Callable[[], None]] = []
_lock = threading.Lock()


def use_background_rates(enabled: bool = True) -> None:
    """Не ходить в сеть в вызывающем потоке: курс грузится в фоне (окно рецептуры)."""
    global _background
    _background = enabled


def add_rates_listener(callback: Callable[[], None]) -> None:
    """``callback()`` после фоновой загрузки курса (вызывается из фонового потока)."""
    _listeners.append(callback)


def remove_rates_listener(callback: Callable[[], None]) -> None:
    if callback in _listeners:
        _listeners.remove(callback)


def _need_fetch(now: float) -> bool:
    if _rates and now - _rates_time < _RATES_TTL:
        return False
    return now - _failure_time >= _FAILURE_TTL


def _fetch() -> None:
    global _rates, _rates_time, _failure_time, rates_date
    now = time.monotonic()
    try:
        response = requests.get(_CBR_URL, timeout=5)
        structure = ET.fromstring(response.content)
        rates = {symbol: to_decimal(structure.find(f"./*[@ID='{cbr_id}']/Value").text)
                 for symbol, cbr_id in _CBR_IDS.items()}
        with _lock:
            _rates, _rates_time = rates, now
            rates_date = structure.attrib.get("Date", "")
    except Exception as e:
        logging.error("Не удалось получить курс валют ЦБ", exc_info=e)
        with _lock:
            _failure_time = now


def _fetch_in_background() -> None:
    global _fetch_thread

    def run():
        _fetch()
        for callback in list(_listeners):
            try:
                callback()
            except Exception:
                logging.error("Ошибка в слушателе курса валют", exc_info=True)

    with _lock:
        if _fetch_thread is not None and _fetch_thread.is_alive():
            return
        _fetch_thread = threading.Thread(target=run, name="cbr-rates", daemon=True)
        _fetch_thread.start()


def exchange_rates() -> Dict[str, Decimal]:
    """Курсы $ и € к рублю; {} — если ЦБ недоступен (или курс ещё грузится в фоне)."""
    if _need_fetch(time.monotonic()):
        if _background:
            _fetch_in_background()
        else:
            _fetch()
    return _rates


def convert_to_rub(price: Decimal, currency: str) -> Optional[Decimal]:
    """Цена в рублях; None — курса валюты нет (ЦБ недоступен или курс ещё загружается)."""
    if currency in ("", "Руб"):
        return price
    rate = exchange_rates().get(currency)
    if rate is None:
        logging.warning(f"Нет курса для валюты «{currency}», цена не учтена")
        return None
    return price * rate
