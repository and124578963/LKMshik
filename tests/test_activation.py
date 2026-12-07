"""Регистрация/вход: согласие на статистику, HTTPS, тайм-ауты, работа без сети. Сеть замокана."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6 import QtWidgets

import activation
from common import paths
from common.secrets import Secrets
from common.settings import get_config_param, get_param


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    return tmp_path / "data"


class FakeResponse:
    def __init__(self, text="", status=200):
        self.text = text
        self.status = status

    def raise_for_status(self):
        if self.status >= 400:
            raise OSError(self.status)


class FakeHttp:
    """Заменитель requests: записывает вызовы; по умолчанию сеть недоступна."""

    def __init__(self, handler=None):
        self.calls = []
        self.handler = handler

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        if self.handler is None:
            raise OSError("нет сети")
        return self.handler(url, params)


@pytest.fixture
def no_network(monkeypatch):
    http = FakeHttp()
    monkeypatch.setattr(activation, "requests", http)
    return http


class FakeMainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.centralwidget = QtWidgets.QWidget(self)
        self.setCentralWidget(self.centralwidget)
        self.verticalLayout = QtWidgets.QVBoxLayout(self.centralwidget)
        self.states = []

    def set_state(self, state):
        self.states.append(state)


def register(qapp, name="Иван", password="1", stats=False, device=False):
    win = FakeMainWindow()
    ui = activation.Ui_register_w()
    ui.setupUi(win)
    ui.name_e.setText(name)
    ui.email_e.setText("ivan@example.com")
    ui.company_e.setText("ООО Краски")
    ui.passw_e.setText(password)
    ui.passw_2_e.setText(password)
    ui.consent_stats_cb.setChecked(stats)
    ui.consent_device_cb.setChecked(device)
    ui.save()
    return win, ui


def test_privacy_text_matches_behaviour():
    text = activation.PRIVACY_TEXT
    assert "никуда не передается" not in text and "храниться" not in text
    assert "только если вы отметите" in text
    assert "HTTPS" in activation.CONSENT_STATS_TEXT
    assert "MAC" in activation.CONSENT_DEVICE_TEXT
    assert activation.API_URL.startswith("https://")


def test_register_defaults_and_password_mismatch(qapp, data_dir, no_network):
    win = FakeMainWindow()
    ui = activation.Ui_register_w()
    ui.setupUi(win)
    assert not ui.consent_stats_cb.isChecked()
    assert not ui.consent_device_cb.isChecked() and not ui.consent_device_cb.isEnabled()
    ui.consent_stats_cb.setChecked(True)
    assert ui.consent_device_cb.isEnabled()
    ui.consent_device_cb.setChecked(True)
    ui.consent_stats_cb.setChecked(False)
    assert not ui.consent_device_cb.isChecked()

    ui.name_e.setText("Иван")
    ui.passw_e.setText("a")
    ui.passw_2_e.setText("b")
    ui.save()
    assert ui.passw_l.text() == "Пароли не совпадают"
    assert win.states == []
    assert get_config_param("name") is None  # ничего не записано при ошибке
    assert not activation.Ui_register_w.check_created()


def test_register_and_login_offline_without_consent(qapp, data_dir, no_network):
    win, _ = register(qapp)
    assert win.states == ["entry"]
    assert get_param(activation.CONSENT_STATS_PARAM) is False
    assert activation.Ui_register_w.check_created()

    win = FakeMainWindow()
    ui = activation.Ui_entry_w()
    ui.setupUi(win)
    ui.passw_e.setText("неверный")
    ui.enter()
    assert ui.label.text() == "Неверный пароль" and win.states == []

    ui.passw_e.setText("1")
    ui.enter()
    assert win.states == ["main"]
    assert Secrets.password == "1"
    assert no_network.calls == []  # без согласия — ни одного запроса


def test_entry_without_name(qapp, data_dir, no_network):
    # Пароль есть, имени нет (старый/повреждённый конфиг) — окно входа не падает
    from common.settings import update_config_param
    update_config_param("password", "Hello, Интерлакокраска!", password="")
    win = FakeMainWindow()
    ui = activation.Ui_entry_w()
    ui.setupUi(win)
    ui.enter()
    assert win.states == ["main"]


@pytest.mark.parametrize("device", [False, True])
def test_login_stats_with_consent(qapp, data_dir, monkeypatch, device):
    http = FakeHttp(lambda url, params: FakeResponse("ok"))
    monkeypatch.setattr(activation, "requests", http)
    register(qapp, stats=True, device=device)
    thread = activation.send_login_stats_in_background()
    thread.join(5)
    assert len(http.calls) == 1
    url, params, timeout = http.calls[0]
    assert url == activation.API_URL and url.startswith("https://")
    assert timeout
    assert params["name"] == "Иван" and params["email"] == "ivan@example.com"
    assert ("mac" in params) is device and ("windows_name" in params) is device


def test_login_stats_failure_is_silent(data_dir):
    http = FakeHttp()
    assert activation.send_login_stats({"f": "logging"}, http=http) is False
    assert http.calls[0][0].startswith("https://")


def test_consent_setter_and_details_text(data_dir, monkeypatch):
    activation.set_login_stats_consent(False, True)
    assert activation.login_stats_consent() == (False, False)
    activation.set_login_stats_consent(True, True)
    assert activation.login_stats_consent() == (True, True)
    # текст «что отправляется» совпадает с тем, что собирает collect_login_stats
    monkeypatch.setattr(activation, "get_config_param", lambda name: "x")
    data = activation.collect_login_stats(include_device=True)
    assert set(data) == {"f", "name", "company", "email", "mac", "windows_name"}
    details = activation.STATS_DETAILS_TEXT
    for word in ("имя", "e-mail", "компания", "MAC-адрес", "имя пользователя ОС", activation.API_URL):
        assert word in details
    assert not hasattr(activation, "Ui_activation_w")


def test_run_in_background_delivers_to_ui_thread(qapp):
    from PySide6 import QtCore
    results = []
    loop = QtCore.QEventLoop()

    def done(value):
        results.append((value, QtCore.QThread.currentThread() == qapp.thread()))
        loop.quit()

    signals = activation.run_in_background(lambda: 42, done, lambda e: loop.quit())
    QtCore.QTimer.singleShot(5000, loop.quit)
    loop.exec()
    assert results == [(42, True)]
    del signals
