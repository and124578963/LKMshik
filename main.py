import datetime
import logging
import os
import shutil
import sys

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtWidgets import QApplication, QMainWindow

from common import paths

APP_TITLE = "ЛКМщик"


class MainWindow(QMainWindow):
    def __init__(self):
        super(MainWindow, self).__init__()
        self.centralwidget = QtWidgets.QWidget(parent=self)
        self.setCentralWidget(self.centralwidget)
        self.verticalLayout = QtWidgets.QVBoxLayout(self.centralwidget)
        self.setWindowIcon(QtGui.QIcon(paths.resource_path('images', 'icon.png')))

        if sys.platform == "darwin":
            self.create_mac_menu_bar()

        # self.set_state("activation") отключена активация
        self.set_state("register")

    def create_mac_menu_bar(self):
        """Минимальное нативное меню macOS. «О программе» и «Выход» Qt сам переносит
        в меню приложения (роли AboutRole/QuitRole), «Выход» получает Cmd+Q."""
        menu_bar = QtWidgets.QMenuBar()  # без родителя — общее меню приложения
        self._menu_bar = menu_bar

        file_menu = menu_bar.addMenu("Файл")
        open_data = file_menu.addAction("Открыть папку с данными")
        open_data.triggered.connect(
            lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(paths.user_data_dir()))))
        quit_action = file_menu.addAction("Выход")
        quit_action.setMenuRole(QtWidgets.QAction.MenuRole.QuitRole)
        quit_action.setShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Quit))
        quit_action.triggered.connect(self.close)

        edit_menu = menu_bar.addMenu("Правка")
        for text, key, slot in (("Отменить", QtGui.QKeySequence.StandardKey.Undo, "undo"),
                                ("Повторить", QtGui.QKeySequence.StandardKey.Redo, "redo"),
                                ("Вырезать", QtGui.QKeySequence.StandardKey.Cut, "cut"),
                                ("Копировать", QtGui.QKeySequence.StandardKey.Copy, "copy"),
                                ("Вставить", QtGui.QKeySequence.StandardKey.Paste, "paste"),
                                ("Выделить всё", QtGui.QKeySequence.StandardKey.SelectAll, "selectAll")):
            action = edit_menu.addAction(text)
            action.setShortcut(QtGui.QKeySequence(key))
            action.triggered.connect(lambda checked=False, s=slot: self._edit_focused(s))

        window_menu = menu_bar.addMenu("Окно")
        minimize = window_menu.addAction("Свернуть")
        minimize.setShortcut(QtGui.QKeySequence("Ctrl+M"))  # Ctrl в Qt на macOS = Cmd
        minimize.triggered.connect(
            lambda: QApplication.activeWindow() and QApplication.activeWindow().showMinimized())
        zoom = window_menu.addAction("Увеличить")
        zoom.triggered.connect(self._toggle_zoom)

        help_menu = menu_bar.addMenu("Справка")
        about = help_menu.addAction("О программе ЛКМщик")
        about.setMenuRole(QtWidgets.QAction.MenuRole.AboutRole)
        about.triggered.connect(self.show_about)
        site = help_menu.addAction("Сайт лкмщик.рф")
        site.triggered.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl("https://лкмщик.рф")))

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

    def show_about(self):
        from common.settings import get_app_version
        QtWidgets.QMessageBox.about(
            self, f"О программе {APP_TITLE}",
            f"{APP_TITLE} (House of Paint)\nВерсия {get_app_version()}\n\n"
            f"Данные пользователя:\n{paths.user_data_dir()}")

    def closeEvent(self, a0: QtGui.QCloseEvent) -> None:
        self.make_backup()
        a0.accept()
        # Закрываем и остальные окна (рецептуры, компоненты), чтобы приложение завершилось
        QApplication.quit()

    @staticmethod
    def make_backup():
        from common.settings import get_database_path
        now = str(datetime.datetime.now())[0:10]
        backup = paths.backup_dir()
        try:
            os.makedirs(backup, exist_ok=True)
            shutil.copy2(get_database_path(), os.path.join(backup, f'reactives_{now}.db'))
            shutil.copytree(paths.saves_dir(), os.path.join(backup, f'saves_{now}'), dirs_exist_ok=True)
        except Exception:
            logging.info("Ошибка при создании бэкапа", exc_info=True)

    def set_state(self, state):
        from activation import Ui_register_w, Ui_entry_w
        from common.ui_elements import delete_chield

        delete_chield(self.verticalLayout)
        # Активация отключена
        # if state == "activation":
        #     self.ui = Ui_activation_w()
        #     self.ui.setupUi(self)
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


def except_hook(cls, exception, traceback):
    sys.__excepthook__(cls, exception, traceback)
    logging.error(exception, exc_info=(cls, exception, traceback))


def prepare_environment():
    """Папка данных пользователя, лог и рабочая папка. Вызывать до импорта окон."""
    data_dir = paths.ensure_user_data()
    logging.basicConfig(filename=paths.log_path(), filemode='w', level=logging.INFO,
                        format="%(asctime)s;%(levelname)s;%(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S", encoding="utf-8", force=True)
    logging.info("Ресурсы: %s; данные: %s", paths.resource_dir(), data_dir)
    if paths.last_migration_source is not None:
        logging.info("Данные старой версии скопированы из %s", paths.last_migration_source)
    # Совместимость: код, который ещё открывает 'saves/...' относительными путями
    # (recepture.py), должен попадать в папку данных, а не в cwd ('/' у .app из Finder).
    os.chdir(data_dir)
    return data_dir


def create_application(argv) -> QApplication:
    # HiDPI: масштабирование интерфейса и чёткие картинки на Retina / 150% в Windows.
    # Атрибуты нужно задать до создания QApplication.
    QApplication.setAttribute(QtCore.Qt.ApplicationAttribute.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(QtCore.Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
    if hasattr(QtGui.QGuiApplication, "setHighDpiScaleFactorRoundingPolicy"):
        # Дробные масштабы (125%, 150%) без округления до 2x
        QtGui.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            QtCore.Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(argv)
    app.setApplicationName(APP_TITLE)
    app.setApplicationDisplayName(APP_TITLE)
    app.setOrganizationName(paths.APP_NAME)
    app.setWindowIcon(QtGui.QIcon(paths.resource_path('images', 'icon.png')))

    from common.ui_elements import load_app_fonts
    family = load_app_fonts()
    if family != "Roboto":
        logging.error("Шрифты Roboto не загружены, используется системный шрифт %s", family)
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
