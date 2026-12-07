"""Совместимость: карточка компонента переехала в ``windows.lab.component_card``.

``CustomEntry``/``CustomCombobox`` по-прежнему импортируют отсюда ``projects`` и ``recepture``.
"""
from common.ui_elements import CustomCombobox, CustomEntry
from windows.lab.component_card import ComponentCard, EditComponentCard, display_label

__all__ = ["ComponentCard", "EditComponentCard", "CustomEntry", "CustomCombobox", "display_label"]
