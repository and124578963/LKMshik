"""«Сохранить как…»: итерация проекта и новое название, ошибки — под полями (U-14)."""
from typing import Callable, List

from PySide6 import QtWidgets
from sqlitedict import SqliteDict

from common import dialogs, paths, theme
from windows.recipe.tools.base import ToolDialog


class SaveAsWindow(ToolDialog):
    def __init__(self, parent, project: str, iteration: str, save_callback: Callable[[str, str], None]):
        super().__init__(parent, "Сохранить рецептуру как")
        self.project = project
        self.iteration = iteration
        self.parent_obj = parent
        self.save_callback = save_callback
        self.setModal(True)
        self.errors = dialogs.FieldErrors()

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        form = QtWidgets.QFormLayout()
        self.iter_c = QtWidgets.QComboBox(self)
        self.iter_c.addItems(self.get_list_iter())
        self.iter_c.setCurrentText(self.iteration)
        self.iter_c.setAccessibleName("Итерация")
        form.addRow("Итерация:", self.iter_c)
        self.name_e = QtWidgets.QLineEdit(self)
        self.name_e.setPlaceholderText("Название новой рецептуры")
        self.name_e.setMinimumWidth(280)
        current = getattr(getattr(parent, "recepture_data", None), "name", "")
        if current:
            self.name_e.setText(f"{current} (копия)")
            self.name_e.selectAll()
        form.addRow("Название:", self.name_e)
        layout.addLayout(form)

        buttons = QtWidgets.QDialogButtonBox(self)
        self.save_b = buttons.addButton("Сохранить", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        theme.set_variant(self.save_b, "primary")
        self.save_b.setDefault(True)
        cancel = buttons.addButton("Отмена", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        self.save_b.clicked.connect(self.save)
        cancel.clicked.connect(self.reject)
        layout.addWidget(buttons)
        self.fit_to_screen(460, 170)

    def get_list_iter(self) -> List[str]:
        return paths.list_iterations(self.project)

    def get_list_recepture(self, iteration) -> List[str]:
        with SqliteDict(paths.saves_path(self.project, iteration)) as mydict:
            return list(mydict.keys())

    def save(self):
        self.errors.clear()
        iteration = self.iter_c.currentText().strip()
        new_name = self.name_e.text().strip()
        if not iteration:
            self.errors.add(self.iter_c, "Выберите итерацию")
        if not new_name:
            self.errors.add(self.name_e, "Укажите название")
        elif iteration and new_name in self.get_list_recepture(iteration):
            self.errors.add(self.name_e, f"В итерации «{iteration}» уже есть рецептура с таким названием")
        if self.errors:
            return
        self.save_callback(iteration, new_name)
        self.accept()
