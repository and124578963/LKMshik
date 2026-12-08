"""Редактор состава рецептуры: строки компонентов и комментариев, перестановка, нумерация.

* :class:`CompositionEditor` — один список (компонент А или Б). Сигнал ``changed`` — любая мутация
  (строка добавлена/удалена/перемещена, изменены название, масса, комментарий) — C-02.
* :class:`ComponentRow` — строка: ручка перетаскивания, №, значок категории, название (с
  автодополнением), масса, «⋯» (комментарий/вверх/вниз/удалить).

Категория определяется по :class:`component_loader.ComponentCatalog` окна — без запросов к базе
на каждое нажатие (C-11), точным совпадением названия (C-14). Перетаскивание — только своих строк
своего списка: собственный MIME-тип и проверка источника (C-15, C-16). Порядок строк меняется и с
клавиатуры: Alt+↑ / Alt+↓.
"""
import os
from typing import List, Optional, Tuple, Union

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import paths, theme
from common.ui_elements import get_numeric_validator, scaled_pixmap
from component_loader import ComponentCatalog, load_component
from recipe_model import NONE_COMMENT, PARAM_NAMES

ROW_MIME = "application/x-lkmshik-recipe-row"
DRAG_DISTANCE = 6   # px: строка короткая, системные 10 px ощущаются «залипанием»

# Категория компонента в базе → (иконка строки, название категории)
CATEGORY_ICONS = {
    "Solvents": ("images/solvent.png", "Растворитель"),
    "Pigments": ("images/pigment.png", "Пигмент"),
    "Fillers": ("images/filler.png", "Наполнитель"),
    "Films": ("images/film.png", "Плёнкообразователь"),
    "Additives": ("images/additive.png", "Функциональная добавка"),
    "PigmPast": ("images/pigm_past.png", "Пигментная паста"),
    "Hardener": ("images/hardener.png", "Отвердитель"),
}
NOT_FOUND_TIP = ("Компонента нет в «Моей лаборатории» — строка не учитывается в расчёте.\n"
                 "Проверьте название или добавьте компонент в «Мою лабораторию».")


class ComponentRow(QtWidgets.QFrame):
    """Строка состава: компонент (название + масса) или комментарий."""
    changed = QtCore.Signal()
    massChanged = QtCore.Signal()

    def __init__(self, editor: "CompositionEditor", name: str = "", mass: str = "",
                 comment: Optional[str] = None):
        super().__init__(editor.rows_widget)
        self.editor = editor
        self.category = ""
        self.is_comment = False
        self._problem = ""

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 1, 0, 1)
        layout.setSpacing(6)

        self.handle = QtWidgets.QLabel("⋮⋮", self)
        self.handle.setFixedWidth(14)
        self.handle.setToolTip("Перетащите, чтобы изменить порядок (или Alt+↑ / Alt+↓)")
        self.handle.setCursor(QtGui.QCursor(Qt.CursorShape.OpenHandCursor))
        theme.set_tone(self.handle, "tertiary")
        layout.addWidget(self.handle)

        self.number_l = QtWidgets.QLabel(self)
        self.number_l.setFixedWidth(22)
        self.number_l.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        theme.set_tone(self.number_l, "secondary")
        layout.addWidget(self.number_l)

        self.icon = QtWidgets.QLabel(self)
        self.icon.setFixedSize(24, 24)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon.installEventFilter(self)
        layout.addWidget(self.icon)

        self.name_edit = QtWidgets.QLineEdit(self)
        self.name_edit.setPlaceholderText("Начните вводить название компонента…")
        self.name_edit.setAccessibleName("Компонент")
        self.name_edit.setMinimumWidth(160)
        completer = QtWidgets.QCompleter(editor.names_model, self.name_edit)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)
        self.name_edit.setCompleter(completer)
        layout.addWidget(self.name_edit, 1)

        self.badge = QtWidgets.QLabel(self)
        theme.set_props(self.badge, role="badge", tone="warning")
        self.badge.hide()
        layout.addWidget(self.badge)

        self.mass_edit = QtWidgets.QLineEdit(self)
        self.mass_edit.setFixedWidth(90)
        self.mass_edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.mass_edit.setValidator(get_numeric_validator())
        self.mass_edit.setPlaceholderText("г")
        self.mass_edit.setAccessibleName("Масса, г")
        layout.addWidget(self.mass_edit)

        self.comment_edit = QtWidgets.QLineEdit(self)
        self.comment_edit.setPlaceholderText("Комментарий (не участвует в расчёте)")
        self.comment_edit.setAccessibleName("Комментарий")
        font = self.comment_edit.font()
        font.setItalic(True)
        self.comment_edit.setFont(font)
        self.comment_edit.hide()
        layout.addWidget(self.comment_edit, 1)

        self.menu_btn = QtWidgets.QPushButton("⋯", self)
        theme.set_variant(self.menu_btn, "icon")
        self.menu_btn.setFixedWidth(28)
        self.menu_btn.setToolTip("Действия со строкой")
        self.menu_btn.setAccessibleName("Действия со строкой")
        self.menu = QtWidgets.QMenu(self.menu_btn)
        self.toggle_action = self.menu.addAction("Сделать комментарием", self.toggle_comment)
        self.menu.addAction("Переместить вверх\tAlt+↑", lambda: self.editor.move_by(self, -1))
        self.menu.addAction("Переместить вниз\tAlt+↓", lambda: self.editor.move_by(self, 1))
        self.menu.addSeparator()
        self.menu.addAction("Удалить строку", lambda: self.editor.remove_row(self))
        self.menu_btn.setMenu(self.menu)
        layout.addWidget(self.menu_btn)

        self.name_edit.setText(name or "")
        self.mass_edit.setText(str(mass or ""))
        self._update_category()
        if comment is not None and comment != NONE_COMMENT:
            self.set_comment_mode(True)
            self.comment_edit.setText(str(comment).replace("\n", " "))

        self.name_edit.textChanged.connect(self._on_name)
        self.mass_edit.textChanged.connect(self._on_mass)
        self.mass_edit.editingFinished.connect(self._normalize_mass)
        self.comment_edit.textChanged.connect(lambda *_: self.changed.emit())
        for w in (self.name_edit, self.mass_edit, self.comment_edit):
            w.installEventFilter(self)

    # ------------------------------------------------------------------ данные

    def get_data(self) -> Union[str, tuple]:
        """Как в файле: строка — комментарий, (название, масса) — компонент."""
        if self.is_comment:
            return self.comment_edit.text()
        return self.name_edit.text(), self.mass_edit.text()

    def get_category(self) -> str:
        return "" if self.is_comment else self.category

    def set_amount(self, amount: str) -> None:
        self.mass_edit.setText(amount)

    def set_number(self, number: Optional[int]) -> None:
        self.number_l.setText("" if number is None else str(number))

    # ------------------------------------------------------------------ события

    def _on_name(self, *_):
        self._update_category()
        self.changed.emit()
        self.massChanged.emit()

    def _on_mass(self, *_):
        self.changed.emit()
        self.massChanged.emit()

    def _normalize_mass(self):
        text = self.mass_edit.text()
        if "." in text:
            self.mass_edit.setText(text.replace(".", ","))

    def _update_category(self):
        found = self.editor.catalog.lookup(self.name_edit.text())
        self.category = found[0] if found else ""
        self._update_icon()

    def _update_icon(self):
        name = self.name_edit.text().strip()
        if self.is_comment:
            self.icon.clear()
            self.icon.setText("✎")
            self.icon.setToolTip("Комментарий")
            theme.set_props(self.icon, role=None, tone="tertiary", category=None)
        elif self.category:
            path, _title = CATEGORY_ICONS[self.category]
            # подложка цвета категории — иконка читается и в тёмной теме
            theme.set_props(self.icon, role="badge", tone=None, category=self.category)
            self.icon.setPixmap(scaled_pixmap(os.path.join(str(paths.resource_dir()), path), 16, 16, self.icon))
            self.icon.setToolTip("")   # подробности — лениво, при наведении (eventFilter)
        elif name:
            self.icon.clear()
            self.icon.setText("?")
            theme.set_props(self.icon, role="badge", tone="warning", category=None)
            self.icon.setToolTip(NOT_FOUND_TIP)
        else:
            self.icon.clear()
            self.icon.setText("")
            theme.set_props(self.icon, role=None, tone=None, category=None)
            self.icon.setToolTip("Введите название компонента")
        self._update_badge()

    def set_problem(self, missing: Optional[List[str]]) -> None:
        """Показать, каких данных не хватает компоненту (U-06)."""
        self._problem = ", ".join(PARAM_NAMES.get(p, p) for p in missing) if missing else ""
        self._update_badge()

    def _update_badge(self):
        if self.is_comment:
            self.badge.hide()
            return
        name = self.name_edit.text().strip()
        if name and not self.category:
            self.badge.setText("Нет в базе")
            self.badge.setToolTip(NOT_FOUND_TIP)
            self.badge.show()
        elif self._problem:
            self.badge.setText("Нет данных")
            self.badge.setToolTip(f"Не указано в «Моей лаборатории»: {self._problem}.\n"
                                  "Часть характеристик не рассчитана.")
            self.badge.show()
        else:
            self.badge.hide()

    def eventFilter(self, obj, event):
        if obj is self.icon and event.type() == QtCore.QEvent.Type.ToolTip and self.category \
                and not self.is_comment and not self.icon.toolTip():
            component = load_component(self.category, self.name_edit.text())
            title = CATEGORY_ICONS[self.category][1]
            self.icon.setToolTip(component.describe() if component is not None else title)
        if event.type() == QtCore.QEvent.Type.KeyPress and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            if event.key() == Qt.Key.Key_Up:
                self.editor.move_by(self, -1)
                return True
            if event.key() == Qt.Key.Key_Down:
                self.editor.move_by(self, 1)
                return True
        return super().eventFilter(obj, event)

    def toggle_comment(self):
        self.set_comment_mode(not self.is_comment)
        if self.is_comment and not self.comment_edit.text():
            self.comment_edit.setText(self.name_edit.text())
        self.editor.renumber()
        self.changed.emit()
        self.massChanged.emit()

    def set_comment_mode(self, comment: bool):
        self.is_comment = comment
        self.name_edit.setVisible(not comment)
        self.mass_edit.setVisible(not comment)
        self.comment_edit.setVisible(comment)
        self.toggle_action.setText("Сделать компонентом" if comment else "Сделать комментарием")
        self._update_icon()

class RowsContainer(QtWidgets.QWidget):
    """Контейнер строк: перетаскивание мышью за свободную часть строки (ручку «⋮⋮», номер, значок).

    Поля ввода и кнопки события мыши забирают себе, поэтому перетаскивание начинается только с «пустых»
    мест строки — событие от них всплывает сюда.
    """

    def __init__(self, editor: "CompositionEditor"):
        super().__init__(editor)
        self.editor = editor
        self.setAcceptDrops(True)
        self._press: Optional[Tuple[QtCore.QPoint, "ComponentRow"]] = None

    def row_at(self, pos: QtCore.QPoint) -> Optional["ComponentRow"]:
        child = self.childAt(pos)
        while child is not None and child.parentWidget() is not self:
            child = child.parentWidget()
        return child if isinstance(child, ComponentRow) else None

    def mousePressEvent(self, event):
        row = self.row_at(event.position().toPoint()) if event.button() == Qt.MouseButton.LeftButton else None
        self._press = (event.position().toPoint(), row) if row is not None else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            start, row = self._press
            distance = min(QtWidgets.QApplication.startDragDistance(), DRAG_DISTANCE)
            if (event.position().toPoint() - start).manhattanLength() >= distance:
                self._press = None
                self.editor.start_drag(row)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._press = None
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event):
        self.editor.drag_enter(event)

    def dragMoveEvent(self, event):
        self.editor.drag_move(event, event.position().toPoint())

    def dragLeaveEvent(self, event):
        self.editor.drop_line.hide()

    def dropEvent(self, event):
        self.editor.drop(event, event.position().toPoint())


class CompositionEditor(QtWidgets.QWidget):
    """Список строк одного компонента (А или Б)."""
    changed = QtCore.Signal()
    massChanged = QtCore.Signal()

    def __init__(self, parent: QtWidgets.QWidget, catalog: ComponentCatalog,
                 names_model: QtCore.QStringListModel):
        super().__init__(parent)
        self.catalog = catalog
        self.names_model = names_model
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        header = QtWidgets.QWidget(self)
        h = QtWidgets.QHBoxLayout(header)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        for text, width, stretch in (("", 14, 0), ("№", 22, 0), ("", 24, 0), ("Компонент", 0, 1),
                                     ("Масса, г", 90, 0), ("", 28, 0)):
            label = QtWidgets.QLabel(text, header)
            theme.set_role(label, "label")
            if width:
                label.setFixedWidth(width)
            if text.startswith("Масса") or text == "№":
                label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            h.addWidget(label, stretch)
        layout.addWidget(header)

        self.rows_widget = RowsContainer(self)
        self.rows_layout = QtWidgets.QVBoxLayout(self.rows_widget)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(2)
        layout.addWidget(self.rows_widget)

        self.drop_line = QtWidgets.QFrame(self.rows_widget)
        self.drop_line.setFixedHeight(2)
        self.drop_line.setAutoFillBackground(True)
        self.drop_line.hide()
        self._paint_drop_line()
        theme.manager().changed.connect(self._paint_drop_line)

        footer = QtWidgets.QWidget(self)
        f = QtWidgets.QHBoxLayout(footer)
        f.setContentsMargins(36, 2, 0, 0)
        f.setSpacing(8)
        self.add_btn = QtWidgets.QPushButton("+ Строка", footer)
        self.add_btn.setToolTip("Добавить строку компонента")
        theme.set_variant(self.add_btn, "ghost")
        self.add_btn.clicked.connect(lambda: self.add_row(focus=True))
        f.addWidget(self.add_btn)
        self.add_comment_btn = QtWidgets.QPushButton("+ Комментарий", footer)
        self.add_comment_btn.setToolTip("Добавить строку-комментарий (не участвует в расчёте)")
        theme.set_variant(self.add_comment_btn, "ghost")
        self.add_comment_btn.clicked.connect(lambda: self.add_row(comment="", focus=True))
        f.addWidget(self.add_comment_btn)
        f.addStretch(1)
        layout.addWidget(footer)

    def _paint_drop_line(self, *_):
        palette = self.drop_line.palette()
        palette.setColor(QtGui.QPalette.ColorRole.Window, theme.color("accent"))
        self.drop_line.setPalette(palette)

    # ------------------------------------------------------------------ строки

    def rows(self) -> List[ComponentRow]:
        result = []
        for i in range(self.rows_layout.count()):
            w = self.rows_layout.itemAt(i).widget()
            if isinstance(w, ComponentRow):
                result.append(w)
        return result

    # Совместимость со старым Ui_Component
    def get_list_obj(self, raw=False) -> List[ComponentRow]:
        return self.rows()

    def add_row(self, name: str = "", value: str = "", callback_mass=None, comment: Optional[str] = None,
                index: Optional[int] = None, focus: bool = False, **_ignored) -> ComponentRow:
        row = ComponentRow(self, name=name, mass=value, comment=comment)
        row.changed.connect(self.changed)
        row.massChanged.connect(self.massChanged)
        if index is None:
            self.rows_layout.addWidget(row)
        else:
            self.rows_layout.insertWidget(index, row)
        self.renumber()
        if focus:
            (row.comment_edit if row.is_comment else row.name_edit).setFocus()
            self.changed.emit()
            self.massChanged.emit()
        return row

    def remove_row(self, row: ComponentRow) -> None:
        rows = self.rows()
        index = rows.index(row)
        self.rows_layout.removeWidget(row)
        row.hide()
        row.deleteLater()
        self.renumber()
        rest = self.rows()
        if rest:
            target = rest[min(index, len(rest) - 1)]
            (target.comment_edit if target.is_comment else target.name_edit).setFocus()
        self.changed.emit()
        self.massChanged.emit()

    def move_row(self, row: ComponentRow, new_index: int) -> None:
        rows = self.rows()
        old = rows.index(row)
        new_index = max(0, min(new_index, len(rows) - 1))
        if new_index == old:
            return
        self.rows_layout.removeWidget(row)
        self.rows_layout.insertWidget(new_index, row)
        self.renumber()
        self.changed.emit()

    def move_by(self, row: ComponentRow, delta: int) -> None:
        focus = QtWidgets.QApplication.focusWidget()
        self.move_row(row, self.rows().index(row) + delta)
        if focus is not None:
            focus.setFocus()

    def clear(self) -> None:
        for row in self.rows():
            self.rows_layout.removeWidget(row)
            row.deleteLater()

    def renumber(self) -> None:
        number = 1
        for row in self.rows():
            if row.is_comment:
                row.set_number(None)
            else:
                row.set_number(number)
                number += 1

    def data(self) -> list:
        return [row.get_data() for row in self.rows()]

    def categories(self) -> List[str]:
        return [row.get_category() for row in self.rows()]

    def set_problems(self, problems: dict) -> None:
        for row in self.rows():
            if row.is_comment:
                continue
            row.set_problem(problems.get(row.name_edit.text().strip())
                            or problems.get(row.name_edit.text()))

    # ------------------------------------------------------------------ drag & drop

    def start_drag(self, row: ComponentRow) -> None:
        mime = QtCore.QMimeData()
        mime.setData(ROW_MIME, QtCore.QByteArray(str(id(row)).encode()))
        drag = QtGui.QDrag(row)
        drag.setMimeData(mime)
        drag.setPixmap(row.grab())
        drag.setHotSpot(QtCore.QPoint(8, row.height() // 2))
        self._dragged = row
        drag.exec(Qt.DropAction.MoveAction)
        self._dragged = None
        self.drop_line.hide()

    def _accepts(self, event) -> bool:
        source = event.source()
        return (event.mimeData().hasFormat(ROW_MIME) and isinstance(source, ComponentRow)
                and source.editor is self)

    def _drop_index(self, pos: QtCore.QPoint) -> int:
        """Индекс вставки по точке в координатах контейнера строк."""
        y = pos.y()
        rows = self.rows()
        for i, row in enumerate(rows):
            if y < row.geometry().center().y():
                return i
        return len(rows)

    def drag_enter(self, event):
        if self._accepts(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def drag_move(self, event, pos: QtCore.QPoint):
        if not self._accepts(event):
            event.ignore()
            return
        event.acceptProposedAction()
        rows = self.rows()
        index = self._drop_index(pos)
        y = rows[index].geometry().top() - 2 if index < len(rows) else rows[-1].geometry().bottom() + 1
        self.drop_line.setGeometry(0, max(0, y), self.rows_widget.width(), 2)
        self.drop_line.show()
        self.drop_line.raise_()

    def drop(self, event, pos: QtCore.QPoint):
        self.drop_line.hide()
        if not self._accepts(event):
            event.ignore()
            return
        row = event.source()
        rows = self.rows()
        index = self._drop_index(pos)
        old = rows.index(row)
        if index > old:
            index -= 1
        event.acceptProposedAction()
        if index != old:
            self.move_row(row, index)


# Совместимость с прежними именами из recepture.py
Ui_Component = CompositionEditor


class SearchCombobox(QtWidgets.QLineEdit):
    """Поле ввода названия с автодополнением по подстроке без учёта регистра."""

    def __init__(self, parent, list_names):
        super().__init__(parent)
        self.setMinimumWidth(250)
        completer = QtWidgets.QCompleter(sorted(set(list_names), key=str.lower), self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.setCompleter(completer)
