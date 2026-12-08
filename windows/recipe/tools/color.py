"""Выбор цвета рецептуры: окно ``ui_elements.ChoiceColor`` с родителем и без пустого цвета.

* окно — дочернее для окна рецептуры (U-27);
* «Сохранить цвет» неактивна, пока цвет не выбран (C-05: раньше уходил ``None``).
"""
from PySide6.QtCore import Qt

from common.ui_elements import ChoiceColor


class RecipeColorDialog(ChoiceColor):
    def __init__(self, recipe_window, callback_color):
        super().__init__(recipe_window, callback_color)
        self.setParent(recipe_window, Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Цвет рецептуры")
        self.button.setEnabled(False)
        self.button.setToolTip("Сначала выберите цвет на одной из вкладок")
        self.resize(380, 380)

    def _picked(self):
        self.button.setEnabled(self.color is not None)

    def set_ral_color(self):
        super().set_ral_color()
        self._picked()

    def set_ncs_color(self):
        super().set_ncs_color()
        self._picked()

    def set_lab_color(self):
        super().set_lab_color()
        self._picked()

    def set_rgb_color(self):
        super().set_rgb_color()
        self._picked()

    def save_color(self):
        if self.color is None:
            return
        self.callback_color(self.color)
        self.close()

    def closeEvent(self, event):
        if getattr(self.parent_window, "choice_color_window", None) is self:
            self.parent_window.choice_color_window = None
        event.accept()
