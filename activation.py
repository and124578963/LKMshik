"""Регистрация, вход и (отключённая) активация.

Сеть (U-09, U-30):

* все запросы — с тайм-аутом и не в UI-потоке; приложение полностью работает без сети;
* статистика входа отправляется **только с согласия** пользователя (галочка при регистрации,
  по умолчанию выключена) и только по HTTPS; MAC-адрес и имя пользователя ОС — только при
  отдельном согласии (вторая галочка, тоже выключена по умолчанию);
* лицензия (активация) запрашивается сначала по HTTPS; HTTP — запасной вариант
  (``ALLOW_HTTP_FALLBACK_FOR_LICENSE``), т.к. поддержку HTTPS сервером не удалось проверить
  офлайн; передаётся только код активации.

Согласия хранятся через ``common.settings.get_param/set_param``
(``CONSENT_STATS_PARAM``, ``CONSENT_DEVICE_PARAM``).
"""
import datetime
import logging
import os
import threading
import webbrowser

import requests
from PySide6 import QtCore, QtGui, QtWidgets

from common.secrets import DEFAULT_KEY, Secrets
from common.settings import (get_config_param, get_param, is_user_created, set_param,
                             update_config_param)
from common.ui_elements import CustomEntry, create_w_lo, generate_font, get_v_spacer
from newReactives import DarkBtn_Ui

SITE_URL = "https://лкмщик.рф/"
API_HOST = "лкмщик.рф"
API_PATH = "/api_path"
API_URL = f"https://{API_HOST}{API_PATH}"
API_URL_HTTP = f"http://{API_HOST}{API_PATH}"
ALLOW_HTTP_FALLBACK_FOR_LICENSE = True
TIME_URL = "https://just-the-time.appspot.com/"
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


def request_license(key: str, http=None) -> str:
    """Дата окончания лицензии 'ГГГГ-ММ-ДД' от сервера; исключение при ошибке."""
    http = http or requests
    urls = [API_URL] + ([API_URL_HTTP] if ALLOW_HTTP_FALLBACK_FOR_LICENSE else [])
    last_error = None
    for url in urls:
        try:
            response = http.get(url, params={"f": "license", "l_key": key}, timeout=NETWORK_TIMEOUT)
            response.raise_for_status()
            date = response.text.strip().replace("\"", "")
            datetime.datetime.strptime(date, "%Y-%m-%d")
            if url.startswith("http://"):
                logging.warning("Лицензия получена по HTTP (без шифрования)")
            return date
        except Exception as e:
            last_error = e
    raise ConnectionError(f"Не удалось проверить код активации: {last_error}")


def fetch_today(http=None) -> datetime.date:
    """Текущая дата по серверу времени (защита от перевода часов); при ошибке — локальная."""
    http = http or requests
    try:
        response = http.get(TIME_URL, timeout=NETWORK_TIMEOUT)
        response.raise_for_status()
        return datetime.datetime.strptime(response.text.strip(), "%Y-%m-%d %H:%M:%S").date()
    except Exception:
        return datetime.date.today()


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

class Ui_activation_w(object):
    """Окно активации. Сейчас отключено в main.py (set_state("activation") закомментирован)."""

    def setupUi(self, MainWindow):
        self.main_window = MainWindow
        self._job = None
        MainWindow.resize(400, 200)
        if self.check_activated():
            self.main_window.set_state("register")
            return
        self.centralwidget = MainWindow.centralwidget
        self.verticalLayout = MainWindow.verticalLayout

        self.activ_l = QtWidgets.QLabel(parent=self.centralwidget)
        self.activ_l.setFont(generate_font(16))
        self.activ_l.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.activ_l.setText("Введите код активации")
        self.verticalLayout.addWidget(self.activ_l, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)
        label = QtWidgets.QLabel(parent=self.centralwidget)
        label.setFont(generate_font(10))
        label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        label.setText(f"Подробнее на {SITE_URL.rstrip('/')}")
        label.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        label.mousePressEvent = lambda event: webbrowser.open_new(SITE_URL)
        self.verticalLayout.addWidget(label, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        self.verticalLayout.addItem(get_v_spacer())
        w, lo = create_w_lo(self.centralwidget, self.verticalLayout)
        code_l = QtWidgets.QLabel(parent=w)
        code_l.setText("Код активации:")
        lo.addWidget(code_l)
        self.code_e = CustomEntry(w, padding=False)
        self.code_e.setFixedWidth(300)
        lo.addWidget(self.code_e)

        self.verticalLayout.addItem(get_v_spacer())
        self.activate_btn = DarkBtn_Ui(self.centralwidget, name="edit_proj")
        self.activate_btn.setText("   Активировать")
        self.activate_btn.clicked.connect(lambda: self.activate())
        self.verticalLayout.addWidget(self.activate_btn)

        MainWindow.setWindowTitle("ЛКМщик - Активация")

    def activate(self):
        key = self.code_e.text().strip()
        if not key:
            self.activ_l.setText("Введите код активации")
            return
        self.activate_btn.setEnabled(False)
        self.activ_l.setText("Проверка кода…")
        self._job = run_in_background(lambda: (request_license(key), fetch_today()),
                                      self._on_activated, self._on_activation_failed,
                                      parent=self.centralwidget)

    def _on_activated(self, result):
        end_date, today = result
        update_config_param("end_date", end_date)
        if self.check_activated(today=today):
            self.main_window.set_state("register")
        else:
            self._on_activation_failed(None)

    def _on_activation_failed(self, error):
        if error is not None:
            logging.info("Активация не удалась: %s", error)
        self.activ_l.setText("Не получилось активировать")
        self.activate_btn.setEnabled(True)

    def check_activated(self, today=None) -> bool:
        """Лицензия действует. Без сети: сравнение с локальной датой (запрос времени —
        только в фоне при активации, чтобы не блокировать интерфейс)."""
        date = get_config_param("end_date")
        if not date:
            return False
        try:
            end_date = datetime.datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError:
            return False
        return end_date > (today or datetime.date.today())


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
        self.activ_l.setFont(generate_font(14))
        self.activ_l.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.activ_l.setText("Информация о пользователе:")
        self.activ_l.setStyleSheet("margin:15 0 3 0;")
        self.verticalLayout.addWidget(self.activ_l, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        describe = QtWidgets.QLabel(parent=self.centralwidget)
        describe.setFont(generate_font(10))
        describe.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        describe.setText(PRIVACY_TEXT)
        describe.setStyleSheet("margin:0 0 7 0;")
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
        self.passw_l.setFont(generate_font(10))
        self.passw_l.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.passw_l.setText("Придумайте пароль для входа в приложение:")
        self.passw_l.setStyleSheet("margin:15 0 7 0;")
        self.verticalLayout.addWidget(self.passw_l, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        self.passw_e = self._add_row("Пароль:", "Может быть пустым", password=True)
        self.passw_2_e = self._add_row("Повторите пароль:", "Может быть пустым", password=True)

        self.verticalLayout.addItem(get_v_spacer())
        activate_btn = DarkBtn_Ui(self.centralwidget, name="edit_proj")
        activate_btn.setText("   Создать пользователя")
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
            self.passw_l.setText("Пароли не совпадают!")
            return
        update_config_param("name", self.name_e.text().strip())
        update_config_param("email", self.email_e.text().strip())
        update_config_param("company", self.company_e.text().strip())
        stats = self.consent_stats_cb.isChecked()
        set_param(CONSENT_STATS_PARAM, stats)
        set_param(CONSENT_DEVICE_PARAM, stats and self.consent_device_cb.isChecked())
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
            self.activ_l.setFont(generate_font(16))
            self.activ_l.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.activ_l.setStyleSheet("margin:5 0 5 0;")
            self.activ_l.setText(f"Добрый день, {name}")
            self.verticalLayout.addWidget(self.activ_l, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)
        else:
            MainWindow.resize(250, 125)

        self.label = QtWidgets.QLabel(parent=self.centralwidget)
        self.label.setFont(generate_font(10))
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
        activate_btn = DarkBtn_Ui(self.centralwidget, name="edit_proj")
        activate_btn.setText("   Войти")
        activate_btn.clicked.connect(lambda: self.enter())
        activate_btn.setShortcut("Return")
        self.verticalLayout.addWidget(activate_btn)
        MainWindow.setWindowTitle("ЛКМщик - Вход в приложение")

    def enter(self):
        password = self.passw_e.text()
        try:
            get_config_param("password", password=password)
        except ValueError:
            self.label.setText("Введен неверный пароль")
            logging.info("Неверный пароль")
            return
        except Exception:
            logging.error("Не удалось проверить пароль", exc_info=True)
            self.label.setText("Не удалось проверить пароль")
            return

        Secrets.password = password
        # Статистика — только с согласия, в фоне; вход не ждёт сеть.
        try:
            send_login_stats_in_background()
        except Exception:
            logging.warning("Не удалось запустить отправку статистики", exc_info=True)
        self.main_window.set_state("main")
