"""Окружение UI-тестов (offscreen): QApplication, временная папка данных, заглушки модальных окон.

Запуск отдельно: ``pytest tests/ui -q`` (или исключить: ``pytest -m "not ui"``).

Что делает сессия:

* ``QT_QPA_PLATFORM=offscreen`` с экраном ``SCREEN`` (1280×720 — самый тесный из целевых профилей,
  FHD при масштабе 150 %) — задаётся при импорте, до создания QApplication;
* ``LKMSHIK_DATA_DIR`` — временная папка с копиями ``reactives.db`` и ``saves/`` из репозитория,
  зарегистрированный пользователь с пустым паролем;
* модальные окна ``common.dialogs`` отвечаются ``responder`` (подтверждения — «Отмена», т. е. ничего
  не удаляется; «Сохранить изменения?» — «Не сохранять»);
* ``QDialog.exec``/``QMessageBox.*``/``QFileDialog``/``QInputDialog``/``QColorDialog``/``QMenu.exec``,
  ``QDrag.exec``, ``QDesktopServices.openUrl``, ``webbrowser``, сеть (``requests``) — заглушки;
* исключения в слотах Qt (они уходят в ``sys.excepthook``) собираются и валят тест.
"""
from __future__ import annotations

import faulthandler
import json
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

import pytest

from tests.ui.helpers import SCREEN, close_all_windows, process_events

ROOT = Path(__file__).resolve().parents[2]
TEST_TIMEOUT = 90  # с; зависший модальный цикл убивает прогон с трассировкой, а не висит вечно


def _screen_config() -> str:
    folder = Path(tempfile.mkdtemp(prefix="lkm-ui-screen-"))
    path = folder / "screen.json"
    path.write_text(json.dumps({"screens": [{
        "name": "test", "x": 0, "y": 0, "width": SCREEN[0], "height": SCREEN[1],
        "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}), encoding="utf-8")
    return str(path)


# До любого создания QApplication (другие тесты делают setdefault("offscreen"))
if os.environ.get("QT_QPA_PLATFORM", "offscreen") == "offscreen":
    os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={_screen_config()}"
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false")
os.environ.setdefault("MPLBACKEND", "Agg")


def pytest_collection_modifyitems(config, items):
    here = Path(__file__).parent
    for item in items:
        if here in Path(str(item.fspath)).parents:
            item.add_marker(pytest.mark.ui)


def pytest_configure(config):
    config.addinivalue_line("markers", "ui: UI-смоук (offscreen Qt), tests/ui")


# ------------------------------------------------------------------ ответчик и журнал окон

class Recorder:
    """Журнал модальных окон, перехваченных заглушками: (kind, text)."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.drags: list = []

    def add(self, kind: str, text: str = ""):
        self.calls.append((kind, str(text)))

    def clear(self):
        self.calls.clear()
        self.drags.clear()


RECORDER = Recorder()


def responder(kind, text, box):
    RECORDER.add(kind, text)
    return {"confirm": False, "ask_save": "discard", "ask_text": None}.get(kind)


class _PopupCloser:
    """Закрывает всплывающие меню сразу после показа (модальный QMenu.exec иначе ждёт пользователя)."""

    def __new__(cls, parent):
        from PySide6 import QtCore, QtWidgets

        class Closer(QtCore.QObject):
            def eventFilter(self, obj, event):
                if event.type() == QtCore.QEvent.Type.Show and isinstance(obj, QtWidgets.QMenu):
                    RECORDER.add("menu", " | ".join(a.text() for a in obj.actions() if a.text()))
                    QtCore.QTimer.singleShot(0, obj.close)
                return False

        return Closer(parent)


def _install_stubs(mp: pytest.MonkeyPatch, out_dir: Path):
    from PySide6 import QtCore, QtGui, QtWidgets

    def rejected(self, *a, **k):
        RECORDER.add("exec:" + type(self).__name__, getattr(self, "text", lambda: "")()
                     if isinstance(self, QtWidgets.QMessageBox) else self.windowTitle())
        return 0

    for cls in (QtWidgets.QDialog, QtWidgets.QMessageBox, QtWidgets.QInputDialog, QtWidgets.QFileDialog,
                QtWidgets.QColorDialog, QtWidgets.QProgressDialog, QtWidgets.QErrorMessage):
        mp.setattr(cls, "exec", rejected)
        if hasattr(cls, "exec_"):
            mp.setattr(cls, "exec_", rejected)

    def box(kind, ret):
        def show(*args, **kwargs):
            text = next((a for a in args[2:3] if isinstance(a, str)), "")
            RECORDER.add("QMessageBox." + kind, text)
            return ret
        return staticmethod(show)

    sb = QtWidgets.QMessageBox.StandardButton
    for kind, ret in (("about", None), ("aboutQt", None), ("information", sb.Ok), ("warning", sb.Ok),
                      ("critical", sb.Ok), ("question", sb.No)):
        mp.setattr(QtWidgets.QMessageBox, kind, box(kind, ret))

    fd = QtWidgets.QFileDialog
    mp.setattr(fd, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    mp.setattr(fd, "getOpenFileNames", staticmethod(lambda *a, **k: ([], "")))
    mp.setattr(fd, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    mp.setattr(fd, "getExistingDirectory", staticmethod(lambda *a, **k: str(out_dir)))
    mp.setattr(QtWidgets.QColorDialog, "getColor", staticmethod(lambda *a, **k: QtGui.QColor()))
    idlg = QtWidgets.QInputDialog
    mp.setattr(idlg, "getText", staticmethod(lambda *a, **k: ("", False)))
    mp.setattr(idlg, "getMultiLineText", staticmethod(lambda *a, **k: ("", False)))
    mp.setattr(idlg, "getItem", staticmethod(lambda *a, **k: ("", False)))
    mp.setattr(idlg, "getInt", staticmethod(lambda *a, **k: (0, False)))
    mp.setattr(idlg, "getDouble", staticmethod(lambda *a, **k: (0.0, False)))
    mp.setattr(QtWidgets.QMenu, "exec", lambda self, *a, **k: None)
    # У экземпляров QMenu.exec (перегрузка со статическим вариантом) подмена класса не срабатывает:
    # меню, открытые через menu.exec(pos), закрываются фильтром событий сразу после показа.
    app = QtWidgets.QApplication.instance()
    closer = _PopupCloser(app)
    app.installEventFilter(closer)
    mp.setattr(sys.modules[__name__], "_POPUP_CLOSER", closer, raising=False)

    def drag_exec(self, *a, **k):
        RECORDER.drags.append(self)
        return QtCore.Qt.DropAction.IgnoreAction

    mp.setattr(QtGui.QDrag, "exec", drag_exec)

    def open_url(url, *a):
        RECORDER.add("openUrl", url.toString() if hasattr(url, "toString") else str(url))
        return True

    mp.setattr(QtGui.QDesktopServices, "openUrl", staticmethod(open_url))
    import webbrowser
    for name in ("open", "open_new", "open_new_tab"):
        mp.setattr(webbrowser, name, lambda url, *a, **k: RECORDER.add("webbrowser", url) or True)
    # Выход из цикла событий в тестах не нужен (его нет), а отложенный Quit мешает следующим тестам
    mp.setattr(QtWidgets.QApplication, "quit", staticmethod(lambda: RECORDER.add("quit")))

    try:
        import requests
    except ImportError:  # pragma: no cover
        return

    def no_network(*a, **k):
        raise requests.exceptions.ConnectionError("сеть отключена в UI-тестах")

    mp.setattr(requests.Session, "request", no_network)


# ------------------------------------------------------------------ сессия

@pytest.fixture(scope="session")
def ui_env(tmp_path_factory):
    """QApplication + папка данных + заглушки. Возвращает словарь с путями и QApplication."""
    data = tmp_path_factory.mktemp("lkm-data")
    out = tmp_path_factory.mktemp("lkm-out")
    shutil.copy2(ROOT / "reactives.db", data / "reactives.db")
    shutil.copytree(ROOT / "saves", data / "saves")
    (data / ".seeded").write_text("1\n", encoding="utf-8")  # не переносить данные из cwd

    mp = pytest.MonkeyPatch()
    mp.setenv("LKMSHIK_DATA_DIR", str(data))
    old_cwd = os.getcwd()

    from PySide6 import QtWidgets
    from common import paths
    paths.ensure_user_data(legacy=[])
    os.chdir(data)  # как main.prepare_environment: старый код открывает 'saves/...' относительно cwd

    import main
    app = QtWidgets.QApplication.instance()
    created = app is None
    if created:
        app = main.create_application([sys.argv[0]])
    else:
        from common import theme
        theme.apply_theme(app, "light")

    from common import dialogs
    previous = dialogs.set_test_responder(responder)
    _install_stubs(mp, out)

    # Зарегистрированный пользователь с пустым паролем
    from common.secrets import DEFAULT_KEY, Secrets
    from common.settings import update_config_param
    update_config_param("name", "Тестовый пользователь")
    update_config_param("email", "")
    update_config_param("company", "")
    update_config_param("password", DEFAULT_KEY, password="")
    Secrets.password = ""

    yield {"app": app, "data": data, "out": out}

    close_all_windows()
    dialogs.set_test_responder(previous)
    mp.undo()
    os.chdir(old_cwd)


@pytest.fixture
def app(ui_env):
    return ui_env["app"]


class SlotErrors(list):
    def text(self) -> str:
        return "\n".join(self)


@pytest.fixture(autouse=True)
def slot_errors(request, ui_env):
    """Исключения из слотов/обработчиков Qt → провал теста (PySide6 отдаёт их в sys.excepthook).

    Проверка — в ``pytest_runtest_call`` (тест падает, а не «ошибка в teardown»); то, что упало
    при закрытии окон после теста, — ошибка teardown.
    """
    errors = SlotErrors()
    previous = sys.excepthook

    def hook(etype, value, tb):
        errors.append("".join(traceback.format_exception(etype, value, tb)))

    sys.excepthook = hook
    request.node._ui_slot_errors = errors
    RECORDER.clear()
    faulthandler.dump_traceback_later(TEST_TIMEOUT, exit=True)
    try:
        yield errors
        errors.clear()
        close_all_windows()
        from common import theme
        if theme.current_mode() != "light":  # кнопки окна настроек могли переключить тему
            theme.set_mode("light")
            process_events(1)
    finally:
        faulthandler.cancel_dump_traceback_later()
        sys.excepthook = previous
    if errors:
        pytest.fail(f"Исключения в слотах Qt при закрытии окон ({len(errors)}):\n{errors.text()}",
                    pytrace=False)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    result = yield
    errors = getattr(item, "_ui_slot_errors", None)
    if errors is not None:
        process_events()
        if errors:
            pytest.fail(f"Исключения в слотах Qt ({len(errors)}):\n{errors.text()}", pytrace=False)
    return result


@pytest.fixture
def main_window(ui_env):
    """Главное окно в состоянии «Мои проекты» (пользователь уже зарегистрирован, пароль пустой)."""
    import main
    window = main.MainWindow()
    window.show()
    window.set_state("main")
    process_events()
    return window


@pytest.fixture
def recorder():
    return RECORDER
