"""Прототип окна рецептуры на PySide6 (Qt 6) с современной темой.

Запуск:  python recipe_window.py [--theme light|dark] [--screenshot out.png]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from fake_data import CATEGORY_BADGES, RECIPE, REAGENTS, SHEAR, VISCOSITY, calc_properties, fit_power_law  # noqa: E402

os.environ.setdefault("QT_API", "pyside6")
import matplotlib  # noqa: E402

matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

THEMES = {
    "light": dict(bg="#f4f5f7", card="#ffffff", text="#1d2330", muted="#6b7280", border="#e3e6eb",
                  accent="#3b6ef5", accent_text="#ffffff", alt="#f8f9fb", sel="#e3ebff", grid="#e5e7eb"),
    "dark": dict(bg="#16181d", card="#1f2229", text="#e6e8ee", muted="#9aa1ad", border="#2d313a",
                 accent="#5b8cff", accent_text="#ffffff", alt="#23262e", sel="#2b3a5e", grid="#333844"),
}

QSS = """
QMainWindow, QWidget#root {{ background: {bg}; }}
QWidget {{ color: {text}; font-size: 13px; }}
QFrame#card {{ background: {card}; border: 1px solid {border}; border-radius: 10px; }}
QLabel#h1 {{ font-size: 18px; font-weight: 600; }}
QLabel#h2 {{ font-size: 14px; font-weight: 600; }}
QLabel#muted {{ color: {muted}; }}
QLabel#value {{ font-size: 15px; font-weight: 600; }}
QLabel#total {{ font-size: 15px; font-weight: 600; color: {accent}; }}
QTableView {{ background: {card}; alternate-background-color: {alt}; border: none;
             gridline-color: transparent; selection-background-color: {sel}; selection-color: {text}; }}
QTableView::item {{ padding: 4px 6px; border-bottom: 1px solid {border}; }}
QHeaderView::section {{ background: {card}; color: {muted}; border: none; border-bottom: 1px solid {border};
                       padding: 6px; font-weight: 600; }}
QPushButton {{ background: {card}; border: 1px solid {border}; border-radius: 6px; padding: 6px 12px; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton#primary {{ background: {accent}; color: {accent_text}; border: none; }}
QComboBox, QLineEdit, QDoubleSpinBox {{ background: {card}; border: 1px solid {accent}; border-radius: 4px; padding: 2px 4px; }}
QToolBar {{ background: {card}; border: none; border-bottom: 1px solid {border}; spacing: 8px; padding: 6px 10px; }}
QSplitter::handle {{ background: transparent; width: 10px; }}
"""

COLS = ["#", "", "Компонент", "Кол-во, г", "Масс. %"]


class RecipeModel(QtCore.QAbstractTableModel):
    """Модель таблицы компонентов. Поддерживает редактирование и перетаскивание строк."""

    MIME = "application/x-lkm-rows"

    def __init__(self, rows):
        super().__init__()
        self.rows = [list(r) for r in rows]

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return len(COLS)

    def total(self):
        return sum(a for _, a in self.rows)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLS[section]
        if role == Qt.TextAlignmentRole and section in (3, 4):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def data(self, index, role=Qt.DisplayRole):
        name, amount = self.rows[index.row()]
        col = index.column()
        if role in (Qt.DisplayRole, Qt.EditRole):
            if col == 0:
                return index.row() + 1
            if col == 1:
                return REAGENTS.get(name, ("?",))[0]
            if col == 2:
                return name
            if col == 3:
                return amount if role == Qt.EditRole else f"{amount:.2f}"
            if col == 4:
                t = self.total()
                return f"{100 * amount / t:.1f}" if t else "0"
        if role == Qt.TextAlignmentRole and col in (0, 3, 4):
            return int(Qt.AlignRight | Qt.AlignVCenter) if col else int(Qt.AlignCenter)
        if role == Qt.ToolTipRole and col == 1:
            return REAGENTS.get(name, ("Неизвестный реагент",))[0]
        if role == Qt.ForegroundRole and col == 2 and name not in REAGENTS:
            return QtGui.QColor("#e0533d")
        return None

    def flags(self, index):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled
        if not index.isValid():
            return Qt.ItemIsDropEnabled
        if index.column() in (2, 3):
            f |= Qt.ItemIsEditable
        return f

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.EditRole:
            return False
        if index.column() == 2:
            self.rows[index.row()][0] = str(value)
        elif index.column() == 3:
            try:
                self.rows[index.row()][1] = max(0.0, float(str(value).replace(",", ".")))
            except ValueError:
                return False
        self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1))
        return True

    # --- drag & drop строк -------------------------------------------------
    def supportedDropActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [self.MIME]

    def mimeData(self, indexes):
        md = QtCore.QMimeData()
        md.setData(self.MIME, str(indexes[0].row()).encode())
        return md

    def dropMimeData(self, data, action, row, column, parent):
        src = int(bytes(data.data(self.MIME)).decode())
        dst = row if row != -1 else (parent.row() if parent.isValid() else self.rowCount())
        self.move_row(src, dst)
        return False  # строку уже переместили сами — Qt не должен удалять исходную

    def move_row(self, src, dst):
        if dst in (src, src + 1) or not (0 <= src < len(self.rows)):
            return
        self.beginMoveRows(QtCore.QModelIndex(), src, src, QtCore.QModelIndex(), dst)
        item = self.rows.pop(src)
        self.rows.insert(dst - 1 if dst > src else dst, item)
        self.endMoveRows()

    def insert(self, row, name="", amount=0.0):
        self.beginInsertRows(QtCore.QModelIndex(), row, row)
        self.rows.insert(row, [name, amount])
        self.endInsertRows()

    def remove(self, row):
        self.beginRemoveRows(QtCore.QModelIndex(), row, row)
        del self.rows[row]
        self.endRemoveRows()


class NameDelegate(QtWidgets.QStyledItemDelegate):
    """Редактируемый комбобокс с автодополнением по подстроке."""

    def createEditor(self, parent, option, index):
        cb = QtWidgets.QComboBox(parent)
        cb.setEditable(True)
        cb.addItems(sorted(REAGENTS))
        comp = cb.completer()
        comp.setFilterMode(Qt.MatchContains)
        comp.setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        return cb

    def setEditorData(self, editor, index):
        editor.setCurrentText(index.data(Qt.EditRole))

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentText())


class BadgeDelegate(QtWidgets.QStyledItemDelegate):
    """Цветной бейдж категории вместо иконки-картинки (чёткий на HiDPI)."""

    def paint(self, painter, option, index):
        QtWidgets.QStyledItemDelegate.paint(self, painter, option, QtCore.QModelIndex())
        text, color = CATEGORY_BADGES.get(index.data(), ("?", "#888888"))
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(option.rect).adjusted(6, 7, -6, -7)
        painter.setBrush(QtGui.QColor(color))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(r, 5, 5)
        painter.setPen(QtGui.QColor("white"))
        f = painter.font()
        f.setBold(True)
        f.setPixelSize(11)
        painter.setFont(f)
        painter.drawText(r, Qt.AlignCenter, text)
        painter.restore()


class Card(QtWidgets.QFrame):
    def __init__(self, title=None):
        super().__init__()
        self.setObjectName("card")
        self.lay = QtWidgets.QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 12)
        if title:
            h = QtWidgets.QLabel(title)
            h.setObjectName("h2")
            self.lay.addWidget(h)
        shadow = QtWidgets.QGraphicsDropShadowEffect(blurRadius=18, offset=QtCore.QPointF(0, 2))
        shadow.setColor(QtGui.QColor(0, 0, 0, 30))
        self.setGraphicsEffect(shadow)


class ChartCard(Card):
    def __init__(self):
        super().__init__("Реология: вязкость от скорости сдвига")
        self.fig = Figure(figsize=(4, 2.6), dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumHeight(220)
        self.lay.addWidget(self.canvas, 1)

    def draw(self, t):
        import numpy as np

        K, n = fit_power_law()
        self.fig.clear()
        self.fig.set_facecolor(t["card"])
        ax = self.fig.add_subplot()
        ax.set_facecolor(t["card"])
        x = np.geomspace(1, 500, 100)
        ax.loglog(SHEAR, VISCOSITY, "o", color=t["accent"], label="эксперимент")
        ax.loglog(x, K * x ** (n - 1), "-", color="#e0533d", label=f"η = {K:.1f}·γ^({n - 1:.2f})")
        ax.set_xlabel("γ, 1/с", color=t["muted"])
        ax.set_ylabel("η, Па·с", color=t["muted"])
        ax.tick_params(colors=t["muted"], which="both")
        for s in ax.spines.values():
            s.set_color(t["border"])
        ax.grid(True, which="major", color=t["grid"], lw=0.6)
        leg = ax.legend(frameon=False, fontsize=9)
        for txt in leg.get_texts():
            txt.set_color(t["text"])
        self.canvas.draw_idle()


class RecipeWindow(QtWidgets.QMainWindow):
    def __init__(self, theme="light"):
        super().__init__()
        self.theme = theme
        self.setWindowTitle("Интерьерная ВД-краска — итерация 3")
        self.resize(1280, 760)

        tb = self.addToolBar("main")
        tb.setMovable(False)
        title = QtWidgets.QLabel("Интерьерная ВД-краска")
        title.setObjectName("h1")
        tb.addWidget(title)
        sub = QtWidgets.QLabel("  Проект «Фасад-2026» · итерация 3")
        sub.setObjectName("muted")
        tb.addWidget(sub)
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.theme_btn = QtWidgets.QPushButton()
        self.theme_btn.clicked.connect(self.toggle_theme)
        tb.addWidget(self.theme_btn)
        save = QtWidgets.QPushButton("Сохранить")
        save.setObjectName("primary")
        tb.addWidget(save)

        root = QtWidgets.QWidget(objectName="root")
        outer = QtWidgets.QHBoxLayout(root)
        outer.setContentsMargins(14, 14, 14, 14)
        split = QtWidgets.QSplitter()
        outer.addWidget(split)
        self.setCentralWidget(root)

        # --- левая часть: таблица компонентов
        left = Card("Компоненты")
        self.model = RecipeModel(RECIPE)
        self.view = QtWidgets.QTableView()
        self.view.setModel(self.model)
        self.view.setItemDelegateForColumn(2, NameDelegate(self.view))
        self.view.setItemDelegateForColumn(1, BadgeDelegate(self.view))
        self.view.setAlternatingRowColors(True)
        self.view.setShowGrid(False)
        self.view.verticalHeader().hide()
        self.view.verticalHeader().setDefaultSectionSize(34)
        self.view.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.view.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.view.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        self.view.setDragDropOverwriteMode(False)
        self.view.setDropIndicatorShown(True)
        self.view.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked
                                  | QtWidgets.QAbstractItemView.EditKeyPressed
                                  | QtWidgets.QAbstractItemView.AnyKeyPressed)
        hh = self.view.horizontalHeader()
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        for c, w in ((0, 36), (1, 46), (3, 100), (4, 80)):
            hh.resizeSection(c, w)
        left.lay.addWidget(self.view)

        btns = QtWidgets.QHBoxLayout()
        for text, slot in (("＋ Добавить", self.add_row), ("－ Удалить", self.remove_row),
                           ("↑", lambda: self.shift(-1)), ("↓", lambda: self.shift(1))):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            btns.addWidget(b)
        btns.addStretch()
        lbl = QtWidgets.QLabel("Итого:")
        lbl.setObjectName("muted")
        btns.addWidget(lbl)
        self.total_l = QtWidgets.QLabel(objectName="total")
        btns.addWidget(self.total_l)
        left.lay.addLayout(btns)
        split.addWidget(left)

        # --- правая часть: свойства + график
        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(14)
        self.props = Card("Расчётные параметры")
        self.grid = QtWidgets.QGridLayout()
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(10)
        self.props.lay.addLayout(self.grid)
        rl.addWidget(self.props)
        self.chart = ChartCard()
        rl.addWidget(self.chart, 1)
        split.addWidget(right)
        split.setSizes([700, 560])

        self.model.dataChanged.connect(self.recalc)
        self.model.rowsInserted.connect(self.recalc)
        self.model.rowsRemoved.connect(self.recalc)
        self.model.rowsMoved.connect(self.recalc)
        self.apply_theme()
        self.recalc()

    def recalc(self, *_):
        self.total_l.setText(f"{self.model.total():.2f} г")
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()
        for i, (label, value, unit) in enumerate(calc_properties(self.model.rows)):
            r, c = divmod(i, 2)
            name = QtWidgets.QLabel(label, objectName="muted")
            val = QtWidgets.QLabel(f"{value} <span style='font-weight:400;font-size:12px'>{unit}</span>",
                                   objectName="value")
            w = QtWidgets.QWidget()
            box = QtWidgets.QVBoxLayout(w)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(2)
            box.addWidget(name)
            box.addWidget(val)
            self.grid.addWidget(w, r, c)

    def current_row(self):
        idx = self.view.currentIndex()
        return idx.row() if idx.isValid() else -1

    def add_row(self):
        row = self.current_row() + 1 if self.current_row() >= 0 else self.model.rowCount()
        self.model.insert(row)
        idx = self.model.index(row, 2)
        self.view.setCurrentIndex(idx)
        self.view.edit(idx)

    def remove_row(self):
        if (r := self.current_row()) >= 0:
            self.model.remove(r)

    def shift(self, d):
        r = self.current_row()
        if r < 0 or not 0 <= r + d < self.model.rowCount():
            return
        self.model.move_row(r, r + d + (1 if d > 0 else 0))
        self.view.selectRow(r + d)

    def toggle_theme(self):
        self.theme = "dark" if self.theme == "light" else "light"
        self.apply_theme()

    def apply_theme(self):
        t = THEMES[self.theme]
        app = QtWidgets.QApplication.instance()
        # Qt ≥ 6.8: сообщаем платформе схему (заголовок окна на Windows/macOS тоже станет тёмным)
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark if self.theme == "dark" else Qt.ColorScheme.Light)
        pal = app.palette()
        for role, key in ((QtGui.QPalette.Window, "bg"), (QtGui.QPalette.Base, "card"),
                          (QtGui.QPalette.Text, "text"), (QtGui.QPalette.WindowText, "text"),
                          (QtGui.QPalette.Button, "card"), (QtGui.QPalette.ButtonText, "text"),
                          (QtGui.QPalette.Highlight, "accent"), (QtGui.QPalette.AlternateBase, "alt")):
            pal.setColor(role, QtGui.QColor(t[key]))
        app.setPalette(pal)
        app.setStyleSheet(QSS.format(**t))
        self.theme_btn.setText("☀ Светлая" if self.theme == "dark" else "☾ Тёмная")
        self.chart.draw(t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="light", choices=THEMES)
    ap.add_argument("--screenshot", help="сохранить PNG и выйти")
    args = ap.parse_args()

    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")  # одинаковая отрисовка на Windows и macOS; HiDPI в Qt 6 включён всегда
    w = RecipeWindow(args.theme)
    w.show()
    if args.screenshot:
        def shot():
            w.chart.canvas.draw()
            w.grab().save(args.screenshot)
            app.quit()
        QtCore.QTimer.singleShot(500, shot)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
