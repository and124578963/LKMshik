"""U-01: каждое окно помещается в 1280×640 (минимальный размер) и открывается в пределах экрана.

Экран стенда — 1280×720 (FHD при 150 %, самый тесный целевой профиль). Окна, которые ещё не
исправлены, помечены ``xfail(strict=False)`` с причиной: после исправления они просто начнут проходить,
пометку можно снять.
"""
from __future__ import annotations

import pytest

from tests.ui import helpers as h
from tests.ui import windows

KNOWN_BAD: dict = {}  # все окна после редизайна (волна 2) помещаются; новые проблемы — сюда с file:line


def _params():
    for window_id in windows.WINDOWS:
        marks = [pytest.mark.xfail(reason=KNOWN_BAD[window_id], strict=False)] if window_id in KNOWN_BAD else []
        yield pytest.param(window_id, id=window_id, marks=marks)


@pytest.mark.parametrize("window_id", list(_params()))
def test_window_fits_screen(ui_env, window_id):
    window = windows.find_window(window_id)
    problems = h.size_problems(window)
    assert not problems, f"{window_id}: " + "; ".join(problems)


@pytest.mark.parametrize("group", list(windows.GROUPS))
def test_unlisted_windows_fit(ui_env, group):
    """Окна, которых нет в списке (новые после рефакторинга), тоже должны помещаться."""
    problems = {}
    for window in windows.open_group(group):
        window_id = windows.window_id(window)
        if window_id not in windows.WINDOWS:
            found = h.size_problems(window)
            if found:
                problems[window_id] = found
    assert not problems, problems
