"""Векторные иконки экрана «Проекты» и компактный логотип (U-18, U-26).

Иконки — контуры из макета docs/ux/mockups/projects.html (24×24, обводка 1.75), рисуются через
QtSvg в цвете токена темы и чёткие на HiDPI. При смене темы виджеты перекрашивает
:func:`refresh_icons` (экран подписан на ``theme.manager().changed``).
"""
from __future__ import annotations

from typing import Dict

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtSvg import QSvgRenderer

from common import theme

PATHS: Dict[str, str] = {
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "more": '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    "pencil": '<path d="M4 20h4L19 9l-4-4L4 16v4Z"/><path d="m13.5 6.5 4 4"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "chart": '<path d="M4 4v16h16"/><path d="m7 15 4-4 3 3 5-6"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1'
                'M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    "flask": '<path d="M9 3h6M10 3v6L4.5 18.5A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.5-2.5L14 9V3"/><path d="M7 15h10"/>',
    "folder": '<path d="M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z"/>',
    "check": '<path d="m5 12 5 5 9-10"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "left": '<path d="m15 6-6 6 6 6"/>',
    "right": '<path d="m9 6 6 6-6 6"/>',
    "open": '<path d="M14 3H6v18h12V7z"/><path d="M14 3v4h4M9 13h6M9 17h6"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
}

_ICON_PROP = "_lkm_icon"


def _svg(name: str, color: str) -> bytes:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>').encode()


def pixmap(name: str, size: int = 20, token: str = "text2", ratio: float = 2.0) -> QtGui.QPixmap:
    """Иконка ``name`` в цвете токена темы ``token`` размером ``size`` логических пикселей."""
    color = theme.tokens().get(token, token)
    px = QtGui.QPixmap(int(size * ratio), int(size * ratio))
    px.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(px)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QtCore.QByteArray(_svg(name, color))).render(painter)
    painter.end()
    px.setDevicePixelRatio(ratio)
    return px


def icon(name: str, token: str = "text2", size: int = 20) -> QtGui.QIcon:
    result = QtGui.QIcon()
    result.addPixmap(pixmap(name, size, token))
    result.addPixmap(pixmap(name, size, "text3"), QtGui.QIcon.Mode.Disabled)
    return result


def set_icon(widget, name: str, token: str = "text2", size: int = 20) -> None:
    """Задать иконку кнопке (или картинку QLabel) и запомнить её для перекраски при смене темы."""
    widget.setProperty(_ICON_PROP, (name, token, size))
    if isinstance(widget, QtWidgets.QLabel):
        widget.setPixmap(pixmap(name, size, token))
    else:
        widget.setIcon(icon(name, token, size))
        widget.setIconSize(QtCore.QSize(size, size))


def refresh_icons(root: QtWidgets.QWidget) -> None:
    """Перекрасить все иконки, заданные через :func:`set_icon`, под текущую тему."""
    for widget in [root, *root.findChildren(QtWidgets.QWidget)]:
        spec = widget.property(_ICON_PROP)
        if spec:
            set_icon(widget, *spec)


def icon_button(parent, name: str, tooltip: str, token: str = "text2", size: int = 18) -> QtWidgets.QPushButton:
    """Кнопка-иконка темы (variant="icon") с подсказкой и accessibleName (U-16)."""
    button = QtWidgets.QPushButton(parent)
    theme.set_variant(button, "icon")
    set_icon(button, name, token, size)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setFixedSize(size + 12, size + 12)
    button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    return button


class Logo(QtWidgets.QWidget):
    """Компактный логотип «ЛКМщик» плитками (как в макете), 24 px высотой, векторный (U-18)."""

    LETTERS = (("Л", "#209FA6", "#FFFFFF"), ("К", "#FFC93C", "#1C2524"), ("М", "#3F768D", "#FFFFFF"),
               ("щ", "#1C2524", "#FFFFFF"), ("и", "#1C2524", "#FFFFFF"), ("к", "#1C2524", "#FFFFFF"))
    HEIGHT = 24

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("ЛКМщик")
        self.setToolTip("ЛКМщик — среда разработки лакокрасочных рецептур")
        self._font = QtGui.QFont(self.font())
        self._font.setPixelSize(15)
        self._font.setBold(True)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)

    def _widths(self):
        metrics = QtGui.QFontMetrics(self._font)
        return [max(18, metrics.horizontalAdvance(ch) + 6) for ch, _, _ in self.LETTERS]

    def sizeHint(self):
        return QtCore.QSize(sum(self._widths()), self.HEIGHT)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setFont(self._font)
        x = 0
        for (ch, bg, fg), w in zip(self.LETTERS, self._widths()):
            rect = QtCore.QRect(x, 0, w, self.HEIGHT)
            painter.fillRect(rect, QtGui.QColor(bg))
            painter.setPen(QtGui.QColor(fg))
            painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, ch)
            x += w
        painter.end()
