"""common/theme.py: токены, палитра, глобальный QSS, режимы темы (offscreen QApplication)."""
import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtGui, QtWidgets  # noqa: E402

from common import paths, theme  # noqa: E402


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(d))
    return d


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


HEX = re.compile(r"^#[0-9A-F]{6}$")


def test_tokens_complete_and_valid():
    assert set(theme.LIGHT) == set(theme.DARK)
    for name, t in theme.THEMES.items():
        for key, value in t.items():
            if key == "scrim":
                assert value.startswith("rgba(")
            else:
                assert HEX.match(value), (name, key, value)
    for key, colors in theme.CATEGORIES.items():
        assert set(colors) == {"light", "dark"}
        for bg, fg in colors.values():
            assert HEX.match(bg) and HEX.match(fg)
    assert set(theme.CHART_SERIES) == {"light", "dark"}


def test_values_match_design_system():
    # Опорные значения из docs/design-system.md, 2.2
    assert theme.LIGHT["accent"] == "#16737A" and theme.DARK["accent"] == "#4CC3C9"
    assert theme.LIGHT["text"] == "#1C2524" and theme.DARK["bg"] == "#111514"
    assert theme.LIGHT["danger"] == "#C0262D" and theme.DARK["onAccent"] == "#111514"


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("fg,bg", [("text", "surface"), ("text", "bg"), ("text2", "surface"),
                                   ("text3", "surface"), ("accent", "surface"), ("onAccent", "accent"),
                                   ("danger", "surface"), ("success", "surface"), ("warning", "surface"),
                                   ("info", "surface"), ("text", "surface2"), ("accent", "accentSubtle")])
def test_text_contrast(scheme, fg, bg):
    t = theme.THEMES[scheme]
    assert theme.contrast_ratio(t[fg], t[bg]) >= 4.5 - 0.05, (scheme, fg, bg)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_control_border_and_category_contrast(scheme):
    t = theme.THEMES[scheme]
    assert theme.contrast_ratio(t["borderStrong"], t["surface"]) >= 3
    for bg, fg in (c[scheme] for c in theme.CATEGORIES.values()):
        assert theme.contrast_ratio(fg, bg) >= 4.5 - 0.05


def test_contrast_ratio_extremes():
    assert theme.contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21)
    assert theme.contrast_ratio("#777777", "#777777") == pytest.approx(1)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_qss_builds(app, scheme):
    t = theme.THEMES[scheme]
    qss = theme.build_qss(t, 13, scheme)
    assert "{" in qss and "{{" not in qss
    assert qss.count("{") == qss.count("}")
    for snippet in ('QPushButton[variant="primary"]', '[role="card"]', '[role="toolbar"]',
                    'QLabel[role="caption"]', 'QLabel[role="title"]', 'QLineEdit[state="error"]',
                    '[role="badge"][category="Solvents"]', '[role="banner"][tone="danger"]'):
        assert snippet in qss
    assert t["accent"] in qss
    # Qt не поддерживает эти свойства — их не должно быть в таблице стилей
    assert "transition" not in qss and "cursor:" not in qss


def test_palette_roles(app):
    t = theme.DARK
    p = theme.build_palette(t)
    R = QtGui.QPalette.ColorRole
    assert p.color(R.Window).name().upper() == t["bg"]
    assert p.color(R.Base).name().upper() == t["surface"]
    assert p.color(R.Text).name().upper() == t["text"]
    assert p.color(R.Highlight).name().upper() == t["accent"]
    assert p.color(R.PlaceholderText).name().upper() == t["text3"]
    assert p.color(QtGui.QPalette.ColorGroup.Disabled, R.Text).name().upper() == t["text3"]


def test_apply_and_switch_modes(app, data_dir):
    received = []
    theme.manager().changed.connect(received.append)
    try:
        assert theme.apply_theme(app, "light") == "light"
        assert app.palette().color(QtGui.QPalette.ColorRole.Window).name().upper() == theme.LIGHT["bg"]
        assert theme.manager().fusion
        assert theme.set_mode("dark") == "dark"
        assert theme.is_dark() and theme.current_mode() == "dark"
        assert app.palette().color(QtGui.QPalette.ColorRole.Window).name().upper() == theme.DARK["bg"]
        assert theme.DARK["accent"] in app.styleSheet()
        assert theme.saved_mode() == "dark"
        assert (data_dir / "ui.ini").exists()
        assert "dark" in received
        import matplotlib
        assert matplotlib.rcParams["axes.facecolor"].upper() == theme.DARK["surface"]
    finally:
        theme.manager().changed.disconnect(received.append)
        theme.set_mode("light")
    assert theme.saved_mode() == "light"


def test_unknown_saved_mode_falls_back(data_dir):
    (data_dir / "ui.ini").write_text("[appearance]\ntheme=purple\n")
    assert theme.saved_mode() == "system"
    with pytest.raises(ValueError):
        theme.manager().apply(mode="purple")


def test_property_helpers(app):
    btn = QtWidgets.QPushButton("OK")
    theme.set_variant(btn, "primary")
    assert btn.property("variant") == "primary"
    theme.set_variant(btn, None)
    assert btn.property("variant") is None
    frame = QtWidgets.QWidget()
    theme.set_props(frame, role="card")
    assert frame.property("role") == "card"
    assert frame.testAttribute(QtGui.Qt.WidgetAttribute.WA_StyledBackground)
    edit = QtWidgets.QLineEdit()
    theme.set_state(edit, "error")
    assert edit.property("state") == "error"


def test_fonts(app):
    family = theme.load_fonts()
    assert family
    assert "Segoe" not in family or os.name == "nt"
    f = theme.font("title")
    assert f.pixelSize() == theme.type_px("title")
    assert theme.type_px("title", 13) == 18 and theme.type_px("caption", 12) == 10


def test_ui_elements_use_theme(app):
    from common import ui_elements
    assert ui_elements.qss_pt(12) == "16px"
    assert ui_elements.generate_font(9).pixelSize() == 12
    lst = ui_elements.CustomListItem(None)
    assert lst.property("role") == "sidebar-list" and not lst.styleSheet()
    entry = ui_elements.CustomEntry(None)
    assert not entry.styleSheet()
    canvas = ui_elements.MplCanvas()
    assert canvas.fig.get_facecolor()[:3] == pytest.approx(QtGui.QColor(theme.tokens()["surface"]).getRgbF()[:3])


# --- каркас приложения (main.py): бэкап и закрытие с несохранёнными окнами ---

def test_backup_second_run_same_day_refreshes(data_dir, monkeypatch):
    import datetime
    import main
    (data_dir / "saves" / "Проект").mkdir(parents=True)
    (data_dir / "saves" / "Проект" / "params").write_text("v1")
    (data_dir / "reactives.db").write_text("db1")
    monkeypatch.setattr("common.settings.get_database_path", lambda: str(data_dir / "reactives.db"))
    day = datetime.date(2026, 12, 8)
    assert main.MainWindow.make_backup(day) is None
    (data_dir / "saves" / "Проект" / "params").write_text("v2")
    (data_dir / "reactives.db").write_text("db2")
    assert main.MainWindow.make_backup(day) is None
    backup = data_dir / "backup"
    assert (backup / "reactives_2026-12-08.db").read_text() == "db2"
    assert (backup / "saves_2026-12-08" / "Проект" / "params").read_text() == "v2"
    assert not list(backup.glob("*.tmp"))


def test_backup_prunes_old_days(data_dir, monkeypatch):
    import datetime
    import main
    (data_dir / "saves").mkdir()
    (data_dir / "reactives.db").write_text("db")
    monkeypatch.setattr("common.settings.get_database_path", lambda: str(data_dir / "reactives.db"))
    for i in range(main.BACKUP_KEEP_DAYS + 3):
        assert main.MainWindow.make_backup(datetime.date(2026, 1, 1) + datetime.timedelta(days=i)) is None
    names = sorted(p.name for p in (data_dir / "backup").glob("reactives_*.db"))
    assert len(names) == main.BACKUP_KEEP_DAYS
    assert names[0] == "reactives_2026-01-04.db"


def test_unsaved_window_detection(app):
    import main
    w = QtWidgets.QWidget()
    w.setWindowTitle("База[*]")
    assert not main.has_unsaved_changes(w)
    w.setWindowModified(True)
    assert main.has_unsaved_changes(w)
    legacy = QtWidgets.QWidget()
    legacy.saved_f = False
    assert main.has_unsaved_changes(legacy)
    assert main.window_label(w) == "База"
