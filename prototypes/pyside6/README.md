# Прототип окна рецептуры — PySide6 (Qt 6)

Один экран: таблица компонентов (автодополнение названия, количество в г, бейдж категории,
добавление/удаление/перемещение строк кнопками и перетаскиванием), итоговая масса,
панель расчётных параметров, график matplotlib с аппроксимацией, светлая/тёмная тема.
Данные фейковые (`../fake_data.py`), модули приложения не импортируются.

## Запуск

```bash
cd prototypes/pyside6
python3 -m venv .venv            # проверено на Python 3.15.2 (Homebrew)
.venv/bin/pip install -r requirements.txt
.venv/bin/python recipe_window.py               # светлая тема
.venv/bin/python recipe_window.py --theme dark
```
Windows: `.venv\Scripts\python recipe_window.py`.

## Проверка без экрана

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python smoke_test.py
QT_QPA_PLATFORM=offscreen .venv/bin/python recipe_window.py --theme dark --screenshot shot.png
```

## Сборка

```bash
.venv/bin/pip install pyinstaller
.venv/bin/pyinstaller --windowed --name RecipePySide6 --paths .. recipe_window.py
```
На macOS получился `.app` размером ~115 МБ (вместе с matplotlib и numpy).

## Что показывает

- `QAbstractTableModel` + `QTableView`: модель/представление, виртуализация строк «бесплатно».
- Делегат `QComboBox` + `QCompleter` с поиском по подстроке (`MatchContains`).
- Делегат-бейдж категории рисуется `QPainter` — чёткий на Retina/HiDPI без PNG-иконок.
- Тема: стиль `Fusion` + палитра + QSS из словаря токенов; `styleHints().setColorScheme()` (Qt ≥ 6.8)
  делает тёмным и системный заголовок окна.
- matplotlib встроен через `backend_qtagg` так же, как в текущем приложении.
