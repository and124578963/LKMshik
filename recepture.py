"""Совместимость: окно рецептуры переехало в пакет ``windows.recipe`` (docs/code-audit.md, раздел 11).

Прежние имена реэкспортируются, чтобы не ломать импорты (``from recepture import ReceptureWindow``).
Новый код импортирует из ``windows.recipe.*``.
"""
from recipe_model import ReceptureDataModel  # noqa: F401
from windows.recipe.components import (CATEGORY_ICONS as _CATEGORY_ICONS, ComponentRow,  # noqa: F401
                                       CompositionEditor, SearchCombobox, Ui_Component)
from windows.recipe.experiment import ColorPanel, ExperimentTable  # noqa: F401
from windows.recipe.save_as import SaveAsWindow  # noqa: F401
from windows.recipe.tools.additive import CountAdditiveWindow  # noqa: F401
from windows.recipe.tools.color import RecipeColorDialog  # noqa: F401
from windows.recipe.tools.combo import CountReceptureCombo  # noqa: F401
from windows.recipe.tools.curve import CountReceptureConstant  # noqa: F401
from windows.recipe.tools.hardener import CountHardenerWindow  # noqa: F401
from windows.recipe.tools.oil_replace import RecountOnMaslo  # noqa: F401
from windows.recipe.tools.philum import PhilumWindow  # noqa: F401
from windows.recipe.tools.settings import ReceptureSettings  # noqa: F401
from windows.recipe.window import ReceptureWindow  # noqa: F401
from windows.recipe.word_export import WordExport, build_docx  # noqa: F401

# Строки «Эксперимента» раньше были классом ExperimentRow; теперь — ExperimentTable.add_row
ExperimentRow = ExperimentTable
