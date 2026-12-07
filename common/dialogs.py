"""Единый API сообщений и диалогов приложения (docs/design-system.md, 5.6).

Модальные окна — стандартные ``QMessageBox``/``QInputDialog`` с родителем (на macOS —
sheet, порядок кнопок — как принято в ОС, т. к. кнопки задаются ролями):

    dialogs.info(self, "Остатки реактивов изменены.")
    dialogs.error(self, "Не удалось рассчитать плотность", details=traceback.format_exc())
    if dialogs.confirm(self, f"Удалить рецептуру «{name}»?", ok_text="Удалить", destructive=True,
                       informative="Это действие нельзя отменить."):
        ...
    answer = dialogs.ask_save(self, "База")   # "save" | "discard" | "cancel"
    name = dialogs.ask_text(self, "Новая итерация", "Название:")  # str | None

Немодальные: ``toast(self, "Рецептура удалена", action_text="Отменить", action=undo)``.
Ошибки полей формы: ``set_field_error(line_edit, "Укажите плотность")`` / ``set_field_error(line_edit, None)``.

Без экрана (тесты, смоук) модальные окна отвечаются функцией ``set_test_responder``:
``responder(kind, text, box) -> ответ`` вызывается вместо ``exec()``; ``kind`` — один из
``"info" | "warning" | "error" | "confirm" | "ask_save" | "ask_text"``; ответ — то, что должна вернуть
функция (``bool`` для confirm, ``"save"/"discard"/"cancel"`` для ask_save, ``str | None`` для ask_text;
для info/warning/error игнорируется). Готовый безопасный ответчик — ``safe_responder``.
"""
from __future__ import annotations

import contextlib
from typing import Any, Callable, Optional

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

__all__ = [
    "info", "warning", "error", "confirm", "ask_save", "ask_text", "toast", "Toast",
    "set_field_error", "FieldErrors", "set_test_responder", "test_responder", "safe_responder",
    "install_translations",
]

APP_TITLE = "ЛКМщик"

Responder = Callable[[str, str, QtWidgets.QWidget], Any]
_responder: Optional[Responder] = None


# --------------------------------------------------------------------------- тестовый ответчик

def set_test_responder(responder: Optional[Responder]) -> Optional[Responder]:
    """Подменить показ модальных окон функцией ``responder(kind, text, box)``; ``None`` — отключить.

    Возвращает предыдущий ответчик (чтобы его можно было восстановить).
    """
    global _responder
    previous, _responder = _responder, responder
    return previous


@contextlib.contextmanager
def test_responder(responder: Optional[Responder]):
    """Контекстный менеджер вокруг ``set_test_responder``."""
    previous = set_test_responder(responder)
    try:
        yield
    finally:
        set_test_responder(previous)


test_responder.__test__ = False  # не собирать pytest'ом


def safe_responder(kind: str, text: str, box: QtWidgets.QWidget) -> Any:
    """Ответчик для смоук-прогонов: на всё отвечает «Отмена» (ничего не удаляет и не теряет)."""
    return {"confirm": False, "ask_save": "cancel", "ask_text": None}.get(kind)


def _run(kind: str, text: str, box: QtWidgets.QDialog, delete: bool = True,
         exec_fn: Optional[Callable[[], Any]] = None) -> Any:
    """Показать ``box`` модально или спросить тестовый ответчик.

    Возвращает ответ ответчика либо маркер ``_EXEC`` — окно было показано, результат читать из ``box``.
    ``delete`` — удалить окно после показа (в следующем цикле событий, результат ещё можно прочитать).
    """
    try:
        if _responder is not None:
            box.hide()
            return _responder(kind, text, box)
        (exec_fn or box.exec)()
        return _EXEC
    finally:
        if delete:
            box.hide()
            box.deleteLater()


_EXEC = object()  # маркер «окно действительно было показано, результат — в самом box»


# --------------------------------------------------------------------------- общая часть

_translations_installed = False


def install_translations(app: Optional[QtCore.QCoreApplication] = None) -> bool:
    """Загрузить русский перевод Qt (стандартные кнопки, «Показать подробности…», контекстные меню).

    Идемпотентно; вызывается автоматически при первом диалоге. Возвращает True, если перевод загружен.
    """
    global _translations_installed
    app = app or QtCore.QCoreApplication.instance()
    if _translations_installed or app is None:
        return _translations_installed
    translator = QtCore.QTranslator(app)
    path = QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load(QtCore.QLocale("ru_RU"), "qtbase", "_", path):
        app.installTranslator(translator)
        _translations_installed = True
    return _translations_installed


def _parent_window(parent: Optional[QtWidgets.QWidget]) -> Optional[QtWidgets.QWidget]:
    if parent is None:
        parent = QtWidgets.QApplication.activeModalWidget() or QtWidgets.QApplication.activeWindow()
        if parent is not None and not parent.isVisible():
            parent = None  # закрывающееся окно: дочернее окно было бы удалено вместе с ним
    return parent.window() if parent is not None else None


def _message_box(parent, icon: QMessageBox.Icon, title: Optional[str], text: str,
                 informative: Optional[str] = None, details: Optional[str] = None) -> QMessageBox:
    install_translations()
    window = _parent_window(parent)
    box = QMessageBox(window)
    _setup_message_box(box, icon, title, text, informative, details)
    return box


def _setup_message_box(box: QMessageBox, icon: QMessageBox.Icon, title: Optional[str], text: str,
                       informative: Optional[str] = None, details: Optional[str] = None) -> None:
    if box.parentWidget() is not None:
        box.setWindowModality(Qt.WindowModality.WindowModal)  # sheet на macOS
    box.setIcon(icon)
    # На macOS QMessageBox заголовок не показывает (так принято в ОС) — дублируем в свойство для тестов.
    box.setWindowTitle(title or APP_TITLE)
    box.setProperty("title", title or APP_TITLE)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(str(text))
    if informative:
        box.setInformativeText(str(informative))
    if details:
        box.setDetailedText(str(details))
    # Ширина 400–560 px (design-system 5.6): QMessageBox не учитывает setMinimumWidth — распорка в сетке.
    grid = box.layout()
    if isinstance(grid, QtWidgets.QGridLayout):
        grid.addItem(QtWidgets.QSpacerItem(400, 0, QtWidgets.QSizePolicy.Policy.Minimum,
                                           QtWidgets.QSizePolicy.Policy.Expanding),
                     grid.rowCount(), 0, 1, grid.columnCount())


_ROLES = {
    QMessageBox.StandardButton.Ok: QMessageBox.ButtonRole.AcceptRole,
    QMessageBox.StandardButton.Save: QMessageBox.ButtonRole.AcceptRole,
    QMessageBox.StandardButton.Discard: QMessageBox.ButtonRole.DestructiveRole,
    QMessageBox.StandardButton.Cancel: QMessageBox.ButtonRole.RejectRole,
}


def _button(box: QMessageBox, standard: QMessageBox.StandardButton, text: str) -> QtWidgets.QAbstractButton:
    """Кнопка с ролью стандартной кнопки ``standard`` и русским текстом.

    Порядок кнопок QMessageBox раскладывает по ролям (нативно для ОС). Стандартные кнопки не используются:
    Qt перезаписывает их текст при смене языка (LanguageChange), и подписи-глаголы бы терялись.
    """
    return box.addButton(text, _ROLES[standard])


def _show_message(kind: str, icon: QMessageBox.Icon, parent, text, title, informative=None, details=None):
    box = _message_box(parent, icon, title, text, informative, details)
    _button(box, QMessageBox.StandardButton.Ok, "ОК")
    _run(kind, str(text), box)


# --------------------------------------------------------------------------- модальные сообщения

def info(parent: Optional[QtWidgets.QWidget], text: str, title: Optional[str] = None,
         informative: Optional[str] = None) -> None:
    """Информационное сообщение с кнопкой «ОК». Для результатов обратимых действий лучше ``toast``."""
    _show_message("info", QMessageBox.Icon.Information, parent, text, title, informative)


def warning(parent: Optional[QtWidgets.QWidget], text: str, title: Optional[str] = None,
            informative: Optional[str] = None) -> None:
    """Предупреждение: что-то сделано не полностью, но данные не потеряны."""
    _show_message("warning", QMessageBox.Icon.Warning, parent, text, title, informative)


def error(parent: Optional[QtWidgets.QWidget], text: str, details: Optional[str] = None,
          title: Optional[str] = None, informative: Optional[str] = None) -> None:
    """Ошибка. ``details`` (например, traceback) — в сворачиваемом блоке «Показать подробности»."""
    _show_message("error", QMessageBox.Icon.Critical, parent, text, title or "Ошибка", informative, details)


def confirm(parent: Optional[QtWidgets.QWidget], text: str, ok_text: str = "ОК", destructive: bool = False,
            informative: Optional[str] = None, title: Optional[str] = None,
            cancel_text: str = "Отмена") -> bool:
    """Вопрос «действие / Отмена». True — пользователь подтвердил.

    ``text`` — вопрос («Удалить проект «Примеры»?»), ``informative`` — пояснение последствий,
    ``ok_text`` — глагол действия («Удалить»). При ``destructive=True`` кнопкой по умолчанию становится
    «Отмена» (Enter не удалит), а кнопка действия получает ``variant="danger"``. Esc — всегда «Отмена».
    """
    box = _message_box(parent, QMessageBox.Icon.Question if not destructive else QMessageBox.Icon.Warning,
                       title or "Подтверждение", text, informative)
    ok = _button(box, QMessageBox.StandardButton.Ok, ok_text)
    cancel = _button(box, QMessageBox.StandardButton.Cancel, cancel_text)
    box.setEscapeButton(cancel)
    if destructive:
        ok.setProperty("variant", "danger")
        box.setDefaultButton(cancel)
    else:
        ok.setProperty("variant", "primary")
        box.setDefaultButton(ok)
    result = _run("confirm", str(text), box)
    if result is not _EXEC:
        return bool(result)
    return box.clickedButton() is ok


def ask_save(parent: Optional[QtWidgets.QWidget], doc_name: str) -> str:
    """«Сохранить изменения в …?» → ``"save"`` | ``"discard"`` | ``"cancel"`` (Esc/закрытие окна — cancel).

    Кнопки — стандартные роли Save/Discard/Cancel, поэтому порядок нативный для macOS и Windows.
    На ``"cancel"`` вызывающий код должен сделать ``event.ignore()``.
    """
    box = _message_box(parent, QMessageBox.Icon.Warning, "Несохранённые изменения",
                       f"Сохранить изменения в «{doc_name}»?",
                       "Если не сохранить, изменения будут потеряны.")
    save = _button(box, QMessageBox.StandardButton.Save, "Сохранить")
    discard = _button(box, QMessageBox.StandardButton.Discard, "Не сохранять")
    cancel = _button(box, QMessageBox.StandardButton.Cancel, "Отмена")
    save.setProperty("variant", "primary")
    box.setDefaultButton(save)
    box.setEscapeButton(cancel)
    result = _run("ask_save", box.text(), box)
    if result is not _EXEC:
        if result not in ("save", "discard", "cancel"):
            raise ValueError(f"ask_save: недопустимый ответ {result!r}")
        return result
    clicked = box.clickedButton()
    if clicked is save:
        return "save"
    if clicked is discard:
        return "discard"
    return "cancel"


def ask_text(parent: Optional[QtWidgets.QWidget], title: str, label: str, text: str = "",
             ok_text: str = "ОК") -> Optional[str]:
    """Однострочный ввод. Возвращает введённую строку (без пробелов по краям) или ``None`` при отмене."""
    install_translations()
    dialog = QtWidgets.QInputDialog(_parent_window(parent))
    if dialog.parentWidget() is not None:
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setWindowTitle(title or APP_TITLE)
    dialog.setLabelText(label)
    dialog.setTextValue(text)
    dialog.setOkButtonText(ok_text)
    dialog.setCancelButtonText("Отмена")
    line_edit = dialog.findChild(QtWidgets.QLineEdit)  # у QInputDialog фиксированный размер по содержимому
    if line_edit is not None:
        line_edit.setMinimumWidth(360)
    result = _run("ask_text", label, dialog)
    if result is not _EXEC:
        return None if result is None else str(result).strip()
    if dialog.result() != QtWidgets.QDialog.DialogCode.Accepted:
        return None
    return dialog.textValue().strip()


# --------------------------------------------------------------------------- toast

class Toast(QtWidgets.QFrame):
    """Неблокирующее уведомление внизу по центру окна-родителя; не забирает фокус.

    Цвета — инвертированная палитра окна (фон = цвет текста), стиль темы может переопределить их
    селектором ``QFrame[role="toast"]`` (дочерние: ``QLabel[role="toast-text"]``, ``QPushButton[role="toast-action"]``).
    """

    MAX_VISIBLE = 3
    MARGIN = 16
    SPACING = 8
    closed = QtCore.Signal()

    def __init__(self, window: QtWidgets.QWidget, text: str, action_text: Optional[str] = None,
                 action: Optional[Callable[[], Any]] = None, timeout_ms: int = 5000):
        super().__init__(window)
        self.setProperty("role", "toast")
        self.setObjectName("toast")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._action = action
        self._closing = False

        palette = window.palette()
        inverted = QtGui.QPalette(palette)
        background = palette.color(QtGui.QPalette.ColorRole.WindowText)
        foreground = palette.color(QtGui.QPalette.ColorRole.Window)
        for role in (QtGui.QPalette.ColorRole.Window, QtGui.QPalette.ColorRole.Base,
                     QtGui.QPalette.ColorRole.Button):
            inverted.setColor(role, background)
        for role in (QtGui.QPalette.ColorRole.WindowText, QtGui.QPalette.ColorRole.Text,
                     QtGui.QPalette.ColorRole.ButtonText):
            inverted.setColor(role, foreground)
        self.setPalette(inverted)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 8 if action_text else 16, 8)
        layout.setSpacing(12)
        self.label = QtWidgets.QLabel(str(text), self)
        self.label.setProperty("role", "toast-text")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.button: Optional[QtWidgets.QPushButton] = None
        if action_text:
            self.button = QtWidgets.QPushButton(action_text, self)
            self.button.setProperty("role", "toast-action")
            self.button.setFlat(True)
            self.button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.button.setCursor(Qt.CursorShape.PointingHandCursor)
            font = self.button.font()
            font.setBold(True)
            self.button.setFont(font)
            self.button.clicked.connect(self.trigger)
            layout.addWidget(self.button)
        self.setMaximumWidth(560)

        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        if timeout_ms and timeout_ms > 0:
            self.timer.start(timeout_ms)

    def preferred_width(self, available: int) -> int:
        """Ширина по тексту в одну строку, в пределах 280…560 px и ширины окна."""
        margins = self.layout().contentsMargins()
        width = self.label.fontMetrics().horizontalAdvance(self.label.text()) + margins.left() + margins.right() + 2
        if self.button is not None:
            width += self.layout().spacing() + self.button.sizeHint().width()
        return max(min(280, available), min(width, available, self.maximumWidth()))

    def paintEvent(self, event):
        if self.styleSheet() or (QtWidgets.QApplication.instance().styleSheet() and
                                 "toast" in QtWidgets.QApplication.instance().styleSheet()):
            return super().paintEvent(event)  # оформление задаёт тема
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.palette().color(QtGui.QPalette.ColorRole.Window))
        painter.drawRoundedRect(QtCore.QRectF(self.rect()), 10, 10)

    def trigger(self):
        """Нажатие на кнопку действия: выполнить ``action`` и закрыть тост."""
        action, self._action = self._action, None
        self.dismiss()
        if action is not None:
            action()

    def dismiss(self):
        if self._closing:
            return
        self._closing = True
        self.timer.stop()
        window = self.parentWidget()
        self.hide()
        self.setParent(None)  # сразу убрать из стека окна
        self.closed.emit()
        self.deleteLater()
        if window is not None:
            _layout_toasts(window)


class _ToastPositioner(QtCore.QObject):
    """Хранит очередь тостов окна (в порядке появления) и перекладывает их при изменении размера окна."""

    def __init__(self, window):
        super().__init__(window)
        self.toasts: list[Toast] = []

    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.Type.Resize, QtCore.QEvent.Type.Show):
            _layout_toasts(obj)
        return False


_positioners: dict[int, _ToastPositioner] = {}


def _key(window: QtWidgets.QWidget) -> int:
    return shiboken6.getCppPointer(window)[0]


def _toasts(window: QtWidgets.QWidget) -> list[Toast]:
    """Видимые тосты окна от старого к новому."""
    positioner = _positioners.get(_key(window))
    if positioner is None:
        return []
    positioner.toasts = [t for t in positioner.toasts if not t._closing]
    return list(positioner.toasts)


def _layout_toasts(window: QtWidgets.QWidget) -> None:
    y = window.height() - Toast.MARGIN
    for toast_widget in reversed(_toasts(window)):  # новые — внизу
        toast_widget.setFixedWidth(toast_widget.preferred_width(window.width() - 2 * Toast.MARGIN))
        toast_widget.adjustSize()
        y -= toast_widget.height()
        toast_widget.move((window.width() - toast_widget.width()) // 2, max(0, y))
        toast_widget.raise_()
        y -= Toast.SPACING


def toast(parent: QtWidgets.QWidget, text: str, action_text: Optional[str] = None,
          action: Optional[Callable[[], Any]] = None, timeout_ms: int = 5000) -> Toast:
    """Показать неблокирующее уведомление внизу окна ``parent`` на ``timeout_ms`` мс (0 — до закрытия).

    ``action_text``/``action`` — кнопка в тосте, например «Отменить» для отмены удаления.
    Одновременно видно не больше трёх тостов — самый старый закрывается.
    """
    window = parent.window()
    key = _key(window)
    positioner = _positioners.get(key)
    if positioner is None:
        positioner = _positioners[key] = _ToastPositioner(window)
        window.installEventFilter(positioner)
        window.destroyed.connect(lambda *_: _positioners.pop(key, None))
    existing = _toasts(window)
    while len(existing) >= Toast.MAX_VISIBLE:
        existing.pop(0).dismiss()
    item = Toast(window, text, action_text, action, timeout_ms)
    positioner.toasts.append(item)
    item.show()
    _layout_toasts(window)
    return item


# --------------------------------------------------------------------------- inline-ошибки полей

_ERROR_LABEL = "_dialogs_error_label"
_SAVED_TOOLTIP = "_dialogs_saved_tooltip"


def _repolish(widget: QtWidgets.QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def _danger_color(widget: QtWidgets.QWidget) -> QtGui.QColor:
    dark = widget.palette().color(QtGui.QPalette.ColorRole.Window).lightness() < 128
    return QtGui.QColor("#FF7A73" if dark else "#C0262D")  # color.danger, docs/design-system.md


def set_field_error(field: QtWidgets.QWidget, message: Optional[str]) -> None:
    """Показать (``message``) или снять (``None``/``""``) ошибку у поля формы.

    Поле получает динамическое свойство ``state="error"`` (тема рисует красную рамку), текст ошибки —
    подпись ``QLabel[role="field-error"]`` прямо под полем, если поле лежит в ``QBoxLayout``/``QFormLayout``,
    иначе — подсказка (tooltip). Ошибка снимается сама, когда пользователь меняет текст поля.
    """
    label: Optional[QtWidgets.QLabel] = getattr(field, _ERROR_LABEL, None)
    if not message:
        if field.property("state") == "error":
            field.setProperty("state", "")
            _repolish(field)
        if label is not None:
            label.hide()
            label.clear()
        if hasattr(field, _SAVED_TOOLTIP):
            field.setToolTip(getattr(field, _SAVED_TOOLTIP))
            delattr(field, _SAVED_TOOLTIP)
        field.setAccessibleDescription("")
        return

    field.setProperty("state", "error")
    _repolish(field)
    field.setAccessibleDescription(message)
    if label is None:
        label = _create_error_label(field)
        setattr(field, _ERROR_LABEL, label)
        for signal_name in ("textEdited", "textChanged", "valueChanged", "currentIndexChanged"):
            signal = getattr(field, signal_name, None)
            if signal is not None and hasattr(signal, "connect"):
                signal.connect(lambda *_, f=field: set_field_error(f, None))
                break
    if label is not None:
        label.setText(message)
        label.show()
    else:
        if not hasattr(field, _SAVED_TOOLTIP):
            setattr(field, _SAVED_TOOLTIP, field.toolTip())
        field.setToolTip(message)


def _create_error_label(field: QtWidgets.QWidget) -> Optional[QtWidgets.QLabel]:
    parent = field.parentWidget()
    layout = parent.layout() if parent is not None else None
    container = _find_layout(layout, field) if layout is not None else None
    if container is None:
        return None
    label = QtWidgets.QLabel(parent)
    label.setProperty("role", "field-error")
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    palette = label.palette()
    palette.setColor(QtGui.QPalette.ColorRole.WindowText, _danger_color(field))
    label.setPalette(palette)
    font = label.font()
    if font.pointSizeF() > 0:
        font.setPointSizeF(max(8.0, font.pointSizeF() - 1))
    label.setFont(font)
    if isinstance(container, QtWidgets.QFormLayout):
        row, _role = container.getWidgetPosition(field)
        container.insertRow(row + 1, "", label)
    else:
        container.insertWidget(container.indexOf(field) + 1, label)
    return label


def _find_layout(layout: QtWidgets.QLayout, field: QtWidgets.QWidget):
    """Вложенный layout, непосредственно содержащий ``field`` (только QBoxLayout/QFormLayout)."""
    if layout.indexOf(field) >= 0:
        if isinstance(layout, QtWidgets.QFormLayout):
            return layout
        if isinstance(layout, QtWidgets.QBoxLayout):
            return layout if layout.direction() in (QtWidgets.QBoxLayout.Direction.TopToBottom,) else None
        return None
    for i in range(layout.count()):
        child = layout.itemAt(i).layout()
        if child is not None:
            found = _find_layout(child, field)
            if found is not None:
                return found
    return None


class FieldErrors:
    """Сбор ошибок формы при проверке перед сохранением.

        errors = FieldErrors()
        if not name.text(): errors.add(name, "Укажите название")
        if density <= 0: errors.add(density_edit, "Плотность должна быть больше 0")
        if errors:                # есть ошибки — фокус уже в первом ошибочном поле
            return
    """

    def __init__(self):
        self._fields: list[QtWidgets.QWidget] = []

    def add(self, field: QtWidgets.QWidget, message: str) -> None:
        set_field_error(field, message)
        if not self._fields:
            field.setFocus(Qt.FocusReason.OtherFocusReason)
        self._fields.append(field)

    def clear(self) -> None:
        for field in self._fields:
            set_field_error(field, None)
        self._fields.clear()

    @property
    def fields(self) -> list[QtWidgets.QWidget]:
        return list(self._fields)

    def __bool__(self) -> bool:
        return bool(self._fields)

    def __len__(self) -> int:
        return len(self._fields)
