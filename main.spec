# -*- mode: python ; coding: utf-8 -*-
# Сборка (PyInstaller 6+):  pyinstaller --noconfirm main.spec
#
# Результат — приложение «одной папкой» (one-folder):
#   Windows: dist/ЛКМщик/ЛКМщик.exe   (+ dist/ЛКМщик/_internal)
#   Linux:   dist/ЛКМщик/ЛКМщик
#   macOS:   dist/ЛКМщик.app           (собирается только на macOS)
#
# images/ и files/ — ресурсы программы (только чтение).
# defaults/ — данные по умолчанию, которые при первом запуске копируются
# в папку данных пользователя (см. common/paths.py).
import os
import shutil
import subprocess
import sys
from pathlib import Path

APP_NAME = 'ЛКМщик'
BUNDLE_ID = 'ru.lkmshik.houseofpaint'
APP_VERSION = '2.1'

ROOT = Path(SPECPATH)
IS_MAC = sys.platform == 'darwin'
IS_WIN = sys.platform == 'win32'


def make_icns(png: Path, out_dir: Path):
    """images/icon.png -> .icns через sips + iconutil (только macOS). None, если не вышло."""
    if not (IS_MAC and shutil.which('sips') and shutil.which('iconutil')):
        return None
    iconset = out_dir / 'icon.iconset'
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir(parents=True)
    try:
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                px = size * scale
                name = f'icon_{size}x{size}{"@2x" if scale == 2 else ""}.png'
                subprocess.run(['sips', '-z', str(px), str(px), str(png), '--out', str(iconset / name)],
                               check=True, stdout=subprocess.DEVNULL)
        icns = out_dir / 'icon.icns'
        subprocess.run(['iconutil', '-c', 'icns', str(iconset), '-o', str(icns)], check=True)
        return str(icns)
    except (OSError, subprocess.CalledProcessError) as e:
        print(f'WARNING: не удалось сделать icon.icns: {e}')
        return None


def default_data():
    """Данные по умолчанию для первого запуска -> defaults/ внутри сборки."""
    result = []
    for name in ('reactives.db', 'import.xlsx'):
        if (ROOT / name).is_file():
            result.append((str(ROOT / name), 'defaults'))
    for project in ('Примеры', 'Тарировочные_кривые'):
        folder = ROOT / 'saves' / project
        if folder.is_dir():
            result.append((str(folder), f'defaults/saves/{project}'))
    return result


if IS_WIN:
    icon = str(ROOT / 'images' / 'icon.ico')
elif IS_MAC:
    icon = make_icns(ROOT / 'images' / 'icon.png', Path(workpath))
else:
    icon = None

a = Analysis(
    [str(ROOT / 'main.py')],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / 'images'), 'images'), (str(ROOT / 'files'), 'files')] + default_data(),
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'pytest', 'tests', 'PyQt6', 'PySide2', 'PySide6'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,      # one-folder: библиотеки собирает COLLECT
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                  # UPX ломает подпись на macOS и часто ловится антивирусами
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name=f'{APP_NAME}.app',
        icon=icon,
        bundle_identifier=BUNDLE_ID,
        version=APP_VERSION,
        info_plist={
            'CFBundleName': APP_NAME,
            'CFBundleDisplayName': APP_NAME,
            'CFBundleShortVersionString': APP_VERSION,
            'CFBundleVersion': APP_VERSION,
            'CFBundleDevelopmentRegion': 'ru',
            'NSHighResolutionCapable': True,
            # Интерфейс рассчитан на светлую тему (жёстко заданные цвета в стилях)
            'NSRequiresAquaSystemAppearance': True,
            'LSApplicationCategoryType': 'public.app-category.productivity',
            'LSMinimumSystemVersion': '10.15',
            'NSHumanReadableCopyright': 'CC BY-NC 4.0',
        },
    )
