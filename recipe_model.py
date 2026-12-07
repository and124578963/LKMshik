"""Данные рецептуры: загрузка/сохранение в saves/ и пересчёт характеристик через calc.

Модуль не зависит от Qt. Окно рецептуры задаёт режим расчёта м.д.н.в. (solids_mode)
и обработчик ошибок расчёта (on_calc_error).
"""
from decimal import Decimal
from typing import Callable, List, Optional, Tuple

from sqlitedict import SqliteDict

from calc import color as color_kit
from calc.components import Component
from calc.numbers import to_decimal
from calc.recipe import SolidsMode, calculate
from common import paths
from common.secrets import Secrets

# Характеристики calc.recipe.RecipeProperties → атрибуты модели (исторические имена, на них
# завязаны сохранённые файлы, окно проекта и экспорт в Word)
_PROPERTY_ATTRS = {
    "price": "price", "solids": "suhoi", "volume_solids": "volume_suhoi", "density": "density",
    "degree_pigm": "degree_pigm", "okp": "okp", "oil": "oil", "const_pigm": "const_pigm", "kokp": "kokp",
    "okp_kokp": "okp_kokp", "hiding_pigm": "hiding_pigm", "hiding_dry": "hiding_dry",
    "hiding_wet": "hiding_wet", "philum": "philum",
}


class ReceptureDataModel:
    def __init__(self, project, iteration, name):
        self.project = project
        self.iteration = iteration
        self.name = name

        self.not_encoded_projects = ['Тарировочные_кривые', 'Тарировочные кривые', 'Примеры']

        self.project_params = []
        self.project_params_value = []
        self.project_color = "#00ffffff"
        self.recepture_color = "#00ffffff"
        self.password = Secrets.password

        self.component_list = [("", "") for _ in range(7)]
        self.list_comments = ["$None" for _ in range(7)]
        self.category_list = ["" for _ in range(7)]

        self.component_list_2 = [("", "") for _ in range(3)]
        self.list_comments_2 = ["$None" for _ in range(3)]
        self.category_list_2 = ["" for _ in range(3)]

        self.experiment_list = []
        self.list_experiment_status = None
        self.notes = ""

        self.flag_2k = False
        self.price_K = 1.0
        self.accurate_density = 0.0

        self.mass = Decimal(0)
        self.price = Decimal(0)
        self.suhoi = Decimal(0)
        self.degree_pigm = Decimal(0)
        self.oil = Decimal(0)
        self.const_pigm = Decimal(0)
        self.hiding_pigm = Decimal(0)
        self.hiding_wet = Decimal(0)
        self.hiding_dry = Decimal(0)
        self.philum = Decimal(0)
        self.okp = Decimal(0)
        self.kokp = Decimal(0)
        self.okp_kokp = Decimal(0)
        self.hiding_dry = Decimal(0)
        self.density = Decimal(0)
        self.volume_suhoi = Decimal(0)

        self.components: List[Component] = []
        self.solids_mode = SolidsMode.ALL
        self.on_calc_error: Optional[Callable[[str], None]] = None

    def get_density(self):
        if self.accurate_density > 0.0:
            return Decimal(self.accurate_density)
        else:
            return self.density

    def map_encrypt(self, _str):
        _str = str(_str)
        password = Secrets.password
        if self.project not in self.not_encoded_projects and _str != "$None":
            result = Secrets().symmetric_encrypt(_str.encode(), password)
        else:
            result = _str
        return result

    def map_decrypt(self, byte):
        password = Secrets.password
        if self.project not in self.not_encoded_projects and byte != "$None":
            result = Secrets().symmetric_decrypt(byte, password).decode()
        else:
            result = byte
        return result

#TODO: Сохранять категории и загружать
    def load_data(self):
        with SqliteDict(paths.project_params_path(self.project)) as mydict:
            enc_data_params = mydict['params']
            enc_data_params_value = mydict['params_value']
            if self.project not in self.not_encoded_projects:
                for params, params_value in zip(enc_data_params, enc_data_params_value):
                    self.project_params.append(Secrets().symmetric_decrypt(params, self.password).decode())
                    self.project_params_value.append(Secrets().symmetric_decrypt(params_value, self.password).decode())
            else:
                self.project_params = enc_data_params
                self.project_params_value = enc_data_params_value
            self.project_color = mydict.get("project_color", "#00ffffff")


        with SqliteDict(paths.saves_path(self.project, self.iteration)) as mydict:
            data_iteraton = dict(mydict)
            self.data = data_iteraton.get(self.name, None)

            # [0] - реактивы, [1]- масса реактивов, [2] - эксперимент параметры,
            # [3] - полученны значения, [4] - заметки, [5] - ТЗ, [6] - расчетные характеристики,
            # [7] - реактивы 2к, [8] - масса реактивов 2к, [9] - dict params
        if self.data is None:
            empty_exp_value = ("" for _ in self.project_params)
            empty_exp_status = (0 for _ in self.project_params)
            self.experiment_list = list(zip(self.project_params, self.project_params_value, empty_exp_value, empty_exp_status))

            return

        if len(self.data) > 9:
            configs = self.data.pop(9)
            self.price_K = configs.get('price_K', 1.0)
            self.accurate_density = configs.get('accurate_density', 0.0)
            self.list_experiment_status = configs.get('list_experiment_status', [0 for _ in self.data[2]])
            self.recepture_color = configs.get("recepture_color", "#00ffffff")
            list_comments = configs.get("list_comments", ["$None" for _ in self.data[0]])
            list_comments_2 = configs.get("list_comments_2", ["$None" for _ in self.data[0]])
            self.list_comments = list(map(self.map_decrypt, list_comments))
            self.list_comments_2 = list(map(self.map_decrypt, list_comments_2))
            self.okp_kokp = configs.get("okp_kokp", Decimal(0))
            self.volume_suhoi = configs.get("volume_suhoi", Decimal(0))
        else:
            self.price_K = 1.0
            self.accurate_density = 0.0
            self.list_experiment_status = [0 for _ in self.data[2]]
            self.recepture_color = "#00ffffff"
            self.list_comments = ["$None" for _ in self.data[0]]
            self.list_comments_2 = ["$None" for _ in self.data[0]]
            self.okp_kokp = Decimal(0)
            self.volume_suhoi = Decimal(0)

        for i, param in enumerate(self.data):
            self.data[i] = list(map(self.map_decrypt, param))

        self.component_list = list(zip(self.data[0], self.data[1]))
        self.component_list_2 = list(zip(self.data[7], self.data[8]))
        self.experiment_list = list(zip(self.data[2], self.data[5], self.data[3], self.list_experiment_status))
        notes = self.data[4]
        if isinstance(notes, list):
            notes = notes[0]
        self.notes = notes

        # Порядок как в save(): ['Цена','м.д.н.в','СП','ОКП','Масло','Кп','Ср укрыв','Укрыв сух пленки','Филум', 'КОКП', 'Укр мокрой пл', 'плотность']
        properties = self.data[6]
        self.price = properties[0]
        self.suhoi = properties[1]
        self.degree_pigm = properties[2]
        self.okp = properties[3]
        self.oil = properties[4]
        self.const_pigm = properties[5]
        self.hiding_pigm = properties[6]
        self.hiding_dry = properties[7]
        self.philum = properties[8]
        self.kokp = properties[9]
        self.hiding_wet = properties[10]
        self.density = properties[11]

        for comp in self.component_list_2:
            if comp[0] != '' and comp[1] != '':
                self.flag_2k = True

    def save(self, event=None, save_as=None):
        if save_as is not None:
            self.iteration = save_as[0]
            self.name = save_as[1]

        self.all_count()
        # [0] - реактивы, [1]- масса реактивов, [2] - эксперимент параметры,
        # [3] - полученны значения, [4] - заметки, [5] - ТЗ, [6] - расчетные характеристики,
        # [7] - реактивы 2к, [8] - масса реактивов 2к, [9] - dict params
        reactives = []
        reactives_mass = []
        experiment_params = []
        experiment_value = []
        note = self.notes
        needed_experiment_value = []
        properies = []
        reactives_2 = []
        reactives_mass_2 = []
        dict_params = {}
        list_comments = []
        list_comments_2 = []
        list_experiment_status = []
        # print(self.component_list)
        for row in self.component_list:
            if isinstance(row, str):
                reactives.append("")
                reactives_mass.append("")
                list_comments.append(row)
            else:
                reactives.append(row[0])
                reactives_mass.append(row[1])
                list_comments.append("$None")

        for row in self.component_list_2:
            if isinstance(row, str):
                reactives_2.append("")
                reactives_mass_2.append("")
                list_comments_2.append(row)
            else:
                reactives_2.append(row[0])
                reactives_mass_2.append(row[1])
                list_comments_2.append("$None")

        for name, need, value, status in self.experiment_list:
            experiment_params.append(name)
            experiment_value.append(value)
            needed_experiment_value.append(need)
            list_experiment_status.append(status)

        # self.properies=['Цена','м.д.н.в','СП','ОКП','Масло','Кп','Ср укрыв','Укрыв сух пленки','Филум', 'КОКП', 'Укр мокрой пл', 'плотность']
        # old style
        properies = [
            self.price,
            self.suhoi,
            self.degree_pigm,
            self.okp,
            self.oil,
            self.const_pigm,
            self.hiding_pigm,
            self.hiding_dry,
            self.philum,
            self.kokp,
            self.hiding_wet,
            self.get_density(),
        ]

        dict_params['price_K'] = self.price_K
        dict_params['accurate_density'] = self.accurate_density
        dict_params["list_experiment_status"] = list_experiment_status
        dict_params["recepture_color"] = self.recepture_color
        dict_params["list_comments"] = list(map(self.map_encrypt, list_comments))
        dict_params["list_comments_2"] = list(map(self.map_encrypt, list_comments_2))
        dict_params["okp_kokp"] = self.okp_kokp
        dict_params["volume_suhoi"] = self.volume_suhoi

        with SqliteDict(paths.saves_path(self.project, self.iteration)) as mydict:

            # [0] - реактивы, [1]- масса реактивов, [2] - эксперимент параметры,
            # [3] - полученны значения, [4] - заметки, [5] - ТЗ, [6] - расчетные характеристики,
            # [7] - реактивы 2к, [8] - масса реактивов 2к, [9] - dict params
            mydict[self.name] = [list(map(self.map_encrypt, reactives)),
                                 list(map(self.map_encrypt, reactives_mass)),
                                 list(map(self.map_encrypt, experiment_params)),
                                 list(map(self.map_encrypt, experiment_value)),
                                 list(map(self.map_encrypt, [note, ])),
                                 list(map(self.map_encrypt, needed_experiment_value)),
                                 list(map(self.map_encrypt, properies)),
                                 list(map(self.map_encrypt, reactives_2)),
                                 list(map(self.map_encrypt, reactives_mass_2)),
                                 dict_params,
                                 ]
            mydict.commit()

    def delete(self):
        with SqliteDict(paths.saves_path(self.project, self.iteration)) as mydict:
            mydict.pop(self.name)
            mydict.commit()

    def get_count_dict(self) -> dict:
        recepture = self
        map_dict_param = {
            "Цена": recepture.price,
            "Маслоемкость 1-го рода": recepture.oil,
            "Масс.д.н.в": recepture.suhoi,
            "Объем.д.н.в": recepture.volume_suhoi,
            "ОКП": recepture.okp,
            "КОКП": recepture.kokp,
            "ОКП/КОКП": recepture.okp_kokp,
            "Укрывистость пигментов": recepture.hiding_pigm,
            "Укрывистость мокрой пленки": recepture.hiding_wet,
            "Укрывистость сухой пленки": recepture.hiding_dry,
            "Филум пигментов": recepture.philum,
            "Плотность": recepture.get_density(),
            "Степень пигментирования": recepture.degree_pigm,
            "Константа наполнения": recepture.const_pigm,
        }
        return map_dict_param

    def count_mass(self, all=False) -> Decimal:
        components, _ = self.get_actual_data_for_count(all=all)
        self.mass = sum((to_decimal(mass) for _, mass in components), Decimal(0))
        return self.mass

    def get_actual_data_for_count(self, all=False) -> Tuple[tuple, tuple]:
        """Строки рецептуры для расчёта: ((название, масса), ...), (категория, ...).

        all=True — все строки с указанной массой (для суммарной массы в окне),
        иначе — только строки с распознанным компонентом (категорией).
        Комментарии (строки-строки вместо пар) пропускаются.
        """
        if self.flag_2k:
            rows = zip(self.component_list + self.component_list_2, self.category_list + self.category_list_2)
        else:
            rows = zip(self.component_list, self.category_list)

        data = [(row, category) for row, category in rows if isinstance(row, tuple) and len(row) == 2]
        if all:
            data = [(row, category) for row, category in data if row[1] != ""]
        else:
            data = [(row, category) for row, category in data if category != ""]
        if not data:
            return (), ()
        components, categories = zip(*data)
        return components, categories

    # --- Расчёт --------------------------------------------------------------------------------

    @staticmethod
    def load_component(category: str, name: str, mass: str) -> Optional[Component]:
        """Компонент с параметрами из базы реактивов (в тестах подменяется)."""
        from component_loader import load_component
        return load_component(category, name, mass)

    def create_category_objs(self):
        components, categories = self.get_actual_data_for_count()
        self.components = []
        for (name, mass), category in zip(components, categories):
            component = self.load_component(category, name, mass)
            if component is not None:
                self.components.append(component)

    def get_components_obj(self) -> List[Component]:
        self.create_category_objs()
        return self.components

    def all_count(self, notify: bool = True) -> str:
        """Пересчитать характеристики. Возвращает текст ошибки ('' — без ошибок).

        notify=False — не вызывать on_calc_error (пересчёт перед открытием окна расчёта).
        """
        self.count_mass()
        self.create_category_objs()
        result = calculate(self.components, self.solids_mode,
                           price_k=Decimal(str(self.price_K)),
                           measured_density=Decimal(str(self.accurate_density)))
        for prop, attr in _PROPERTY_ATTRS.items():
            setattr(self, attr, getattr(result.properties, prop))

        if not result.errors:
            return ""
        info_text = 'ОШИБКА ПРИ РАСЧЕТЕ! \nПроверьте расчетные значения используемых ' \
                    '\nкомпонентов в Моя лаборатория.\n' + "\n".join(result.errors) + "\n"
        if notify and self.on_calc_error is not None:
            self.on_calc_error(info_text)
        return info_text

    def count_delta_e_color(self) -> str:
        alfa1 = self.project_color[0:3]
        r1 = float(int(self.project_color[3:5], 16))
        g1 = float(int(self.project_color[5:7], 16))
        b1 = float(int(self.project_color[7:], 16))

        if self.recepture_color is None:
            return ""

        alfa2 = self.recepture_color[0:3]
        r2 = float(int(self.recepture_color[3:5], 16))
        g2 = float(int(self.recepture_color[5:7], 16))
        b2 = float(int(self.recepture_color[7:], 16))

        # прозрачные исключаем
        if alfa1 == "#00" or alfa2 == "#00":
            return ""

        rgb1 = [r1 / 255, g1 / 255, b1 / 255]
        rgb2 = [r2 / 255, g2 / 255, b2 / 255]

        lab1 = color_kit.rgb2lab(rgb1)
        lab2 = color_kit.rgb2lab(rgb2)

        L1 = round(lab1[0], 1)
        a1 = round(lab1[1], 1)
        b1 = round(lab1[2], 1)

        L2 = round(lab2[0], 1)
        a2 = round(lab2[1], 1)
        b2 = round(lab2[2], 1)

        delta = ((L1 - L2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2) ** 0.5
        delta = str(round(delta, 2)).replace(".", ",")
        return delta
