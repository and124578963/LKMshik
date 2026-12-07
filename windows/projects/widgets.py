"""Небольшие виджеты экрана «Проекты»: подпись с многоточием, перенос по строкам, адаптивная сетка.

Без фиксированных ширин, обрезающих текст (U-12): длинный текст — с многоточием и полным
текстом в подсказке, карточки переносятся по колонкам под ширину окна.
"""
from __future__ import annotations

from typing import List, Optional

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import theme


def label(text: str = "", parent=None, role: Optional[str] = None, tone: Optional[str] = None,
          **props) -> QtWidgets.QLabel:
    widget = QtWidgets.QLabel(text, parent)
    theme.set_props(widget, role=role, tone=tone, **props)
    return widget


class Divider(QtWidgets.QWidget):
    """Горизонтальная линия цвета ``border`` темы."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), theme.color("border"))
        painter.end()


class ElidedLabel(QtWidgets.QLabel):
    """QLabel, который не растягивает раскладку: не помещается — «…» и полный текст в подсказке."""

    def __init__(self, text: str = "", parent=None, role: Optional[str] = None, tone: Optional[str] = None,
                 mode: Qt.TextElideMode = Qt.TextElideMode.ElideRight):
        super().__init__(parent)
        self._full = ""
        self._mode = mode
        self._own_tooltip = ""
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        theme.set_props(self, role=role, tone=tone)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 — API Qt
        self._full = text or ""
        self.setAccessibleName(self._full)
        self._update()

    def fullText(self) -> str:  # noqa: N802
        return self._full

    def setOwnToolTip(self, text: str) -> None:  # noqa: N802
        self._own_tooltip = text
        self._update()

    def isElided(self) -> bool:  # noqa: N802
        return super().text() != self._full

    def sizeHint(self):
        hint = super().sizeHint()
        m = self.contentsMargins()
        return QtCore.QSize(self.fontMetrics().horizontalAdvance(self._full) + 4 + m.left() + m.right(),
                            hint.height())

    def minimumSizeHint(self):
        return QtCore.QSize(24, super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QtCore.QEvent.Type.FontChange, QtCore.QEvent.Type.StyleChange):
            self._update()
            self.updateGeometry()

    def _update(self):
        width = self.contentsRect().width()
        metrics = self.fontMetrics()
        if not width or metrics.horizontalAdvance(self._full) <= width:
            elided = self._full
        else:
            elided = metrics.elidedText(self._full, self._mode, width)
        super().setText(elided)
        tips = [t for t in ((self._full if elided != self._full else ""), self._own_tooltip) if t]
        self.setToolTip("\n".join(tips))


class FlowLayout(QtWidgets.QLayout):
    """Раскладка «по строкам с переносом» (чипы требований ТЗ)."""

    def __init__(self, parent=None, spacing: int = 6):
        super().__init__(parent)
        self._items: List[QtWidgets.QLayoutItem] = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, width):  # noqa: N802
        return self._do_layout(QtCore.QRect(0, 0, width, 0), dry=True)

    def setGeometry(self, rect):  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, dry=False)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        size = QtCore.QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QtCore.QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect, dry):
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_height = area.x(), area.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > area.right() + 1 and line_height > 0:
                x = area.x()
                y += line_height + self._spacing
                line_height = 0
            if not dry:
                item.setGeometry(QtCore.QRect(QtCore.QPoint(x, y), hint))
            x += hint.width() + self._spacing
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + m.bottom()


class CardGrid(QtWidgets.QWidget):
    """Сетка карточек равной ширины: число колонок — по ширине (минимум ``min_width`` на карточку)."""

    def __init__(self, parent=None, min_width: int = 260, spacing: int = 12):
        super().__init__(parent)
        self.min_width = min_width
        self._widgets: List[QtWidgets.QWidget] = []
        self._columns = 0
        self._grid = QtWidgets.QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Minimum)

    def widgets(self) -> List[QtWidgets.QWidget]:
        return list(self._widgets)

    def set_widgets(self, widgets: List[QtWidgets.QWidget]) -> None:
        for widget in self._widgets:
            if widget not in widgets:
                self._grid.removeWidget(widget)
        self._widgets = list(widgets)
        for widget in self._widgets:
            widget.setParent(self)
        self._columns = 0
        self._relayout(force=True)

    def columns(self) -> int:
        return self._columns

    def columns_for(self, width: int) -> int:
        spacing = self._grid.spacing()
        return max(1, (width + spacing) // (self.min_width + spacing))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self, force: bool = False):
        width = self.width() or (self.parentWidget().width() if self.parentWidget() else 0)
        columns = self.columns_for(width)
        if columns == self._columns and not force:
            return
        for widget in self._widgets:
            self._grid.removeWidget(widget)
        for col in range(max(columns, self._columns)):
            self._grid.setColumnStretch(col, 1 if col < columns else 0)
            self._grid.setColumnMinimumWidth(col, 0)
        self._columns = columns
        for index, widget in enumerate(self._widgets):
            self._grid.addWidget(widget, index // columns, index % columns)
            widget.show()
