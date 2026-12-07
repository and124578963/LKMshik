"""Снимает скриншоты всех окон ЛКМщика в offscreen-режиме.
Запуск: cd <копия репо> && QT_QPA_PLATFORM=offscreen python capture.py <profile> <W> <H> <outdir>
"""
import os
import sys
import traceback

profile, W, H, OUT = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, os.getcwd())

import requests


def _no_net(*a, **k):
    raise requests.exceptions.ConnectionError("network disabled in capture")


requests.get = _no_net

from PyQt5 import QtWidgets, QtCore, QtGui

app = QtWidgets.QApplication(sys.argv)

log = open(os.path.join(OUT, "_log.txt"), "w")


def L(*a):
    print(*a)
    print(*a, file=log)
    log.flush()


import newReactives

popup_counter = [0]


def fake_exec(self):
    popup_counter[0] += 1
    self.adjustSize()
    name = f"popup_{popup_counter[0]:02d}"
    try:
        self.show()
        app.processEvents()
        self.grab().save(os.path.join(OUT, name + ".png"))
        L("POPUP", name, self.size().width(), self.size().height(), repr(getattr(self, 'text', '')))
        self.hide()
    except Exception:
        L("popup grab failed", traceback.format_exc())
    return True


newReactives.InfoWindow.exec = fake_exec
newReactives.InfoWindow.exec_ = fake_exec

# QInputDialog / QFileDialog не трогаем

from common.settings import update_config_param
from common.secrets import Secrets
import main

fdb = QtGui.QFontDatabase
L("families with Roboto:", [f for f in fdb().families() if 'Roboto' in f])


def snap(w, name, size=None, top=True):
    try:
        if size:
            w.resize(*size)
        w.show()
        for _ in range(5):
            app.processEvents()
            QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
            app.processEvents()
        pm = w.grab()
        pm.save(os.path.join(OUT, name + ".png"))
        msz = w.minimumSizeHint()
        L("SNAP", name, "size", w.width(), w.height(), "minHint", msz.width(), msz.height(),
          "min", w.minimumSize().width(), w.minimumSize().height())
    except Exception:
        L("FAILED", name, traceback.format_exc())


def safe(name, fn):
    try:
        return fn()
    except Exception:
        L("ERROR in", name, traceback.format_exc())


# 1. register
mw = main.MainWindow()
snap(mw, "01_register")
L("register font:", mw.ui3.activ_l.font().family(), QtGui.QFontInfo(mw.ui3.activ_l.font()).family())

# set a test user in the scratch copy config
update_config_param("name", "Тестовый пользователь")
update_config_param("email", "")
update_config_param("company", "")
update_config_param("password", "Hello, Интерлакокраска!", password="")
Secrets.password = ""

mw2 = main.MainWindow()  # теперь check_created() -> entry
snap(mw2, "02_entry")

# main
mw2.set_state("main")
snap(mw2, "03_projects_empty", (W, H))
pu = mw2.ui2
safe("select", lambda: pu.select_project("Примеры"))
snap(mw2, "04_projects_examples", (W, H))
pu.scrollArea.verticalScrollBar().setValue(pu.scrollArea.verticalScrollBar().maximum())
snap(mw2, "04b_projects_examples_scrolled", (W, H))
safe("select2", lambda: pu.select_project("Тарировочные_кривые"))
snap(mw2, "05_projects_curves", (W, H))
safe("select3", lambda: pu.select_project("Примеры"))

# project menu windows
import projects

safe("add_proj", lambda: pu.add_project())
if projects.AddProjectWindow.instance:
    snap(projects.AddProjectWindow.instance if isinstance(projects.AddProjectWindow.instance, QtWidgets.QWidget) else pu.dialogs[-1], "06_add_project")
    pu.dialogs[-1].close()
else:
    snap(pu.dialogs[-1], "06_add_project")
    pu.dialogs[-1].hide()
projects.AddProjectWindow.instance = None
safe("edit_proj", lambda: pu.edit_project())
if pu.dialogs:
    snap(pu.dialogs[-1], "07_edit_project")
    pu.dialogs[-1].hide()
projects.AddProjectWindow.instance = None

safe("settings", pu.open_settings)
if pu.settings_window: snap(pu.settings_window, "08_app_settings")
safe("info", pu.open_info)
if pu.info_window: snap(pu.info_window, "09_app_info")
safe("search", pu.open_search)
if pu.search_window: snap(pu.search_window, "10_search_by_component")

# graph window for first iteration
try:
    it = pu.list_iter_obj[0]
    it.open_graf_window()
    gw = getattr(it, 'graf_window', None) or getattr(it, 'window', None)
    cand = [w for w in app.topLevelWidgets() if isinstance(w, projects.DrawGraf)]
    if cand:
        snap(cand[-1], "11_iteration_chart")
except Exception:
    L("graf", traceback.format_exc())

# 2. reagents
mc = newReactives.MyComponentsUi()
snap(mc, "20_reagents_solvents", (min(1200, W), min(800, H)))
snap(mc, "20b_reagents_solvents_full", (W, H))
from common.settings import TABLE_DICT
L("families after main:", [f for f in fdb().families() if "Roboto" in f])
for cat in list(TABLE_DICT.values())[1:]:
    if safe("cat" + cat, lambda c=cat: mc.select_category(c)) is None:
        snap(mc, f"21_reagents_{cat}", (W, H))
mc.select_category("Pigments")
safe("add card", mc.open_component_card)
if mc.dialogs:
    card = mc.dialogs[-1]
    snap(card, "22_component_card_new")
    tw = card.findChild(QtWidgets.QTabWidget)
    if tw:
        for i in range(tw.count()):
            tw.setCurrentIndex(i)
            snap(card, f"22_component_card_new_tab{i}")
    card.hide()
try:
    mc.table.setCurrentIndex(mc.table.model().index(0, 1))
    mc.edit_component_card()
    card = mc.dialogs[-1]
    snap(card, "23_component_card_edit")
    card.hide()
except Exception:
    L("edit card", traceback.format_exc())
safe("settings_r", mc.open_settings)
if len(mc.dialogs):
    d = mc.dialogs[-1]
    if isinstance(d, newReactives.SettingsWindow):
        snap(d, "24_reagents_settings")
mc.search_lineEdit.setText("xxxxxxx")
snap(mc, "25_reagents_empty_search", (W, H))
mc.hide()

# 3. recipe window
import recepture

for it_name, rec in [("Пример_итерации_1", "Рецептура_1"), ("Пример_комб_расчета", "База")]:
    tag = "a" if rec == "Рецептура_1" else "b"
    try:
        rw = recepture.ReceptureWindow("Примеры", it_name, rec, project_window=pu)
    except Exception:
        L("recepture", traceback.format_exc())
        continue
    snap(rw, f"30{tag}_recipe_default")
    snap(rw, f"30{tag}_recipe_full", (W, H))
    tw = rw.tabWidget
    for i in range(tw.count()):
        tw.setCurrentIndex(i)
        snap(rw, f"31{tag}_recipe_tab{i}", (W, H))
    tw.setCurrentIndex(0)
    if tag == "a":
        safe("2k", lambda: rw.show_2k(None))
        snap(rw, "32a_recipe_2k", (W, H))
        for meth, nm in [("open_r_settings", "settings_window"), ("open_count_additives", "additive_window"),
                         ("open_count_hardeners", "hardener_window"), ("open_recount_on_maslo", "recount_on_maslo_window"),
                         ("open_count_recepture_const", "count_recepture_constant"),
                         ("open_count_recepture_comb", "count_recepture_combo"),
                         ("open_philums", "philum_window"), ("open_choice_color", "choice_color_window")]:
            safe(meth, getattr(rw, meth))
            w = getattr(rw, nm)
            if w is not None:
                snap(w, f"33_{nm}")
                if nm in ("count_recepture_constant", "count_recepture_combo"):
                    safe("curve", lambda: w.select_curve("Пример ПФ-060 - Диоксид титана"))
                    snap(w, f"33_{nm}_curve")
                w.hide()
        try:
            sa = recepture.SaveAsWindow(rw, "Примеры", it_name, lambda *a: None)
            snap(sa, "34_save_as")
            sa.hide()
        except Exception:
            L("saveas", traceback.format_exc())
        # count all (popups expected)
        safe("count_all", rw.count_all)
        snap(rw, "35_recipe_after_count", (W, H))
    else:
        safe("open_count_recepture_comb", rw.open_count_recepture_comb)
        if rw.count_recepture_combo is not None:
            snap(rw.count_recepture_combo, "36_combo_calc_from_base")
    rw.hide()

# new empty recipe
try:
    rw = recepture.ReceptureWindow("Примеры", "Пример_итерации_1", "Новая", project_window=pu, is_new=True)
    snap(rw, "37_recipe_new_empty")
except Exception:
    L("new recepture", traceback.format_exc())

L("DONE")
log.close()
os._exit(0)
