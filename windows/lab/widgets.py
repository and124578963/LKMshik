"""Общие виджеты лаборатории: значки в цветах темы, кнопки, поле поиска, образец цвета.

``DarkBtn_Ui`` — прежняя «тёмная» кнопка с иконкой (её импортируют ``projects`` и ``recepture``).
Теперь её вид задаёт тема (U-17): основное действие — ``variant="primary"``, удаление —
``variant="danger"``, остальное — обычная кнопка. Иконка перекрашивается под тему.
"""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import paths, theme

BASE_DIR = str(paths.resource_dir())


# --------------------------------------------------------------------------- значки

@lru_cache(maxsize=256)
def _tinted_pixmap(name: str, color: str, size: int, ratio: float) -> QtGui.QPixmap:
    source = QtGui.QImage(os.path.join(BASE_DIR, "images", name))
    side = max(1, int(round(size * ratio)))
    if source.isNull():
        pixmap = QtGui.QPixmap(side, side)
        pixmap.fill(Qt.GlobalColor.transparent)
        return pixmap
    image = source.convertToFormat(QtGui.QImage.Format.Format_ARGB32_Premultiplied).scaled(
        side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    painter = QtGui.QPainter(image)
    painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(image.rect(), QtGui.QColor(color))
    painter.end()
    pixmap = QtGui.QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def _ratio() -> float:
    app = QtWidgets.QApplication.instance()
    return float(app.devicePixelRatio()) if app is not None else 1.0


def tinted_icon(name: str, color: str, size: int = 16, disabled_color: Optional[str] = None) -> QtGui.QIcon:
    """Иконка из ``images/<name>``, перекрашенная по альфа-каналу в ``color`` (токен темы или #RRGGBB)."""
    tokens = theme.tokens()
    color = tokens.get(color, color)
    icon = QtGui.QIcon(_tinted_pixmap(name, color, size, _ratio()))
    disabled = tokens.get(disabled_color or "text3", disabled_color or "#888888")
    icon.addPixmap(_tinted_pixmap(name, disabled, size, _ratio()), QtGui.QIcon.Mode.Disabled)
    return icon


class ThemedIcon(QtCore.QObject):
    """Держит иконку кнопки в цвете темы и перекрашивает её при смене темы."""

    def __init__(self, button: QtWidgets.QAbstractButton, name: str, color: str, size: int = 16):
        super().__init__(button)
        self._button, self.name, self.color, self.size = button, name, color, size
        theme.manager().changed.connect(self.apply)
        self.apply()

    def set_color(self, color: str) -> None:
        self.color = color
        self.apply()

    def apply(self, *_):
        try:
            self._button.setIcon(tinted_icon(self.name, self.color, self.size))
            self._button.setIconSize(QtCore.QSize(self.size, self.size))
        except RuntimeError:  # кнопка уже удалена
            pass


def glyph_icon(kind: str, color: str, size: int = 16) -> QtGui.QIcon:
    """Простые векторные значки, которых нет в images/: ``search``, ``plus``, ``more``."""
    tokens = theme.tokens()
    icon = QtGui.QIcon()
    for mode, token in ((QtGui.QIcon.Mode.Normal, color), (QtGui.QIcon.Mode.Disabled, "text3")):
        ratio = _ratio()
        pixmap = QtGui.QPixmap(int(size * ratio), int(size * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(pixmap)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        pen = QtGui.QPen(QtGui.QColor(tokens.get(token, token)), max(1.5, size / 10))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        s = float(size)
        if kind == "search":
            painter.drawEllipse(QtCore.QRectF(s * 0.14, s * 0.14, s * 0.52, s * 0.52))
            painter.drawLine(QtCore.QPointF(s * 0.6, s * 0.6), QtCore.QPointF(s * 0.86, s * 0.86))
        elif kind == "plus":
            painter.drawLine(QtCore.QPointF(s * 0.5, s * 0.18), QtCore.QPointF(s * 0.5, s * 0.82))
            painter.drawLine(QtCore.QPointF(s * 0.18, s * 0.5), QtCore.QPointF(s * 0.82, s * 0.5))
        elif kind == "more":
            painter.setBrush(pen.color())
            painter.setPen(Qt.PenStyle.NoPen)
            for x in (0.2, 0.5, 0.8):
                painter.drawEllipse(QtCore.QPointF(s * x, s * 0.5), s * 0.08, s * 0.08)
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


class ThemedGlyph(QtCore.QObject):
    """Как ``ThemedIcon``, но для ``glyph_icon``."""

    def __init__(self, button, kind: str, color: str, size: int = 16):
        super().__init__(button)
        self._button, self.kind, self.color, self.size = button, kind, color, size
        theme.manager().changed.connect(self.apply)
        self.apply()

    def apply(self, *_):
        try:
            self._button.setIcon(glyph_icon(self.kind, self.color, self.size))
            self._button.setIconSize(QtCore.QSize(self.size, self.size))
        except RuntimeError:
            pass


class Separator(QtWidgets.QWidget):
    """Линия 1 px цвета ``border`` темы (вертикальная или горизонтальная)."""

    def __init__(self, orientation=Qt.Orientation.Vertical, parent=None):
        super().__init__(parent)
        self._orientation = orientation
        if orientation == Qt.Orientation.Vertical:
            self.setFixedWidth(1)
        else:
            self.setFixedHeight(1)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), theme.color("border"))


def set_themed_icon(button: QtWidgets.QAbstractButton, name: str, color: str = "text", size: int = 16) -> ThemedIcon:
    holder = getattr(button, "_themed_icon", None)
    if holder is not None:
        holder.name, holder.size = name, size
        holder.set_color(color)
        return holder
    holder = ThemedIcon(button, name, color, size)
    button._themed_icon = holder
    return holder


def swatch_pixmap(argb: str, size: int = 14) -> Optional[QtGui.QPixmap]:
    """Образец цвета #AARRGGBB (шахматка под прозрачностью, рамка); ``None``, если цвета нет."""
    color = QtGui.QColor(argb or "")
    if not argb or len(argb) < 7 or not color.isValid():
        return None
    ratio = _ratio()
    pixmap = QtGui.QPixmap(int(size * ratio), int(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    rect = QtCore.QRectF(0.5, 0.5, size - 1, size - 1)
    if color.alpha() < 255:
        cell = size / 4
        for i in range(4):
            for j in range(4):
                painter.fillRect(QtCore.QRectF(i * cell, j * cell, cell, cell),
                                 QtGui.QColor("#FFFFFF" if (i + j) % 2 else "#C8C8C8"))
    painter.setBrush(color)
    painter.setPen(QtGui.QPen(theme.color("border"), 1))
    painter.drawRoundedRect(rect, 3, 3)
    painter.end()
    return pixmap


# --------------------------------------------------------------------------- кнопки

# имя → (иконка, текст, вариант)
DARK_BUTTONS = {
    "add": ("+", "Добавить", "primary"),
    "del": ("del.png", "Удалить", "danger"),
    "setting": ("setting.png", "", "icon"),
    "add_proj": ("+", "Добавить проект", "primary"),
    "warehouse": ("warehouse.png", "Моя лаборатория", "secondary"),
    "edit_proj": ("edit_proj.png", "Изменить проект", "secondary"),
    "save_settings": ("edit_proj.png", "Сохранить изменения", "primary"),
    "calc": ("calc.png", "Рассчитать", "primary"),
    "brish": ("brish.png", "Указать", "secondary"),
    "menu": ("menu_project.png", "", "icon"),
    "search": ("search.png", "Найти рецептуры", "primary"),
}

_ICON_COLOR = {"primary": "onAccent", "danger": "danger", "secondary": "text", "icon": "text2"}


class DarkBtn_Ui(QtWidgets.QPushButton):
    """Кнопка с иконкой из набора ``DARK_BUTTONS`` (совместимая сигнатура ``DarkBtn_Ui(parent, name)``)."""

    def __init__(self, parent, name):
        super().__init__(parent=parent)
        icon_name, text, variant = DARK_BUTTONS[name]
        self.setObjectName(name)
        self.setText(text)
        self.setAcceptDrops(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.set_variant(self, variant)
        if variant == "icon":
            self.setFixedSize(32, 32)
            self.setToolTip({"setting": "Настройки", "menu": "Меню"}.get(name, ""))
        if icon_name == "+":
            self._themed_icon = ThemedGlyph(self, "plus", _ICON_COLOR[variant], 16)
        else:
            set_themed_icon(self, icon_name, _ICON_COLOR[variant], 16)

    def set_variant(self, variant: str) -> None:
        theme.set_variant(self, variant)
        holder = getattr(self, "_themed_icon", None)
        if holder is not None:
            holder.color = _ICON_COLOR.get(variant, "text")
            holder.apply()


# --------------------------------------------------------------------------- поиск

class SearchField(QtWidgets.QLineEdit):
    """Поле поиска: лупа, подсказка, кнопка очистки, Esc очищает (U-07)."""

    def __init__(self, parent=None, placeholder: str = "Поиск"):
        super().__init__(parent)
        self.setObjectName("search_lineEdit")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setDragEnabled(False)
        self._icon_action = self.addAction(QtGui.QIcon(), QtWidgets.QLineEdit.ActionPosition.LeadingPosition)
        theme.manager().changed.connect(self._update_icon)
        self._update_icon()

    def _update_icon(self, *_):
        try:
            self._icon_action.setIcon(glyph_icon("search", "text2", 16))
        except RuntimeError:
            pass

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() == Qt.Key.Key_Escape and self.text():
            self.clear()
            return
        super().keyPressEvent(event)


class CastomInput(SearchField):
    """Прежнее имя поля поиска (совместимость)."""

    def __init__(self, parent):
        super().__init__(parent, "Поиск по названию, шифру, поставщику…")
