"""Headless-проверка логики прототипа: QT_QPA_PLATFORM=offscreen python smoke_test.py"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets  # noqa: E402

import recipe_window as rw  # noqa: E402

app = QtWidgets.QApplication(sys.argv)
w = rw.RecipeWindow("light")
m = w.model
n0, total0 = m.rowCount(), m.total()
m.insert(0, "Тальк Finntalc M15", 10.0)
assert m.rowCount() == n0 + 1 and abs(m.total() - total0 - 10) < 1e-9
m.setData(m.index(0, 3), "12,5")
assert m.rows[0][1] == 12.5
m.move_row(0, 3)  # перетаскивание строки 0 перед строкой 3
assert m.rows[2][0] == "Тальк Finntalc M15", m.rows[:3]
m.remove(2)
assert m.rowCount() == n0
w.toggle_theme()
assert w.theme == "dark"
assert w.total_l.text() == f"{total0:.2f} г"
print("OK:", m.rowCount(), "строк, итого", w.total_l.text())
