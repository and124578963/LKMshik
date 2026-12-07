# Прототип окна рецептуры — pywebview + HTML/CSS/JS

Тот же экран, что и в `../pyside6`, но интерфейс — веб-страница (`web/index.html`, чистый JS без
сборщиков и CDN), отображаемая системным движком: WKWebView на macOS, WebView2 (Edge) на Windows.
Python-сторона (`app.py`, класс `Api`) отдаёт данные, считает свойства и рисует график matplotlib в SVG.
Данные фейковые (`../fake_data.py`).

## Запуск

```bash
cd prototypes/pywebview
python3 -m venv .venv            # проверено на Python 3.15.2 (Homebrew), macOS
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
.venv/bin/python app.py --theme dark
```
Windows: нужен WebView2 Runtime (в Windows 10/11 обычно уже установлен) и `pythonnet`
(ставится зависимостью pywebview). На Windows прототип не проверялся.

## Проверка

```bash
.venv/bin/python smoke_test.py                       # Python-API без окна
.venv/bin/python app.py --screenshot shot.png        # только macOS: снимок WKWebView, окно закроется само
```
Headless-режима у pywebview нет: окно ненадолго появляется на экране.

## Сборка

```bash
.venv/bin/pip install pyinstaller
.venv/bin/pyinstaller --windowed --name RecipeWebview --paths .. --add-data "web:web" app.py
```
На macOS `.app` ~61 МБ. Подводный камень, пойманный при проверке: PyInstaller не видит
`matplotlib.backends.backend_svg` — нужен явный импорт (он есть в `app.py`).

## Что показывает

- Мост JS ↔ Python: `window.pywebview.api.calc(rows)` возвращает Promise.
- Автодополнение — `<input list>` + `<datalist>` (внешний вид зависит от движка; для полноценного
  комбобокса нужен JS-компонент, например Tom Select или AG Grid).
- Перетаскивание строк — HTML5 drag&drop; тема — CSS-переменные.
- График — тот же код matplotlib, но вывод в SVG (без интерактивного зума; для него — Plotly/ECharts).
