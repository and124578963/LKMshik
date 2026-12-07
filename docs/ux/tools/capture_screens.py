"""Скриншоты всех окон ЛКМщика (offscreen) — светлая и тёмная тема, несколько профилей экрана.

Запуск из корня репозитория::

    .venv/bin/python docs/ux/tools/capture_screens.py --out /tmp/lkm-shots
    .venv/bin/python docs/ux/tools/capture_screens.py --out /tmp/lkm-shots --profile 1366x768 --theme dark

Результат: ``<out>/<профиль>/<тема>/<группа>_<окно>[_tabN].png`` и ``<out>/<профиль>/_log.txt`` (размеры окон,
нарушения U-01, ошибки). Профили:

=============  ==========================  =====
профиль        логический экран            DPR
=============  ==========================  =====
1366x768       1366×768                    1
1440x900       1440×900                    1
1920x1080      1920×1080                   1
fhd150         1280×720 (FHD при 150 %)    1.5
=============  ==========================  =====

Каждый профиль снимается в отдельном процессе (экран offscreen задаётся до создания QApplication).
Данные — временная копия ``reactives.db`` и ``saves/`` из репозитория, сеть и модальные окна заглушены
(как в ``tests/ui``); окна открываются теми же группами, что и в UI-тестах (``tests/ui/windows.py``).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

PROFILES = {
    "1366x768": (1366, 768, 1.0),
    "1440x900": (1440, 900, 1.0),
    "1920x1080": (1920, 1080, 1.0),
    "fhd150": (1280, 720, 1.5),
}
THEMES = ("light", "dark")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, help="папка для снимков")
    parser.add_argument("--profile", action="append", choices=sorted(PROFILES),
                        help="профиль экрана (можно несколько; по умолчанию все)")
    parser.add_argument("--theme", action="append", choices=THEMES,
                        help="тема (можно несколько; по умолчанию обе)")
    parser.add_argument("--group", action="append",
                        help="группа окон из tests/ui/windows.py (main, projects, lab, cards, recipe); по умолчанию все")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


# ------------------------------------------------------------------ родительский процесс

def run_profiles(args) -> int:
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for profile in args.profile or list(PROFILES):
        width, height, dpr = PROFILES[profile]
        work = Path(tempfile.mkdtemp(prefix=f"lkm-shots-{profile}-"))
        screen = work / "screen.json"
        screen.write_text(json.dumps({"screens": [{
            "name": profile, "x": 0, "y": 0, "width": width, "height": height,
            "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": dpr}]}), encoding="utf-8")
        env = dict(os.environ,
                   QT_QPA_PLATFORM=f"offscreen:configfile={screen}",
                   LKMSHIK_DATA_DIR=str(work / "data"),
                   QT_LOGGING_RULES="qt.qpa.*=false",
                   MPLBACKEND="Agg",
                   PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH")])))
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", "--out", str(out / profile)]
        for theme in args.theme or THEMES:
            cmd += ["--theme", theme]
        for group in args.group or []:
            cmd += ["--group", group]
        result = subprocess.run(cmd, cwd=str(ROOT), env=env)
        shots = sum(1 for _ in (out / profile).rglob("*.png"))
        print(f"{profile}: {shots} снимков, код {result.returncode}, журнал {out / profile / '_log.txt'}")
        failed += result.returncode != 0
        shutil.rmtree(work, ignore_errors=True)
    return 1 if failed else 0


# ------------------------------------------------------------------ рабочий процесс (один профиль)

def worker(args) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log_file = open(out / "_log.txt", "w", encoding="utf-8")
    errors = []

    def log(*parts):
        line = " ".join(str(p) for p in parts)
        print(line, file=log_file, flush=True)

    sys.path.insert(0, str(ROOT))
    data = Path(os.environ["LKMSHIK_DATA_DIR"])
    data.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "reactives.db", data / "reactives.db")
    shutil.copytree(ROOT / "saves", data / "saves", dirs_exist_ok=True)
    (data / ".seeded").write_text("1\n", encoding="utf-8")

    import pytest
    from common import paths
    paths.ensure_user_data(legacy=[])
    os.chdir(data)

    import main
    app = main.create_application([sys.argv[0]])
    from common import dialogs, theme
    from tests.ui import conftest, helpers as h, windows
    dialogs.set_test_responder(conftest.responder)
    mp = pytest.MonkeyPatch()
    conftest._install_stubs(mp, out)

    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        errors.append(text)
        log("ERROR в слоте Qt:\n" + text)

    sys.excepthook = hook
    screen = app.primaryScreen()
    log(f"экран {screen.geometry().width()}×{screen.geometry().height()} DPR {screen.devicePixelRatio()}")

    def grab(window):
        """Снимок в физических пикселях экрана (offscreen-окно может не знать DPR экрана)."""
        pixmap = window.grab()
        ratio = (window.screen() or app.primaryScreen()).devicePixelRatio()
        if pixmap.devicePixelRatio() + 1e-6 < ratio:
            from PySide6 import QtCore, QtGui
            size = window.size()
            pixmap = QtGui.QPixmap(round(size.width() * ratio), round(size.height() * ratio))
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(QtCore.Qt.GlobalColor.transparent)
            window.render(pixmap)
        return pixmap

    def snap(window, folder: Path, name: str):
        h.process_events()
        stem = name.replace(":", "_").replace(" ", "_")
        file, n = folder / f"{stem}.png", 1
        while file.exists():
            n += 1
            file = folder / f"{stem}_{n}.png"
        grab(window).save(str(file))
        g = window.frameGeometry()
        problems = h.size_problems(window)
        log(f"SNAP {file.name}: {g.width()}×{g.height()} at {g.x()},{g.y()} "
            f"min {window.minimumSize().width()}×{window.minimumSize().height()}"
            + (" — " + "; ".join(problems) if problems else ""))

    from common.secrets import DEFAULT_KEY, Secrets
    from common.settings import update_config_param
    for mode in args.theme or THEMES:
        folder = out / mode
        folder.mkdir(parents=True, exist_ok=True)
        theme.set_mode(mode)
        log(f"== тема {mode}")
        # Регистрация: до создания пользователя (в первой теме пользователя ещё нет)
        if mode == (args.theme or THEMES)[0] and not (args.group and "main" not in args.group):
            try:
                window = h.show(main.MainWindow())
                snap(window, folder, "main_" + windows.window_id(window))
            except Exception:  # noqa: BLE001
                hook(*sys.exc_info())
            h.close_all_windows()
            update_config_param("name", "Тестовый пользователь")
            update_config_param("email", "")
            update_config_param("company", "")
            update_config_param("password", DEFAULT_KEY, password="")
            Secrets.password = ""
        for group in args.group or list(windows.GROUPS):
            try:
                opened = windows.open_group(group)
            except Exception:  # noqa: BLE001
                hook(*sys.exc_info())
                h.close_all_windows()
                continue
            for window in sorted(opened, key=windows.window_id):
                name = f"{group}_{windows.window_id(window)}"
                try:
                    snap(window, folder, name)
                    tabs = [t for t in window.findChildren(h.QtWidgets.QTabWidget) if t.isVisibleTo(window)]
                    for tab in tabs[:1]:  # вкладки главной панели окна
                        for i in range(1, tab.count()):
                            tab.setCurrentIndex(i)
                            snap(window, folder, f"{name}_tab{i}")
                        tab.setCurrentIndex(0)
                except Exception:  # noqa: BLE001
                    hook(*sys.exc_info())
            h.close_all_windows()
    log(f"DONE, ошибок: {len(errors)}")
    log_file.close()
    sys.stdout.flush()
    os._exit(1 if errors else 0)  # без деструкторов Qt в произвольном порядке


def main_cli(argv=None) -> int:
    args = parse_args(argv)
    return worker(args) if args.worker else run_profiles(args)


if __name__ == "__main__":
    sys.exit(main_cli())
