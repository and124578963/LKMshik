"""Окно рецептуры и его вспомогательные окна.

    window.py        — ReceptureWindow (тулбар, вкладки, сохранение, закрытие, удаление)
    components.py    — CompositionEditor / ComponentRow (состав), SearchCombobox
    experiment.py    — ExperimentTable, ColorPanel
    properties.py    — PropertiesPanel (расчётные параметры, ошибки расчёта)
    save_as.py       — SaveAsWindow
    word_export.py   — build_docx (без Qt) и WordExport (диалоги)
    ops.py           — чистые операции: формат чисел, пересчёт масс, растворитель, имя файла
    warehouse.py     — списание со склада одной транзакцией с отменой
    tools/           — окна расчётов: additive, hardener, oil_replace, curve, combo, philum, settings, color
"""
