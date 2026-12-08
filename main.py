import datetime
import logging
import logging.handlers
import sys
from typing import List, Optional

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QMainWindow

from common import backup, paths

APP_TITLE = "ЛКМщик"

# Сколько дневных резервных копий хранить в backup/ (см. common.backup)
BACKUP_KEEP_DAYS = backup.KEEP_DAYS
# Лог: errors.log + 3 предыдущих по 1 МБ (перезапуск больше не стирает лог падения, C-53)
LOG_MAX_BYTES = 1024 * 1024
LOG_BACKUPS = 3

StandardKey = QKeySequence.StandardKey


def has_unsaved_changes(window: QtWidgets.QWidget) -> bool:
    """Есть ли в окне несохранённые изменения.

    Основной признак — ``isWindowModified()`` (окна выставляют его через setWindowModified);
    для окна рецептуры старого образца — флаг ``saved_f``.
    """
    if window.isWindowModified():
        return True
    return getattr(window, "saved_f", True) is False


def open_windows(exclude: Optional[QtWidgets.QWidget] = None) -> List[QtWidgets.QWidget]:
    """Видимые окна приложения верхнего уровня (без меню, подсказок и т. п.)."""
    skip = {QtCore.Qt.WindowType.Popup, QtCore.Qt.WindowType.ToolTip, QtCore.Qt.WindowType.SplashScreen,
            QtCore.Qt.WindowType.Desktop}
    result = []
    for w in QApplication.topLevelWidgets():
        if w is exclude or not w.isVisible() or w.windowType() in skip:
            continue
        if isinstance(w, (QtWidgets.QMenu, QtWidgets.QMenuBar)):
            continue
        result.append(w)
    return result


def window_label(window: QtWidgets.QWidget) -> str:
    title = window.windowTitle().replace("[*]", "").strip()
    return title or window.__class__.__name__


class MainWindow(QMainWindow):
    def __init__(self):
        super(MainWindow, self).__init__()
        self.centralwidget = QtWidgets.QWidget(parent=self)
        self.setCentralWidget(self.centralwidget)
        self.verticalLayout = QtWidgets.QVBoxLayout(self.centralwidget)
        self.setWindowIcon(QtGui.QIcon(paths.resource_path('images', 'icon.png')))
        self.ui2 = None
        self.settings_dialog = None
        self._main_actions: List[QAction] = []

        self.create_menu_bar()
        self.set_state("register")

    # ------------------------------------------------------------------ меню

    def create_menu_bar(self):
        """Главное меню (Файл/Правка/Вид/Окно/Справка) на всех ОС.

        На macOS — общее меню приложения (QMenuBar без родителя, видно из любого окна);
        «О программе», «Настройки…» и «Выход» Qt переносит в меню «ЛКМщик» по ролям.
        На Windows/Linux — строка меню главного окна.
        """
        if sys.platform == "darwin":
            menu_bar = QtWidgets.QMenuBar()  # без родителя — общее меню приложения
        else:
            menu_bar = self.menuBar()
        self._menu_bar = menu_bar

        # ---- Файл
        file_menu = menu_bar.addMenu("&Файл")
        self.new_project_action = self._add(file_menu, "Новый проект…", self._project_slot("add_project"),
                                            StandardKey.New, main_only=True)
        self.lab_action = self._add(file_menu, "Моя лаборатория", self._project_slot("open_my_components"),
                                    "Ctrl+L", main_only=True)
        file_menu.addSeparator()
        self._add(file_menu, "Открыть папку с данными", self.open_data_dir)
        self._add(file_menu, "Создать резервную копию", self.backup_now)
        file_menu.addSeparator()
        self.settings_action = self._add(file_menu, "Настройки…", lambda: self.open_app_settings(),
                                         StandardKey.Preferences)
        self.settings_action.setMenuRole(QAction.MenuRole.PreferencesRole)
        file_menu.addSeparator()
        self._add(file_menu, "Закрыть окно", self.close_active_window, StandardKey.Close)
        quit_action = self._add(file_menu, "Выход", self.close, StandardKey.Quit)
        quit_action.setMenuRole(QAction.MenuRole.QuitRole)

        # ---- Правка: действия над полем ввода в фокусе
        edit_menu = menu_bar.addMenu("&Правка")
        for text, key, slot in (("Отменить", StandardKey.Undo, "undo"),
                                ("Повторить", StandardKey.Redo, "redo"),
                                (None, None, None),
                                ("Вырезать", StandardKey.Cut, "cut"),
                                ("Копировать", StandardKey.Copy, "copy"),
                                ("Вставить", StandardKey.Paste, "paste"),
                                ("Выделить всё", StandardKey.SelectAll, "selectAll")):
            if text is None:
                edit_menu.addSeparator()
                continue
            self._add(edit_menu, text, lambda checked=False, s=slot: self._edit_focused(s), key)
        edit_menu.addSeparator()
        self.find_action = self._add(edit_menu, "Найти рецептуры по компоненту…", self._project_slot("open_search"),
                                     StandardKey.Find, main_only=True)

        # ---- Вид: тема
        view_menu = menu_bar.addMenu("&Вид")
        theme_menu = view_menu.addMenu("Тема")
        from common import theme
        self.theme_group = QtGui.QActionGroup(self)
        self.theme_group.setExclusive(True)
        self.theme_actions = {}
        for mode in theme.MODES:
            action = theme_menu.addAction(theme.MODE_TITLES[mode])
            action.setCheckable(True)
            action.setData(mode)
            self.theme_group.addAction(action)
            self.theme_actions[mode] = action
        self.theme_actions.get(theme.current_mode(), self.theme_actions["system"]).setChecked(True)
        self.theme_group.triggered.connect(lambda action: self.set_theme_mode(action.data()))
        theme.manager().modeChanged.connect(self._sync_theme_menu)
        view_menu.addSeparator()
        full = self._add(view_menu, "Полноэкранный режим", self._toggle_full_screen, StandardKey.FullScreen)
        full.setMenuRole(QAction.MenuRole.NoRole)

        # ---- Окно
        window_menu = menu_bar.addMenu("&Окно")
        self._add(window_menu, "Свернуть", self._minimize_active, "Ctrl+M")  # Ctrl в Qt на macOS = Cmd
        self._add(window_menu, "Увеличить", self._toggle_zoom)
        window_menu.addSeparator()
        self._add(window_menu, "Проекты", self.bring_to_front)

        # ---- Справка
        help_menu = menu_bar.addMenu("&Справка")
        about = self._add(help_menu, f"О программе {APP_TITLE}", self.show_about)
        about.setMenuRole(QAction.MenuRole.AboutRole)
        self.app_info_action = self._add(help_menu, "Информация о приложении", self._project_slot("open_info"),
                                         main_only=True)
        self._add(help_menu, "Сайт лкмщик.рф",
                  lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl("https://лкмщик.рф")))

    def _add(self, menu: QtWidgets.QMenu, text: str, slot, shortcut=None, main_only=False) -> QAction:
        action = menu.addAction(text)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(lambda checked=False: slot())
        if sys.platform != "darwin":
            # Строка меню принадлежит главному окну — горячие клавиши работают, пока оно активно
            self.addAction(action)
        if main_only:
            self._main_actions.append(action)
        return action

    def _project_slot(self, name: str):
        """Действие экрана «Проекты» (доступно после входа)."""
        def call():
            if self.ui2 is not None:
                self.bring_to_front()
                getattr(self.ui2, name)()
        return call

    def _update_actions(self, state: str):
        self.logged_in = state == "main"
        if self.settings_dialog is not None:
            self.settings_dialog.set_locked(not self.logged_in)
        for action in self._main_actions:
            action.setEnabled(state == "main")

    def set_theme_mode(self, mode: str):
        from common import theme
        theme.set_mode(mode)

    def _sync_theme_menu(self, mode: str):
        """Тему сменили в окне настроек — отметить пункт меню «Вид → Тема»."""
        action = self.theme_actions.get(mode)
        if action is not None and not action.isChecked():
            action.setChecked(True)

    def open_app_settings(self, page: Optional[str] = None):
        """Окно «Настройки» — одно на приложение; повторный вызов поднимает открытое (C-55).

        ``page`` — раздел (ключ из ``windows.app_settings.PAGES``); None — как было открыто.
        """
        if self.settings_dialog is not None:
            if page is not None:
                self.settings_dialog.show_page(page)
            self.settings_dialog.show()
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()
            return self.settings_dialog
        from windows.app_settings import AppSettingsDialog
        dialog = AppSettingsDialog(self, page=page or "appearance",
                                   locked=not getattr(self, "logged_in", False))
        dialog.dataRestored.connect(self._on_data_restored)
        # WA_DeleteOnClose: после закрытия объект удаляется, ссылку сбрасывает destroyed
        dialog.destroyed.connect(self._forget_settings_dialog)
        self.settings_dialog = dialog
        dialog.show()
        return dialog

    def _forget_settings_dialog(self, *_):
        self.settings_dialog = None

    def _on_data_restored(self):
        """Из корзины восстановлено — перечитать список проектов, если экран проектов открыт."""
        reload = getattr(self.ui2, "load_list_projects", None)
        if callable(reload):
            try:
                reload()
            except Exception:  # noqa: BLE001 — экран проектов обновится при следующем открытии
                logging.warning("Не удалось обновить список проектов", exc_info=True)

    @staticmethod
    def _edit_focused(slot_name):
        widget = QApplication.focusWidget()
        slot = getattr(widget, slot_name, None)
        if callable(slot):
            slot()

    @staticmethod
    def _toggle_zoom():
        window = QApplication.activeWindow()
        if window is not None:
            window.showNormal() if window.isMaximized() else window.showMaximized()

    @staticmethod
    def _minimize_active():
        window = QApplication.activeWindow()
        if window is not None:
            window.showMinimized()

    def _toggle_full_screen(self):
        window = QApplication.activeWindow() or self
        window.showNormal() if window.isFullScreen() else window.showFullScreen()

    def close_active_window(self):
        window = QApplication.activeWindow()
        if window is not None:
            window.close()

    def bring_to_front(self):
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    @staticmethod
    def open_data_dir():
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(paths.user_data_dir())))

    def show_about(self):
        self.open_app_settings("about")

    # ------------------------------------------------------------------ закрытие и бэкап

    def closeEvent(self, a0: QtGui.QCloseEvent) -> None:
        if not self.close_other_windows():
            a0.ignore()
            return
        error = self.make_backup()
        if error is not None:
            from common import dialogs
            if not dialogs.confirm(self, "Не удалось создать резервную копию данных. Выйти без неё?",
                                   ok_text="Выйти", destructive=True, informative=error):
                a0.ignore()
                return
        a0.accept()
        # Остальные окна уже закрыты; завершаем цикл событий
        QApplication.quit()

    def close_other_windows(self) -> bool:
        """Закрыть остальные окна. Если есть несохранённые — спросить. False — выход отменён."""
        others = open_windows(exclude=self)
        unsaved = [w for w in others if has_unsaved_changes(w)]
        if unsaved:
            answer = self.ask_about_unsaved(unsaved)
            if answer == "cancel":
                return False
            if answer == "discard":
                for w in unsaved:
                    w.setWindowModified(False)
                    if hasattr(w, "saved_f"):
                        w.saved_f = True
        for w in others:
            if w.isVisible() and not w.close():
                # Окно отказалось закрываться (пользователь выбрал «Отмена» в его диалоге)
                w.raise_()
                w.activateWindow()
                return False
        return True

    def ask_about_unsaved(self, windows: List[QtWidgets.QWidget]) -> str:
        """«review» — пройти по окнам (каждое спросит само), «discard» — выйти без сохранения,
        «cancel» — не выходить."""
        names = "\n".join(f"• {window_label(w)}" for w in windows[:10])
        if len(windows) > 10:
            names += f"\n… и ещё {len(windows) - 10}"
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning, APP_TITLE,
                                    "Есть несохранённые изменения. Выйти из программы?", parent=self)
        box.setInformativeText(f"Открытые окна с изменениями:\n{names}")
        review = box.addButton("Сохранить…", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Не сохранять", QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QtWidgets.QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(review)
        box.setEscapeButton(QtWidgets.QMessageBox.StandardButton.Cancel)
        box.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
        box.exec()
        clicked = box.clickedButton()
        if clicked is review:
            return "review"
        if clicked is discard:
            return "discard"
        return "cancel"

    def backup_now(self):
        from common import dialogs
        error = self.make_backup()
        if error is None:
            dialogs.info(self, "Резервная копия сохранена.", informative=paths.backup_dir())
        else:
            dialogs.error(self, "Не удалось создать резервную копию.", details=error)

    @staticmethod
    def make_backup(now: Optional[datetime.date] = None) -> Optional[str]:
        """Дневная копия базы и проектов (см. common.backup). Возвращает None или текст ошибки."""
        return backup.make_backup(now, keep=BACKUP_KEEP_DAYS)

    # ------------------------------------------------------------------ экраны

    def set_state(self, state):
        from activation import Ui_register_w, Ui_entry_w
        from common.ui_elements import delete_chield

        delete_chield(self.verticalLayout)
        if state == "main":
            from projects import Projects_Ui
            self.ui2 = Projects_Ui()
            self.ui2.setupUi(self)
            self.showMaximized()
        elif state == "register":
            self.ui3 = Ui_register_w()
            self.ui3.setupUi(self)
        elif state == "entry":
            self.ui4 = Ui_entry_w()
            self.ui4.setupUi(self)
        self._update_actions(state)


def except_hook(cls, exception, traceback):
    sys.__excepthook__(cls, exception, traceback)
    logging.error(exception, exc_info=(cls, exception, traceback))


def prepare_environment():
    """Папка данных пользователя и лог. Вызывать до импорта окон.

    Рабочая папка не меняется (C-53): все пути к данным строятся через ``common.paths``.
    """
    data_dir = paths.ensure_user_data()
    handler = logging.handlers.RotatingFileHandler(paths.log_path(), maxBytes=LOG_MAX_BYTES,
                                                   backupCount=LOG_BACKUPS, encoding="utf-8")
    logging.basicConfig(handlers=[handler], level=logging.INFO,
                        format="%(asctime)s;%(levelname)s;%(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S", force=True)
    logging.info("Запуск. Ресурсы: %s; данные: %s", paths.resource_dir(), data_dir)
    if paths.last_migration_source is not None:
        logging.info("Данные старой версии скопированы из %s", paths.last_migration_source)
    return data_dir


def create_application(argv) -> QApplication:
    # HiDPI в Qt 6 включён всегда; задаём только политику округления масштаба.
    # Атрибуты нужно задать до создания QApplication.
    if hasattr(QtGui.QGuiApplication, "setHighDpiScaleFactorRoundingPolicy"):
        # Дробные масштабы (125%, 150%) без округления до 2x
        QtGui.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            QtCore.Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(argv)
    app.setApplicationName(APP_TITLE)
    app.setApplicationDisplayName(APP_TITLE)
    app.setOrganizationName(paths.APP_NAME)
    app.setWindowIcon(QtGui.QIcon(paths.resource_path('images', 'icon.png')))

    # Русский перевод стандартных кнопок и меню Qt («Cancel» → «Отмена» и т. п.)
    from common import dialogs
    if not dialogs.install_translations(app):
        logging.info("Перевод Qt (qtbase_ru) не найден")

    # Шрифт (системный UI, фолбэк Roboto), палитра, глобальный QSS, цвета matplotlib
    from common import theme
    scheme = theme.apply_theme(app)
    logging.info("Тема: %s (%s), шрифт: %s", theme.current_mode(), scheme, theme.ui_font_family())
    return app


def main():
    prepare_environment()
    sys.excepthook = except_hook
    app = create_application(sys.argv)

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
