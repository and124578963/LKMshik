"""Числа в интерфейсе: десятичная запятая, два знака после запятой."""
from decimal import Decimal, InvalidOperation


def to_decimal(text, default: Decimal = Decimal(0)) -> Decimal:
    """Строку из поля ввода («1,5», «1.5», «», «.») в Decimal; пустое и некорректное → default."""
    if isinstance(text, Decimal):
        return text
    text = str(text).replace(",", ".").strip()
    if text in ("", "."):
        return default
    try:
        return Decimal(text)
    except InvalidOperation:
        return default


def normalize_number(number: Decimal) -> str:
    """Decimal → строка для интерфейса: «1234,50»."""
    normalized = number.normalize()
    _, _, exponent = normalized.as_tuple()
    normalized = normalized if exponent <= 0 else normalized.quantize(1)
    normalized = normalized.quantize(Decimal("1.00"), "ROUND_HALF_EVEN")
    return str(normalized).replace(".", ",")
