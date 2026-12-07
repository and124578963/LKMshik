"""Поле поиска рецептур в боковой панели (U-07, бывшее окно ``SearchReceptureByComponent``).

Плейсхолдер, значок лупы, кнопка очистки, Esc — очистить, ввод с задержкой 250 мс; сам поиск — в
``store.search`` (не короче двух символов, ошибки отдельных рецептур пропускаются, C-28).
"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from windows.projects import icons, store

DEBOUNCE_MS = 250


class SearchField(QtWidgets.QLineEdit):
    """Сигнал ``query_changed(text)`` — после паузы во вводе; ``""`` — поиск сброшен."""

    query_changed = QtCore.Signal(str)
    submitted = QtCore.Signal()  # Enter: перейти к результатам
    PLACEHOLDER = "Найти рецептуру или компонент"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText(self.PLACEHOLDER)
        self.setClearButtonEnabled(True)
        self.setAccessibleName("Поиск рецептур по названию или компоненту")
        find = QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Find).toString(
            QtGui.QKeySequence.SequenceFormat.NativeText)
        self.setToolTip(f"Поиск рецептур по названию или компоненту ({find}); Esc — сбросить.\n"
                        f"Не короче {store.MIN_QUERY} символов.")
        self._icon_action = self.addAction(icons.icon("search", "text3", 16),
                                           QtWidgets.QLineEdit.ActionPosition.LeadingPosition)
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self._emit)
        self.textChanged.connect(self._on_text)
        self._last = ""

    def refresh_icon(self):
        self._icon_action.setIcon(icons.icon("search", "text3", 16))

    def _on_text(self, text: str):
        if not text.strip():
            self._timer.stop()
            self._emit()
        else:
            self._timer.start()

    def _emit(self):
        text = self.text().strip()
        if text != self._last:
            self._last = text
            self.query_changed.emit(text)

    def flush(self):
        """Выполнить отложенный поиск сразу (Enter, тесты)."""
        self._timer.stop()
        self._emit()

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() == Qt.Key.Key_Escape and self.text():
            self.clear()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.flush()
            self.submitted.emit()
            return
        super().keyPressEvent(event)
