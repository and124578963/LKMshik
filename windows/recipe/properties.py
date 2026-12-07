"""Панель «Расчётные параметры» окна рецептуры (U-11, U-06, U-13).

Значения показываются сразу (из файла), после автопересчёта обновляются. Не рассчитанная
характеристика — «—» с подсказкой и значком предупреждения, а не «0,00». Над списком — баннер
с перечнем компонентов, у которых не хватает данных.
"""
import datetime
from typing import Iterable, Optional

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from common import theme
from windows.recipe.ops import fmt

# (атрибут модели, подпись, единицы, подсказка)
PROPERTIES = (
    ("price", "Стоимость", "руб/кг", "Себестоимость с учётом коэффициента стоимости (настройки расчёта)"),
    ("density", "Плотность", "г/см³", "Плотность ЛКМ: ρ = Σm / Σ(m/ρ). Если задана экспериментальная "
                                     "плотность — показывается она"),
    ("suhoi", "Массовая доля нелетучих (м.д.н.в.)", "%", "Массовая доля нелетучих веществ; что учитывать — "
                                                         "в настройках расчёта"),
    ("volume_suhoi", "Объёмная доля нелетучих (о.д.н.в.)", "%", "ГОСТ Р 50535, метод Б"),
    ("oil", "Маслоёмкость I рода", "г/100 г", "Средняя маслоёмкость пигментов и наполнителей"),
    ("degree_pigm", "Степень пигментирования", "", "Масса пигментов и наполнителей / сухая масса плёнкообразователей"),
    ("const_pigm", "Константа наполнения", "", "Маслоёмкость × степень пигментирования"),
    ("okp", "ОКП", "%", "Объёмная концентрация пигментов и наполнителей в сухой плёнке"),
    ("kokp", "КОКП", "%", "Критическая объёмная концентрация пигментов"),
    ("okp_kokp", "ОКП / КОКП", "%", "Отношение ОКП к КОКП"),
    ("philum", "Филум пигментов", "", "Ф = укрывистость × маслоёмкость / 100, среднее по пигментам"),
    ("hiding_pigm", "Укрывистость пигментов", "г/м²", "Средняя укрывистость пигментов (без наполнителей)"),
    ("hiding_wet", "Укрывистость мокрой плёнки", "г/м²", ""),
    ("hiding_dry", "Укрывистость сухой плёнки", "г/м²", ""),
)
TITLES = {attr: title for attr, title, _u, _t in PROPERTIES}


class PropertiesPanel(QtWidgets.QWidget):
    settingsRequested = QtCore.Signal()
    calculateRequested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Расчётные параметры", self)
        theme.set_role(title, "heading")
        head.addWidget(title, 1)
        self.settings_btn = QtWidgets.QPushButton("Настройки…", self)
        self.settings_btn.setToolTip("Настройки расчёта: м.д.н.в., коэффициент стоимости, "
                                     "экспериментальная плотность")
        theme.set_variant(self.settings_btn, "ghost")
        self.settings_btn.clicked.connect(self.settingsRequested)
        head.addWidget(self.settings_btn)
        layout.addLayout(head)

        self.banner = QtWidgets.QLabel(self)
        self.banner.setWordWrap(True)
        self.banner.setTextFormat(Qt.TextFormat.PlainText)
        theme.set_props(self.banner, role="banner", tone="warning")
        self.banner.hide()
        layout.addWidget(self.banner)

        form = QtWidgets.QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        form.setColumnStretch(0, 1)
        self.values = {}
        self.marks = {}
        for r, (attr, title, unit, tip) in enumerate(PROPERTIES):
            label = QtWidgets.QLabel(title, self)
            label.setToolTip(tip)
            label.setWordWrap(True)
            form.addWidget(label, r, 0)
            value = QtWidgets.QLabel("—", self)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value.setMinimumWidth(64)
            font = theme.font("body-strong")
            value.setFont(font)
            form.addWidget(value, r, 1)
            unit_l = QtWidgets.QLabel(unit, self)
            theme.set_role(unit_l, "caption")
            unit_l.setMinimumWidth(44)
            form.addWidget(unit_l, r, 2)
            mark = QtWidgets.QLabel("⚠", self)
            theme.set_tone(mark, "warning")
            mark.setFixedWidth(16)
            mark.setVisible(False)
            form.addWidget(mark, r, 3)
            self.values[attr] = value
            self.marks[attr] = mark
        layout.addLayout(form)

        foot = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel(self)
        theme.set_role(self.status, "caption")
        foot.addWidget(self.status, 1)
        self.calc_btn = QtWidgets.QPushButton("Рассчитать", self)
        self.calc_btn.clicked.connect(self.calculateRequested)
        foot.addWidget(self.calc_btn)
        layout.addLayout(foot)

    def show_model(self, model, failed: Iterable[str] = (), errors: Optional[str] = None,
                   status: Optional[str] = None) -> None:
        failed = set(failed)
        for attr, value_l in self.values.items():
            value = model.get_density() if attr == "density" else getattr(model, attr, None)
            bad = attr in failed
            value_l.setText("—" if bad else fmt(value))
            tip = "Не рассчитано — см. сообщение выше" if bad else ""
            value_l.setToolTip(tip)
            self.marks[attr].setVisible(bad)
            self.marks[attr].setToolTip(tip)
        if errors:
            self.banner.setText(errors)
            self.banner.show()
        else:
            self.banner.hide()
        if status is not None:
            self.status.setText(status)

    @staticmethod
    def stamp(prefix: str = "Пересчитано") -> str:
        return f"✓ {prefix} · {datetime.datetime.now():%H:%M:%S}"
