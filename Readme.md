# House of Paint (ЛКМщик)

## More about it
https://лкмщик.рф

## Preamble
This project was created during my early stages of learning IT, so the code may not be perfect.
If you'd like to contribute to the development of this project, we can start with refactoring. Please contact me, and I'll explain everything.

## Description
This application is designed for paint and coatings laboratories that use chemical raw materials to formulate paint recipes.
The application allows you to:
*   Keep track of reagents in the laboratory.
*   Create paint and coating formulations.
*   Store and visualize information about formulations.
*   Calculate parameters for single-component and two-component formulations.

You can check the source code for security and build the .exe file yourself.

## File Descriptions
*   `main.py`: The main file that initiates the application launch, registration, and password entry windows.
*   `projects.py`: The projects window, displaying a grid of formulations.
*   `recepture.py`: The specific formulation window, where formulations are created and edited.
*   `newReactives.py`: The window displaying a tabular list of reagents in the laboratory.
*   `component_card.py`: The window for adding new and editing existing reagents.
*   `activation.py`: Application activation logic (deprecated).
*   `database.py`: Handles database connection via SQLite.
*   `common/paths.py`: Where resources and user data live (see below).
*   `saves/`: Default projects (examples and calibration curves) copied to the user data folder on first start. The file structure mirrors the SQLite database.
*   `reactives.db`: Default SQLite database for reagents (copied to the user data folder on first start).

## Prerequisites
*   Python 3.11+ (Windows, macOS, Linux). Microsoft Word is not required: export to .docx works via `python-docx`.

## Run from source
macOS / Linux:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```
Windows (PowerShell or cmd):
```bat
py -3 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```
The app can be started from any current directory: images and fonts are found next to the code,
user data lives in the user data folder (see below).

## Where user data lives
Settings (`configuration`), the reagent database (`reactives.db`), projects (`saves/`), backups (`backup/`),
`import.xlsx`, `global_reactives.gdb` and `errors.log` are stored in the per-user data folder:

| OS      | Folder                                              |
|---------|-----------------------------------------------------|
| Windows | `%APPDATA%\LKMshik`                                 |
| macOS   | `~/Library/Application Support/LKMshik`             |
| Linux   | `$XDG_DATA_HOME/LKMshik` (usually `~/.local/share/LKMshik`) |

*   On the first start the folder is filled automatically. If the app finds data of an older version in the
    current directory or next to the executable (`configuration`, `reactives.db`, `saves/`), it **copies** it
    (the old files are not touched). Whatever is still missing is taken from the defaults shipped with the app
    (`reactives.db`, `import.xlsx`, `saves/Примеры`, `saves/Тарировочные_кривые`).
*   The environment variable `LKMSHIK_DATA_DIR` overrides the folder, e.g. to keep working with the data in
    the project folder as before: `LKMSHIK_DATA_DIR=. python main.py` (Windows: `set LKMSHIK_DATA_DIR=.`),
    or for a portable install / tests.
*   On macOS the folder can be opened from the menu «Файл → Открыть папку с данными», and «ЛКМщик → О программе»
    shows its path. The path is also written to the first line of `errors.log`.
*   A backup (`backup/reactives_<date>.db`, `backup/saves_<date>/`) is made when the main window is closed.
*   All path logic is in `common/paths.py`.

## Tests
Calculation tests don't need PyQt5, Windows or the reagent database:
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```
Expected values follow [docs/formulas.md](docs/formulas.md) (formula numbers are referenced in the tests).
Tests marked `xfail` are known bugs; once a bug is fixed, the test starts passing and the `xfail` mark must be removed.

## Build the application
PyInstaller can't cross-compile: build on the OS you are building for.
```bash
python3 -m venv .venv-build
.venv-build/bin/pip install -r requirements.txt pyinstaller      # Windows: .venv-build\Scripts\pip ...
.venv-build/bin/pyinstaller --noconfirm main.spec                 # Windows: .venv-build\Scripts\pyinstaller ...
```
The result is a one-folder app in `dist/`:
*   **Windows:** `dist\ЛКМщик\ЛКМщик.exe` — distribute the whole `dist\ЛКМщик` folder (e.g. zip it or wrap it in an installer).
*   **macOS:** `dist/ЛКМщик.app` — drag it to `/Applications`. The icon is generated from `images/icon.png`
    with `sips`/`iconutil`. The bundle is only ad-hoc signed: on another Mac, Gatekeeper will ask to confirm the
    first launch (right click → Open), or sign/notarize it with your Developer ID.
*   **Linux:** `dist/ЛКМщик/ЛКМщик`.

Images, fonts and the default data are bundled; nothing has to be copied next to the executable.
User data is created in the user data folder on first start (see above).

## Roadmap / To-Do (Priority Tasks)
*   Normalize data in the database.
*   Merge formulations and reagents into a single database.
*   Migrate to SQLAlchemy.

## Contributing
As mentioned, if you're interested in contributing, especially with refactoring, please reach out.

## License

This project is licensed under the **Creative Commons Attribution-NonCommercial 4.0 International License (CC BY-NC 4.0)**.

You are free to:

*   **Share** — copy and redistribute the material in any medium or format.
*   **Adapt** — remix, transform, and build upon the material.

Under the following terms:

*   **Attribution** — You must give appropriate credit, provide a link to the license, and indicate if changes were made. You may do so in any reasonable manner, but not in any way that suggests the licensor endorses you or your use.
*   **NonCommercial** — You may not use the material for commercial purposes.
*   **No additional restrictions** — You may not apply legal terms or technological measures that legally restrict others from doing anything the license permits.

For the full license text, please visit: [https://creativecommons.org/licenses/by-nc/4.0/](https://creativecommons.org/licenses/by-nc/4.0/)

**In simple terms:** You are free to edit the code and use this application for any of your personal purposes. However, you are not permitted to sell the application itself or use it for other commercial purposes. If you share or adapt the code, you must provide appropriate credit to the original author(s) and indicate that it is licensed under CC BY-NC 4.0.
