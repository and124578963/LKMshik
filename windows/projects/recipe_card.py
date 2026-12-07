"""Карточка рецептуры в итерации (бывший ``projects.Recepture``) и плитка «+ Новая рецептура».

Карточка фокусируется с клавиатуры (Tab), открывается Enter/двойным щелчком, имеет контекстное меню
и кнопку «⋯» (U-16); статусы характеристик показаны значком и подписью, а не только цветом (U-15);
длинные названия — с многоточием (U-12), числа — с десятичной запятой (U-13).
"""
from __future__ import annotations

from typing import Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import theme
from common.ui_elements import generate_color
from windows.projects import icons, store
from windows.projects.widgets import Divider, ElidedLabel, label

MIME_RECIPE = "application/x-lkmshik-recipe"
MAX_COMPONENTS = 6
MAX_PROPERTIES = 6

STATUS_VIEW = {
    # статус: (значок, тон, подпись для подсказки/чтения с экрана)
    store.STATUS_OK: ("✓", "success", "в норме"),
    store.STATUS_BAD: ("✕", "danger", "вне ТЗ"),
    store.STATUS_NONE: ("", "tertiary", "не измерено"),  # значение и так «—»
    store.STATUS_NEUTRAL: ("", "secondary", "без оценки"),
}


def plural(n: int, forms: Tuple[str, str, str]) -> str:
    """plural(3, ("компонент", "компонента", "компонентов")) → «компонента»."""
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def swatch(parent, color: str, size: int = 16) -> QtWidgets.QLabel:
    """Образец цвета; прозрачный цвет — на шахматном фоне."""
    widget = QtWidgets.QLabel(parent)
    theme.set_role(widget, "swatch")
    image = QtGui.QPixmap.fromImage(generate_color(color or store.DEFAULT_COLOR))
    ratio = 2.0
    image = image.scaled(int(size * ratio), int(size * ratio), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    image.setDevicePixelRatio(ratio)
    widget.setPixmap(image)
    widget.setFixedSize(size + 2, size + 2)
    widget.setScaledContents(False)
    widget.setToolTip("Цвет рецептуры" if QtGui.QColor(color or "").alpha() else "Цвет не задан")
    return widget


def badge(parent, text: str, tone: Optional[str] = None, category: Optional[str] = None) -> QtWidgets.QLabel:
    widget = QtWidgets.QLabel(text, parent)
    theme.set_props(widget, role="badge", tone=tone, category=category)
    return widget


class RecipeCard(QtWidgets.QFrame):
    """Карточка рецептуры. Сигналы несут саму карточку; ``move_requested`` — сдвиг на ±1."""

    open_requested = QtCore.Signal(object)
    delete_requested = QtCore.Signal(object)
    move_requested = QtCore.Signal(object, int)
    dropped = QtCore.Signal(object, str)  # (карточка-цель, имя перетащенной рецептуры)

    def __init__(self, summary: store.RecipeSummary, parent=None, movable: bool = True,
                 show_location: bool = False):
        super().__init__(parent)
        self.summary = summary
        self.project, self.iteration, self.name = summary.project, summary.iteration, summary.name
        self.movable = movable
        self._press_pos: Optional[QtCore.QPoint] = None
        self._drop_highlight = False

        theme.set_role(self, "card")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(movable)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Preferred)
        self.setAccessibleName(f"Рецептура {summary.name}")
        self.setAccessibleDescription("Enter — открыть, Delete — удалить, Ctrl+стрелки — переставить")
        self.setToolTip("Двойной щелчок или Enter — открыть рецептуру")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 8, 12)
        layout.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(swatch(self, summary.color))
        self.title = ElidedLabel(summary.name, self, role="heading")
        head.addWidget(self.title, 1)
        self.more_btn = icons.icon_button(self, "more", f"Действия с рецептурой «{summary.name}»", size=16)
        self.more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # то же меню — клавишей меню/Shift+F10
        self.more_btn.clicked.connect(lambda: self.show_menu(self.more_btn.mapToGlobal(
            QtCore.QPoint(0, self.more_btn.height()))))
        head.addWidget(self.more_btn)
        layout.addLayout(head)

        if show_location:
            where = ElidedLabel(f"{summary.project} · {store.display_name(summary.iteration)}", self,
                                role="caption")
            layout.addWidget(where)

        if summary.error:
            error = label("Не удалось прочитать рецептуру", self, role="caption", tone="danger")
            error.setToolTip(summary.error)
            error.setWordWrap(True)
            layout.addWidget(error)
        else:
            self._add_components(layout)
            self._add_properties(layout)
        layout.addStretch(1)
        self._add_footer(layout)

    # ----------------------------------------------------------------- содержимое

    def _rows_grid(self, layout) -> QtWidgets.QGridLayout:
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(2)
        grid.setColumnStretch(0, 1)
        layout.addLayout(grid)
        return grid

    def _add_components(self, layout):
        components = self.summary.components
        if not components:
            layout.addWidget(label("Состав не заполнен", self, role="caption"))
            return
        grid = self._rows_grid(layout)
        for row, (name, amount) in enumerate(components[:MAX_COMPONENTS]):
            grid.addWidget(ElidedLabel(name, self), row, 0)
            value = label(amount, self)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(value, row, 1)
        rest = len(components) - MAX_COMPONENTS
        total = f"всего {store.format_number(store.normalize_mass(self.summary.total_mass))} г"
        text = f"ещё {rest} {plural(rest, ('компонент', 'компонента', 'компонентов'))} · {total}" \
            if rest > 0 else total
        caption = label(text, self, role="caption")
        if rest > 0:
            caption.setToolTip("\n".join(f"{n} — {a}" for n, a in components[MAX_COMPONENTS:]))
        layout.addWidget(caption)

    def _add_properties(self, layout):
        props = self.summary.properties
        if not props:
            return
        layout.addWidget(Divider(self))
        grid = self._rows_grid(layout)
        for row, prop in enumerate(props[:MAX_PROPERTIES]):
            glyph, tone, text = STATUS_VIEW[prop.status]
            tip = f"{prop.name}: {prop.value or 'не измерено'}"
            if prop.required:
                tip += f"\nТЗ: {prop.required}"
            tip += f"\nСтатус: {text}"
            name = ElidedLabel(prop.name, self, tone="secondary")
            name.setOwnToolTip(tip)
            grid.addWidget(name, row, 0)
            value = label(prop.value or "—", self, tone=None if prop.value else "tertiary")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setToolTip(tip)
            grid.addWidget(value, row, 1)
            status = label(glyph, self, tone=tone)
            status.setFixedWidth(14)
            status.setAlignment(Qt.AlignmentFlag.AlignCenter)
            status.setToolTip(text)
            status.setAccessibleName(text)
            grid.addWidget(status, row, 2)
        rest = len(props) - MAX_PROPERTIES
        if rest > 0:
            more = label(f"ещё {rest} {plural(rest, ('характеристика', 'характеристики', 'характеристик'))}",
                         self, role="caption")
            more.setToolTip("\n".join(f"{p.name}: {p.value or '—'} ({STATUS_VIEW[p.status][2]})"
                                      for p in props[MAX_PROPERTIES:]))
            layout.addWidget(more)

    def _add_footer(self, layout):
        bad, ok, none = (self.summary.count(s) for s in (store.STATUS_BAD, store.STATUS_OK, store.STATUS_NONE))
        if not (bad or ok or none):
            return
        foot = QtWidgets.QHBoxLayout()
        foot.setSpacing(6)
        if bad:
            foot.addWidget(badge(self, f"✕ {bad} вне ТЗ", tone="danger"))
        if ok:
            foot.addWidget(badge(self, f"✓ {ok} в норме", tone="success"))
        if none:
            foot.addWidget(badge(self, f"{none} не измерено", category="Producer"))
        foot.addStretch(1)
        layout.addLayout(foot)

    # ----------------------------------------------------------------- действия

    def menu(self) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(self)
        menu.addAction(icons.icon("open"), "Открыть", lambda: self.open_requested.emit(self))
        if self.movable:
            menu.addSeparator()
            left = menu.addAction(icons.icon("left"), "Переместить влево", lambda: self.move_requested.emit(self, -1))
            left.setShortcut(QtGui.QKeySequence("Ctrl+Left"))
            right = menu.addAction(icons.icon("right"), "Переместить вправо",
                                   lambda: self.move_requested.emit(self, 1))
            right.setShortcut(QtGui.QKeySequence("Ctrl+Right"))
        menu.addSeparator()
        delete = menu.addAction(icons.icon("trash", "danger"), "Удалить…", lambda: self.delete_requested.emit(self))
        delete.setShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Delete))
        return menu

    def show_menu(self, global_pos: QtCore.QPoint):
        self.setFocus(Qt.FocusReason.PopupFocusReason)
        self.menu().exec(global_pos)

    def contextMenuEvent(self, event):
        self.show_menu(event.globalPos())

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        key, mods = event.key(), event.modifiers()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.open_requested.emit(self)
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_requested.emit(self)
        elif self.movable and mods & Qt.KeyboardModifier.ControlModifier and key in (Qt.Key.Key_Left,
                                                                                    Qt.Key.Key_Right):
            self.move_requested.emit(self, -1 if key == Qt.Key.Key_Left else 1)
        elif key == Qt.Key.Key_Menu:
            self.show_menu(self.mapToGlobal(QtCore.QPoint(16, 16)))
        else:
            super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.open_requested.emit(self)
        else:
            super().mouseDoubleClickEvent(event)

    # ----------------------------------------------------------------- перетаскивание (порядок в итерации)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self.movable and self._press_pos is not None and event.buttons() & Qt.MouseButton.LeftButton
                and (event.position().toPoint() - self._press_pos).manhattanLength()
                >= QtWidgets.QApplication.startDragDistance()):
            self._press_pos = None
            drag = QtGui.QDrag(self)
            mime = QtCore.QMimeData()
            mime.setData(MIME_RECIPE, self.key_bytes())
            drag.setMimeData(mime)
            drag.setPixmap(self.grab().scaledToWidth(min(240, self.width()),
                                                     Qt.TransformationMode.SmoothTransformation))
            drag.exec(Qt.DropAction.MoveAction)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._press_pos = None
        super().mouseReleaseEvent(event)

    def key_bytes(self) -> QtCore.QByteArray:
        return QtCore.QByteArray("\x1f".join((self.project, self.iteration, self.name)).encode())

    @staticmethod
    def parse_key(data) -> Optional[Tuple[str, str, str]]:
        parts = bytes(data).decode(errors="replace").split("\x1f")
        return tuple(parts) if len(parts) == 3 else None

    def _accepts(self, event) -> Optional[str]:
        if not event.mimeData().hasFormat(MIME_RECIPE):
            return None
        key = self.parse_key(event.mimeData().data(MIME_RECIPE))
        if key is None or key[:2] != (self.project, self.iteration) or key[2] == self.name:
            return None
        return key[2]

    def dragEnterEvent(self, event):
        if self._accepts(event):
            self._drop_highlight = True
            self.update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._drop_highlight = False
        self.update()

    def dropEvent(self, event):
        self._drop_highlight = False
        self.update()
        name = self._accepts(event)
        if name:
            event.acceptProposedAction()
            self.dropped.emit(self, name)

    # ----------------------------------------------------------------- фокус

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QtWidgets.QScrollArea):
            parent = parent.parentWidget()
        if isinstance(parent, QtWidgets.QScrollArea):
            parent.ensureWidgetVisible(self, 16, 16)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.hasFocus() or self._drop_highlight:
            painter = QtGui.QPainter(self)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            pen = QtGui.QPen(theme.color("focusRing"), 2)
            if self._drop_highlight:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)
            painter.end()


class AddTile(QtWidgets.QAbstractButton):
    """Плитка с пунктирной рамкой «+ Новая рецептура» (U-19). Фокусируется, нажимается Enter/пробелом."""

    def __init__(self, text: str, hint: str = "", parent=None, min_height: int = 120):
        super().__init__(parent)
        self.setText(text)
        self._hint = hint
        self.setAccessibleName(text)
        self.setToolTip(text)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(min_height)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Preferred)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self):
        return QtCore.QSize(260, self.minimumHeight())

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        t = theme.tokens()
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rect = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        hovered = self.underMouse() or self.isDown()
        if hovered:
            painter.setBrush(QtGui.QColor(t["surface2"]))
        pen = QtGui.QPen(QtGui.QColor(t["focusRing"] if self.hasFocus() else t["borderStrong"]),
                         2 if self.hasFocus() else 1)
        pen.setStyle(Qt.PenStyle.SolidLine if self.hasFocus() else Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawRoundedRect(rect, 6, 6)

        plus = icons.pixmap("plus", 20, "accent")
        metrics = self.fontMetrics()
        lines = [self.text()] + ([self._hint] if self._hint else [])
        block = 20 + 6 + metrics.height() * len(lines)
        y = (self.height() - block) / 2
        painter.drawPixmap(QtCore.QPointF((self.width() - 20) / 2, y), plus)
        y += 26
        for index, line in enumerate(lines):
            font = QtGui.QFont(self.font())
            font.setWeight(QtGui.QFont.Weight.DemiBold if index == 0 else QtGui.QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(QtGui.QColor(t["text2"] if index == 0 else t["text3"]))
            text = QtGui.QFontMetrics(font).elidedText(line, Qt.TextElideMode.ElideRight, self.width() - 16)
            painter.drawText(QtCore.QRectF(8, y, self.width() - 16, metrics.height()),
                             Qt.AlignmentFlag.AlignCenter, text)
            y += metrics.height()
        painter.end()
