"""Совместимость: экран «Проекты» переехал в пакет :mod:`windows.projects`.

Модуль реэкспортирует прежние имена, чтобы не ломать импорты (``from projects import Projects_Ui`` в main.py,
скрипты скриншотов). Новый код импортирует из ``windows.projects.*``.
"""
from windows.projects.about import AppInfoDialog, UserProfileDialog
from windows.projects.chart import ChartData, IterationChart
from windows.projects.iteration import IterationSection
from windows.projects.project_dialogs import ProjectDialog
from windows.projects.recipe_card import AddTile, RecipeCard
from windows.projects.screen import ProjectsScreen, Projects_Ui
from windows.projects.search import SearchField

# Прежние имена классов
Iteration = IterationSection
Recepture = RecipeCard
AddButtonIteration = AddTile
AddProjectWindow = ProjectDialog
DrawGraf = IterationChart
WindowSettings = UserProfileDialog
ApplicationInfo = AppInfoDialog


class EditProjectWindow(ProjectDialog):
    """``EditProjectWindow(project_name)`` — диалог изменения проекта."""

    def __init__(self, project_name, parent=None, rename_guard=None):
        super().__init__(parent, project_name, rename_guard=rename_guard)


def __getattr__(name):
    # Раньше projects импортировал окно рецептуры; оставляем ленивый доступ без цикла импортов.
    if name in ("ReceptureWindow", "ReceptureDataModel"):
        import recepture
        return getattr(recepture, name)
    raise AttributeError(name)


__all__ = [
    "Projects_Ui", "ProjectsScreen", "IterationSection", "RecipeCard", "AddTile", "ProjectDialog",
    "EditProjectWindow", "IterationChart", "ChartData", "UserProfileDialog", "AppInfoDialog", "SearchField",
    "Iteration", "Recepture", "AddButtonIteration", "AddProjectWindow", "DrawGraf", "WindowSettings",
    "ApplicationInfo",
]
