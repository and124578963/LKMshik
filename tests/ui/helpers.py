"""Обобщённые действия с окнами: найти/нажать кнопки, навести мышь, перетащить, проверить размер.

Всё ищется по публичным типам Qt (``QAbstractButton``, ``QAbstractItemView``, ``QTabWidget``…),
а не по именам атрибутов окон — внутренности окон меняются при рефакторинге.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Callable, Iterable, List, Optional

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest


SCREEN = (1280, 720)      # экран offscreen: FHD при масштабе 150 % — самый тесный профиль
MAX_MIN_SIZE = (1280, 640)  # U-01: окно должно помещаться в 1280×640

DESTRUCTIVE_WORDS = ("удал", "списать", "очистить корзину")


# ------------------------------------------------------------------ цикл событий

def process_events(rounds: int = 3):
    from PySide6 import QtCore, QtWidgets
    app = QtWidgets.QApplication.instance()
    for _ in range(rounds):
        app.processEvents()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
    app.processEvents()


def close_all_windows():
    """Закрыть все окна (несохранённое — «Не сохранять» через ответчик) и удалить их."""
    import shiboken6
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance()
    if app is None:
        return
    for w in list(app.topLevelWidgets()):
        if not shiboken6.isValid(w):
            continue
        try:
            if type(w).__name__ == "MainWindow":
                w.hide()  # closeEvent главного окна делает бэкап и завершает приложение
            elif w.isVisible():
                w.close()
            w.hide()
            w.deleteLater()
        except RuntimeError:
            pass
    process_events()


# ------------------------------------------------------------------ окна

def top_levels() -> List[QtWidgets.QWidget]:
    """Видимые окна верхнего уровня (без меню, подсказок, строки меню macOS)."""
    result = []
    for w in QtWidgets.QApplication.topLevelWidgets():
        if not shiboken6.isValid(w) or not w.isVisible():
            continue
        if isinstance(w, (QtWidgets.QMenu, QtWidgets.QMenuBar)):
            continue
        if w.windowType() in (Qt.WindowType.Popup, Qt.WindowType.ToolTip, Qt.WindowType.SplashScreen):
            continue
        if type(w).__name__ in ("Toast",) or w.inherits("QCompleter"):
            continue
        result.append(w)
    return result


def new_windows(before: Iterable[QtWidgets.QWidget]) -> List[QtWidgets.QWidget]:
    known = {id(w) for w in before}
    return [w for w in top_levels() if id(w) not in known]


def show(window: QtWidgets.QWidget) -> QtWidgets.QWidget:
    window.show()
    process_events()
    return window


# ------------------------------------------------------------------ кнопки

def is_destructive(button: QtWidgets.QAbstractButton) -> bool:
    variant = str(button.property("variant") or "")
    if variant.startswith("danger"):
        return True
    text = " ".join((button.text(), button.toolTip(), button.accessibleName(), button.objectName())).lower()
    if any(word in text for word in DESTRUCTIVE_WORDS):
        return True
    return button.objectName().lower() in ("del", "delete", "del_proj", "del_rec")


def has_menu(button: QtWidgets.QAbstractButton) -> bool:
    menu = getattr(button, "menu", None)
    return callable(menu) and menu() is not None


def visible_buttons(window: QtWidgets.QWidget) -> List[QtWidgets.QAbstractButton]:
    return [b for b in window.findChildren(QtWidgets.QAbstractButton)
            if shiboken6.isValid(b) and b.isVisibleTo(window) and b.isEnabled()
            and not isinstance(b, QtWidgets.QTabBar)]


def button_label(button: QtWidgets.QAbstractButton) -> str:
    """Текст, подсказка и доступное имя кнопки и её родителя (иконки-кнопки подписаны у контейнера)."""
    parts = [button.text(), button.toolTip(), button.accessibleName()]
    parent = button.parentWidget()
    if parent is not None and not button.text().strip():
        parts += [parent.toolTip(), parent.accessibleName()]
    return " ".join(p for p in parts if p).strip()


def find_buttons(window: QtWidgets.QWidget, *words: str) -> List[QtWidgets.QAbstractButton]:
    """Видимые доступные кнопки, в подписи которых есть все ``words`` (без учёта регистра)."""
    words = [w.lower() for w in words]
    return [b for b in visible_buttons(window) if all(w in button_label(b).lower() for w in words)]


def click_and_collect(button: QtWidgets.QAbstractButton) -> List[QtWidgets.QWidget]:
    """Нажать кнопку и вернуть окна, которые после этого открылись."""
    before = top_levels()
    button.click()
    process_events()
    return new_windows(before)


@dataclass
class ClickReport:
    clicked: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    opened: List[QtWidgets.QWidget] = field(default_factory=list)


def describe(button: QtWidgets.QAbstractButton) -> str:
    label = button.text().strip() or button.toolTip() or button.accessibleName() or button.objectName()
    return f"{type(button).__name__}({label!r})"


def _page_switchers(window: QtWidgets.QWidget):
    """Переключатели страниц окна: QTabWidget и пары «список слева + QStackedWidget» (сайдбар настроек).

    Возвращает список (count, set_index, current_index).
    """
    result = []
    for tab in window.findChildren(QtWidgets.QTabWidget):
        if tab.isVisibleTo(window):
            result.append((tab, tab.count, tab.setCurrentIndex, tab.currentIndex))
    lists = [v for v in window.findChildren(QtWidgets.QListWidget) if v.isVisibleTo(window)]
    for stack in window.findChildren(QtWidgets.QStackedWidget):
        if not stack.isVisibleTo(window) or isinstance(stack.parentWidget(), QtWidgets.QTabWidget):
            continue
        for view in lists:
            if view.count() == stack.count() > 1:
                result.append((view, view.count, view.setCurrentRow, view.currentRow))
                break
    return result


def tab_pages(window: QtWidgets.QWidget):
    """Перебрать страницы окна (вкладки и разделы сайдбара); yield после каждой смены страницы."""
    switchers = _page_switchers(window)
    yield None
    for owner, count, set_index, current_index in switchers:
        if not shiboken6.isValid(owner):
            continue
        current = current_index()
        for i in range(count()):
            if not shiboken6.isValid(owner):
                break
            set_index(i)
            process_events(1)
            yield owner
        if shiboken6.isValid(owner):
            set_index(current)


def find_actions(window: QtWidgets.QWidget, *words: str) -> List[QtGui.QAction]:
    """Действия меню окна (кнопок «…», контекстных), в тексте которых есть все ``words``."""
    words = [w.lower() for w in words]
    result = []
    for menu in window.findChildren(QtWidgets.QMenu):
        for action in menu.actions():
            text = action.text().replace("&", "").lower()
            if not action.isSeparator() and all(w in text for w in words):
                result.append(action)
    return result


def trigger_menu(menu: QtWidgets.QMenu, report: ClickReport, skip: Callable[[QtGui.QAction], bool]):
    for action in menu.actions():
        if action.isSeparator() or not action.isEnabled():
            continue
        if action.menu() is not None:
            trigger_menu(action.menu(), report, skip)
            continue
        name = action.text().replace("&", "")
        if skip(action) or any(w in name.lower() for w in DESTRUCTIVE_WORDS):
            report.skipped.append(f"action {name!r}")
            continue
        action.trigger()
        process_events(1)
        report.clicked.append(f"action {name!r}")


def _button_key(button: QtWidgets.QAbstractButton, window: QtWidgets.QWidget):
    """Ключ кнопки, устойчивый к пересборке экрана: та же кнопка на том же месте — тот же ключ."""
    pos = button.mapTo(window, QPoint(0, 0))
    return type(button).__name__, button_label(button), button.objectName(), pos.x(), pos.y()


def click_all(window: QtWidgets.QWidget, skip: Callable[[QtWidgets.QAbstractButton], bool] = lambda b: False,
              max_clicks: int = 400) -> ClickReport:
    """Нажать все видимые доступные кнопки окна (на всех вкладках), кроме разрушительных.

    Кнопки с меню не нажимаются (``QPushButton`` с меню открывает модальный ``QMenu.exec`` из C++) —
    вместо этого вызываются действия меню. Если нажатие пересобрало экран (кнопки удалены), список
    кнопок собирается заново, уже нажатые (тот же тип, подпись и место) пропускаются.
    Окна, открывшиеся по ходу, — в ``report.opened``.
    """
    report = ClickReport()
    before = top_levels()
    seen = set()
    for _tab in tab_pages(window):
        rescan = True
        while rescan and len(report.clicked) < max_clicks:
            rescan = False
            if not shiboken6.isValid(window) or not window.isVisible():
                break
            for button in visible_buttons(window):
                if not shiboken6.isValid(button) or not button.isVisibleTo(window) or not button.isEnabled():
                    continue
                key = _button_key(button, window)
                if key in seen:
                    continue
                seen.add(key)
                if is_destructive(button) or skip(button):
                    report.skipped.append(describe(button))
                    continue
                if has_menu(button):
                    trigger_menu(button.menu(), report, lambda a: False)
                    continue
                label = describe(button)
                button.click()
                process_events(1)
                report.clicked.append(label)
                if not shiboken6.isValid(button):  # экран пересобран — собрать кнопки заново
                    rescan = True
                    break
    report.opened = new_windows(before)
    return report


# ------------------------------------------------------------------ мышь

def _mouse(widget, kind, pos: QPoint, button, buttons):
    QtWidgets.QApplication.sendEvent(widget, QtGui.QMouseEvent(
        kind, QPointF(pos), QPointF(widget.mapToGlobal(pos)), button, buttons, Qt.KeyboardModifier.NoModifier))


def double_click(widget: QtWidgets.QWidget, pos: QPoint):
    """Двойной щелчок левой кнопкой (press, release, dblclick, release — как от ОС)."""
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    E = QtCore.QEvent.Type
    _mouse(widget, E.MouseButtonPress, pos, left, left)
    _mouse(widget, E.MouseButtonRelease, pos, left, none)
    _mouse(widget, E.MouseButtonDblClick, pos, left, left)
    _mouse(widget, E.MouseButtonRelease, pos, left, none)
    process_events(1)


def row_count(view: QtWidgets.QAbstractItemView) -> int:
    model = view.model()
    return 0 if model is None else model.rowCount(QtCore.QModelIndex())


def filled_rows(view: QtWidgets.QAbstractItemView) -> int:
    """Строки, в которых есть хоть один непустой текст (пустая строка-заглушка не считается)."""
    model = view.model()
    if model is None:
        return 0
    root = QtCore.QModelIndex()
    return sum(1 for r in range(model.rowCount(root))
               if any(str(model.index(r, c).data() or "").strip() for c in range(model.columnCount(root))))


# ------------------------------------------------------------------ наведение мыши

def hover_all(window: QtWidgets.QWidget) -> int:
    """Навести и увести мышь с каждого видимого виджета окна (Enter/HoverMove/Leave)."""
    count = 0
    for w in [window] + window.findChildren(QtWidgets.QWidget):
        if not shiboken6.isValid(w) or not w.isVisibleTo(window):
            continue
        local = QPointF(min(2, max(0, w.width() - 1)), min(2, max(0, w.height() - 1)))
        glob = QPointF(w.mapToGlobal(local.toPoint()))
        QtWidgets.QApplication.sendEvent(w, QtGui.QEnterEvent(local, local, glob))
        if w.testAttribute(Qt.WidgetAttribute.WA_Hover):
            QtWidgets.QApplication.sendEvent(
                w, QtGui.QHoverEvent(QtCore.QEvent.Type.HoverMove, local, glob, local))
        QtWidgets.QApplication.sendEvent(w, QtCore.QEvent(QtCore.QEvent.Type.Leave))
        count += 1
    # и настоящий проход курсором по окну
    for y in range(5, max(6, window.height()), max(20, window.height() // 12)):
        QTest.mouseMove(window, QPoint(window.width() // 2, y))
    process_events(1)
    return count


# ------------------------------------------------------------------ drag & drop

class _Drop(QtGui.QDropEvent):
    """QDropEvent с источником (у настоящего его выдаёт менеджер перетаскивания Qt)."""

    def __init__(self, pos: QPointF, mime: QtCore.QMimeData, source):
        super().__init__(pos, Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, mime,
                         Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        self._source = source

    def source(self):
        return self._source


class _DragMove(QtGui.QDragMoveEvent):
    def __init__(self, pos: QPoint, mime: QtCore.QMimeData, source,
                 kind=QtCore.QEvent.Type.DragMove):
        super().__init__(pos, Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, mime,
                         Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, kind)
        self._source = source

    def source(self):
        return self._source


class _DragEnter(QtGui.QDragEnterEvent):
    def __init__(self, pos: QPoint, mime: QtCore.QMimeData, source):
        super().__init__(pos, Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, mime,
                         Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        self._source = source

    def source(self):
        return self._source


def drag_item(source: QtWidgets.QWidget, target: QtWidgets.QWidget, recorder) -> bool:
    """Перетащить виджет-элемент ``source`` (карточку) на ``target``: мышь на источнике, Drop — на цели.

    Возвращает False, если перетаскивание не началось (``QDrag.exec`` не вызван).
    """
    start = source.rect().center()
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    E = QtCore.QEvent.Type
    _mouse(source, E.MouseButtonPress, start, left, left)
    drags_before = len(recorder.drags)
    distance = QtWidgets.QApplication.startDragDistance() + 4
    for step in (distance // 2, distance, distance * 2):
        _mouse(source, E.MouseMove, start + QPoint(step, step), none, left)
        if len(recorder.drags) > drags_before:
            break
    if len(recorder.drags) == drags_before:
        _mouse(source, E.MouseButtonRelease, start, left, none)
        return False
    drag = recorder.drags[-1]
    mime, src = drag.mimeData(), drag.source()
    pos = target.rect().center()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        enter, move = _DragEnter(pos, mime, src), _DragMove(pos, mime, src)
    QtWidgets.QApplication.sendEvent(target, enter)
    QtWidgets.QApplication.sendEvent(target, move)
    QtWidgets.QApplication.sendEvent(target, _Drop(QPointF(pos), mime, src))
    if shiboken6.isValid(source):
        _mouse(source, E.MouseButtonRelease, start, left, none)
    process_events()
    return True


def view_rows(view: QtWidgets.QAbstractItemView) -> List[str]:
    """Подписи строк представления: текст, а если его нет (виджет в строке) — доступный текст или UserRole."""
    model = view.model()
    rows = []
    for r in range(model.rowCount(QtCore.QModelIndex())):
        index = model.index(r, 0)
        text = index.data(Qt.ItemDataRole.DisplayRole) or index.data(Qt.ItemDataRole.UserRole) \
            or index.data(Qt.ItemDataRole.AccessibleTextRole) or ""
        rows.append(str(text))
    return rows


def click_row(view: QtWidgets.QAbstractItemView, row: int):
    index = view.model().index(row, 0)
    view.scrollTo(index)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     view.visualRect(index).center())
    process_events()


def overrides(widget: QtWidgets.QWidget, method: str) -> bool:
    """Переопределяет ли Python-класс виджета обработчик Qt ``method``."""
    for cls in type(widget).__mro__:
        if method in vars(cls):
            return not cls.__module__.startswith("PySide6")
    return False


def drag_containers(window: QtWidgets.QWidget) -> List[QtWidgets.QWidget]:
    """Виджеты окна со своим перетаскиванием (переопределены mouseMove и drop) и ≥ 2 видимыми детьми."""
    result = []
    for w in window.findChildren(QtWidgets.QWidget):
        if overrides(w, "dropEvent") and overrides(w, "mouseMoveEvent") and w.layout() is not None:
            if len(child_rows(w)) >= 2:
                result.append(w)
    return result


def child_rows(container: QtWidgets.QWidget) -> List[QtWidgets.QWidget]:
    """Видимые непосредственные дочерние виджеты контейнера в порядке на экране."""
    rows = [c for c in container.findChildren(QtWidgets.QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
            if c.isVisibleTo(container)]
    rows.sort(key=lambda c: (c.y(), c.x()))
    return rows


def drag_row(container: QtWidgets.QWidget, src: int = 0, dst: int = 1, recorder=None) -> Optional[list]:
    """Перетащить мышью строку ``src`` контейнера на место строки ``dst``.

    Нажатие и движение — настоящими событиями мыши; ``QDrag.exec`` заглушен и запоминает объект
    перетаскивания, после чего Enter/Move/Drop отправляются в контейнер с его mime-данными и источником.
    Возвращает порядок строк после перетаскивания (или None, если перетаскивание не началось).
    """
    container.layout().activate()
    process_events(1)
    rows = child_rows(container)
    start = rows[src].geometry().center()
    target = rows[dst].geometry().center()
    QtWidgets.QApplication.sendEvent(container, QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonPress, QPointF(start), QPointF(container.mapToGlobal(start)),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    moved = start + QPoint(0, 8)
    drags_before = len(recorder.drags) if recorder is not None else 0
    QtWidgets.QApplication.sendEvent(container, QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseMove, QPointF(moved), QPointF(container.mapToGlobal(moved)),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    if recorder is None or len(recorder.drags) == drags_before:
        return None
    drag = recorder.drags[-1]
    mime, source = drag.mimeData(), drag.source()
    with warnings.catch_warnings():  # конструкторы с QPoint помечены устаревшими, других в PySide6 нет
        warnings.simplefilter("ignore", DeprecationWarning)
        enter, move = _DragEnter(target, mime, source), _DragMove(target, mime, source)
    QtWidgets.QApplication.sendEvent(container, enter)
    QtWidgets.QApplication.sendEvent(container, move)
    QtWidgets.QApplication.sendEvent(container, _Drop(QPointF(target), mime, source))
    QtWidgets.QApplication.sendEvent(container, QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease, QPointF(target), QPointF(container.mapToGlobal(target)),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    container.layout().activate()
    process_events(1)
    return child_rows(container)


# ------------------------------------------------------------------ размеры

def size_problems(window: QtWidgets.QWidget) -> List[str]:
    """Нарушения U-01: минимальный размер > 1280×640, окно не на экране."""
    problems = []
    process_events(1)
    minimum = window.minimumSize()
    layout = window.layout()
    if layout is not None:
        minimum = minimum.expandedTo(layout.totalMinimumSize())
    if minimum.width() > MAX_MIN_SIZE[0] or minimum.height() > MAX_MIN_SIZE[1]:
        problems.append(f"минимальный размер {minimum.width()}×{minimum.height()} > "
                        f"{MAX_MIN_SIZE[0]}×{MAX_MIN_SIZE[1]}")
    screen = (window.screen() or QtWidgets.QApplication.primaryScreen()).availableGeometry()
    geometry = window.frameGeometry()
    if not window.isMaximized() and not screen.contains(geometry):
        problems.append(f"окно {geometry.x()},{geometry.y()} {geometry.width()}×{geometry.height()} "
                        f"выходит за экран {screen.width()}×{screen.height()}")
    return problems
