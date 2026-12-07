"""Окно рецептуры: состав, расчётные параметры, эксперимент, цвет, заметки.

* Изменения отслеживаются в одной точке (:meth:`ReceptureWindow.mark_modified`) → ``setWindowModified``
  и ``[*]`` в заголовке (U-04, C-02). Флаг снимается только после успешного сохранения.
* Закрытие с изменениями — «Сохранить / Не сохранять / Отмена» (``dialogs.ask_save``). Удаление — в
  корзину с «Отменить» в тосте и без повторной записи рецептуры (C-01).
* Расчётные параметры видны сразу и пересчитываются автоматически через 300 мс после правки (U-11);
  кнопка «Рассчитать» (Ctrl/Cmd+Enter) осталась. Ошибки — в баннере с именами компонентов (U-06).
* Тулбар с подписями и горячими клавишами (U-22): Ctrl/Cmd+S, Ctrl/Cmd+Shift+S, Ctrl/Cmd+Enter,
  Ctrl/Cmd+W. Окна расчётов — дочерние диалоги (U-27). Окно помещается в 1280×640 (U-01).
"""
import logging
import sys
from decimal import Decimal
from typing import Optional

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

import component_loader
from calc.recipe import SolidsMode
from common import dialogs, theme
from common.settings import get_suhoi_type
from common.ui_elements import set_window_icon
from component_loader import ComponentCatalog
from recipe_model import CALC_ERRORS, PARAM_NAMES, ReceptureDataModel
from windows.recipe import ops, warehouse
from windows.recipe.components import CompositionEditor
from windows.recipe.experiment import ColorPanel, ExperimentTable
from windows.recipe.properties import PropertiesPanel
from windows.recipe.save_as import SaveAsWindow
from windows.recipe.word_export import WordExport

RECALC_DELAY_MS = 300
MIN_SIZE = QtCore.QSize(960, 560)

# атрибут-ссылка на окно инструмента → (модуль, класс)
TOOLS = {
    "settings_window": ("windows.recipe.tools.settings", "ReceptureSettings"),
    "additive_window": ("windows.recipe.tools.additive", "CountAdditiveWindow"),
    "hardener_window": ("windows.recipe.tools.hardener", "CountHardenerWindow"),
    "recount_on_maslo_window": ("windows.recipe.tools.oil_replace", "RecountOnMaslo"),
    "count_recepture_constant": ("windows.recipe.tools.curve", "CountReceptureConstant"),
    "count_recepture_combo": ("windows.recipe.tools.combo", "CountReceptureCombo"),
    "philum_window": ("windows.recipe.tools.philum", "PhilumWindow"),
    "choice_color_window": ("windows.recipe.tools.color", "RecipeColorDialog"),
    "save_as_window": None,
}


def _shortcut(*keys) -> list:
    return [QtGui.QKeySequence(k) for k in keys]


class _RatesBridge(QtCore.QObject):
    """Сигнал «курс загружен» из фонового потока в поток интерфейса."""
    ready = QtCore.Signal()


class ReceptureWindow(QtWidgets.QWidget):

    def __init__(self, project_name: str, iter_name: str, name: str, project_window=None, is_new=False,
                 parent=None):
        super().__init__(parent)
        self.project_window = project_window
        self.project = project_name
        self.iter = iter_name
        self.name = name
        self._tools = {}
        self._loading = True
        self._deleted = False
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        set_window_icon(self)
        theme.set_role(self, "window")

        self.catalog = ComponentCatalog()
        self.names_model = QtCore.QStringListModel(sorted(self.catalog.names, key=str.lower), self)

        self.recepture_data = ReceptureDataModel(project_name, iter_name, name)
        self.recepture_data.load_data()
        self.refresh_calc_settings()

        component_loader.use_background_rates(True)
        self._rates = _RatesBridge(self)
        self._rates.ready.connect(lambda: self.schedule_recalc())
        self._rates_listener = self._rates.ready.emit
        component_loader.add_rates_listener(self._rates_listener)

        self.recalc_timer = QtCore.QTimer(self)
        self.recalc_timer.setSingleShot(True)
        self.recalc_timer.setInterval(RECALC_DELAY_MS)
        self.recalc_timer.timeout.connect(lambda: self.recalculate(quiet=True))

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        self.tabWidget = QtWidgets.QTabWidget(self)
        self.tabWidget.setDocumentMode(True)
        self.tabWidget.addTab(self._build_composition_tab(), "Состав")
        self.tabWidget.addTab(self._build_experiment_tab(), "Эксперимент")
        self.tabWidget.addTab(self._build_color_tab(), "Цвет")
        self.tabWidget.addTab(self._build_notes_tab(), "Заметки")
        root.addWidget(self.tabWidget, 1)

        self._create_actions()
        self.update_title()
        self.update_total()
        self.properties.show_model(self.recepture_data, status="Значения из файла · пересчёт…"
                                   if self.recepture_data.exists else "")
        self._loading = False
        self.setWindowModified(False)
        self._update_modified_label()
        self.place_on_screen()
        QtCore.QTimer.singleShot(0, self, lambda: self.recalculate(quiet=True))

    # ================================================================== построение

    def _build_header(self) -> QtWidgets.QWidget:
        bar = QtWidgets.QFrame(self)
        theme.set_role(bar, "toolbar")
        layout = QtWidgets.QHBoxLayout(bar)
        layout.setContentsMargins(16, 8, 12, 8)
        layout.setSpacing(8)

        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(0)
        self.breadcrumbs = QtWidgets.QLabel(bar)
        theme.set_role(self.breadcrumbs, "caption")
        titles.addWidget(self.breadcrumbs)
        name_row = QtWidgets.QHBoxLayout()
        name_row.setSpacing(12)
        self.name_recepture = QtWidgets.QLabel(self.name, bar)
        theme.set_role(self.name_recepture, "title")
        self.name_recepture.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        name_row.addWidget(self.name_recepture)
        self.modified_l = QtWidgets.QLabel("● Изменено", bar)
        theme.set_tone(self.modified_l, "warning")
        self.modified_l.setToolTip("Есть несохранённые изменения")
        name_row.addWidget(self.modified_l)
        name_row.addStretch(1)
        titles.addLayout(name_row)
        layout.addLayout(titles, 1)

        def button(text, tip, slot, variant=None):
            b = QtWidgets.QPushButton(text, bar)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_: slot())
            if variant:
                theme.set_variant(b, variant)
            layout.addWidget(b)
            return b

        mod = "⌘" if sys.platform == "darwin" else "Ctrl+"
        self.calc_btn = button("Рассчитать", f"Пересчитать характеристики ({mod}Enter)", self.count_all, "ghost")
        self.tools_btn = QtWidgets.QPushButton("Инструменты", bar)
        self.tools_btn.setToolTip("Расчёты компонентов и рецептур, справочник филумов, операции с массой")
        self.tools_menu = self._build_tools_menu(self.tools_btn)
        self.tools_btn.setMenu(self.tools_menu)
        layout.addWidget(self.tools_btn)
        self.word_btn = button("Экспорт в Word", "Сохранить рецептуру в документ Word", self.save_word)
        self.save_as_btn = button("Сохранить как…", f"Сохранить копию под другим названием ({mod}Shift+S)",
                                  lambda: self.save(save_as=True))
        self.save_btn = button("Сохранить", f"Сохранить рецептуру ({mod}S)", self.save, "primary")
        self.more_btn = QtWidgets.QPushButton("⋯", bar)
        self.more_btn.setToolTip("Ещё")
        self.more_btn.setAccessibleName("Ещё")
        theme.set_variant(self.more_btn, "icon")
        more = QtWidgets.QMenu(self.more_btn)
        self.delete_action = more.addAction("Удалить рецептуру…", self.delete)
        self.more_btn.setMenu(more)
        layout.addWidget(self.more_btn)
        return bar

    def _build_tools_menu(self, parent) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(parent)
        menu.addSection("Расчёт компонентов")
        menu.addAction("Функциональные добавки и сиккативы…", self.open_count_additives)
        menu.addAction("Отвердитель…", self.open_count_hardeners)
        menu.addAction("Замена по маслоёмкости…", self.open_recount_on_maslo)
        menu.addSection("Расчёт рецептуры")
        menu.addAction("По константе наполнения (кривая)…", self.open_count_recepture_const)
        menu.addAction("Комбинированный расчёт…", self.open_count_recepture_comb)
        menu.addSection("Масса и склад")
        menu.addAction("Пересчитать на массу…", self.recount_mass)
        menu.addAction("Довести растворителем…", self.add_solvent)
        menu.addAction("Списать со склада…", self.subtract_warehouse)
        menu.addSection("Справочники и настройки")
        menu.addAction("Филумы пигментов…", self.open_philums)
        menu.addAction("Настройки расчёта…", self.open_r_settings)
        return menu

    def _build_composition_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        theme.set_role(tab, "page")
        layout = QtWidgets.QHBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        splitter = QtWidgets.QSplitter(Qt.Orientation.Horizontal, tab)
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter)

        # --- левая часть: состав
        self.scrollArea = QtWidgets.QScrollArea(splitter)
        self.scrollArea.setWidgetResizable(True)
        self.scrollArea.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        content = QtWidgets.QWidget()
        theme.set_role(content, "page")
        col = QtWidgets.QVBoxLayout(content)
        col.setContentsMargins(16, 12, 12, 16)
        col.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        title_a = QtWidgets.QLabel("Компонент А", content)
        theme.set_role(title_a, "heading")
        head.addWidget(title_a)
        head.addStretch(1)
        for text, tip, slot in (("Пересчитать на массу…", "Пропорционально пересчитать массы на новую сумму",
                                 self.recount_mass),
                                ("Довести растворителем…", "Добавить растворители до нужной массы", self.add_solvent),
                                ("Списать со склада…", "Вычесть массы компонентов из остатков "
                                                       "«Моей лаборатории» (можно отменить)",
                                 self.subtract_warehouse)):
            b = QtWidgets.QPushButton(text, content)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_, s=slot: s())
            head.addWidget(b)
        col.addLayout(head)

        self.component_one = CompositionEditor(content, self.catalog, self.names_model)
        col.addWidget(self.component_one)

        total = QtWidgets.QHBoxLayout()
        total.addStretch(1)
        total_l = QtWidgets.QLabel("Итого:", content)
        theme.set_role(total_l, "label")
        total.addWidget(total_l)
        self.amount_all_value = QtWidgets.QLabel(content)
        self.amount_all_value.setFont(theme.font("body-strong"))
        self.amount_all_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        total.addWidget(self.amount_all_value)
        total.addSpacing(40)
        col.addLayout(total)

        self.btn_2k = QtWidgets.QCheckBox("Компонент Б (отвердитель) — для двухкомпонентных систем", content)
        self.btn_2k.setToolTip("Показать и учитывать в расчёте второй компонент (2К)")
        col.addWidget(self.btn_2k)
        self.title_b = QtWidgets.QLabel("Компонент Б (отвердитель)", content)
        theme.set_role(self.title_b, "heading")
        col.addWidget(self.title_b)
        self.component_two = CompositionEditor(content, self.catalog, self.names_model)
        col.addWidget(self.component_two)
        col.addStretch(1)
        self.scrollArea.setWidget(content)

        data = self.recepture_data
        for (name, value), comment in zip(data.component_list, data.list_comments):
            self.component_one.add_row(name=name, value=value, comment=comment)
        for (name, value), comment in zip(data.component_list_2, data.list_comments_2):
            self.component_two.add_row(name=name, value=value, comment=comment)
        if not self.component_one.rows():
            self.component_one.add_row()
        if not self.component_two.rows():
            self.component_two.add_row()
        self.btn_2k.setChecked(data.flag_2k)
        self._show_2k(data.flag_2k)
        self.btn_2k.toggled.connect(self._toggle_2k)
        for editor in (self.component_one, self.component_two):
            editor.changed.connect(self.mark_modified)
            editor.massChanged.connect(self.update_total)

        # --- правая часть: расчётные параметры
        right = QtWidgets.QScrollArea(splitter)
        right.setWidgetResizable(True)
        right.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        right.setMinimumWidth(300)
        right.setMaximumWidth(560)
        panel_page = QtWidgets.QWidget()
        theme.set_role(panel_page, "panel")
        pl = QtWidgets.QVBoxLayout(panel_page)
        pl.setContentsMargins(16, 12, 16, 16)
        self.properties = PropertiesPanel(panel_page)
        self.properties.settingsRequested.connect(self.open_r_settings)
        self.properties.calculateRequested.connect(self.count_all)
        pl.addWidget(self.properties)
        pl.addStretch(1)
        right.setWidget(panel_page)

        splitter.addWidget(self.scrollArea)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([640, 380])
        return tab

    def _build_experiment_tab(self) -> QtWidgets.QWidget:
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        page = QtWidgets.QWidget()
        theme.set_role(page, "page")
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 16)
        title = QtWidgets.QLabel("Экспериментальные значения", page)
        theme.set_role(title, "heading")
        layout.addWidget(title)
        self.experiment = ExperimentTable(page)
        for row in self.recepture_data.experiment_list:
            self.experiment.add_row(*row)
        self.experiment.changed.connect(self.mark_modified)
        layout.addWidget(self.experiment, 1)
        area.setWidget(page)
        return area

    def _build_color_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        theme.set_role(page, "page")
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 16)
        title = QtWidgets.QLabel("Цвет", page)
        theme.set_role(title, "heading")
        layout.addWidget(title)
        self.color_panel = ColorPanel(page)
        self.color_panel.chooseRequested.connect(self.open_choice_color)
        layout.addWidget(self.color_panel, 1)
        self._show_colors()
        return page

    def _build_notes_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        theme.set_role(page, "page")
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 16)
        self.description = QtWidgets.QPlainTextEdit(page)
        self.description.setPlaceholderText("Заметки к рецептуре: порядок загрузки, режимы диспергирования, "
                                            "наблюдения…")
        self.description.setPlainText(self.recepture_data.notes or "")
        self.description.textChanged.connect(self.mark_modified)
        layout.addWidget(self.description)
        return page

    def _create_actions(self):
        def action(text, keys, slot):
            a = QtGui.QAction(text, self)
            a.setShortcuts(keys)
            a.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            a.triggered.connect(lambda *_: slot())
            self.addAction(a)
            return a

        self.save_action = action("Сохранить", _shortcut(QtGui.QKeySequence.StandardKey.Save), self.save)
        self.save_as_action = action("Сохранить как…", _shortcut("Ctrl+Shift+S"), lambda: self.save(save_as=True))
        self.calc_action = action("Рассчитать", _shortcut("Ctrl+Return", "Ctrl+Enter"), self.count_all)
        if sys.platform != "darwin":
            # на macOS Cmd+W даёт меню «Файл → Закрыть окно» главного окна (main.py)
            self.close_action = action("Закрыть", _shortcut("Ctrl+W"), self.close)

    def place_on_screen(self):
        """Размер по экрану (не больше доступной области) и центр текущего экрана (U-01)."""
        anchor = self.project_window if isinstance(self.project_window, QtWidgets.QWidget) else None
        screen = anchor.screen() if anchor is not None else \
            (QtGui.QGuiApplication.screenAt(QtGui.QCursor.pos()) or QtGui.QGuiApplication.primaryScreen())
        area = screen.availableGeometry() if screen is not None else QtCore.QRect(0, 0, 1280, 640)
        self.setMinimumSize(min(MIN_SIZE.width(), area.width()), min(MIN_SIZE.height(), area.height()))
        width = max(self.minimumWidth(), min(1320, area.width() - 40))
        height = max(self.minimumHeight(), min(860, area.height() - 40))
        self.resize(width, height)
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        frame.moveTop(max(area.top(), frame.top()))
        frame.moveLeft(max(area.left(), frame.left()))
        self.move(frame.topLeft())

    # ================================================================== состояние

    @property
    def saved_f(self) -> bool:
        """Совместимость: True — изменений нет."""
        return not self.isWindowModified()

    @saved_f.setter
    def saved_f(self, value: bool):
        self.setWindowModified(not value)
        self._update_modified_label()

    def mark_modified(self, *_):
        """Единая точка «рецептура изменена» (C-02): + автопересчёт."""
        if self._loading:
            return
        if not self.isWindowModified():
            self.setWindowModified(True)
            self._update_modified_label()
        self.schedule_recalc()

    set_unsaved = mark_modified

    def _set_clean(self):
        self.setWindowModified(False)
        self._update_modified_label()

    def _update_modified_label(self):
        self.modified_l.setVisible(self.isWindowModified())

    def update_title(self):
        self.setWindowTitle(f"{self.project} - {self.iter} - {self.name}[*]")
        self.breadcrumbs.setText(f"{self.project.replace('_', ' ')} › {self.iter.replace('_', ' ')}")
        self.name_recepture.setText(self.name)

    def refresh_project_window(self):
        if self.project_window is not None:
            try:
                self.project_window.select_project(self.project)
            except Exception:   # noqa: BLE001 — окно проектов могло быть закрыто
                logging.error("Не удалось обновить окно проекта", exc_info=True)

    def refresh_calc_settings(self):
        """Режим расчёта м.д.н.в. — общая настройка программы, может меняться в окне настроек."""
        try:
            self.recepture_data.solids_mode = SolidsMode(int(get_suhoi_type()))
        except (TypeError, ValueError):
            self.recepture_data.solids_mode = SolidsMode.ALL

    # ================================================================== состав и расчёт

    def _show_2k(self, on: bool):
        self.title_b.setVisible(on)
        self.component_two.setVisible(on)

    def _toggle_2k(self, on: bool):
        self.recepture_data.flag_2k = on
        self._show_2k(on)
        self.update_total()
        self.mark_modified()

    def show_2k(self, event=None):
        """Совместимость: переключить компонент Б."""
        self.btn_2k.setChecked(not self.btn_2k.isChecked())

    def add_row(self, _type, name="", value="", comment="$None"):
        editor = self.component_one if _type == "one" else self.component_two
        editor.add_row(name=name, value=value, comment=comment)
        self.mark_modified()

    def add_component_row(self, name: str, mass: str):
        """Добавить компонент в конец компонента А (из окон расчёта); пустая последняя строка переиспользуется."""
        rows = self.component_one.rows()
        last = rows[-1] if rows else None
        if last is not None and not last.is_comment and not last.get_data()[0].strip() \
                and not last.get_data()[1].strip():
            last.name_edit.setText(name)
            last.mass_edit.setText(mass)
        else:
            self.component_one.add_row(name=name, value=mass, focus=False)
            self.mark_modified()
        self.update_total()

    def collect_rows_data(self):
        data = self.recepture_data
        data.component_list = self.component_one.data()
        data.category_list = self.component_one.categories()
        data.component_list_2 = self.component_two.data()
        data.category_list_2 = self.component_two.categories()
        data.flag_2k = self.btn_2k.isChecked()

    def collect_exp_data(self):
        self.recepture_data.experiment_list = self.experiment.get()

    def collect_note(self):
        self.recepture_data.notes = self.description.toPlainText()

    def collect_all(self):
        self.collect_rows_data()
        self.collect_exp_data()
        self.collect_note()

    def update_total(self, *_):
        self.collect_rows_data()
        mass = self.recepture_data.count_mass(all=True)
        self.amount_all_value.setText(f"{ops.fmt(mass)} г")
        self.amount_all_value.setToolTip("Сумма масс компонентов А и Б" if self.btn_2k.isChecked()
                                         else "Сумма масс компонента А")

    def count_mass(self, collected=False):
        """Совместимость: обновить «Итого» (флаг изменений не трогает — C-02)."""
        self.update_total()

    def schedule_recalc(self, immediate: bool = False):
        if immediate:
            self.recalc_timer.stop()
            self.recalculate(quiet=True)
        else:
            self.recalc_timer.start()

    def recalculate(self, quiet: bool = True) -> str:
        """Пересчитать характеристики и показать их (без модальных окон)."""
        if not shiboken6.isValid(self):
            return ""
        self.recalc_timer.stop()
        self.collect_rows_data()
        self.refresh_calc_settings()
        data = self.recepture_data
        try:
            text = data.all_count(notify=False)
        except Exception as e:   # noqa: BLE001 — например, база недоступна
            logging.error("Ошибка расчёта рецептуры", exc_info=True)
            self.properties.show_model(data, failed=(), errors=f"Расчёт не выполнен: {e}",
                                       status="")
            return str(e)
        self.update_total()
        banner = self.problems_text()
        self.properties.show_model(data, failed=data.failed_properties, errors=banner,
                                   status=self.properties.stamp("Пересчитано автоматически" if quiet
                                                                else "Рассчитано"))
        problems = dict(data.problems)
        self.component_one.set_problems(problems)
        self.component_two.set_problems(problems)
        return text

    def problems_text(self) -> str:
        """Текст баннера: что не рассчитано и у каких компонентов каких данных не хватает (U-06)."""
        data = self.recepture_data
        lines = []
        titles = []
        for error in data.calc_errors:
            title = CALC_ERRORS.get(error, ((), (), error))[2]
            if title not in titles:
                titles.append(title)
        if titles:
            lines.append("Не рассчитано: " + ", ".join(titles) + ".")
        for name, missing in data.problems.items():
            lines.append(f"• «{name}»: не указано — " + ", ".join(PARAM_NAMES.get(p, p) for p in missing))
        if data.unresolved:
            lines.append("• Нет в «Моей лаборатории» (не учитываются): "
                         + ", ".join(f"«{n}»" for n in data.unresolved))
        if lines and (data.problems or data.unresolved):
            lines.append("Данные компонентов можно дополнить в «Моей лаборатории».")
        return "\n".join(lines)

    def count_all(self):
        """«Рассчитать» (Ctrl/Cmd+Enter)."""
        self.recalculate(quiet=False)

    # ================================================================== сохранение

    def save(self, save_as=None) -> Optional[bool]:
        if save_as:
            if not self._valid_tool("save_as_window"):
                dialog = SaveAsWindow(self, self.project, self.iter, self.save_as)
                self._tools["save_as_window"] = dialog
                dialog.show()
            else:
                self._tools["save_as_window"].raise_()
            return None
        self.collect_all()
        self.refresh_calc_settings()
        try:
            self.recepture_data.save()
        except Exception as e:   # noqa: BLE001
            logging.error("Не удалось сохранить рецептуру", exc_info=True)
            dialogs.error(self, f"Не удалось сохранить рецептуру «{self.name}».", details=str(e))
            return False
        self._set_clean()
        self.recalculate(quiet=True)
        dialogs.toast(self, "Рецептура сохранена", timeout_ms=2500)
        self.refresh_project_window()
        return True

    def save_as(self, iteration, new_name):
        self.collect_all()
        self.refresh_calc_settings()
        try:
            self.recepture_data.save(save_as=(iteration, new_name))
        except Exception as e:   # noqa: BLE001
            logging.error("Не удалось сохранить рецептуру", exc_info=True)
            dialogs.error(self, f"Не удалось сохранить рецептуру «{new_name}».", details=str(e))
            return
        self.iter = iteration
        self.name = new_name
        self.update_title()
        self._set_clean()
        dialogs.toast(self, f"Сохранено как «{new_name}»", timeout_ms=2500)
        self.refresh_project_window()

    def save_word(self):
        self.collect_all()
        self.recalculate(quiet=True)   # C-06: в документ — актуальные характеристики
        if self.recepture_data.calc_errors:
            if not dialogs.confirm(self, "Часть характеристик не рассчитана.", ok_text="Экспортировать",
                                   informative=self.problems_text() + "\n\nВ документе они будут равны 0."):
                return
        WordExport(self.recepture_data, parent=self)

    def delete(self):
        if not dialogs.confirm(self, f"Удалить рецептуру «{self.name}»?", ok_text="Удалить", destructive=True,
                               informative="Рецептура будет перемещена в корзину — её можно восстановить."):
            return
        try:
            item = self.recepture_data.delete_to_trash()
        except Exception as e:   # noqa: BLE001
            logging.error("Не удалось удалить рецептуру", exc_info=True)
            dialogs.error(self, f"Не удалось удалить рецептуру «{self.name}».", details=str(e))
            return
        self._deleted = True          # C-01: закрыть без вопроса о сохранении
        self._set_clean()
        self.close()
        self.refresh_project_window()
        target = self.project_window if isinstance(self.project_window, QtWidgets.QWidget) else None
        if item is not None and target is not None and shiboken6.isValid(target):
            project_window = self.project_window
            project = self.project

            def undo():
                from common import trash
                try:
                    trash.restore(item)
                except Exception as e:   # noqa: BLE001
                    dialogs.error(target, "Не удалось восстановить рецептуру.", details=str(e))
                    return
                try:
                    project_window.select_project(project)
                except Exception:   # noqa: BLE001
                    logging.error("Не удалось обновить окно проекта", exc_info=True)
            dialogs.toast(target, f"Рецептура «{self.name}» удалена", action_text="Отменить", action=undo)

    def closeEvent(self, event: QtGui.QCloseEvent):
        if not self._deleted and self.isWindowModified():
            answer = dialogs.ask_save(self, self.name)
            if answer == "cancel":
                event.ignore()
                return
            if answer == "save" and not self.save():
                event.ignore()
                return
        component_loader.remove_rates_listener(self._rates_listener)
        self.recalc_timer.stop()
        for key in list(self._tools):
            if self._valid_tool(key):
                self._tools[key].close()
        event.accept()
        super().closeEvent(event)

    # ================================================================== операции с массой и складом

    def _rows(self):
        editors = [self.component_one] + ([self.component_two] if self.btn_2k.isChecked() else [])
        return [row for editor in editors for row in editor.rows()]

    def _ask_mass(self, title: str, label: str) -> Optional[Decimal]:
        text = dialogs.ask_text(self, title, label, ops.fmt(self.recepture_data.count_mass(all=True)) or "100")
        if text is None:
            return None
        try:
            value = ops.parse_number(text)
        except ValueError:
            value = None
        if value is None or value <= 0:
            dialogs.warning(self, f"«{text}» — не положительное число.", informative="Введите массу в граммах, "
                                                                                     "например 100 или 250,5.")
            return None
        return value

    def recount_mass(self):
        self.collect_rows_data()
        rows = [r for r in self._rows() if not r.is_comment]
        if not rows:
            return
        total = self._ask_mass("Пересчитать на массу", "Новая общая масса, г:")
        if total is None:
            return
        try:
            masses = ops.rescale([r.get_data()[1] for r in rows], total)
        except ValueError as e:
            dialogs.warning(self, "Массы не пересчитаны.", informative=str(e))
            return
        for row, mass in zip(rows, masses):
            if mass is not None:
                row.set_amount(ops.fmt_mass(mass))
        self.mark_modified()

    def add_solvent(self):
        self.collect_rows_data()
        rows = self._rows()
        goal = self._ask_mass("Довести растворителем", "Масса рецептуры после добавления растворителя, г:")
        if goal is None:
            return
        data = [None if r.is_comment else (*r.get_data(), r.get_category()) for r in rows]
        try:
            masses = ops.add_solvent(data, goal)
        except ValueError as e:
            dialogs.warning(self, "Растворитель не добавлен.", informative=str(e))
            return
        for row, mass in zip(rows, masses):
            if mass is not None:
                row.set_amount(ops.fmt_mass(mass))
        self.mark_modified()

    def subtract_warehouse(self):
        """«Списать со склада»: по тем же записям базы, что распознаны в строках (C-03), с отменой."""
        self.collect_rows_data()
        lines = [(r.get_category(), r.get_data()[0], r.get_data()[1]) for r in self._rows()
                 if not r.is_comment and r.get_category()]
        try:
            plan = warehouse.plan_write_off(lines)
        except Exception as e:   # noqa: BLE001
            logging.error("Списание со склада", exc_info=True)
            dialogs.error(self, "Не удалось прочитать остатки.", details=str(e))
            return
        if plan.errors or plan.shortages:
            dialogs.warning(self, "Ничего не списано.",
                            informative="\n".join(plan.errors + (["Не хватает на складе:"] + plan.shortages
                                                                 if plan.shortages else [])))
            return
        if not plan.changes:
            dialogs.info(self, "Нечего списывать: в рецептуре нет компонентов из «Моей лаборатории».")
            return
        summary = "\n".join(f"{c.name}: {ops.fmt(c.old)} → {ops.fmt(c.new)} г" for c in plan.changes[:12])
        if len(plan.changes) > 12:
            summary += f"\n… и ещё {len(plan.changes) - 12}"
        if not dialogs.confirm(self, f"Списать со склада {len(plan.changes)} компонентов?", ok_text="Списать",
                               informative=summary):
            return
        try:
            undo_data = warehouse.apply(plan)
        except Exception as e:   # noqa: BLE001
            logging.error("Списание со склада", exc_info=True)
            dialogs.error(self, "Склад не изменён.", details=str(e))
            return

        def undo():
            try:
                warehouse.undo(undo_data)
            except Exception as e:   # noqa: BLE001
                dialogs.error(self, "Не удалось отменить списание.", details=str(e))
                return
            dialogs.toast(self, "Списание отменено", timeout_ms=2500)
        dialogs.toast(self, f"Списано со склада: {len(plan.changes)} компонентов", action_text="Отменить",
                      action=undo, timeout_ms=8000)

    # ================================================================== окна инструментов

    def _valid_tool(self, key) -> bool:
        w = self._tools.get(key)
        return w is not None and shiboken6.isValid(w) and w.isVisible()

    def _open_tool(self, key, prepare=False):
        if self._valid_tool(key):
            w = self._tools[key]
            w.raise_()
            w.activateWindow()
            return w
        if prepare:
            self.recalculate(quiet=True)
        else:
            self.collect_rows_data()
        module, cls = TOOLS[key]
        import importlib
        factory = getattr(importlib.import_module(module), cls)
        try:
            w = factory(self, self.set_selected_color) if key == "choice_color_window" else factory(self)
        except Exception as e:   # noqa: BLE001
            logging.error("Не удалось открыть окно %s", cls, exc_info=True)
            dialogs.error(self, "Не удалось открыть окно.", details=str(e))
            return None
        self._tools[key] = w
        w.show()
        return w

    def open_r_settings(self):
        return self._open_tool("settings_window")

    def open_count_additives(self):
        return self._open_tool("additive_window")

    def open_count_hardeners(self):
        return self._open_tool("hardener_window")

    def open_recount_on_maslo(self):
        return self._open_tool("recount_on_maslo_window")

    def open_count_recepture_const(self):
        return self._open_tool("count_recepture_constant", prepare=True)

    def open_count_recepture_comb(self):
        return self._open_tool("count_recepture_combo", prepare=True)

    def open_philums(self):
        return self._open_tool("philum_window")

    def open_choice_color(self):
        return self._open_tool("choice_color_window")

    def _show_colors(self):
        data = self.recepture_data
        self.color_panel.set_colors(data.project_color, data.recepture_color, data.count_delta_e_color())

    def set_selected_color(self, argb):
        if not argb:
            return   # C-05: пустой цвет не сохраняем
        self.recepture_data.recepture_color = argb
        self._show_colors()
        self.mark_modified()


def _tool_property(key):
    def getter(self):
        return self._tools.get(key) if self._valid_tool(key) else None

    def setter(self, value):
        if value is None:
            self._tools.pop(key, None)
        else:
            self._tools[key] = value
    return property(getter, setter)


for _key in TOOLS:
    setattr(ReceptureWindow, _key, _tool_property(_key))
