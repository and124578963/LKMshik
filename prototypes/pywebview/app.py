"""Прототип окна рецептуры: pywebview (WebView2 / WKWebView) + HTML/JS, расчёты и график на Python.

Запуск:  python app.py [--theme light|dark] [--screenshot out.png]
--screenshot сейчас реализован только для macOS (снимок WKWebView через PyObjC).
"""
import argparse
import io
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from fake_data import CATEGORY_BADGES, RECIPE, REAGENTS, SHEAR, VISCOSITY, calc_properties, fit_power_law  # noqa: E402

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import webview  # noqa: E402
from matplotlib.backends import backend_svg  # noqa: E402,F401  — явный импорт, чтобы PyInstaller включил SVG-бэкенд
from matplotlib.figure import Figure  # noqa: E402

COLORS = {
    "light": dict(card="#ffffff", text="#1d2330", muted="#6b7280", border="#e3e6eb", grid="#e5e7eb", accent="#3b6ef5"),
    "dark": dict(card="#1f2229", text="#e6e8ee", muted="#9aa1ad", border="#2d313a", grid="#333844", accent="#5b8cff"),
}


class Api:
    """Методы этого класса доступны из JS как window.pywebview.api.<имя>() и возвращают Promise."""

    def __init__(self, theme):
        self.theme = theme

    def initial_data(self):
        return {
            "rows": [list(r) for r in RECIPE],
            "reagents": {n: v[0] for n, v in REAGENTS.items()},
            "badges": CATEGORY_BADGES,
            "theme": self.theme,
        }

    def calc(self, rows):
        return calc_properties([(n, float(a)) for n, a in rows])

    def chart_svg(self, theme):
        """matplotlib -> SVG: существующий код графиков с аппроксимацией переносится почти как есть."""
        import numpy as np

        t = COLORS.get(theme, COLORS["light"])
        K, n = fit_power_law()
        fig = Figure(figsize=(5, 3), layout="constrained")
        fig.set_facecolor(t["card"])
        ax = fig.add_subplot()
        ax.set_facecolor(t["card"])
        x = np.geomspace(1, 500, 100)
        ax.loglog(SHEAR, VISCOSITY, "o", color=t["accent"], label="эксперимент")
        ax.loglog(x, K * x ** (n - 1), "-", color="#e0533d", label=f"η = {K:.1f}·γ^({n - 1:.2f})")
        ax.set_xlabel("γ, 1/с", color=t["muted"])
        ax.set_ylabel("η, Па·с", color=t["muted"])
        ax.tick_params(colors=t["muted"], which="both")
        for s in ax.spines.values():
            s.set_color(t["border"])
        ax.grid(True, which="major", color=t["grid"], lw=0.6)
        leg = ax.legend(frameon=False, fontsize=9)
        for txt in leg.get_texts():
            txt.set_color(t["text"])
        buf = io.StringIO()
        fig.savefig(buf, format="svg")
        svg = buf.getvalue()
        return svg[svg.index("<svg"):]


def snapshot_macos(window, path, app_quit):
    """Снимок содержимого WKWebView (без прав на запись экрана)."""
    from AppKit import NSBitmapImageRep, NSPNGFileType  # pyobjc, ставится вместе с pywebview на macOS
    from PyObjCTools import AppHelper
    from webview.platforms.cocoa import BrowserView

    wk = BrowserView.instances[window.uid].webview

    def handler(image, error):
        if image is not None:
            rep = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
            rep.representationUsingType_properties_(NSPNGFileType, None).writeToFile_atomically_(path, True)
            print("screenshot:", path)
        else:
            print("snapshot error:", error)
        app_quit()

    AppHelper.callAfter(lambda: wk.takeSnapshotWithConfiguration_completionHandler_(None, handler))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="light", choices=COLORS)
    ap.add_argument("--screenshot")
    args = ap.parse_args()

    api = Api(args.theme)
    window = webview.create_window("Интерьерная ВД-краска — итерация 3", os.path.join(HERE, "web", "index.html"),
                                   js_api=api, width=1280, height=760, min_size=(900, 560))

    def on_loaded():
        if args.screenshot:
            threading.Timer(2.0, lambda: snapshot_macos(window, os.path.abspath(args.screenshot),
                                                        window.destroy)).start()

    window.events.loaded += on_loaded
    webview.start()


if __name__ == "__main__":
    main()
