import copy
import os
from decimal import Decimal
from typing import List, Tuple

import ncs
import numpy as np
from PySide6 import QtGui, QtCore, QtWidgets
from PySide6.QtCore import QStringListModel, QRegularExpression, Qt, QSize, QRect, QModelIndex
from PySide6.QtGui import QImage, QFont, QRegularExpressionValidator, QIcon, QColor, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QCompleter, QColorDialog

import sys
import matplotlib

matplotlib.use('QtAgg')
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from scipy.optimize import curve_fit
from calc import color as color_kit
from calc.numbers import normalize_number  # noqa: F401 — используется в других модулях через ui_elements

from common import paths
from common import theme

# Корень ресурсов (images/, files/) с прямыми слешами — используется и в QSS url().
BASE_DIR = paths.resource_dir().as_posix()

class HoverableButton(QtWidgets.QPushButton):
    hover = QtCore.Signal(str)

    def __init__(self, parent, _type, size):
        super(HoverableButton, self).__init__(parent=parent)
        self.click_event = None
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        tooltip_dict = {
            "plus": "Добавить строку",
            "plus_2": "Добавить строку",
            "minus": "Удалить строку",
            "minus_2": "Удалить строку",
            "save": "Сохранить",
            "save_as": "Сохранить как",
            "word": "Создать Word-файл",
            "del_rec": "Удалить рецептуру",
            "swap": "Доп. действия над компонентом",
            "2k": "Показать второй компонент",
            "settings": "Настройки расчета",
            "menu": "Дополнительные действия",
            "swap_r": "",
        }
        self.setToolTip(tooltip_dict[_type])

        img_dict = {
            "plus": ["images/plus.png", "images/plus-on.png"],
            "plus_2": ["images/plus.png", "images/plus-on.png"],
            "minus": ["images/minus.png", "images/minus-on.png"],
            "minus_2": ["images/minus_2.png", "images/minus-on.png"],
            "save": ["images/save.png", "images/save-on.png"],
            "save_as": ["images/save_as.png", "images/save_as-on.png"],
            "word": ["images/word.png", "images/word-on.png"],
            "del_rec": ["images/del_rec.png", "images/del_rec-on.png"],
            "swap": ["images/swap_v.png", "images/swap_v.png"],
            "2k": ["images/2K.png", "images/2K-on.png"],
            "settings": ["images/settings_btn.png", "images/settings_btn-on.png"],
            "menu": ["images/menu.png", "images/menu-on.png"],
            "swap_r": ["images/swap_icon.png", "images/swap_icon-on.png"],
        }
        self.icon = QtGui.QIcon()
        self.icon.addPixmap(QtGui.QPixmap(os.path.join(BASE_DIR, img_dict[_type][0])), QtGui.QIcon.Mode.Normal, QtGui.QIcon.State.Off)
        self.icon_on = QtGui.QIcon()
        self.icon_on.addPixmap(QtGui.QPixmap(os.path.join(BASE_DIR, img_dict[_type][1])), QtGui.QIcon.Mode.Normal, QtGui.QIcon.State.Off)
        self.icon_off = self.icon
        self.setIcon(self.icon)
        x, y = size
        x = int(x * 1.5)
        y = int(y * 1.5)

        self.setIconSize(QtCore.QSize(x, y))
        self.setAccessibleName(tooltip_dict[_type])
        theme.set_variant(self, "icon")

    def enterEvent(self, event):
        self.hover.emit("enterEvent")
        self.setIcon(self.icon_on)
        super(HoverableButton, self).enterEvent(event)

    def leaveEvent(self, event):
        self.hover.emit("leaveEvent")
        self.setIcon(self.icon)
        super(HoverableButton, self).leaveEvent(event)

    def set_pressed(self):
        if self.icon_off is self.icon:
            self.icon = self.icon_on
            self.setIcon(self.icon)
        else:
            self.icon = self.icon_off
            self.setIcon(self.icon)


class DragHoverableButton(QtWidgets.QLabel):
    hover = QtCore.Signal(str)
    def __init__(self, parent, _type, size, move_area_obj):
        super(DragHoverableButton, self).__init__(parent)
        self.move_area_obj = move_area_obj

        x, y = size
        x = int(x * 1.5)
        y = int(y * 1.5)

        self.pixmap = scaled_pixmap(os.path.join(BASE_DIR, "images/swap_icon.png"), x, y, self)
        self.pixmap_on = scaled_pixmap(os.path.join(BASE_DIR, "images/swap_icon-on.png"), x, y, self)

        self.setPixmap(self.pixmap)

    def enterEvent(self, event):
        self.hover.emit("enterEvent")
        self.setPixmap(self.pixmap_on)
        # self.setIcon(self.icon_on)
        self.move_area_obj.acceptMove = True
        super(DragHoverableButton, self).enterEvent(event)

    def leaveEvent(self, event):
        self.hover.emit("leaveEvent")
        # self.setIcon(self.icon)
        self.setPixmap(self.pixmap)
        self.move_area_obj.acceptMove = False
        super(DragHoverableButton, self).leaveEvent(event)

    # def mousePressEvent(self, event: QtGui.QMouseEvent):
    #     self.move_area_obj.mousePressEvent(event)

    # def mouseMoveEvent(self, event):
    #     self.move_area_obj.mouseMoveEvent(event)
    #
    # def mouseReleaseEvent(self, event):
    #     self.move_area_obj.mouseReleaseEvent(event)
    #
    # def dragEnterEvent(self, event):
    #     self.move_area_obj.dragEnterEvent(event)
    #
    # def dropEvent(self, event: QtGui.QMouseEvent):
    #     self.move_area_obj.dropEvent(event)


class CustomTextEdit(QtWidgets.QTextEdit):
    def __init__(self, parent, type):
        super(CustomTextEdit, self).__init__(parent=parent)
        if type == "white":
            # Поле без рамки на фоне карточки (описание, заметки)
            theme.set_variant(self, "plain")
        elif type == "comment":
            self.setFixedHeight(49)


class ColorButton(QtWidgets.QPushButton):
    def __init__(self, parent: QtWidgets.QWidget, color: str):
        super(ColorButton, self).__init__(parent=parent)
        # Параметр color оставлен для совместимости: вид кнопки задаёт тема (variant="secondary")
        self.setSizeIncrement(QtCore.QSize(0, 0))
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        self.setObjectName(color)
        theme.set_variant(self, "secondary")


class CustomCombobox(QtWidgets.QComboBox):
    def __init__(self, parent, _type=None):
        super(CustomCombobox, self).__init__(parent=parent)
        self._type = _type
        self.wheelEvent = lambda event: None
        self.setMinimumSize(350, 32)
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))

    def text(self):
        return self.currentText()

    def setText(self, text):
        if self.isEditable():
            self.setEditText(text)
        elif self._type == "Валюта":
            if text == "$":
                self.setCurrentIndex(1)
            elif text == "€":
                self.setCurrentIndex(2)
            else:
                self.setCurrentIndex(0)


class CustomEntry(QtWidgets.QLineEdit):
    def __init__(self, parent, padding=True):
        super(CustomEntry, self).__init__(parent=parent)
        self.setMinimumSize(250, 32)
        if padding:
            # Место справа под значок/кнопку внутри поля
            self.setTextMargins(0, 0, 22, 0)


class CustomMenu(QtWidgets.QMenu):
    def __init__(self, parent):
        super(CustomMenu, self).__init__(parent)
        # Вид меню задаёт глобальная тема (QMenu в common/theme.py)


class MenuButton(HoverableButton):
    def __init__(self, parent, _type, size):
        super(MenuButton, self).__init__(parent, _type, size)

    # def mouseDoubleClickEvent(self, a0: QtGui.QMouseEvent) -> None:
    #     super(MenuButton, self).mouseDoubleClickEvent(a0)
    #     self.showMenu()
    #

    # def mousePressEvent(self, e: QtGui.QMouseEvent) -> None:
    #     # super(MenuButton, self).mousePressEvent(e)
    #     pass

    # def contextMenuEvent(self, a0: QtGui.QContextMenuEvent) -> None:
    #     super(MenuButton, self).contextMenuEvent(a0)
    #


class CustomRadioBtn(QtWidgets.QRadioButton):
    def __init__(self, color):
        super(CustomRadioBtn, self).__init__()
        color_dict = {
            "red": ["images/radioButton/rb-red.png", "images/radioButton/rb-red-true.png"],
            "green": ["images/radioButton/rb-green.png", "images/radioButton/rb-green-true.png"],
            "grey": ["images/radioButton/rb-grey.png", "images/radioButton/rb-grey-true.png"],
        }
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        self.setStyleSheet(
            """

QRadioButton::indicator {{
                width:20px;height:20px;
                border-radius:0px;
                }}
QRadioButton::indicator:checked {{border-image: url({1});}}
QRadioButton::indicator:unchecked {{border-image: url({0});}}
                
""".format(BASE_DIR.replace("\\","/") + "/" + color_dict[color][0],
            BASE_DIR.replace("\\","/") + "/" + color_dict[color][1])
        )


class CustomListItem(QtWidgets.QListView):
    def __init__(self, parent):
        super(CustomListItem, self).__init__(parent=parent)
        self.setMouseTracking(True)
        # Список сайдбара: выбранный пункт — accent-subtle + жёлтая полоса слева (тема)
        theme.set_role(self, "sidebar-list")
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

    def set_list_elements(self, list_strings: List[str]):
        self.list_strings = list_strings
        self.listModel = QStringListModel()
        self.listModel.setStringList(self.list_strings)
        self.setModel(self.listModel)

    def change_selected(self, name):
        name = 'Тарировочные кривые' if name == "Тарировочные_кривые" else name
        self.reset()
        if name in self.list_strings:
            index = self.list_strings.index(name)
        else:
            index = -1
        self.setCurrentIndex(self.listModel.index(index))


class MplCanvas(FigureCanvasQTAgg):
    def __init__(self, parent=None, width=5, height=5, dpi=90):
        theme.apply_matplotlib_style()
        self.fig = Figure(figsize=(width, height), dpi=dpi)
        self.axes = self.fig.add_subplot(111)
        theme.style_figure(self.fig, self.axes)
        self.fig.subplots_adjust(left=0.12, bottom=0.12, right=0.95, top=0.95)
        super(MplCanvas, self).__init__(self.fig)
        theme.manager().changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, scheme: str):
        theme.style_figure(self.fig, scheme=scheme)
        self.draw_idle()

    def curve_fit(self, *args):
        popt, _ = curve_fit(*args)
        return popt

    def exponenta(self, x, a, b, c, d, e):
        # print(x, a, b, c)
        return a * np.float_power(x, 4) + b * np.float_power(x, 3) + c * np.float_power(x, 2) \
               + d * np.float_power(x, 1) + e


class ChoiceColor(QtWidgets.QWidget):
    def __init__(self, parent, callback_color):
        super(ChoiceColor, self).__init__()
        self.parent_window = parent
        self.color = None
        self.callback_color = callback_color
        self.resize(287, 237)
        self.verticalLayout = QtWidgets.QVBoxLayout(self)
        self.verticalLayout.setContentsMargins(0, 0, 0, 0)
        self.verticalLayout.setSpacing(0)
        self.tabWidget = QtWidgets.QTabWidget(parent=self)
        set_window_icon(self)

        self.ral_tab = QtWidgets.QWidget()
        self.verticalLayout_3 = QtWidgets.QVBoxLayout(self.ral_tab)
        ral_label = QtWidgets.QLabel(parent=self.ral_tab)
        ral_label.setText("Выбрать RAL:")
        self.verticalLayout_3.addWidget(ral_label)
        self.comboBox_ral = CustomCombobox(self.ral_tab)
        self.ral_list = self.get_RAL_list()
        self.comboBox_ral.addItem("")
        for ral in self.ral_list:
            self.comboBox_ral.addItem(QIcon(QtGui.QPixmap(generate_color(ral[1]))), ral[0])
        self.comboBox_ral.currentIndexChanged.connect(lambda: self.set_ral_color())
        self.verticalLayout_3.addWidget(self.comboBox_ral)
        self.verticalLayout_3.addItem(get_v_spacer())
        fix_tab_bg(self.ral_tab)
        self.tabWidget.addTab(self.ral_tab, "RAL")

        self.ncs_tab = QtWidgets.QWidget()
        self.verticalLayout_4 = QtWidgets.QVBoxLayout(self.ncs_tab)
        label_ncs = QtWidgets.QLabel(parent=self.ncs_tab)
        label_ncs.setText("Выбрать NCS")
        self.verticalLayout_4.addWidget(label_ncs)
        self.comboBox_ncs = CustomEntry(self.ncs_tab)
        self.comboBox_ncs.textChanged.connect(lambda :self.set_ncs_color())
        list_all_ncs_names = [i.name for i in ncs.all()]
        self.list_all_ncs_names = set(list_all_ncs_names)
        completer = QCompleter(self.list_all_ncs_names)
        completer.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.comboBox_ncs.setCompleter(completer)
        self.update()
        self.verticalLayout_4.addWidget(self.comboBox_ncs)
        self.verticalLayout_4.addItem(get_v_spacer())
        fix_tab_bg(self.ncs_tab)
        self.tabWidget.addTab(self.ncs_tab, "NCS")

        self.lab_tab = QtWidgets.QWidget()
        self.verticalLayout_5 = QtWidgets.QVBoxLayout(self.lab_tab)
        lab_label = QtWidgets.QLabel(parent=self.lab_tab)
        lab_label.setText("Указать Lab:")
        self.verticalLayout_5.addWidget(lab_label)
        w, lo = create_w_lo(self.lab_tab, self.verticalLayout_5)
        label = QtWidgets.QLabel(w)
        label.setText("L (0...100):")
        lo.addWidget(label)
        self.lab_L_e = CustomEntry(w, padding=False)
        self.lab_L_e.setValidator(get_numeric_validator())
        self.lab_L_e.textChanged.connect(lambda : self.set_lab_color())
        lo.addWidget(self.lab_L_e)

        w, lo = create_w_lo(self.lab_tab, self.verticalLayout_5)
        label = QtWidgets.QLabel(w)
        label.setText("a (-128...127):")
        lo.addWidget(label)
        self.lab_a_e = CustomEntry(w, padding=False)
        self.lab_a_e.setValidator(get_numeric_validator(minus=True))
        self.lab_a_e.textChanged.connect(lambda: self.set_lab_color())
        lo.addWidget(self.lab_a_e)

        w, lo = create_w_lo(self.lab_tab, self.verticalLayout_5)
        label = QtWidgets.QLabel(w)
        label.setText("b (-128...127):")
        lo.addWidget(label)
        self.lab_b_e = CustomEntry(w, padding=False)
        self.lab_b_e.setValidator(get_numeric_validator(minus=True))
        self.lab_b_e.textChanged.connect(lambda: self.set_lab_color())
        lo.addWidget(self.lab_b_e)

        self.verticalLayout_5.addItem(get_v_spacer())
        fix_tab_bg(self.lab_tab)
        self.tabWidget.addTab(self.lab_tab, "LAB")

        self.rgb_tab = QtWidgets.QWidget()
        self.verticalLayout_6 = QtWidgets.QVBoxLayout(self.rgb_tab)
        self.rgb_button = ColorButton(self.rgb_tab, color="blue")
        self.rgb_button.setText("Выбрать RGB")
        self.rgb_button.clicked.connect(lambda:self.set_rgb_color())
        self.verticalLayout_6.addWidget(self.rgb_button)
        fix_tab_bg(self.rgb_tab)
        self.tabWidget.addTab(self.rgb_tab, "RGB")

        self.verticalLayout.addWidget(self.tabWidget)

        self.common_w = QtWidgets.QWidget(parent=self)
        self.verticalLayout_2 = QtWidgets.QVBoxLayout(self.common_w)
        label_color = QtWidgets.QLabel(parent=self.common_w)
        label_color.setText("Выбрано:")
        label_color.setFont(generate_font(12))
        self.verticalLayout_2.addWidget(label_color)
        self.color_l = QtWidgets.QLabel(parent=self.common_w)
        image = QtGui.QPixmap(generate_color("#00000000"))
        self.color_l.setPixmap(image)
        self.color_l.setMaximumSize(QSize(99, 99))
        theme.set_role(self.color_l, "swatch")
        self.verticalLayout_2.addWidget(self.color_l, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        self.button = ColorButton(self.common_w, color="blue")
        self.button.setText("Сохранить цвет")
        theme.set_variant(self.button, "primary")
        self.button.clicked.connect(lambda : self.save_color())
        self.verticalLayout_2.addWidget(self.button)
        self.verticalLayout.addWidget(self.common_w)

        self.tabWidget.setCurrentIndex(0)

        self.setWindowTitle("Выбрать цвет")

    def closeEvent(self, event):
        self.parent_window.choice_color_window = None

    def save_color(self):
        self.callback_color(self.color)
        self.closeEvent(None)
        self.destroy()

    @staticmethod
    def get_RAL_list():
        with open(os.path.join(BASE_DIR, 'files/RALcolor'), 'r') as ral_file:
            ral_str = ral_file.read().split("\n")
            list_ral = []
            for line in ral_str:
                line = line.strip()
                columns = line.split()
                number = columns[0]
                a = "FF"
                r = hex(int(columns[1])).split("x")[-1]
                r = r if len(r) == 2 else "0" + r
                g = hex(int(columns[2])).split("x")[-1]
                g = g if len(g) == 2 else "0" + g
                b = hex(int(columns[3])).split("x")[-1]
                b = b if len(b) == 2 else "0" + b
                argb = "#" + a + r + g + b
                # print(f"r:{r}-{columns[1]} g:{g}-{columns[2]} b:{b}-{columns[3]}  argb:{argb}")

                name = columns[4]
                list_ral.append((f"{number} - {name}", argb))

        return list_ral

    def set_ncs_color(self):
        text = self.comboBox_ncs.text()
        if text in self.list_all_ncs_names:
            ncs_hex = ncs.get(name=text).hex.replace("#", "")
            argb = "#FF" + ncs_hex
            image = QtGui.QPixmap(generate_color(argb))
            self.color_l.setPixmap(image)
            self.color = argb

    def set_lab_color(self):
        L = self.lab_L_e.text() if self.lab_L_e.text() not in ["", "-"] else "0"
        a = self.lab_a_e.text() if self.lab_a_e.text() not in ["", "-"]  else "0"
        b = self.lab_b_e.text() if self.lab_b_e.text() not in ["", "-"]  else "0"
        L = float(L.replace(",", "."))
        if L > 100:
            self.lab_L_e.setText("100")
            L = 100
        if L < 0:
            self.lab_L_e.setText("0")
            L = 0

        a = float(a.replace(",", "."))
        if a > 127:
            self.lab_a_e.setText("127")
            a = 127
        if a < -128:
            self.lab_a_e.setText("-128")
            a = -128

        b = float(b.replace(",", "."))
        if b > 127:
            self.lab_b_e.setText("127")
            b = 127
        if b < -128:
            self.lab_b_e.setText("-128")
            b = -128
        rgb = [c * 255 for c in color_kit.lab2rgb((L, a, b))]
        tuple1 = (int(round(rgb[0])), int(round(rgb[1])), int(round(rgb[2])))
        hex1 = '%02x%02x%02x' % tuple1
        argb = "#FF" + hex1
        image = QtGui.QPixmap(generate_color(argb))
        self.color_l.setPixmap(image)
        self.color = argb

    def set_rgb_color(self):
        col = QColorDialog.getColor(options=QColorDialog.ColorDialogOption.ShowAlphaChannel, title="Выбор цвета")
        if col.isValid():
            argb = col.name(QColor.NameFormat.HexArgb)
            image = QtGui.QPixmap(generate_color(argb))
            self.color_l.setPixmap(image)
            self.color = argb


    def set_ral_color(self):
        selected = self.comboBox_ral.text()
        argb = None
        for i in self.ral_list:
            if i[0] == selected:
                argb = i[1]
                break
        if argb is not None:
            image = QtGui.QPixmap(generate_color(argb))
            self.color_l.setPixmap(image)
            self.color = argb


def generate_color(argb: str) -> QImage:
    """Образец цвета #AARRGGBB поверх шахматного фона (чтобы была видна прозрачность)."""
    if argb is None:
        argb = "#00ffffff"
    image = QImage(os.path.join(BASE_DIR, "images/black_white_background.png"))
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    painter = QtGui.QPainter(image)
    painter.fillRect(image.rect(), QColor(argb))
    painter.end()
    return image


# Размеры в generate_font/qss_pt исторически заданы в пунктах «под Windows» (96 dpi:
# 1 pt = 4/3 px). Переводим их в логические пиксели — так текст одинаков на Windows и macOS.
PT_TO_PX = 96 / 72
FONT_SCALE = PT_TO_PX if sys.platform == "darwin" else 1.0  # устарело, оставлено для совместимости


def load_app_fonts() -> str:
    """Зарегистрировать Roboto и выбрать шрифт интерфейса (вызывать после создания QApplication).

    По умолчанию — системный UI-шрифт (SF Pro / Segoe UI Variable / Segoe UI), Roboto —
    фолбэк. Возвращает семейство, которое использует generate_font.
    """
    return theme.load_fonts()


def _px(size: float) -> int:
    return max(1, int(round(size * PT_TO_PX)))


def qss_pt(size: float) -> str:
    """Размер шрифта для QSS: «пункты под Windows» → логические пиксели (одинаково на всех ОС)."""
    return f"{_px(size)}px"


def generate_font(size: int, bold=False) -> QFont:
    """Шрифт интерфейса размером size «пунктов под Windows» (9 → 12 px, 12 → 16 px).

    Для нового кода лучше theme.font("title"/"heading"/"caption"…) — шкала из дизайн-системы.
    """
    font = QtGui.QFont(theme.ui_font_family())
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    font.setPixelSize(_px(size))
    return font


def scaled_pixmap(path: str, width: int, height: int, widget: QtWidgets.QWidget = None) -> QPixmap:
    """Картинка размером width x height логических пикселей, чёткая на HiDPI (Retina) экранах."""
    ratio = widget.devicePixelRatioF() if widget is not None else QtWidgets.QApplication.instance().devicePixelRatio()
    pixmap = QPixmap(path).scaled(int(width * ratio), int(height * ratio),
                                  Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def delete_chield(loyout):
    while loyout.count():
        child = loyout.takeAt(0)
        if child.widget():
            child.widget().deleteLater()


def create_w_lo(parent_w: QtWidgets.QWidget, parent_lo: QtWidgets.QBoxLayout) -> \
        Tuple[QtWidgets.QWidget, QtWidgets.QBoxLayout]:
    w = QtWidgets.QWidget(parent=parent_w)
    lo = QtWidgets.QHBoxLayout(w)
    lo.setSpacing(5)
    lo.setContentsMargins(0, 0, 0, 0)
    parent_lo.addWidget(w)
    return w, lo


def insert_w_lo(idex: int, parent_w: QtWidgets.QWidget, parent_lo: QtWidgets.QBoxLayout) -> \
        Tuple[QtWidgets.QWidget, QtWidgets.QBoxLayout]:
    w = QtWidgets.QWidget(parent=parent_w)
    lo = QtWidgets.QHBoxLayout(w)
    lo.setSpacing(5)
    lo.setContentsMargins(0, 0, 0, 0)
    parent_lo.insertWidget(idex, w)
    return w, lo


def get_numeric_validator(minus=False):
    if minus:
        reg_ex = QRegularExpression(r"[-]?[0-9]*[\,,.]{1}[0-9]*")
    else:
        reg_ex = QRegularExpression(r"[0-9]*[\,,.]{1}[0-9]*")
    validator = QRegularExpressionValidator(reg_ex)
    return validator


def get_h_spacer():
    return QtWidgets.QSpacerItem(20, 40, QtWidgets.QSizePolicy.Policy.Expanding,
                                 QtWidgets.QSizePolicy.Policy.Minimum)


def get_v_spacer():
    return QtWidgets.QSpacerItem(20, 40, QtWidgets.QSizePolicy.Policy.Minimum,
                                 QtWidgets.QSizePolicy.Policy.Expanding)


def change_position_window(self, x: int = 0, y: int = 0):
    qr = self.frameGeometry()
    cp = self.screen().availableGeometry().center()
    qr.moveCenter(cp)
    coord = qr.topLeft()
    x = coord.x() + x
    y = coord.y() + y
    coord.setX(x)
    coord.setY(y)
    self.move(coord)


def set_window_icon(self):
    self.setWindowIcon(QtGui.QIcon(os.path.join(BASE_DIR, 'images/icon.png')))

def fix_tab_bg(tab: QtWidgets.QWidget):
    """Фон страницы вкладки — surface из темы (role="page")."""
    tab.setObjectName("tab")
    theme.set_role(tab, "page")
