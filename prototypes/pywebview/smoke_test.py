"""Проверка Python-стороны без окна: python smoke_test.py"""
import app

api = app.Api("light")
d = api.initial_data()
props = api.calc(d["rows"])
assert props[0][0] == "Стоимость" and len(props) == 8, props
for theme in ("light", "dark"):
    assert api.chart_svg(theme).startswith("<svg")
print("OK:", len(d["rows"]), "строк;", ", ".join(f"{l}={v}{u}" for l, v, u in props[:3]))
