"""Вкладки «Эксперимент» и «Цвет» окна рецептуры.

:class:`ExperimentTable` — параметры проекта: требуемое значение (ТЗ), полученное и оценка.
Номер строки сетки хранится в самой таблице, а не в атрибуте класса (C-12).
"""
from typing import List, Tuple

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import theme
from common.ui_elements import generate_color

# Код статуса в файле → подпись и тон
STATUSES = ((0, "Не оценено", None), (1, "Соответствует", "success"), (-1, "Не соответствует", "danger"))


class ExperimentTable(QtWidgets.QWidget):
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QtWidgets.QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnStretch(0, 3)
        self.grid.setColumnStretch(2, 1)
        for col, text in enumerate(("Параметр", "Требуемое значение", "Полученное значение", "Оценка")):
            label = QtWidgets.QLabel(text, self)
            theme.set_role(label, "label")
            self.grid.addWidget(label, 0, col)
        self._row = 1
        self.rows: List[Tuple[str, str, QtWidgets.QLineEdit, QtWidgets.QComboBox]] = []
        self.empty = QtWidgets.QLabel("В проекте не заданы экспериментальные параметры. "
                                      "Их можно указать в настройках проекта.", self)
        self.empty.setWordWrap(True)
        theme.set_tone(self.empty, "secondary")
        self.grid.addWidget(self.empty, 1, 0, 1, 4)
        self.grid.setRowStretch(1000, 1)

    def add_row(self, name: str, needed: str, value: str, status) -> None:
        if not str(name).strip() and not str(needed).strip() and not str(value).strip():
            # пустые строки параметров проекта сохраняем, но не показываем
            self.rows.append((name, needed, None, None))
            return
        self.empty.hide()
        r = self._row
        name_l = QtWidgets.QLabel(str(name), self)
        name_l.setWordWrap(True)
        self.grid.addWidget(name_l, r, 0, Qt.AlignmentFlag.AlignVCenter)
        needed_l = QtWidgets.QLabel(str(needed) or "—", self)
        needed_l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.grid.addWidget(needed_l, r, 1, Qt.AlignmentFlag.AlignVCenter)
        edit = QtWidgets.QLineEdit(self)
        edit.setText(str(value))
        edit.setAccessibleName(f"{name}: полученное значение")
        edit.setMinimumWidth(120)
        edit.textChanged.connect(lambda *_: self.changed.emit())
        self.grid.addWidget(edit, r, 2)
        combo = QtWidgets.QComboBox(self)
        combo.setAccessibleName(f"{name}: оценка")
        for code, text, _tone in STATUSES:
            combo.addItem(self._status_icon(_tone), text, code)
        try:
            code = int(status)
        except (TypeError, ValueError):
            code = 0
        combo.setCurrentIndex(max(0, combo.findData(code)))
        combo.currentIndexChanged.connect(lambda *_: self.changed.emit())
        self.grid.addWidget(combo, r, 3)
        self.rows.append((name, needed, edit, combo))
        self._row += 1

    @staticmethod
    def _status_icon(tone):
        pixmap = QtGui.QPixmap(12, 12)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(pixmap)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        color = theme.color(tone) if tone else theme.color("borderStrong")
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(1, 1, 10, 10)
        painter.end()
        return QtGui.QIcon(pixmap)

    def get(self) -> list:
        result = []
        for name, needed, edit, combo in self.rows:
            if edit is None:
                result.append((name, needed, "", 0))
            else:
                result.append((name, needed, edit.text(), combo.currentData()))
        return result


class ColorPanel(QtWidgets.QWidget):
    """Требуемый цвет (проекта), полученный цвет рецептуры и ΔE."""
    chooseRequested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        grid = QtWidgets.QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(8)
        for col, text in enumerate(("Требуемый цвет (проект)", "Полученный цвет")):
            label = QtWidgets.QLabel(text, self)
            theme.set_role(label, "label")
            grid.addWidget(label, 0, col)
        self.required = self._swatch()
        self.obtained = self._swatch()
        grid.addWidget(self.required, 1, 0)
        grid.addWidget(self.obtained, 1, 1)
        self.required_l = QtWidgets.QLabel(self)
        self.obtained_l = QtWidgets.QLabel(self)
        for label in (self.required_l, self.obtained_l):
            theme.set_role(label, "caption")
        grid.addWidget(self.required_l, 2, 0)
        grid.addWidget(self.obtained_l, 2, 1)
        self.choose_btn = QtWidgets.QPushButton("Выбрать цвет…", self)
        self.choose_btn.clicked.connect(self.chooseRequested)
        grid.addWidget(self.choose_btn, 3, 1)
        self.delta_l = QtWidgets.QLabel(self)
        self.delta_l.setToolTip("Цветовое различие ΔE (CIE76) между требуемым и полученным цветом")
        theme.set_role(self.delta_l, "heading")
        grid.addWidget(self.delta_l, 4, 0, 1, 2)
        grid.setColumnStretch(2, 1)
        grid.setRowStretch(5, 1)

    def _swatch(self) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(self)
        label.setFixedSize(96, 96)
        label.setScaledContents(True)
        theme.set_role(label, "swatch")
        return label

    @staticmethod
    def _is_set(argb) -> bool:
        return bool(argb) and len(argb) == 9 and argb[1:3].lower() != "00"

    def _show(self, swatch: QtWidgets.QLabel, caption: QtWidgets.QLabel, argb):
        if self._is_set(argb):
            swatch.setPixmap(QtGui.QPixmap.fromImage(generate_color(argb)))
            swatch.setText("")
            caption.setText("#" + argb[3:].upper())
        else:
            swatch.clear()
            swatch.setText("Не задан")
            swatch.setAlignment(Qt.AlignmentFlag.AlignCenter)
            caption.setText("")

    def set_colors(self, project_color, recipe_color, delta_e: str) -> None:
        self._show(self.required, self.required_l, project_color)
        self._show(self.obtained, self.obtained_l, recipe_color)
        self.delta_l.setText(f"ΔE = {delta_e}" if delta_e else "ΔE — задайте оба цвета")
