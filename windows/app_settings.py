"""Окно «Настройки…» приложения (меню «Файл → Настройки…», на macOS — «ЛКМщик → Настройки…»).

Разделы (список слева, страница справа):

* **Внешний вид** — тема: Системная / Светлая / Тёмная (``common.theme.set_mode``);
* **Данные** — папка данных, файл базы компонентов, резервная копия, корзина;
* **Конфиденциальность** — согласия на статистику входа (``activation``) и точный текст того,
  что отправляется;
* **Профиль** — имя, e-mail, компания (хранятся локально);
* **О программе** — версия и пути.

Изменения применяются сразу (как в настройках macOS), кнопка «Закрыть» только закрывает окно.
Вид — только через свойства темы (``role``/``variant``/``tone``), без локальных стилей.
"""
from __future__ import annotations

import datetime
import logging
import os
import platform
from typing import Callable, Optional

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import backup, dialogs, paths, theme, trash

PAGES = (
    ("appearance", "Внешний вид"),
    ("data", "Данные"),
    ("privacy", "Конфиденциальность"),
    ("profile", "Профиль"),
    ("about", "О программе"),
)

TRASH_KIND_TITLES = {
    trash.KIND_PROJECT: "Проект",
    trash.KIND_ITERATION: "Итерация",
    trash.KIND_RECIPE: "Рецептура",
    trash.KIND_COMPONENT: "Компонент",
    trash.KIND_FILE: "Файл",
}

PROFILE_FIELDS = (
    ("name", "Имя:", "Для разделения пользователей при многопользовательском режиме"),
    ("email", "E-mail:", "Для уведомлений о крупных обновлениях"),
    ("company", "Компания:", "Название компании"),
)


def _caption(text: str, parent: QtWidgets.QWidget, selectable: bool = False) -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(text, parent)
    label.setWordWrap(True)
    theme.set_role(label, "caption")
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class PathLabel(QtWidgets.QLabel):
    """Путь в одну строку, сокращённый посередине под ширину (полный — в подсказке).

    Длинный путь без пробелов не переносится, поэтому обычный QLabel растягивал бы окно.
    """

    def __init__(self, text: str = "", parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self._full = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(120)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        copy = QtGui.QAction("Скопировать путь", self)
        copy.triggered.connect(lambda: QtWidgets.QApplication.clipboard().setText(self._full))
        self.addAction(copy)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 — API Qt
        self._full = str(text)
        self.setToolTip(self._full)
        self._elide()

    def fullText(self) -> str:  # noqa: N802
        return self._full

    def text(self) -> str:
        return self._full

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        width = max(self.width(), self.minimumWidth())
        super().setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideMiddle, width))


def _path_label(text: str, parent: QtWidgets.QWidget) -> QtWidgets.QLabel:
    label = PathLabel(text, parent)
    theme.set_role(label, "mono")
    return label


def _form(page: QtWidgets.QWidget) -> QtWidgets.QFormLayout:
    form = QtWidgets.QFormLayout()
    form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.DontWrapRows)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    form.setHorizontalSpacing(16)
    form.setVerticalSpacing(12)
    return form


def _row(parent: QtWidgets.QWidget, *widgets, stretch_first: bool = True) -> QtWidgets.QWidget:
    box = QtWidgets.QWidget(parent)
    lo = QtWidgets.QHBoxLayout(box)
    lo.setContentsMargins(0, 0, 0, 0)
    lo.setSpacing(8)
    for i, w in enumerate(widgets):
        lo.addWidget(w, 1 if (i == 0 and stretch_first) else 0)
    if not stretch_first:
        lo.addStretch(1)
    return box


class AppSettingsDialog(QtWidgets.QDialog):
    """Окно настроек приложения. Немодальное, одно на приложение (см. ``main.MainWindow``)."""

    #: Из корзины что-то восстановлено — экрану проектов стоит перечитать список.
    dataRestored = QtCore.Signal()
    #: Сменился файл базы компонентов.
    databaseChanged = QtCore.Signal(str)

    # Разделы, недоступные до входа: в них данные пользователя (корзина, база реактивов, профиль)
    LOCKED_PAGES = ("data", "profile")

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None, page: str = "appearance",
                 locked: bool = False):
        super().__init__(parent)
        self.locked = False
        self.setWindowTitle("Настройки")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumSize(640, 440)
        self.resize(800, 580)
        # Хуки для тестов: открытие папки/ссылки и выбор файла без настоящих системных окон
        self.open_url: Callable[[QtCore.QUrl], bool] = QtGui.QDesktopServices.openUrl
        self.choose_file: Callable[[], str] = self._choose_database_file

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QtWidgets.QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)

        self.sidebar = QtWidgets.QListWidget(self)
        theme.set_role(self.sidebar, "sidebar-list")
        self.sidebar.setFixedWidth(200)
        self.sidebar.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        body.addWidget(self.sidebar)

        self.stack = QtWidgets.QStackedWidget(self)
        body.addWidget(self.stack, 1)

        self.pages: dict[str, QtWidgets.QWidget] = {}
        builders = {"appearance": self._build_appearance, "data": self._build_data,
                    "privacy": self._build_privacy, "profile": self._build_profile,
                    "about": self._build_about}
        for key, title in PAGES:
            self.sidebar.addItem(title)
            page_widget = self._page(title)
            builders[key](page_widget, page_widget.layout())
            page_widget.layout().addStretch(1)
            scroll = QtWidgets.QScrollArea(self.stack)
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
            scroll.setWidget(page_widget)
            theme.set_role(scroll, "page")
            self.stack.addWidget(scroll)
            self.pages[key] = page_widget
        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close, self)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Close).setText("Закрыть")
        buttons.rejected.connect(self.reject)
        footer = QtWidgets.QWidget(self)
        theme.set_role(footer, "window")
        flo = QtWidgets.QHBoxLayout(footer)
        flo.setContentsMargins(16, 10, 16, 12)
        flo.addWidget(buttons)
        outer.addWidget(footer)

        theme.manager().modeChanged.connect(self._sync_theme)
        self.set_locked(locked)
        self.show_page(page)

    # ------------------------------------------------------------------ каркас

    def _page(self, title: str) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        theme.set_role(page, "page")
        lo = QtWidgets.QVBoxLayout(page)
        lo.setContentsMargins(24, 20, 24, 20)
        lo.setSpacing(12)
        header = QtWidgets.QLabel(title, page)
        theme.set_role(header, "title")
        lo.addWidget(header)
        return page

    def set_locked(self, locked: bool) -> None:
        """До входа скрыть разделы с данными пользователя."""
        self.locked = locked
        keys = [k for k, _ in PAGES]
        for key in self.LOCKED_PAGES:
            self.sidebar.setRowHidden(keys.index(key), locked)
        if locked and self.current_page() in self.LOCKED_PAGES:
            self.show_page("appearance")

    def show_page(self, key: str) -> None:
        keys = [k for k, _ in PAGES]
        if self.locked and key in self.LOCKED_PAGES:
            key = "appearance"
        self.sidebar.setCurrentRow(keys.index(key) if key in keys else 0)

    def current_page(self) -> str:
        return PAGES[max(0, self.stack.currentIndex())][0]

    # ------------------------------------------------------------------ Внешний вид

    def _build_appearance(self, page, lo):
        form = _form(page)
        group = QtWidgets.QWidget(page)
        glo = QtWidgets.QVBoxLayout(group)
        glo.setContentsMargins(0, 0, 0, 0)
        glo.setSpacing(6)
        self.theme_group = QtWidgets.QButtonGroup(self)
        self.theme_buttons: dict[str, QtWidgets.QRadioButton] = {}
        for mode in theme.MODES:
            rb = QtWidgets.QRadioButton(theme.MODE_TITLES[mode], group)
            rb.setProperty("mode", mode)
            self.theme_group.addButton(rb)
            self.theme_buttons[mode] = rb
            glo.addWidget(rb)
        self._sync_theme(theme.current_mode())
        self.theme_group.buttonToggled.connect(self._on_theme_toggled)
        form.addRow("Тема:", group)
        form.addRow("", _caption("«Системная» следует настройке macOS/Windows и меняется вместе с ней.", page))
        lo.addLayout(form)

    def _on_theme_toggled(self, button: QtWidgets.QAbstractButton, checked: bool):
        if checked and button.property("mode") != theme.current_mode():
            theme.set_mode(button.property("mode"))

    def _sync_theme(self, mode: str):
        button = self.theme_buttons.get(mode)
        if button is not None and not button.isChecked():
            button.setChecked(True)

    # ------------------------------------------------------------------ Данные

    def _build_data(self, page, lo):
        form = _form(page)

        self.data_dir_label = _path_label(str(paths.user_data_dir()), page)
        open_btn = QtWidgets.QPushButton("Открыть", page)
        open_btn.setToolTip("Показать папку в Finder/Проводнике")
        open_btn.clicked.connect(self.open_data_dir)
        self.open_data_btn = open_btn
        form.addRow("Папка данных:", _row(page, self.data_dir_label, open_btn))

        self.database_label = _path_label("", page)
        change_btn = QtWidgets.QPushButton("Изменить…", page)
        change_btn.clicked.connect(self.change_database)
        default_btn = QtWidgets.QPushButton("По умолчанию", page)
        default_btn.clicked.connect(self.reset_database)
        self.default_db_btn = default_btn
        form.addRow("База компонентов:", _row(page, self.database_label, change_btn, default_btn))

        self.backup_label = QtWidgets.QLabel(page)
        self.backup_label.setWordWrap(True)
        backup_btn = QtWidgets.QPushButton("Создать сейчас", page)
        backup_btn.clicked.connect(self.backup_now)
        self.backup_btn = backup_btn
        form.addRow("Резервная копия:", _row(page, self.backup_label, backup_btn))
        lo.addLayout(form)

        box = QtWidgets.QGroupBox("Корзина", page)
        blo = QtWidgets.QVBoxLayout(box)
        blo.setSpacing(8)
        blo.addWidget(_caption("Удалённые проекты, итерации и рецептуры. Элементы старше "
                               f"{trash.DEFAULT_KEEP_DAYS} дней можно очистить.", box))
        self.trash_tree = QtWidgets.QTreeWidget(box)
        self.trash_tree.setHeaderLabels(["Что", "Название", "Удалено"])
        self.trash_tree.setRootIsDecorated(False)
        self.trash_tree.setUniformRowHeights(True)
        self.trash_tree.setAlternatingRowColors(True)
        self.trash_tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.trash_tree.setMinimumHeight(110)
        header = self.trash_tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.trash_tree.itemSelectionChanged.connect(self._update_trash_buttons)
        self.trash_tree.itemDoubleClicked.connect(lambda *_: self.restore_selected())
        blo.addWidget(self.trash_tree, 1)
        self.trash_empty_label = _caption("Корзина пуста.", box)
        blo.addWidget(self.trash_empty_label)

        self.restore_btn = QtWidgets.QPushButton("Восстановить", box)
        self.restore_btn.clicked.connect(self.restore_selected)
        self.delete_btn = QtWidgets.QPushButton("Удалить навсегда…", box)
        theme.set_variant(self.delete_btn, "danger")
        self.delete_btn.clicked.connect(self.delete_selected)
        self.purge_btn = QtWidgets.QPushButton(f"Очистить старше {trash.DEFAULT_KEEP_DAYS} дней…", box)
        self.purge_btn.clicked.connect(self.purge_old)
        blo.addWidget(_row(box, self.restore_btn, self.delete_btn, self.purge_btn, stretch_first=False))
        lo.addWidget(box, 1)

        self.refresh_data()

    def refresh_data(self):
        """Перечитать пути, дату копии и корзину."""
        from common.settings import get_database_path
        try:
            db_path = get_database_path()
        except Exception:  # noqa: BLE001 — повреждённые настройки не должны ломать окно
            logging.warning("Не удалось прочитать путь к базе", exc_info=True)
            db_path = paths.default_database_path()
        self.database_label.setText(db_path)
        self.default_db_btn.setEnabled(os.path.abspath(db_path) != os.path.abspath(paths.default_database_path()))
        days = backup.backup_days()
        if days:
            self.backup_label.setText(f"Последняя: {datetime.date.fromisoformat(days[-1]):%d.%m.%Y} "
                                      f"(хранятся {backup.KEEP_DAYS} дней). Копия делается и при выходе.")
        else:
            self.backup_label.setText("Копий пока нет. Копия делается при выходе из программы.")
        self.refresh_trash()

    def refresh_trash(self):
        self.trash_tree.clear()
        try:
            items = trash.list_items()
        except Exception:  # noqa: BLE001
            logging.error("Не удалось прочитать корзину", exc_info=True)
            items = []
        for item in items:
            try:
                when = item.deleted_datetime.astimezone().strftime("%d.%m.%Y %H:%M")
            except ValueError:
                when = item.deleted_at
            row = QtWidgets.QTreeWidgetItem([TRASH_KIND_TITLES.get(item.kind, item.kind), item.label, when])
            row.setData(0, Qt.ItemDataRole.UserRole, item.id)
            row.setToolTip(1, item.original_path)
            self.trash_tree.addTopLevelItem(row)
        self.trash_tree.setVisible(bool(items))
        self.trash_empty_label.setVisible(not items)
        self.purge_btn.setEnabled(bool(items))
        self._update_trash_buttons()

    def _update_trash_buttons(self):
        has = bool(self.trash_tree.selectedItems())
        self.restore_btn.setEnabled(has)
        self.delete_btn.setEnabled(has)

    def _selected_ids(self) -> list[str]:
        return [row.data(0, Qt.ItemDataRole.UserRole) for row in self.trash_tree.selectedItems()]

    def restore_selected(self):
        ids = self._selected_ids()
        if not ids:
            return
        restored, errors = [], []
        for item_id in ids:
            try:
                restored.append(trash.restore(item_id))
            except Exception as error:  # noqa: BLE001
                logging.error("Не удалось восстановить %s", item_id, exc_info=True)
                errors.append(str(error))
        self.refresh_trash()
        if restored:
            self.dataRestored.emit()
            names = ", ".join(f"«{r.label}»" for r in restored[:3])
            more = f" и ещё {len(restored) - 3}" if len(restored) > 3 else ""
            dialogs.toast(self, f"Восстановлено: {names}{more}")
        if errors:
            dialogs.error(self, "Не удалось восстановить часть элементов.", details="\n".join(errors))

    def delete_selected(self):
        ids = self._selected_ids()
        if not ids:
            return
        text = ("Удалить выбранный элемент навсегда?" if len(ids) == 1
                else f"Удалить навсегда выбранные элементы ({len(ids)})?")
        if not dialogs.confirm(self, text, ok_text="Удалить навсегда", destructive=True,
                               informative="Восстановить их будет нельзя."):
            return
        for item_id in ids:
            try:
                trash.delete_permanently(item_id)
            except Exception:  # noqa: BLE001
                logging.error("Не удалось удалить из корзины %s", item_id, exc_info=True)
        self.refresh_trash()

    def purge_old(self):
        days = trash.DEFAULT_KEEP_DAYS
        if not dialogs.confirm(self, f"Удалить навсегда всё, что лежит в корзине дольше {days} дней?",
                               ok_text="Очистить", destructive=True,
                               informative="Восстановить эти элементы будет нельзя."):
            return
        removed = trash.purge(days)
        self.refresh_trash()
        dialogs.toast(self, f"Удалено из корзины: {removed}" if removed else "Таких старых элементов нет")

    def open_data_dir(self):
        self.open_url(QtCore.QUrl.fromLocalFile(str(paths.user_data_dir())))

    def _choose_database_file(self) -> str:
        from common.settings import get_database_path
        file_name, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "База компонентов", os.path.dirname(get_database_path()),
            "База компонентов (*.db);;Все файлы (*)")
        return file_name

    def change_database(self):
        file_name = self.choose_file()
        if not file_name:
            return
        if not _looks_like_sqlite(file_name):
            dialogs.warning(self, "Этот файл не похож на базу компонентов.",
                            informative=f"{file_name}\n\nВыберите файл .db, созданный ЛКМщиком.")
            return
        self._set_database(file_name)

    def reset_database(self):
        self._set_database(None)

    def _set_database(self, value: Optional[str]):
        from common.settings import get_database_path, update_config_param
        if value is None:
            update_config_param("database_path", paths.DATABASE_NAME)  # относительно папки данных
        else:
            update_config_param("database_path", value)
        self.refresh_data()
        self.databaseChanged.emit(get_database_path())
        dialogs.toast(self, "База компонентов изменена. Откройте «Мою лабораторию» заново.")

    def backup_now(self):
        error = backup.make_backup()
        self.refresh_data()
        if error is None:
            dialogs.toast(self, "Резервная копия сохранена", action_text="Показать",
                          action=lambda: self.open_url(QtCore.QUrl.fromLocalFile(paths.backup_dir())))
        else:
            dialogs.error(self, "Не удалось создать резервную копию.", details=error)

    # ------------------------------------------------------------------ Конфиденциальность

    def _build_privacy(self, page, lo):
        import activation
        lo.addWidget(_caption(activation.PRIVACY_TEXT.replace("\n", " "), page))
        self.consent_stats_cb = QtWidgets.QCheckBox(activation.CONSENT_STATS_TEXT, page)
        self.consent_device_cb = QtWidgets.QCheckBox(activation.CONSENT_DEVICE_TEXT, page)
        stats, device = activation.login_stats_consent()
        self.consent_stats_cb.setChecked(stats)
        self.consent_device_cb.setChecked(device)
        self.consent_device_cb.setEnabled(stats)
        lo.addWidget(self.consent_stats_cb)
        device_row = QtWidgets.QWidget(page)
        dlo = QtWidgets.QHBoxLayout(device_row)
        dlo.setContentsMargins(24, 0, 0, 0)
        dlo.addWidget(self.consent_device_cb)
        lo.addWidget(device_row)

        box = QtWidgets.QGroupBox("Что именно отправляется", page)
        blo = QtWidgets.QVBoxLayout(box)
        self.stats_details_label = QtWidgets.QLabel(activation.STATS_DETAILS_TEXT, box)
        self.stats_details_label.setWordWrap(True)
        self.stats_details_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        blo.addWidget(self.stats_details_label)
        lo.addWidget(box)
        lo.addWidget(_caption("Изменения действуют со следующего входа.", page))

        self.consent_stats_cb.toggled.connect(self._save_consent)
        self.consent_device_cb.toggled.connect(self._save_consent)

    def _save_consent(self, *_):
        import activation
        stats = self.consent_stats_cb.isChecked()
        self.consent_device_cb.setEnabled(stats)
        if not stats and self.consent_device_cb.isChecked():
            self.consent_device_cb.blockSignals(True)
            self.consent_device_cb.setChecked(False)
            self.consent_device_cb.blockSignals(False)
        activation.set_login_stats_consent(stats, self.consent_device_cb.isChecked())

    # ------------------------------------------------------------------ Профиль

    def _build_profile(self, page, lo):
        from common.settings import get_config_param
        lo.addWidget(_caption("Хранится только на этом компьютере. Разработчику передаётся лишь "
                              "с согласия (раздел «Конфиденциальность»).", page))
        form = _form(page)
        self.profile_edits: dict[str, QtWidgets.QLineEdit] = {}
        for key, title, tip in PROFILE_FIELDS:
            edit = QtWidgets.QLineEdit(page)
            edit.setToolTip(tip)
            edit.setMaximumWidth(420)
            try:
                edit.setText(get_config_param(key) or "")
            except Exception:  # noqa: BLE001
                logging.warning("Не удалось прочитать %s", key, exc_info=True)
            edit.editingFinished.connect(lambda k=key: self._save_profile_field(k))
            form.addRow(title, edit)
            self.profile_edits[key] = edit
        lo.addLayout(form)

    def _save_profile_field(self, key: str):
        from common.settings import get_config_param, update_config_param
        value = self.profile_edits[key].text().strip()
        try:
            if value == (get_config_param(key) or ""):
                return
        except Exception:  # noqa: BLE001
            pass
        update_config_param(key, value)

    def save_profile(self):
        for key in self.profile_edits:
            self._save_profile_field(key)

    # ------------------------------------------------------------------ О программе

    def _build_about(self, page, lo):
        from common.settings import get_app_version
        form = _form(page)
        name = QtWidgets.QLabel("ЛКМщик", page)
        theme.set_role(name, "heading")
        form.addRow("", name)
        form.addRow("", _caption("Среда разработки лакокрасочных рецептур (House of Paint).", page))
        self.version_label = QtWidgets.QLabel(get_app_version(), page)
        self.version_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow("Версия:", self.version_label)
        form.addRow("Папка данных:", _path_label(str(paths.user_data_dir()), page))
        form.addRow("Программа:", _path_label(str(paths.resource_dir()), page))
        env = QtWidgets.QLabel(f"Python {platform.python_version()}, Qt {QtCore.qVersion()}, "
                               f"{platform.system()} {platform.release()}", page)
        theme.set_tone(env, "secondary")
        form.addRow("Окружение:", env)
        site = QtWidgets.QPushButton("лкмщик.рф", page)
        theme.set_variant(site, "link")
        site.clicked.connect(lambda: self.open_url(QtCore.QUrl("https://лкмщик.рф")))
        form.addRow("Сайт:", _row(page, site, stretch_first=False))
        lo.addLayout(form)

    # ------------------------------------------------------------------ закрытие

    def _finish(self) -> None:
        # Поле в фокусе могло не получить editingFinished
        if hasattr(self, "profile_edits"):
            try:
                self.save_profile()
            except Exception:  # noqa: BLE001
                logging.error("Не удалось сохранить профиль", exc_info=True)

    def done(self, result: int) -> None:
        self._finish()
        super().done(result)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self._finish()
        super().closeEvent(event)


def _looks_like_sqlite(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False
