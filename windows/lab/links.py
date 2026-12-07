"""Безопасное открытие ссылок из базы (C-38).

Значения «Ссылка на ТДС», «Сайт» и «E-mail» берутся из базы, которую можно выбрать или
импортировать. Открываются только ``http(s)://``, ``mailto:`` и локальные документы с расширениями
из ``DOCUMENT_EXTENSIONS`` — исполняемый файл не будет запущен обработчиком ОС.
"""
from __future__ import annotations

import os
from typing import Optional

from PySide6 import QtCore, QtGui

DOCUMENT_EXTENSIONS = (".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".xls", ".xlsx", ".ods",
                       ".png", ".jpg", ".jpeg")


def safe_url(text: str, kind: str = "link") -> Optional[QtCore.QUrl]:
    """QUrl, который можно открыть, или ``None``.

    ``kind``: ``"link"`` — веб-адрес или локальный документ; ``"site"`` — только веб-адрес
    (адрес без схемы получает ``https://``); ``"email"`` — адрес почты.
    """
    text = str(text or "").strip()
    if not text:
        return None
    if kind == "email":
        address = text[7:] if text.lower().startswith("mailto:") else text
        if "@" not in address or any(c in address for c in " \t\r\n<>\"'"):
            return None
        local, _, domain = address.rpartition("@")
        if not local or "." not in domain:
            return None
        return QtCore.QUrl("mailto:" + address)
    lower = text.lower()
    if lower.startswith(("http://", "https://")):
        url = QtCore.QUrl(text, QtCore.QUrl.ParsingMode.StrictMode)
        return url if url.isValid() and url.host() else None
    if kind == "site":
        if "." in text and " " not in text and "/" not in text.split(".")[0] and ":" not in text:
            url = QtCore.QUrl("https://" + text, QtCore.QUrl.ParsingMode.StrictMode)
            return url if url.isValid() and url.host() else None
        return None
    path = text[7:] if lower.startswith("file://") else text
    if os.path.splitext(path)[1].lower() in DOCUMENT_EXTENSIONS and os.path.isfile(path):
        return QtCore.QUrl.fromLocalFile(os.path.abspath(path))
    return None


def open_url(text: str, kind: str = "link") -> bool:
    url = safe_url(text, kind)
    if url is None:
        return False
    return QtGui.QDesktopServices.openUrl(url)
