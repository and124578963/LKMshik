"""Регистрация и вход.

Сеть (U-09, U-30):

* все запросы — с тайм-аутом и не в UI-потоке; приложение полностью работает без сети;
* статистика входа отправляется **только с согласия** пользователя (галочка при регистрации,
  по умолчанию выключена) и только по HTTPS; MAC-адрес и имя пользователя ОС — только при
  отдельном согласии (вторая галочка, тоже выключена по умолчанию);
* окно активации по коду удалено (C-51: было отключено и ходило за временем на сторонний сервер).

Согласия хранятся через ``common.settings.get_param/set_param``
(``CONSENT_STATS_PARAM``, ``CONSENT_DEVICE_PARAM``); менять их можно и позже — «Настройки… →
Конфиденциальность» (``windows/app_settings.py``) через :func:`set_login_stats_consent`.
Что именно отправляется, описывает ``STATS_DETAILS_TEXT`` (его показывает окно настроек).
"""
import logging
import os
import threading

import requests
from PySide6 import QtCore, QtWidgets

from common import theme

from common.secrets import DEFAULT_KEY, Secrets
from common.settings import (get_config_param, get_param, is_user_created, set_param,
                             update_config_param)
from common.ui_elements import CustomEntry, create_w_lo, get_v_spacer

SITE_URL = "https://лкмщик.рф/"
API_HOST = "лкмщик.рф"
API_PATH = "/api_path"
API_URL = f"https://{API_HOST}{API_PATH}"
NETWORK_TIMEOUT = (5, 10)  # (соединение, чтение), секунд

CONSENT_STATS_PARAM = "consent_login_stats"
CONSENT_DEVICE_PARAM = "consent_device_info"

PRIVACY_TEXT = (
    "Компоненты, рецептуры и проекты хранятся только на этом компьютере.\n"
    "Имя, e-mail и компания сохраняются локально и передаются разработчику\n"
    "только если вы отметите это ниже. Приложение работает и без интернета."
)
CONSENT_STATS_TEXT = "Сообщать разработчику о входах: имя, e-mail, компания (по HTTPS)"
CONSENT_DEVICE_TEXT = "Также передавать MAC-адрес и имя пользователя ОС"
# Точное описание запроса collect_login_stats/send_login_stats — держать в согласии с кодом.
STATS_DETAILS_TEXT = (
    f"При каждом входе в программу на {API_URL} (HTTPS) отправляются имя, e-mail и компания "
    "из вашего профиля. Со второй галочкой к ним добавляются MAC-адрес сетевой карты этого "
    "компьютера и имя пользователя ОС. Компоненты, рецептуры, проекты и пароль не отправляются "
    "никогда. Без галочек программа ничего не передаёт."
)


# ------------------------------------------------------------ сеть (без Qt)

def collect_login_stats(include_device: bool = False) -> dict:
    """Данные для статистики входа. MAC и логин ОС — только при ``include_device``."""
    data = {"f": "logging",
            "name": get_config_param("name") or "",
            "company": get_config_param("company") or "",
            "email": get_config_param("email") or ""}
    if include_device:
        try:
            from uuid import getnode
            data["mac"] = getnode()
        except Exception:
            data["mac"] = "Не удалось определить"
        try:
            data["windows_name"] = os.getlogin()
        except Exception:
            data["windows_name"] = "Не удалось определить"
    return data


def send_login_stats(data: dict, http=None) -> bool:
    """Отправить статистику входа. Только HTTPS, с тайм-аутом; ошибки не пробрасываются."""
    http = http or requests
    try:
        response = http.get(API_URL, params=data, timeout=NETWORK_TIMEOUT)
        response.raise_for_status()
        return True
    except Exception as e:
        logging.info("Статистика входа не отправлена: %s", e)
        return False


def login_stats_consent() -> tuple:
    """(согласие на статистику, согласие на MAC/логин ОС)."""
    stats = bool(get_param(CONSENT_STATS_PARAM, False))
    return stats, stats and bool(get_param(CONSENT_DEVICE_PARAM, False))


def set_login_stats_consent(stats: bool, device: bool = False) -> None:
    """Сохранить согласия. Согласие на MAC/логин ОС действует только вместе с основным."""
    set_param(CONSENT_STATS_PARAM, bool(stats))
    set_param(CONSENT_DEVICE_PARAM, bool(stats) and bool(device))


def send_login_stats_in_background(http=None):
    """Если пользователь согласился — отправить статистику в фоновом потоке. Возвращает поток или None."""
    stats, device = login_stats_consent()
    if not stats:
        return None
    data = collect_login_stats(include_device=device)
    thread = threading.Thread(target=send_login_stats, args=(data, http),
                              name="login-stats", daemon=True)
    thread.start()
    return thread


class _WorkerSignals(QtCore.QObject):
    finished = QtCore.Signal(object)
    failed = QtCore.Signal(object)


class _Worker(QtCore.QRunnable):
    def __init__(self, fn, signals):
        super().__init__()
        self.fn = fn
        self.signals = signals

    def run(self):
        try:
            result = self.fn()
        except Exception as e:
            self.signals.failed.emit(e)
        else:
            self.signals.finished.emit(result)


def run_in_background(fn, on_success=None, on_error=None, parent=None) -> _WorkerSignals:
    """Выполнить ``fn`` в пуле потоков Qt; колбэки вызываются в UI-потоке.

    Возвращает объект сигналов — держите ссылку на него, пока работа не закончится.
    """
    signals = _WorkerSignals(parent)
    if on_success is not None:
        signals.finished.connect(on_success)
    if on_error is not None:
        signals.failed.connect(on_error)
    QtCore.QThreadPool.globalInstance().start(_Worker(fn, signals))
    return signals


# ------------------------------------------------------------ окна

class Ui_register_w(object):
    def setupUi(self, MainWindow):
        self.main_window = MainWindow
        if self.check_created():
            self.main_window.set_state("entry")
            return
        MainWindow.resize(400, 200)
        self.centralwidget = MainWindow.centralwidget
        self.verticalLayout = MainWindow.verticalLayout

        self.activ_l = QtWidgets.QLabel(parent=self.centralwidget)
        theme.set_role(self.activ_l, "title")
        self.activ_l.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.activ_l.setText("Информация о пользователе")
        self.verticalLayout.addWidget(self.activ_l, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        describe = QtWidgets.QLabel(parent=self.centralwidget)
        theme.set_props(describe, role="caption")
        describe.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        describe.setText(PRIVACY_TEXT)
        self.privacy_l = describe
        self.verticalLayout.addWidget(describe, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        self.name_e = self._add_row("Ваше имя:", "Для разделения пользователей \nпри многопользовательском режиме")
        self.email_e = self._add_row("E-mail:", "Для уведомлений о крупных обновлениях")
        self.company_e = self._add_row("Название компании:", "Для статистики")

        self.consent_stats_cb = QtWidgets.QCheckBox(CONSENT_STATS_TEXT, parent=self.centralwidget)
        self.consent_stats_cb.setChecked(False)
        self.verticalLayout.addWidget(self.consent_stats_cb)
        self.consent_device_cb = QtWidgets.QCheckBox(CONSENT_DEVICE_TEXT, parent=self.centralwidget)
        self.consent_device_cb.setChecked(False)
        self.consent_device_cb.setEnabled(False)
        self.consent_stats_cb.toggled.connect(self._on_stats_toggled)
        self.verticalLayout.addWidget(self.consent_device_cb)

        self.passw_l = QtWidgets.QLabel(parent=self.centralwidget)
        self.passw_l.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.passw_l.setText("Придумайте пароль для входа в приложение:")
        self.verticalLayout.addWidget(self.passw_l, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        self.passw_e = self._add_row("Пароль:", "Может быть пустым", password=True)
        self.passw_2_e = self._add_row("Повторите пароль:", "Может быть пустым", password=True)

        self.verticalLayout.addItem(get_v_spacer())
        activate_btn = QtWidgets.QPushButton("Создать пользователя", parent=self.centralwidget)
        theme.set_variant(activate_btn, "primary")
        activate_btn.setDefault(True)
        activate_btn.clicked.connect(lambda: self.save())
        self.verticalLayout.addWidget(activate_btn)

        MainWindow.setWindowTitle("ЛКМщик - Создание пользователя")

    def _add_row(self, title, tooltip, password=False):
        w, lo = create_w_lo(self.centralwidget, self.verticalLayout)
        label = QtWidgets.QLabel(parent=w)
        label.setText(title)
        label.setToolTip(tooltip)
        lo.addWidget(label)
        entry = CustomEntry(w, padding=False)
        entry.setFixedWidth(400)
        if password:
            entry.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        lo.addWidget(entry, alignment=QtCore.Qt.AlignmentFlag.AlignRight)
        return entry

    def _on_stats_toggled(self, checked):
        self.consent_device_cb.setEnabled(checked)
        if not checked:
            self.consent_device_cb.setChecked(False)

    def save(self):
        passw1 = self.passw_e.text()
        if passw1 != self.passw_2_e.text():
            self.passw_l.setText("Пароли не совпадают")
            theme.set_tone(self.passw_l, "danger")
            return
        update_config_param("name", self.name_e.text().strip())
        update_config_param("email", self.email_e.text().strip())
        update_config_param("company", self.company_e.text().strip())
        set_login_stats_consent(self.consent_stats_cb.isChecked(), self.consent_device_cb.isChecked())
        # Пароль записывается последним: по нему is_user_created() считает регистрацию завершённой.
        update_config_param("password", DEFAULT_KEY, password=passw1)
        self.main_window.set_state("entry")

    @staticmethod
    def check_created():
        return is_user_created()


class Ui_entry_w(object):
    def setupUi(self, MainWindow):
        self.main_window = MainWindow

        self.centralwidget = MainWindow.centralwidget
        self.verticalLayout: QtWidgets.QVBoxLayout = MainWindow.verticalLayout
        self.verticalLayout.setSpacing(15)

        try:
            name = (get_config_param("name") or "").strip()
        except Exception:
            logging.warning("Не удалось прочитать имя пользователя", exc_info=True)
            name = ""

        if name:
            MainWindow.resize(250, 150)
            self.activ_l = QtWidgets.QLabel(parent=self.centralwidget)
            theme.set_role(self.activ_l, "title")
            self.activ_l.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.activ_l.setText(f"Добрый день, {name}")
            self.verticalLayout.addWidget(self.activ_l, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)
        else:
            MainWindow.resize(250, 125)

        self.label = QtWidgets.QLabel(parent=self.centralwidget)
        self.label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.label.setText("Для входа в приложение введите ваш пароль:")
        self.verticalLayout.addWidget(self.label, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        self.verticalLayout.addItem(get_v_spacer())
        w, lo = create_w_lo(self.centralwidget, self.verticalLayout)

        self.passw_e = CustomEntry(w, padding=False)
        self.passw_e.setMinimumSize(250, 32)
        self.passw_e.setMaximumWidth(250)
        self.passw_e.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        lo.addWidget(self.passw_e)

        self.verticalLayout.addItem(get_v_spacer())
        activate_btn = QtWidgets.QPushButton("Войти", parent=self.centralwidget)
        theme.set_variant(activate_btn, "primary")
        activate_btn.clicked.connect(lambda: self.enter())
        activate_btn.setShortcut("Return")
        self.verticalLayout.addWidget(activate_btn)
        MainWindow.setWindowTitle("ЛКМщик - Вход в приложение")

    def enter(self):
        password = self.passw_e.text()
        try:
            get_config_param("password", password=password)
        except ValueError:
            self.label.setText("Неверный пароль")
            theme.set_tone(self.label, "danger")
            logging.info("Неверный пароль")
            return
        except Exception:
            logging.error("Не удалось проверить пароль", exc_info=True)
            self.label.setText("Не удалось проверить пароль")
            theme.set_tone(self.label, "danger")
            return

        Secrets.password = password
        # Статистика — только с согласия, в фоне; вход не ждёт сеть.
        try:
            send_login_stats_in_background()
        except Exception:
            logging.warning("Не удалось запустить отправку статистики", exc_info=True)
        self.main_window.set_state("main")
