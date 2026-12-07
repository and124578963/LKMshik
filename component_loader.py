"""Загрузка компонентов рецептуры из базы реактивов в объекты calc.components.

Цены в валюте пересчитываются в рубли по курсу ЦБ; курс запрашивается один раз
и кэшируется на время работы программы.
"""
import logging
import time
import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import Dict, Optional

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


def load_component(category: str, name: str, mass="0") -> Optional[Component]:
    """Компонент из базы реактивов; None, если категории нет или компонент не найден."""
    if category not in _NUMERIC:
        return None
    cls, numeric = _NUMERIC[category]
    text = _TEXT.get(category, {})
    columns = ["price", "valuta"] + list(numeric.values()) + list(text.values())
    rows = _get_db().get_info_reactive(category, name, ", ".join(columns))
    if not rows:
        logging.error(f"Компонент «{name}» не найден в категории {category}")
        return None
    values = dict(zip(columns, rows[0]))

    params = {field: to_decimal(str(values[column])) for field, column in numeric.items()}
    for field, column in text.items():
        value = str(values[column] or "")
        params[field] = value.strip().lower() == "да" if field == "in_film_params" else value
    price = convert_to_rub(to_decimal(str(values["price"])), str(values["valuta"] or "Руб"))
    return cls(name=name, mass=to_decimal(mass), price=price, **params)


# --- Курсы валют ЦБ -------------------------------------------------------------------------------

_CBR_URL = "http://www.cbr.ru/scripts/XML_daily.asp"
_CBR_IDS = {"$": "R01235", "€": "R01239"}
_RATES_TTL = 60 * 60          # курс обновляется раз в час
_FAILURE_TTL = 10 * 60        # после неудачи не ходим в сеть 10 минут
_rates: Dict[str, Decimal] = {}
_rates_time = 0.0
_failure_time = -_FAILURE_TTL


def exchange_rates() -> Dict[str, Decimal]:
    """Курсы $ и € к рублю; {} — если ЦБ недоступен."""
    global _rates, _rates_time, _failure_time
    now = time.monotonic()
    if _rates and now - _rates_time < _RATES_TTL:
        return _rates
    if now - _failure_time < _FAILURE_TTL:
        return _rates
    try:
        response = requests.get(_CBR_URL, timeout=5)
        structure = ET.fromstring(response.content)
        _rates = {symbol: to_decimal(structure.find(f"./*[@ID='{cbr_id}']/Value").text)
                  for symbol, cbr_id in _CBR_IDS.items()}
        _rates_time = now
    except Exception as e:
        logging.error("Не удалось получить курс валют ЦБ", exc_info=e)
        _failure_time = now
    return _rates


def convert_to_rub(price: Decimal, currency: str) -> Decimal:
    if currency in ("", "Руб"):
        return price
    rate = exchange_rates().get(currency)
    if rate is None:
        logging.error(f"Нет курса для валюты «{currency}», цена принята равной 0")
        return Decimal(0)
    return price * rate
