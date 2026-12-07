# Выбор UI-фреймворка для «ЛКМщика»

*Дата исследования: декабрь 2026. Версии и даты взяты с PyPI, qt.io и из документации проектов (ссылки ниже).
Пометка **[не проверено]** означает оценку по опыту без подтверждающего источника.*

## TL;DR

**Рекомендация: перейти с PyQt5 на PySide6 (Qt 6.12 LTS)** и одновременно переделать визуальный слой:
единые дизайн-токены (светлая/тёмная тема), стиль `Fusion` + QSS, модель/представление вместо
таблиц из виджетов-строк. Это единственный вариант, который одновременно:

- сохраняет всё, что уже умеет приложение (редактируемые таблицы, комплитеры, drag&drop, matplotlib) без переписывания логики;
- снимает лицензионный конфликт: PyQt5/PyQt6 — GPLv3, что несовместимо с CC BY-NC; PySide6 — LGPLv3;
- уходит с Qt 5.15, у которого больше нет открытых исправлений;
- переносится механически за 1–2 недели, а затем UI можно улучшать экран за экраном.

Веб-интерфейс (pywebview + HTML/JS) — достойный второй вариант, если владелец хочет «вид как у
современного веб-приложения» и готов вести две кодовые базы (Python + JS). Но это полный
переписывающий проект UI (оценка 2–3 месяца), а выигрыш во внешнем виде, как показали прототипы,
достижим и на Qt.

![PySide6, macOS Retina](ui-framework/pyside6-macos-native.png)

---

## 1. Сравнение

Оценки: ✅ хорошо, ⚠️ с оговорками, ❌ плохо / не подходит.

| Критерий | PySide6 | PyQt6 | PyQt5 (остаться) | Flet | pywebview + HTML/JS | NiceGUI (native) | Toga/BeeWare | Kivy/KivyMD | Dear PyGui |
|---|---|---|---|---|---|---|---|---|---|
| Последняя версия | 6.12.1 (01.12.2026) | 6.12.1 (14.11.2026) | 5.15.11 (07.2024, последняя) | 1.1.4 (26.11.2026) | 6.2.1 (04.2026) | 4.1.0 (24.11.2026) | 0.5.7 (10.2026), до 1.0 | Kivy 2.3.2 (11.2026), KivyMD 2.0.0 | 2.3.1 (05.2026) |
| Лицензия | LGPLv3 ✅ | GPLv3 / коммерч. ❌ | GPLv3 / коммерч. ❌ | Apache-2.0 ✅ | BSD-3 ✅ | MIT ✅ | BSD-3 ✅ | MIT ✅ | MIT ✅ |
| Wheel под Python 3.15 (проверено `pip`) | ✅ abi3 universal2 | ✅ abi3 universal2 | ⚠️ abi3, только arm64 | ✅ (pure) | ✅ установился | ✅ (pure) | ✅ (pure) | ❌ Kivy нет wheel | ❌ нет wheel |
| Нативность / HiDPI | ✅ HiDPI всегда включён в Qt 6, системные диалоги | ✅ | ⚠️ HiDPI вручную, Qt 5 не знает новых ОС | ⚠️ Material/Cupertino, не нативно; HiDPI ✅ | ⚠️ веб-вид; HiDPI ✅ | ⚠️ веб-вид (Quasar) | ✅ полностью нативно | ❌ свой OpenGL-рендер | ❌ GPU immediate-mode |
| Таблицы (сотни строк, редактирование, drag&drop, комплитер) | ✅ QTableView + делегаты + QCompleter | ✅ | ✅ | ⚠️ DataTable/DataTable2 — нет проверенной встроенной правки ячеек и перетаскивания | ✅ через JS-грид (AG Grid, Tabulator) | ✅ `ui.aggrid` [не проверено в native] | ❌ нет правки ячеек, сортировки, перетаскивания | ❌ нет зрелого редактируемого грида | ⚠️ быстрые таблицы, но всё вручную |
| matplotlib | ✅ `backend_qtagg`, код переносится как есть | ✅ | ✅ | ⚠️ `MatplotlibChart` (есть открытый баг с зависанием) | ⚠️ SVG/PNG, без зума; либо Plotly/ECharts | ✅ `ui.matplotlib`, `ui.plotly` | ⚠️ toga-chart [не проверено] | ⚠️ сторонний виджет | ❌ только картинкой; есть свой ImPlot |
| Тёмная/светлая тема | ✅ палитра+QSS, `setColorScheme` (Qt ≥ 6.8) | ✅ | ⚠️ только вручную | ✅ встроено | ✅ CSS-переменные | ✅ встроено | ✅ следует системе | ⚠️ KivyMD | ⚠️ вручную |
| Упаковка | PyInstaller / `pyside6-deploy` (Nuitka); **.app 115 МБ** (замер) | PyInstaller | PyInstaller (как сейчас) | `flet build` (нужен Flutter SDK) | PyInstaller; **.app 61 МБ** (замер) | `nicegui-pack` (PyInstaller) | Briefcase: .msi/.app, подпись и нотаризация встроены | PyInstaller | PyInstaller |
| Зрелость / поддержка | ✅ официальная привязка Qt Company, LTS до 2031 | ✅ Riverbank | ❌ Qt 5.15 без открытых исправлений | ⚠️ 1.0 вышел в 09.2026, переписан с нуля | ✅ стабилен, но небольшая команда | ✅ активная разработка | ⚠️ до 1.0 | ⚠️ KivyMD 2.0 ломает API | ❌ фактически один разработчик |
| Цена миграции с ~9 тыс. строк PyQt5 | **1–2 нед.** механики + редизайн по экранам | 1–2 нед. | 0 | полная переделка UI | полная переделка UI + JS | полная переделка UI | полная переделка UI | полная переделка UI | полная переделка UI |
| Удобство разработки | ✅ Qt Designer, огромная документация | ✅ | ✅ | ✅ hot reload, только Python | ⚠️ два языка, но DevTools и любая веб-библиотека | ✅ только Python | ⚠️ мало виджетов | ⚠️ свой язык KV | ⚠️ всё вручную |

### Ключевые выводы по каждому варианту

**PySide6.** Версия 6.12.1 от 1 декабря 2026, Python 3.10–3.15 ([PyPI](https://pypi.org/project/PySide6/)).
Вышла вместе с Qt 6.12 — текущим LTS, поддержка до сентября 2031
([qt.io: последние релизы](https://www.qt.io/development/qt-framework/latest-releases),
[таблица релизов Qt](https://doc.qt.io/qt-6/qt-releases.html); в таблице колонка LTS для 6.12 почему-то «No» — вероятно, опечатка).
Это крупный релиз ([блог Qt for Python 6.12](https://www.qt.io/blog/qt-for-python-release-6.12-is-here)).
`pyside6-deploy` с 6.12 по умолчанию собирает standalone, а не onefile, и настраивается через pyproject.toml
([документация](https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-deploy.html)).
matplotlib поддерживает PySide6 через `backend_qtagg`, привязка выбирается переменной `QT_API`
([документация matplotlib](https://matplotlib.org/stable/api/backend_qt_api.html)).
Лицензия LGPLv3. Подходит для распространения под CC BY-NC при динамической линковке: PyInstaller в режиме onedir
оставляет библиотеки Qt отдельными файлами, которые можно заменить. Нужно приложить текст LGPL и указать на исходники Qt.
*(Это не юридическая консультация.)*

**PyQt6.** Версия 6.12.1, wheel `cp310-abi3`, в том числе win_arm64 и macOS universal2
([PyPI](https://pypi.org/project/PyQt6/)). Технически почти то же, что PySide6, но лицензия **GPLv3 или коммерческая**.
GPL требует распространять производное ПО под GPL-совместимой лицензией. CC BY-NC с запретом коммерческого
использования GPL-несовместима. Значит, без покупки лицензии Riverbank PyQt — конфликт.
**Это касается и нынешнего PyQt5.**

**PyQt5 (остаться).** 5.15.11 от июля 2024 — последний релиз ([PyPI](https://pypi.org/project/PyQt5/)).
Открытая поддержка Qt 5.15 закончилась с выходом Qt 6. Платная поддержка закончилась в мае 2025,
дальше только платное Extended Security Maintenance
([qt.io](https://www.qt.io/blog/extended-security-maintenance-for-qt-5.15-begins-may-2025),
[qt.io](https://www.qt.io/blog/qt-5.15-extended-support-for-subscription-license-holders)).
Чем это грозит:

- новые версии macOS и Windows будут ломать мелочи, и исправлять их никто не будет;
- HiDPI и тёмную тему придётся делать вручную;
- на macOS есть только arm64-wheel, без universal2.

**Flet.** Версия 1.0 вышла в сентябре 2026 и переписана с нуля, сейчас актуальна 1.1.4
([PyPI](https://pypi.org/project/flet/),
[обзор релиза 1.0](https://www.marktechpost.com/2026/09/20/flet-1-0-released-build-production-web-desktop-and-mobile-apps-in-python-only/),
[runtimewire](https://runtimewire.com/article/flet-1-0-python-cross-platform-apps-feodor-fitsner)).
Плюсы: красивый Material/Cupertino «из коробки», тёмная тема и hot reload.
Минусы именно для нашего приложения:

- таблицы — `DataTable`/`DataTable2` ([docs](https://docs.flet.dev/datatable2)); проверенных встроенных правки ячеек, виртуализации и перетаскивания строк нет;
- `MatplotlibChart` есть ([docs](https://docs.flet.dev/charts/matplotlib_chart)), но с открытым багом зависания ([#6709](https://github.com/flet-dev/flet/issues/6709));
- `flet build` требует Flutter SDK;
- упакованное приложение несёт свой Python 3.12–3.14.

Экосистема после переписывания ещё молодая.

**pywebview + HTML/JS.** Версия 6.2.1, BSD-3 ([PyPI](https://pypi.org/project/pywebview/)).
Использует системный движок: WebView2 на Windows и WKWebView на macOS, поэтому бандл маленький.
Любой веб-грид (AG Grid Community, Tabulator) закрывает требования к таблицам с запасом,
графики можно делать на Plotly/ECharts или оставить matplotlib в SVG.
Цена — второй язык и второй стек (JS/CSS, возможно сборщик). Отладка моста JS↔Python неудобнее.
На Windows внешний вид зависит от наличия WebView2 Runtime. В классификаторах PyPI указаны Python до 3.13,
но на 3.15 библиотека у нас установилась и работает (проверено на macOS).

**NiceGUI (native mode).** Версия 4.1.0, MIT, Python 3.11–3.15 ([PyPI](https://pypi.org/project/nicegui/)).
`ui.run(native=True)` — это тот же pywebview, но поверх локального сервера FastAPI
([документация](https://nicegui.io/documentation/section_configuration_deployment)).
Плюс: всё на Python, есть `ui.aggrid` и `ui.matplotlib`/`ui.plotly`.
Минусы: лишний слой (веб-сервер внутри десктоп-приложения) и известные проблемы native-режима — пустое окно, зависимость от .NET на Windows
([#1674](https://github.com/zauberzeug/nicegui/discussions/1674), [#3815](https://github.com/zauberzeug/nicegui/issues/3815)).
Хороший кандидат, если однажды понадобится и веб-версия.

**Toga / BeeWare.** Toga 0.5.7, Briefcase 0.4.7 ([PyPI toga](https://pypi.org/project/toga/),
[PyPI briefcase](https://pypi.org/project/briefcase/)). Плюсы: по-настоящему нативные виджеты, лучшая история упаковки и
подписи (Briefcase). Но у `Table` нет правки ячеек, сортировки и перетаскивания
([документация Table](https://toga.beeware.org/en/stable/reference/api/widgets/table.html)) — а это основа нашего приложения.
Не подходит.

**Kivy / KivyMD.** Kivy 2.3.2, wheel до cp314; под **3.15 wheel нет** ([PyPI](https://pypi.org/project/Kivy/), проверено `pip`).
KivyMD 2.0.0 есть на PyPI и ломает API ([changelog](https://kivymd.readthedocs.io/en/latest/changelog/index.html)).
Рендер свой, на OpenGL, ориентирован на мобильные устройства и не выглядит нативно на десктопе. Зрелого редактируемого грида нет.
Не подходит.

**Dear PyGui.** Версия 2.3.1, **wheel под 3.15 нет** (проверено `pip`), wheel для macOS есть только под arm64
([PyPI](https://pypi.org/project/dearpygui/)). Почти весь код пишет один разработчик, около 300 открытых issues
([GitHub](https://github.com/hoffstadt/DearPyGui), [repopilot](https://repopilot.app/r/hoffstadt/dearpygui)).
Фреймворк хорош для инструментов реального времени, но не для форм и офисных таблиц. Не подходит.

**Упаковка в целом.** PyInstaller 6.22.3 поддерживает Python 3.8–3.15 ([PyPI](https://pypi.org/project/pyinstaller/)).
Для macOS при любом фреймворке, кроме Briefcase, `codesign` + `notarytool` нужно настраивать самостоятельно
(нужен Apple Developer ID, 99 $/год). Для Windows без подписи SmartScreen будет предупреждать при первом запуске.

---

## 2. Прототипы

Оба прототипа реализуют один и тот же экран — окно рецептуры — на общих фейковых данных
(`prototypes/fake_data.py`). Модули приложения они не импортируют.

| | PySide6 | pywebview |
|---|---|---|
| Код | `prototypes/pyside6/recipe_window.py` (~400 строк) | `prototypes/pywebview/app.py` (~110) + `web/index.html` (~150) |
| Python | 3.15.2 (Homebrew), PySide6-Essentials 6.12.1, matplotlib 3.11.2 | 3.15.2, pywebview 6.2.1, pyobjc-core 13.1 |
| Headless-запуск | ✅ `QT_QPA_PLATFORM=offscreen`, smoke-тест модели (вставка, правка, перемещение, удаление, смена темы) | ⚠️ headless нет; Python-API проверен `smoke_test.py`, окно запускалось на macOS, снимок WKWebView через PyObjC |
| Нативный запуск на macOS | ✅ Retina-скриншот 2560×1520 | ✅ |
| Сборка PyInstaller (macOS, onedir `.app`) | ✅ 115 МБ, запускается | ✅ 61 МБ, запускается (после явного импорта `backend_svg`) |
| Windows | не проверялось | не проверялось |

Что есть в обоих:

- таблица компонентов: номер, бейдж категории, название с автодополнением, количество в г, массовая доля;
- кнопки «Добавить», «Удалить», «↑», «↓» и перетаскивание строк мышью;
- итоговая масса;
- панель расчётных параметров с единицами: стоимость, плотность, доля нелетучих по массе и объёму, маслоёмкость, ОКП, КОКП, ОКП/КОКП;
- log-log график вязкости с аппроксимацией степенным законом;
- переключатель темы.

### PySide6

| Светлая (offscreen) | Тёмная (offscreen) |
|---|---|
| ![](ui-framework/pyside6-light.png) | ![](ui-framework/pyside6-dark.png) |

Заметки:

- Современный вид дают ~40 строк QSS на дизайн-токенах, «карточки» с тенью и бейджи категорий,
  которые рисуются `QPainter` (чёткие на Retina, без PNG). Стиль `Fusion` даёт одинаковую отрисовку на Windows и macOS.
- `QAbstractTableModel` + `QTableView` вместо строк-виджетов: сотни строк без тормозов, клавиатурная навигация,
  перетаскивание через `InternalMove`.
  В текущем `recepture.py` строки рецептуры — отдельные виджеты (`category_icon`, `number_l`, `name_comp`, `amount`).
  Именно это место стоит переписать при миграции.
- `QCompleter` с `MatchContains` ищет по подстроке, например «тит» → «Диоксид титана».
- `styleHints().setColorScheme()` (Qt ≥ 6.8) переключает и системный заголовок окна.
- Мелкие грабли: при размере шрифта в QSS (`px`) `pointSizeF()` возвращает −1, поэтому в делегатах использовать `setPixelSize`.

### pywebview (HTML/CSS/JS)

| Светлая (macOS) | Тёмная (macOS) |
|---|---|
| ![](ui-framework/pywebview-light.png) | ![](ui-framework/pywebview-dark.png) |

Заметки:

- Вёрстка, тема на CSS-переменных и HTML5 drag&drop заняли меньше кода, чем в Qt. Внешне результат практически идентичен.
- Автодополнение через `<datalist>` выглядит по-разному в WebKit и Chromium. Для продакшена понадобится
  JS-компонент: Tom Select, AG Grid с cell editor. Значит, появятся npm-зависимости и сборка.
- График — тот же код matplotlib, но вывод в SVG, без зума и панорамирования.
  Интерактивность потребует Plotly/ECharts, то есть переписывания графиков.
- Проблемы при сборке: PyInstaller не подхватил `matplotlib.backends.backend_svg`, и в собранном `.app` график молча не рисовался.
  Это типичная проблема гибридного стека — ошибка уходит в лог Python, а UI остаётся пустым.
- Выигрыш по размеру (61 против 115 МБ) даёт системный WebView, а не отсутствие Qt.

---

## 3. Рекомендация и план миграции

**Выбор: PySide6 6.12 (LTS) + собственная тема на дизайн-токенах.**

Почему не веб-стек: главное требование — «выглядеть и работать хорошо на Windows и macOS».
Прототип показывает, что Qt 6 + QSS этого достигает. Переход на HTML/JS означал бы переписать ~5 тыс. строк UI
и поддерживать второй язык, и всё это ради внешнего вида, который достигается и так.
К веб-варианту (pywebview или NiceGUI) стоит вернуться, только если появится требование веб-версии или мобильного доступа.

### Фазы

| # | Фаза | Содержание | Оценка |
|---|---|---|---|
| 0 | Подготовка | Ветка; расчётный слой уже выносится в `calc/` (идёт параллельно); smoke-тесты UI на `pytest-qt` в offscreen для основных окон | 2–3 дня |
| 1 | Механический перенос PyQt5 → PySide6 | `PyQt5` → `PySide6`; `pyqtSignal` → `Signal` (4 места); короткие enum → полные (`Qt.AlignLeft` → `Qt.AlignmentFlag.AlignLeft`, в PySide6 короткие пока работают, но лучше сразу); `backend_qt5agg` → `backend_qtagg` (1 место); `QAction`/`QShortcut` и `exec_` в коде не используются — правок не требуют; правка `main.spec` | 3–5 дней |
| 2 | Тема и дизайн-система | Вынести 63 вызова `setStyleSheet` в один модуль `common/theme.py`: токены (цвета, отступы, радиусы) → QSS + палитра; светлая/тёмная, следование системной (`colorScheme`); шрифт — системный (SF / Segoe UI Variable) | 1 неделя |
| 3 | Окно рецептуры | Таблица компонентов на `QAbstractTableModel` + делегаты (комплитер, бейдж категории, числовой редактор); drag&drop; панель свойств карточками; графики matplotlib в цветах темы | 1,5–2 недели |
| 4 | Остальные окна | Сетка проектов (`projects.py`), таблица реагентов (`newReactives.py` — уже `QAbstractTableModel`), карточка реагента (`component_card.py`), мелкие диалоги расчётов | 2–3 недели |
| 5 | Упаковка и выпуск | PyInstaller onedir (или `pyside6-deploy`), универсальный `.app`, подпись и нотаризация (Developer ID), Windows-инсталлятор (Inno Setup/MSIX), файлы LGPL в комплекте; CI-сборка на GitHub Actions для `windows-latest` и `macos-latest` | 1 неделя |

**Итого: ~6–9 недель** одного разработчика с частичной занятостью. Фаза 1 сама по себе даёт работающее приложение на Qt 6
(HiDPI, свежая macOS, LGPL), поэтому её можно выпустить отдельно.

### Риски

- **Лицензия.** Сейчас PyQt5 (GPL) + CC BY-NC — формальный конфликт. PySide6 его снимает, но нужно соблюдать LGPL:
  onedir, без статической линковки, текст лицензии в дистрибутиве.
- **Нативность против «единого вида».** Стиль Fusion + QSS одинаков на обеих ОС, но не идентичен системному.
  Если владелец хочет «как у macOS», придётся оставить стиль `macos`/`windows11` и ограничиться палитрой. Решить на фазе 2.
- **QSS и производительность.** Тяжёлые QSS на больших таблицах замедляют отрисовку. Для таблиц рисовать делегатами, а не стилями ячеек.
- **matplotlib и тёмная тема.** Цвета фигур нужно перерисовывать при смене темы; в прототипе это уже сделано.
- **Подпись macOS.** Без Developer ID и нотаризации Gatekeeper блокирует запуск скачанного `.app`. Это затраты (99 $/год) и настройка CI.
- **Размер бандла.** ~115 МБ на macOS. Если нужно меньше: `PySide6-Essentials` вместо полного PySide6 (уже в прототипе),
  исключать ненужные модули Qt, рассмотреть `pyside6-deploy` (Nuitka).
- **Не проверено на Windows.** Оба прототипа запускались только на macOS (Apple Silicon). До начала фазы 3 стоит
  запустить `prototypes/pyside6` на Windows 11 с масштабом 125–150 %.
- **Python 3.15.** У всех выбранных библиотек есть wheel. У Kivy и Dear PyGui wheel нет — ещё один довод против них.
