"""Тема интерфейса «ЛКМщик»: токены, QPalette, единая таблица стилей, шрифт, matplotlib.

Единственное место, где живут цвета приложения (см. docs/design-system.md, разделы 2–5
и «Реализация в Qt»). Локальные ``setStyleSheet`` с цветами в окнах не нужны: виджету
задают динамическое свойство, а внешний вид описан в глобальном QSS этого модуля.

Подключение (уже сделано в main.create_application)::

    from common import theme
    theme.apply_theme(app)          # Fusion + палитра + QSS + шрифт + matplotlib

Словарь свойств (значения — строки; после смены свойства на живом виджете нужен
re-polish — его делают хелперы ``set_variant/set_role/set_state/set_tone/set_props``):

``variant`` — QPushButton / QToolButton
    ``secondary`` (по умолчанию у QPushButton, можно не задавать) — рамка, фон surface;
    ``primary`` — одно главное действие панели (заливка accent);
    ``ghost`` — без рамки и фона, фон при наведении (тулбары, действия в карточках);
    ``danger`` — как secondary, текст красный («Удалить»);
    ``danger-filled`` — заливка danger (кнопка подтверждения удаления);
    ``icon`` — квадратная кнопка-иконка без рамки (24–32 px), обязателен tooltip;
    ``link`` — текстовая ссылка цвета accent.
    QToolButton без variant выглядит как ``ghost``.

``role`` — контейнеры (QFrame/QWidget; для QWidget хелпер включает WA_StyledBackground)
    ``window`` — фон окна (bg); ``page`` — фон вкладки/области прокрутки (surface);
    ``card`` — карточка (surface, рамка border, радиус 6); ``panel`` — подложка surface-2;
    ``toolbar`` — полоса тулбара (bg, нижняя граница); ``sidebar`` — боковая панель
    (bg, правая граница); ``banner`` — баннер-сообщение (вместе с ``tone``);
    ``badge`` — бейдж-«пилюля» QLabel (вместе с ``tone`` или ``category``);
    ``swatch`` — образец цвета QLabel (рамка border, радиус 3);
    ``sidebar-list`` — QListView/QListWidget сайдбара (выбранный — accent-subtle +
    жёлтая полоса слева).

``role`` — текст (QLabel)
    ``display`` 24 px/600, ``title`` 18 px/600, ``heading`` 15 px/600, ``label`` 12 px/500
    цветом text-secondary, ``caption`` 11 px цветом text-secondary, ``mono`` моноширинный,
    ``error`` — текст ошибки под полем (caption цветом danger).
    Размеры даны для базового шрифта 13 px и масштабируются от системного.

``tone`` — цвет текста QLabel (и фон для ``banner``/``badge``):
    ``secondary``, ``tertiary``, ``accent``, ``success``, ``warning``, ``danger``, ``info``.

``category`` — для ``role="badge"``: ключ TABLE_DICT (``Solvents``, ``Pigments``,
    ``PigmPast``, ``Fillers``, ``Films``, ``Additives``, ``Hardener``, ``Producer``,
    ``Unknown``) — цвета из таблицы категорий.

``variant`` — поля ввода (QLineEdit, QTextEdit, QPlainTextEdit)
    ``plain`` — без рамки на фоне surface (описание, заметки внутри карточки).

``state`` — поля ввода (QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox,
    QDoubleSpinBox): ``error`` — красная рамка; пустая строка/None — обычное состояние.

Чего в QSS Qt нет и писать не нужно: ``transition``, ``cursor``, ``box-shadow``
(курсор — ``widget.setCursor``, анимации — ``QPropertyAnimation``).

Тема следует настройке ОС (``QStyleHints.colorScheme`` с живым переключением) или явному
выбору пользователя (``set_mode("light"|"dark"|"system")``, хранится в ``ui.ini`` в папке
данных). Подписка на смену темы: ``theme.manager().changed.connect(slot)`` — слот получает
``"light"``/``"dark"``. Цвета из кода: ``theme.color("accent")`` → QColor,
``theme.tokens()["accent"]`` → ``"#16737A"``.
"""
from __future__ import annotations

import os
import sys
from typing import Dict, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

# ----------------------------------------------------------------------------- токены

LIGHT: Dict[str, str] = {
    "bg": "#F5F4F0",
    "surface": "#FFFFFF",
    "surface2": "#EFEDE8",
    "border": "#D6D3CC",
    "borderStrong": "#8A867E",
    "text": "#1C2524",
    "text2": "#55605E",
    "text3": "#6F7876",
    "accent": "#16737A",
    "accentHover": "#0F5F65",
    "onAccent": "#FFFFFF",
    "accentSubtle": "#E1F1F1",
    "highlight": "#FFD23F",
    "success": "#1D7A3A",
    "warning": "#9A5B00",
    "danger": "#C0262D",
    "info": "#2F6B8A",
    "focusRing": "#16737A",
    "scrim": "rgba(28, 37, 36, 0.40)",
    "successSubtle": "#E3F3E8",
    "warningSubtle": "#FBF0DC",
    "dangerSubtle": "#FBE6E6",
    "infoSubtle": "#E3EEF4",
}

DARK: Dict[str, str] = {
    "bg": "#111514",
    "surface": "#181D1C",
    "surface2": "#212827",
    "border": "#323A39",
    "borderStrong": "#6B7473",
    "text": "#E7EBEA",
    "text2": "#A8B1AF",
    "text3": "#8C9593",
    "accent": "#4CC3C9",
    "accentHover": "#6FD3D8",
    "onAccent": "#111514",
    "accentSubtle": "#183C3E",
    "highlight": "#FFD23F",
    "success": "#5CC97F",
    "warning": "#F0B453",
    "danger": "#FF7A73",
    "info": "#7FB8D6",
    "focusRing": "#4CC3C9",
    "scrim": "rgba(0, 0, 0, 0.55)",
    "successSubtle": "#16301F",
    "warningSubtle": "#3A2B12",
    "dangerSubtle": "#3D1C1B",
    "infoSubtle": "#16293A",
}

THEMES: Dict[str, Dict[str, str]] = {"light": LIGHT, "dark": DARK}

# Категории компонентов: ключ TABLE_DICT → {тема: (фон, текст)}
CATEGORIES: Dict[str, Dict[str, Tuple[str, str]]] = {
    "Solvents": {"light": ("#E3F0FB", "#1F5F99"), "dark": ("#17324A", "#9CC9F2")},
    "Pigments": {"light": ("#FBE5E2", "#A8322A"), "dark": ("#41201D", "#F2A59D")},
    "PigmPast": {"light": ("#F6E3F2", "#8A2F78"), "dark": ("#3A1D36", "#E7A3D9")},
    "Fillers": {"light": ("#F1EBE0", "#74552A"), "dark": ("#352C1E", "#DCC49B")},
    "Films": {"light": ("#FBF1D6", "#7F5900"), "dark": ("#3A2F12", "#F0CF73")},
    "Additives": {"light": ("#E1F3EA", "#22704A"), "dark": ("#163327", "#8FD9B2")},
    "Hardener": {"light": ("#E8E7F7", "#4B47A0"), "dark": ("#24233F", "#B9B5F2")},
    "Producer": {"light": ("#ECEEEE", "#4F5958"), "dark": ("#262C2B", "#B9C1BF")},
    "Unknown": {"light": ("#FBF0DC", "#9A5B00"), "dark": ("#3A2B12", "#F0B453")},
}

# Палитра серий графиков (design-system.md, 5.8)
CHART_SERIES: Dict[str, Tuple[str, ...]] = {
    "light": ("#16737A", "#C0262D", "#9A5B00", "#4B47A0", "#22704A", "#8A2F78"),
    "dark": ("#4CC3C9", "#FF7A73", "#F0B453", "#B9B5F2", "#8FD9B2", "#E7A3D9"),
}

TONES = ("secondary", "tertiary", "accent", "success", "warning", "danger", "info")
VARIANTS = ("primary", "secondary", "ghost", "danger", "danger-filled", "icon", "link")

# Отступы, размеры, радиусы (px)
SPACE = {0: 0, 1: 2, 2: 4, 3: 8, 4: 12, 5: 16, 6: 24, 7: 32, 8: 48}
SIZE = {"control-sm": 24, "control": 32, "control-lg": 40, "icon-sm": 16, "icon": 20, "icon-lg": 24,
        "sidebar": 240, "toolbar": 48}
RADIUS = {"sm": 4, "md": 6, "lg": 10}

# Шкала шрифтов для базы 13 px: (размер px, насыщенность)
TYPE_SCALE = {
    "display": (24, 600), "title": (18, 600), "heading": (15, 600), "body": (13, 400),
    "body-strong": (13, 600), "label": (12, 500), "caption": (11, 400), "mono": (12, 400),
}
BASE_PX = 13

MODES = ("system", "light", "dark")
MODE_TITLES = {"system": "Системная", "light": "Светлая", "dark": "Тёмная"}


# ----------------------------------------------------------------------------- контраст

def _rgb(value: str) -> Tuple[float, float, float]:
    c = QtGui.QColor(value)
    return c.redF(), c.greenF(), c.blueF()


def relative_luminance(value: str) -> float:
    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in _rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    """Контраст по WCAG 2.1 (1…21)."""
    l1, l2 = sorted((relative_luminance(fg), relative_luminance(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


# ----------------------------------------------------------------------------- шрифт

_font_family: Optional[str] = None
_GENERIC_FAMILIES = {"", "sans serif", "sans-serif", "helvetica", "arial", "ms shell dlg 2", "fixed"}


def load_fonts() -> str:
    """Зарегистрировать Roboto из files/ и выбрать семейство интерфейса.

    Системный UI-шрифт по умолчанию: SF Pro на macOS, Segoe UI Variable (Win 11) /
    Segoe UI на Windows, шрифт рабочего стола в Linux. Roboto — только если система
    отдала обобщённое семейство (например, «Sans Serif» на платформе offscreen).
    Возвращает фактическое имя семейства.
    """
    global _font_family
    from common import paths

    roboto = set()
    for name in ("Roboto-Regular.ttf", "Roboto-Medium.ttf"):
        font_id = QtGui.QFontDatabase.addApplicationFont(paths.resource_path("files", name))
        if font_id != -1:
            roboto.update(QtGui.QFontDatabase.applicationFontFamilies(font_id))

    system = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.GeneralFont).family()
    family = system
    if sys.platform == "win32":
        for candidate in ("Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"):
            if QtGui.QFontDatabase.hasFamily(candidate):
                family = candidate
                break
    if (family.lower() in _GENERIC_FAMILIES or not QtGui.QFontDatabase.hasFamily(family)) and roboto:
        family = sorted(roboto)[0]
    _font_family = family
    return family


def ui_font_family() -> str:
    if _font_family is None:
        return QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.GeneralFont).family()
    return _font_family


def base_pixel_size() -> int:
    """Базовый размер текста интерфейса в логических пикселях (macOS 13, Windows ≈ 12)."""
    app = QtWidgets.QApplication.instance()
    font = app.font() if app is not None else QtGui.QFont()
    px = QtGui.QFontInfo(font).pixelSize()
    return max(11, min(px, 16)) if px > 0 else BASE_PX


def type_px(role: str, base: Optional[int] = None) -> int:
    """Размер шрифта роли из TYPE_SCALE, пересчитанный от базового."""
    base = base_pixel_size() if base is None else base
    size, _ = TYPE_SCALE[role]
    return max(9, size + (base - BASE_PX))


def font(role: str = "body") -> QtGui.QFont:
    """QFont роли типографики (display/title/heading/body/body-strong/label/caption/mono)."""
    if role == "mono":
        f = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
    else:
        f = QtGui.QFont(ui_font_family())
    f.setPixelSize(type_px(role))
    f.setWeight(QtGui.QFont.Weight(TYPE_SCALE[role][1]))
    return f


# ----------------------------------------------------------------------------- палитра и QSS

def build_palette(t: Dict[str, str]) -> QtGui.QPalette:
    C = QtGui.QColor
    R = QtGui.QPalette.ColorRole
    G = QtGui.QPalette.ColorGroup
    p = QtGui.QPalette()
    roles = {
        R.Window: t["bg"], R.WindowText: t["text"], R.Base: t["surface"],
        R.AlternateBase: t["surface2"], R.Text: t["text"], R.PlaceholderText: t["text3"],
        R.Button: t["surface"], R.ButtonText: t["text"], R.BrightText: t["onAccent"],
        R.Highlight: t["accent"], R.HighlightedText: t["onAccent"], R.Link: t["accent"],
        R.LinkVisited: t["accentHover"], R.ToolTipBase: t["text"], R.ToolTipText: t["surface"],
        R.Light: t["surface"], R.Midlight: t["surface2"], R.Mid: t["border"],
        R.Dark: t["borderStrong"], R.Shadow: "#000000", R.Accent: t["accent"],
    }
    for role, value in roles.items():
        p.setColor(role, C(value))
    for role in (R.Text, R.WindowText, R.ButtonText):
        p.setColor(G.Disabled, role, C(t["text3"]))
    p.setColor(G.Disabled, R.Highlight, C(t["border"]))
    p.setColor(G.Disabled, R.Base, C(t["surface2"]))
    return p


_QSS_TEMPLATE = """
/* ЛКМщик — глобальная таблица стилей, собрана из токенов common/theme.py */
QToolTip {{ background: {text}; color: {surface}; border: 1px solid {text};
           padding: 4px 8px; border-radius: 4px; }}

/* ---------- кнопки ---------- */
QPushButton {{ min-height: 30px; padding: 0 12px; border-radius: 4px;
              border: 1px solid {borderStrong}; background: {surface}; color: {text}; }}
QPushButton:hover {{ background: {surface2}; }}
QPushButton:pressed {{ background: {border}; }}
QPushButton:focus {{ border: 2px solid {focusRing}; padding: 0 11px; min-height: 28px; }}
QPushButton:checked {{ background: {accentSubtle}; border-color: {accent}; }}
QPushButton:disabled {{ color: {text3}; border-color: {border}; background: {surface}; }}

QPushButton[variant="primary"], QToolButton[variant="primary"] {{
    background: {accent}; border: 1px solid {accent}; color: {onAccent}; font-weight: 600; }}
QPushButton[variant="primary"]:hover, QToolButton[variant="primary"]:hover {{
    background: {accentHover}; border-color: {accentHover}; }}
QPushButton[variant="primary"]:focus {{ border: 2px solid {text}; }}
QPushButton[variant="primary"]:disabled, QToolButton[variant="primary"]:disabled {{
    background: {surface2}; border-color: {border}; color: {text3}; }}

QPushButton[variant="danger"], QToolButton[variant="danger"] {{ color: {danger}; }}
QPushButton[variant="danger"]:hover, QToolButton[variant="danger"]:hover {{ background: {dangerSubtle}; }}
QPushButton[variant="danger-filled"] {{ background: {danger}; border: 1px solid {danger};
    color: {surface}; font-weight: 600; }}
QPushButton[variant="danger-filled"]:focus {{ border: 2px solid {text}; }}

QPushButton[variant="ghost"], QPushButton[variant="icon"], QPushButton[variant="link"] {{
    border: 1px solid transparent; background: transparent; }}
QPushButton[variant="ghost"]:hover, QPushButton[variant="icon"]:hover {{ background: {surface2}; }}
QPushButton[variant="ghost"]:pressed, QPushButton[variant="icon"]:pressed {{ background: {border}; }}
QPushButton[variant="ghost"]:checked, QPushButton[variant="icon"]:checked {{ background: {accentSubtle}; }}
QPushButton[variant="ghost"]:focus, QPushButton[variant="icon"]:focus, QPushButton[variant="link"]:focus {{
    border: 2px solid {focusRing}; }}
QPushButton[variant="ghost"]:disabled, QPushButton[variant="icon"]:disabled {{ background: transparent; }}
QPushButton[variant="icon"] {{ min-height: 0; min-width: 0; padding: 2px; }}
QPushButton[variant="icon"]:focus {{ padding: 1px; }}
QPushButton[variant="icon"]::menu-indicator {{ image: none; width: 0; height: 0; }}
QPushButton[variant="link"] {{ color: {accent}; padding: 0 2px; min-height: 0; }}
QPushButton[variant="link"]:hover {{ color: {accentHover}; text-decoration: underline; }}

QToolButton {{ border: 1px solid transparent; background: transparent; color: {text};
              padding: 4px; border-radius: 4px; }}
QToolButton:hover {{ background: {surface2}; }}
QToolButton:pressed {{ background: {border}; }}
QToolButton:checked {{ background: {accentSubtle}; }}
QToolButton:focus {{ border: 1px solid {focusRing}; }}
QToolButton:disabled {{ color: {text3}; }}
QToolButton[variant="secondary"] {{ border: 1px solid {borderStrong}; background: {surface}; }}

/* ---------- поля ввода ---------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QComboBox {{
    min-height: 30px; padding: 0 8px; border: 1px solid {borderStrong}; border-radius: 4px;
    background: {surface}; color: {text}; selection-background-color: {accent};
    selection-color: {onAccent}; }}
QTextEdit, QPlainTextEdit {{ padding: 4px; border: 1px solid {borderStrong}; border-radius: 4px;
    background: {surface}; color: {text}; selection-background-color: {accent};
    selection-color: {onAccent}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QComboBox:focus {{
    border: 2px solid {focusRing}; padding: 0 7px; min-height: 28px; }}
QTextEdit:focus, QPlainTextEdit:focus {{ border: 2px solid {focusRing}; padding: 3px; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled,
QTextEdit:disabled, QPlainTextEdit:disabled {{ color: {text3}; border-color: {border}; background: {surface2}; }}
QLineEdit:read-only {{ background: {surface2}; }}
QLineEdit[state="error"], QSpinBox[state="error"], QDoubleSpinBox[state="error"],
QComboBox[state="error"], QTextEdit[state="error"], QPlainTextEdit[state="error"] {{
    border: 2px solid {danger}; }}
QLineEdit[state="error"], QSpinBox[state="error"], QDoubleSpinBox[state="error"], QComboBox[state="error"] {{
    padding: 0 7px; min-height: 28px; }}
QLabel[role="field-error"] {{ color: {danger}; background: transparent; }}
QFrame[role="toast"] {{ background: {text}; border: none; border-radius: 8px; }}
QLabel[role="toast-text"] {{ color: {surface}; background: transparent; }}
QPushButton[role="toast-action"] {{ color: {surface}; background: transparent; border: none;
    font-weight: 600; text-decoration: underline; padding: 2px 6px; min-height: 0; }}
QLineEdit[variant="plain"], QTextEdit[variant="plain"], QPlainTextEdit[variant="plain"],
QLineEdit[variant="plain"]:focus, QTextEdit[variant="plain"]:focus, QPlainTextEdit[variant="plain"]:focus {{
    border: none; padding: 4px; background: {surface}; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 24px;
    border: none; }}
QComboBox::down-arrow {{ image: url("{arrow}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {surface}; color: {text}; border: 1px solid {border};
    selection-background-color: {accentSubtle}; selection-color: {text}; outline: 0; }}

QCheckBox, QRadioButton {{ spacing: 8px; color: {text}; }}

/* ---------- таблицы и списки ---------- */
QAbstractItemView {{ background: {surface}; alternate-background-color: {surface2}; color: {text};
    selection-background-color: {accentSubtle}; selection-color: {text}; }}
QTableView, QTreeView, QListView {{ border: 1px solid {border}; gridline-color: {border}; outline: 0; }}
QTableView::item:selected, QTreeView::item:selected, QListView::item:selected {{
    background: {accentSubtle}; color: {text}; }}
QHeaderView::section {{ background: {surface2}; color: {text2}; border: none;
    border-right: 1px solid {border}; border-bottom: 1px solid {border}; padding: 4px 8px;
    font-size: {px_label}px; font-weight: 500; }}
QTableCornerButton::section {{ background: {surface2}; border: none;
    border-right: 1px solid {border}; border-bottom: 1px solid {border}; }}
QListView[role="sidebar-list"] {{ border: none; background: {bg}; }}
QListView[role="sidebar-list"]::item {{ min-height: 32px; padding: 0 12px; border-left: 3px solid transparent; }}
QListView[role="sidebar-list"]::item:hover {{ background: {surface2}; }}
QListView[role="sidebar-list"]::item:selected {{ background: {accentSubtle}; color: {text};
    border-left: 3px solid {highlight}; font-weight: 600; }}

/* ---------- вкладки, меню, прокрутка ---------- */
QTabWidget::pane {{ border: 1px solid {border}; border-radius: 0; background: {surface}; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {text2}; padding: 6px 12px; border: none;
    border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ color: {text}; }}
QTabBar::tab:selected {{ color: {text}; border-bottom: 2px solid {accent}; }}
QTabBar::tab:disabled {{ color: {text3}; }}

QMenuBar {{ background: {bg}; color: {text}; }}
QMenuBar::item:selected {{ background: {surface2}; }}
QMenu {{ background: {surface}; color: {text}; border: 1px solid {border}; padding: 4px 0; }}
QMenu::item {{ padding: 6px 24px 6px 12px; background: transparent; }}
QMenu::item:selected {{ background: {accentSubtle}; color: {text}; }}
QMenu::item:disabled {{ color: {text3}; }}
QMenu::separator {{ height: 1px; background: {border}; margin: 4px 8px; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
QScrollBar::handle {{ background: {border}; border-radius: 4px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {borderStrong}; }}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QGroupBox {{ border: 1px solid {border}; border-radius: 6px; margin-top: 12px; padding: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; color: {text2}; }}
QProgressBar {{ border: 1px solid {border}; border-radius: 4px; background: {surface2};
    color: {text}; text-align: center; min-height: 8px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}
QSplitter::handle {{ background: {border}; }}
QStatusBar {{ background: {bg}; color: {text2}; }}

/* ---------- контейнеры ---------- */
*[role="window"] {{ background: {bg}; }}
*[role="page"] {{ background: {surface}; }}
*[role="panel"] {{ background: {surface2}; border-radius: 6px; }}
*[role="card"] {{ background: {surface}; border: 1px solid {border}; border-radius: 6px; }}
*[role="toolbar"] {{ background: {bg}; border: none; border-bottom: 1px solid {border}; }}
*[role="sidebar"] {{ background: {bg}; border: none; border-right: 1px solid {border}; }}
*[role="card"] QLabel, *[role="panel"] QLabel, *[role="toolbar"] QLabel, *[role="sidebar"] QLabel,
*[role="page"] QLabel {{ background: transparent; border: none; }}

/* ---------- текст ---------- */
QLabel {{ color: {text}; }}
QLabel[role="display"] {{ font-size: {px_display}px; font-weight: 600; }}
QLabel[role="title"] {{ font-size: {px_title}px; font-weight: 600; }}
QLabel[role="heading"] {{ font-size: {px_heading}px; font-weight: 600; }}
QLabel[role="label"] {{ font-size: {px_label}px; font-weight: 500; color: {text2}; }}
QLabel[role="caption"] {{ font-size: {px_caption}px; color: {text2}; }}
QLabel[role="mono"] {{ font-family: "{mono}"; font-size: {px_mono}px; }}
QLabel[role="error"] {{ font-size: {px_caption}px; color: {danger}; }}
QLabel[role="swatch"] {{ border: 1px solid {border}; border-radius: 3px; }}
QLabel[tone="secondary"] {{ color: {text2}; }}
QLabel[tone="tertiary"] {{ color: {text3}; }}
QLabel[tone="accent"] {{ color: {accent}; }}
QLabel[tone="success"] {{ color: {success}; }}
QLabel[tone="warning"] {{ color: {warning}; }}
QLabel[tone="danger"] {{ color: {danger}; }}
QLabel[tone="info"] {{ color: {info}; }}

*[role="banner"] {{ border-radius: 6px; padding: 8px 12px; background: {infoSubtle}; color: {text}; }}
*[role="badge"] {{ border-radius: 10px; padding: 0 6px; min-height: 20px; max-height: 20px;
    font-size: {px_caption}px; font-weight: 600; background: {surface2}; color: {text2}; }}
"""


def _tone_rules(t: Dict[str, str]) -> str:
    rules = []
    for tone in ("success", "warning", "danger", "info"):
        rules.append(f'*[role="banner"][tone="{tone}"] {{ background: {t[tone + "Subtle"]}; color: {t["text"]}; '
                     f'border-left: 3px solid {t[tone]}; }}')
        rules.append(f'*[role="badge"][tone="{tone}"] {{ background: {t[tone + "Subtle"]}; color: {t[tone]}; }}')
    rules.append(f'*[role="badge"][tone="accent"] {{ background: {t["accentSubtle"]}; color: {t["accent"]}; }}')
    return "\n".join(rules)


def _category_rules(scheme: str) -> str:
    rules = []
    for key, colors in CATEGORIES.items():
        bg, fg = colors[scheme]
        rules.append(f'*[role="badge"][category="{key}"] {{ background: {bg}; color: {fg}; }}')
    return "\n".join(rules)


def _arrow_icon(scheme: str, color: str) -> str:
    """SVG-стрелка выпадающего списка в цвете темы (кешируется в папке данных)."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
           f'<path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="{color}" stroke-width="1.5" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    folder = QtCore.QDir.tempPath() if _cache_dir() is None else _cache_dir()
    path = os.path.join(folder, f"lkmshik-chevron-{scheme}.svg")
    try:
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
    except OSError:
        return ""
    return path.replace("\\", "/")


def _cache_dir() -> Optional[str]:
    try:
        from common import paths
        return os.path.join(str(paths.user_data_dir()), "cache")
    except Exception:  # noqa: BLE001 — тема не должна падать из-за папки данных
        return None


def build_qss(t: Dict[str, str], base_px: int = BASE_PX, scheme: Optional[str] = None) -> str:
    """Глобальная таблица стилей из токенов ``t``."""
    if scheme is None:
        scheme = "dark" if t is DARK or t.get("bg") == DARK["bg"] else "light"
    values = dict(t)
    for role in TYPE_SCALE:
        values["px_" + role.replace("-", "_")] = type_px(role, base_px)
    values["mono"] = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont).family()
    values["arrow"] = _arrow_icon(scheme, t["text2"])
    qss = _QSS_TEMPLATE.format(**values)
    return "\n".join((qss, _tone_rules(t), _category_rules(scheme)))


# ----------------------------------------------------------------------------- режим темы

_SETTINGS_KEY = "appearance/theme"


def _settings() -> QtCore.QSettings:
    from common import paths
    return QtCore.QSettings(os.path.join(str(paths.user_data_dir()), "ui.ini"), QtCore.QSettings.Format.IniFormat)


def saved_mode() -> str:
    """Режим из настроек: system / light / dark."""
    try:
        value = str(_settings().value(_SETTINGS_KEY, "system"))
    except Exception:  # noqa: BLE001
        return "system"
    return value if value in MODES else "system"


def _save_mode(mode: str) -> None:
    s = _settings()
    s.setValue(_SETTINGS_KEY, mode)
    s.sync()


def system_scheme() -> str:
    """Тема ОС: "light" или "dark" (при неизвестной — по яркости системной палитры)."""
    app = QtGui.QGuiApplication.instance()
    if app is None:
        return "light"
    scheme = app.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return "dark"
    if scheme == Qt.ColorScheme.Light:
        return "light"
    return "light"


class ThemeManager(QtCore.QObject):
    """Текущая тема и сигналы смены: ``changed("light"|"dark")`` — схемы,
    ``modeChanged("system"|"light"|"dark")`` — выбора пользователя (меню «Вид → Тема» и окно
    настроек синхронизируются через него)."""

    changed = QtCore.Signal(str)
    modeChanged = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.mode = "system"
        self.scheme = "light"
        self._connected = False
        self._applying = False
        self.fusion = False

    def tokens(self) -> Dict[str, str]:
        return THEMES[self.scheme]

    def apply(self, app: Optional[QtWidgets.QApplication] = None, mode: Optional[str] = None) -> str:
        app = app or QtWidgets.QApplication.instance()
        if app is None:
            raise RuntimeError("theme.apply_theme() вызывается после создания QApplication")
        if mode is not None:
            if mode not in MODES:
                raise ValueError(f"Неизвестный режим темы: {mode}")
            previous_mode, self.mode = self.mode, mode
        else:
            previous_mode = self.mode
        hints = app.styleHints()
        self._applying = True
        try:
            # Рамка окна и нативные диалоги — в цвет выбранной темы
            if hasattr(hints, "setColorScheme"):
                hints.setColorScheme({"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}
                                     .get(self.mode, Qt.ColorScheme.Unknown))
            scheme = self.mode if self.mode != "system" else system_scheme()
            if not self.fusion:
                # Одинаковая основа на всех ОС: стили macOS/windowsvista палитрой не перекрашиваются
                app.setStyle("Fusion")
                self.fusion = True
            t = THEMES[scheme]
            app.setPalette(build_palette(t))
            app.setStyleSheet(build_qss(t, base_pixel_size(), scheme))
        finally:
            self._applying = False
        if not self._connected:
            hints.colorSchemeChanged.connect(self._on_system_scheme)
            self._connected = True
        previous, self.scheme = self.scheme, scheme
        apply_matplotlib_style()
        if previous != scheme:
            self.changed.emit(scheme)
        if previous_mode != self.mode:
            self.modeChanged.emit(self.mode)
        return scheme

    def _on_system_scheme(self, *_):
        if self._applying or self.mode != "system":
            return
        if system_scheme() != self.scheme:
            self.apply()


_manager: Optional[ThemeManager] = None


def manager() -> ThemeManager:
    global _manager
    if _manager is None:
        _manager = ThemeManager()
    return _manager


def apply_theme(app: Optional[QtWidgets.QApplication] = None, mode: Optional[str] = None) -> str:
    """Установить стиль Fusion, шрифт, палитру и QSS. ``mode=None`` — из настроек.

    Возвращает действующую схему: "light" или "dark".
    """
    app = app or QtWidgets.QApplication.instance()
    if _font_family is None:
        load_fonts()
        f = QtGui.QFont(app.font())
        f.setFamily(_font_family)
        app.setFont(f)
    return manager().apply(app, saved_mode() if mode is None else mode)


def set_mode(mode: str) -> str:
    """Выбор пользователя (Вид → Тема): сохранить и применить."""
    _save_mode(mode)
    return manager().apply(mode=mode)


def current_mode() -> str:
    return manager().mode


def current_scheme() -> str:
    return manager().scheme


def is_dark() -> bool:
    return manager().scheme == "dark"


def tokens() -> Dict[str, str]:
    """Токены текущей темы (копию не делает — не изменять)."""
    return manager().tokens()


def color(name: str) -> QtGui.QColor:
    return QtGui.QColor(tokens()[name])


def category_colors(key: str) -> Tuple[str, str]:
    """(фон, текст) бейджа категории в текущей теме; неизвестный ключ — «Unknown»."""
    return CATEGORIES.get(key, CATEGORIES["Unknown"])[manager().scheme]


# ----------------------------------------------------------------------------- свойства

def repolish(widget: QtWidgets.QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def set_props(widget: QtWidgets.QWidget, **props) -> QtWidgets.QWidget:
    """Задать несколько динамических свойств и перерисовать: ``set_props(w, role="badge", tone="danger")``.

    Значение None/"" снимает свойство.
    """
    for name, value in props.items():
        widget.setProperty(name, None if value in (None, "") else str(value))
    if props.get("role") and not isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton,
                                                     QtWidgets.QAbstractScrollArea)):
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    repolish(widget)
    return widget


def set_variant(widget: QtWidgets.QWidget, name: Optional[str]) -> QtWidgets.QWidget:
    return set_props(widget, variant=name)


def set_role(widget: QtWidgets.QWidget, name: Optional[str]) -> QtWidgets.QWidget:
    return set_props(widget, role=name)


def set_tone(widget: QtWidgets.QWidget, name: Optional[str]) -> QtWidgets.QWidget:
    return set_props(widget, tone=name)


def set_state(widget: QtWidgets.QWidget, name: Optional[str]) -> QtWidgets.QWidget:
    """``set_state(edit, "error")`` — красная рамка; ``set_state(edit, None)`` — снять."""
    return set_props(widget, state=name)


# ----------------------------------------------------------------------------- matplotlib

def matplotlib_rc(scheme: Optional[str] = None) -> Dict[str, object]:
    from cycler import cycler  # зависимость matplotlib

    scheme = scheme or manager().scheme
    t = THEMES[scheme]
    return {
        "figure.facecolor": t["surface"],
        "figure.edgecolor": t["surface"],
        "savefig.facecolor": t["surface"],
        "axes.facecolor": t["surface"],
        "axes.edgecolor": t["borderStrong"],
        "axes.labelcolor": t["text2"],
        "axes.titlecolor": t["text"],
        "axes.grid": True,
        "grid.color": t["border"],
        "grid.linewidth": 0.8,
        "text.color": t["text"],
        "xtick.color": t["text2"],
        "ytick.color": t["text2"],
        "legend.facecolor": t["surface"],
        "legend.edgecolor": t["border"],
        "legend.labelcolor": t["text"],
        "axes.prop_cycle": cycler(color=list(CHART_SERIES[scheme])),
        "font.size": 9,
    }


def apply_matplotlib_style(scheme: Optional[str] = None) -> None:
    """Цвета графиков из токенов (для фигур, созданных после вызова)."""
    try:
        import matplotlib
    except ImportError:  # pragma: no cover
        return
    matplotlib.rcParams.update(matplotlib_rc(scheme))


def style_figure(fig, *axes, scheme: Optional[str] = None) -> None:
    """Перекрасить уже созданную фигуру (после смены темы)."""
    rc = matplotlib_rc(scheme)
    fig.set_facecolor(rc["figure.facecolor"])
    for ax in axes or fig.axes:
        ax.set_facecolor(rc["axes.facecolor"])
        for spine in ax.spines.values():
            spine.set_edgecolor(rc["axes.edgecolor"])
        ax.tick_params(colors=rc["xtick.color"], labelcolor=rc["xtick.color"])
        ax.xaxis.label.set_color(rc["axes.labelcolor"])
        ax.yaxis.label.set_color(rc["axes.labelcolor"])
        ax.title.set_color(rc["axes.titlecolor"])
        ax.grid(True, color=rc["grid.color"], linewidth=rc["grid.linewidth"])
        legend = ax.get_legend()
        if legend is not None:
            legend.get_frame().set_facecolor(rc["legend.facecolor"])
            legend.get_frame().set_edgecolor(rc["legend.edgecolor"])
            for text in legend.get_texts():
                text.set_color(rc["legend.labelcolor"])
