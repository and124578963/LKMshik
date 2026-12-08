"""Данные рецептуры: загрузка/сохранение в saves/ и пересчёт характеристик через calc.

Модуль не зависит от Qt. Окно рецептуры задаёт режим расчёта м.д.н.в. (solids_mode)
и обработчик ошибок расчёта (on_calc_error).

Формат записи рецептуры в файле итерации (SqliteDict, ключ — название рецептуры)::

    [0] названия компонентов А, [1] массы А, [2] параметры эксперимента, [3] полученные значения,
    [4] [заметки], [5] требуемые значения (ТЗ), [6] расчётные характеристики (12 шт.),
    [7] названия компонентов Б (2К), [8] массы Б, [9] dict настроек (может отсутствовать — старый формат)

Шифрование (C-22). Значения хранятся либо открытым текстом (``str``/``Decimal``), либо зашифрованными
``bytes`` (``Secrets.symmetric_encrypt`` паролем сеанса). При чтении решение принимается **по каждому
значению**: ``bytes`` расшифровываются, остальное берётся как есть — поэтому рецептура читается при любом
названии проекта, в том числе после переименования «Примеры» ↔ «Мой проект». При записи режим берётся
из параметров проекта (:func:`encryption_mode`: флаг ``params["encrypted"]``, который ведёт окно проектов,
иначе тип хранимых там значений, и лишь для пустых params — прежнее правило по имени), так что сохранение
«мигрирует» рецептуру в режим проекта. В запись рецептуры ([9]) кладётся ``encrypted`` — для справки.
"""
import logging
from decimal import Decimal
from typing import Callable, Dict, List, Optional, Tuple

from sqlitedict import SqliteDict

from calc import color as color_kit
from calc.components import Additive, Component, Film, Filler, Hardener, Pigment, PigmentPaste, Solvent
from calc.numbers import to_decimal
from calc.recipe import SolidsMode, calculate
from common import paths
from common.secrets import Secrets

NONE_COMMENT = "$None"   # «строка — компонент, а не комментарий»
TRANSPARENT = "#00ffffff"

# Характеристики calc.recipe.RecipeProperties → атрибуты модели (исторические имена, на них
# завязаны сохранённые файлы, окно проекта и экспорт в Word)
_PROPERTY_ATTRS = {
    "price": "price", "solids": "suhoi", "volume_solids": "volume_suhoi", "density": "density",
    "degree_pigm": "degree_pigm", "okp": "okp", "oil": "oil", "const_pigm": "const_pigm", "kokp": "kokp",
    "okp_kokp": "okp_kokp", "hiding_pigm": "hiding_pigm", "hiding_dry": "hiding_dry",
    "hiding_wet": "hiding_wet", "philum": "philum",
}

# Тексты ошибок calc.recipe.calculate → какие атрибуты модели не рассчитаны
# и какие параметры компонентов на это влияют (для понятного сообщения, U-06).
CALC_ERRORS: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...], str]] = {
    "Ошибка в расчете цены. Переведите валюту в Руб.": (("price",), ("price",), "стоимость"),
    "Ошибка при расчете м.д.н.в.": (("suhoi",), ("solids_fraction",), "м.д.н.в."),
    "Ошибка в расчете плотности": (("density", "volume_suhoi"), ("density",), "плотность"),
    "Ошибка в расчете степени пигм.": (("degree_pigm", "const_pigm"), ("solids_fraction",),
                                       "степень пигментирования"),
    "Ошибка в расчете ОКП": (("okp", "okp_kokp"), ("density", "density_dry", "density_pigment"), "ОКП"),
    "Ошибка в расчете маслоемкости": (("oil", "const_pigm"), ("oil_absorption",), "маслоёмкость"),
    "Ошибка в расчете укрывистости": (("hiding_pigm", "hiding_dry", "hiding_wet"), ("hiding",), "укрывистость"),
    "Ошибка в расчете филума": (("philum",), ("hiding", "oil_absorption"), "филум"),
    "Ошибка в расчете КОКП": (("kokp", "okp_kokp"), ("density", "oil_absorption"), "КОКП"),
    "Ошибка в расчете об. доли нелетучих в-в": (("volume_suhoi",), ("density", "density_solvent"),
                                                "объёмная доля нелетучих"),
}

# Параметр компонента → как назвать его в сообщении
PARAM_NAMES = {
    "density": "плотность", "density_dry": "плотность сухой плёнки", "density_pigment":
        "плотность пигментной части", "oil_absorption": "маслоёмкость", "hiding": "укрывистость",
    "solids_fraction": "м.д.н.в.", "density_solvent": "плотность растворителя", "price": "курс валюты",
}

# Какие параметры обязательны для расчёта у каждой категории
_REQUIRED = {
    Solvent: ("density",),
    Pigment: ("density", "oil_absorption", "hiding"),
    Filler: ("density", "oil_absorption"),
    Film: ("density", "density_dry", "solids_fraction"),
    Additive: ("density",),
    PigmentPaste: ("density", "density_dry", "density_pigment", "solids_fraction"),
    Hardener: ("density", "density_dry", "solids_fraction"),
}


def missing_params(component: Component) -> List[str]:
    """Параметры компонента, без которых часть характеристик не рассчитать (нулевые/не указанные)."""
    result = []
    for cls, params in _REQUIRED.items():
        if type(component) is cls:
            result = [p for p in params if not getattr(component, p, None)]
            break
    if getattr(component, "price_missing", False):
        result.append("price")
    return result


# --------------------------------------------------------------------------- шифрование

def is_encrypted_value(value) -> bool:
    return isinstance(value, (bytes, bytearray, memoryview))


def decode_value(value, password=None):
    """Значение из файла: ``bytes`` расшифровываются, остальное возвращается как есть."""
    if is_encrypted_value(value):
        return Secrets().symmetric_decrypt(bytes(value), password or Secrets.password).decode()
    return value


def encode_value(value, encrypted: bool, password=None):
    """Значение для записи. ``$None`` (маркер «не комментарий») не шифруется — так было всегда."""
    value = str(value)
    if encrypted and value != NONE_COMMENT:
        return Secrets().symmetric_encrypt(value.encode(), password or Secrets.password)
    return value


def _params_encryption(params: dict) -> Optional[bool]:
    """Режим шифрования по содержимому файла params проекта; None — не определить."""
    flag = params.get("encrypted")
    if isinstance(flag, bool):
        return flag
    values = [params.get("description")] + list(params.get("params") or []) + list(params.get("params_value") or [])
    values = [v for v in values if v is not None]
    if any(is_encrypted_value(v) for v in values):
        return True
    if values:
        return False
    return None


# Проекты, которые до появления флага ``encrypted`` в params хранились открытым текстом
LEGACY_PLAIN_PROJECTS = ('Тарировочные_кривые', 'Тарировочные кривые', 'Примеры')


def encryption_mode(params: dict, project: str) -> bool:
    """Режим записи проекта: флаг ``params["encrypted"]`` (его пишет окно проектов), иначе — тип значений
    в params (bytes → шифруется), иначе (params пусты) — прежнее правило по имени проекта.
    Без пароля сеанса запись всё равно пойдёт открытым текстом (см. ``_write_encrypted``)."""
    mode = _params_encryption(params)
    if mode is None:
        mode = project not in LEGACY_PLAIN_PROJECTS
    return bool(mode)


def project_is_encrypted(project: str) -> bool:
    """Шифровать ли рецептуры проекта (по saves/<проект>/params; имя — только последний резерв)."""
    try:
        with SqliteDict(paths.project_params_path(project)) as mydict:
            params = dict(mydict)
    except Exception:  # нет файла/повреждён
        logging.info("Не удалось прочитать params проекта %s", project, exc_info=True)
        params = {}
    return encryption_mode(params, project)


def recipe_is_encrypted(data) -> bool:
    """Зашифрована ли запись рецептуры (есть ли в ней хоть одно значение bytes)."""
    def walk(value):
        if is_encrypted_value(value):
            return True
        if isinstance(value, dict):
            return any(walk(v) for v in value.values())
        if isinstance(value, (list, tuple)):
            return any(walk(v) for v in value)
        return False
    return walk(data)


# --------------------------------------------------------------------------- модель

class ReceptureDataModel:
    def __init__(self, project, iteration, name):
        self.project = project
        self.iteration = iteration
        self.name = name

        self.project_params = []
        self.project_params_value = []
        self.project_color = TRANSPARENT
        self.recepture_color = TRANSPARENT
        self.password = Secrets.password
        self.encrypted: Optional[bool] = None   # режим записи; None — определить по проекту при сохранении
        self.exists = False                      # рецептура есть в файле итерации
        self.configs: dict = {}                  # весь словарь [9]: неизвестные ключи (position…) сохраняются (C-04)

        self.component_list = [("", "") for _ in range(7)]
        self.list_comments = [NONE_COMMENT for _ in range(7)]
        self.category_list = ["" for _ in range(7)]

        self.component_list_2 = [("", "") for _ in range(3)]
        self.list_comments_2 = [NONE_COMMENT for _ in range(3)]
        self.category_list_2 = ["" for _ in range(3)]

        self.experiment_list = []
        self.list_experiment_status = None
        self.notes = ""

        self.flag_2k = False
        self.price_K = 1.0
        self.accurate_density = 0.0

        self.mass = Decimal(0)
        for attr in set(_PROPERTY_ATTRS.values()):
            setattr(self, attr, Decimal(0))

        self.components: List[Component] = []
        self.solids_mode = SolidsMode.ALL
        self.on_calc_error: Optional[Callable[[str], None]] = None
        # Результат последнего расчёта (U-06)
        self.calc_errors: List[str] = []
        self.failed_properties: set = set()
        self.problems: Dict[str, List[str]] = {}      # компонент → недостающие параметры
        self.unresolved: List[str] = []               # строки с названием, которого нет в базе

    def get_density(self):
        if self.accurate_density and float(self.accurate_density) > 0.0:
            return Decimal(str(self.accurate_density))
        return self.density

    # Совместимость: раньше решение о шифровании принималось по имени проекта.
    def map_encrypt(self, _str):
        return encode_value(_str, self._write_encrypted())

    def map_decrypt(self, value):
        return decode_value(value)

    def _write_encrypted(self) -> bool:
        if self.encrypted is None:
            self.encrypted = project_is_encrypted(self.project)
        if self.encrypted and Secrets.password is None:
            logging.error("Нет пароля сеанса: рецептура «%s» сохраняется без шифрования", self.name)
            return False
        return self.encrypted

    # ------------------------------------------------------------------ загрузка

    def load_data(self):
        try:
            with SqliteDict(paths.project_params_path(self.project)) as mydict:
                params = dict(mydict)
        except Exception:
            logging.error("Не удалось прочитать параметры проекта %s", self.project, exc_info=True)
            params = {}
        self.project_params = [decode_value(v) for v in params.get('params', [])]
        self.project_params_value = [decode_value(v) for v in params.get('params_value', [])]
        self.project_color = params.get("project_color", TRANSPARENT) or TRANSPARENT
        self.encrypted = encryption_mode(params, self.project)

        with SqliteDict(paths.saves_path(self.project, self.iteration)) as mydict:
            data = mydict.get(self.name, None)

        if data is None:
            self.exists = False
            self.data = None
            self.experiment_list = [(p, v, "", 0) for p, v in zip(self.project_params, self.project_params_value)]
            return

        self.exists = True
        data = list(data)
        configs = dict(data.pop(9)) if len(data) > 9 else {}
        while len(data) < 9:
            data.append([])
        self.configs = configs
        self.data = [[decode_value(v) for v in part] for part in data]

        self.price_K = configs.get('price_K', 1.0)
        self.accurate_density = configs.get('accurate_density', 0.0)
        self.list_experiment_status = configs.get('list_experiment_status', [0 for _ in self.data[2]])
        self.recepture_color = configs.get("recepture_color", TRANSPARENT) or TRANSPARENT
        list_comments = configs.get("list_comments", [NONE_COMMENT for _ in self.data[0]])
        list_comments_2 = configs.get("list_comments_2", [NONE_COMMENT for _ in self.data[7]])   # C-17
        self.list_comments = [decode_value(v) for v in list_comments]
        self.list_comments_2 = [decode_value(v) for v in list_comments_2]
        # Комментариев может быть меньше, чем строк (старые файлы): недостающие — компоненты
        self.list_comments += [NONE_COMMENT] * (len(self.data[0]) - len(self.list_comments))
        self.list_comments_2 += [NONE_COMMENT] * (len(self.data[7]) - len(self.list_comments_2))
        self.okp_kokp = to_decimal(decode_value(configs.get("okp_kokp", Decimal(0))))
        self.volume_suhoi = to_decimal(decode_value(configs.get("volume_suhoi", Decimal(0))))

        self.component_list = list(zip(self.data[0], self.data[1]))
        self.component_list_2 = list(zip(self.data[7], self.data[8]))
        status = list(self.list_experiment_status) + [0] * (len(self.data[2]) - len(self.list_experiment_status))
        self.experiment_list = list(zip(self.data[2], self.data[5], self.data[3], status))
        notes = self.data[4]
        if isinstance(notes, list):
            notes = notes[0] if notes else ""
        self.notes = notes or ""

        # Порядок как в save(): ['Цена','м.д.н.в','СП','ОКП','Масло','Кп','Ср укрыв','Укрыв сух пленки',
        # 'Филум', 'КОКП', 'Укр мокрой пл', 'плотность']
        properties = [to_decimal(v) for v in self.data[6]] + [Decimal(0)] * (12 - len(self.data[6]))
        (self.price, self.suhoi, self.degree_pigm, self.okp, self.oil, self.const_pigm, self.hiding_pigm,
         self.hiding_dry, self.philum, self.kokp, self.hiding_wet, self.density) = properties[:12]

        self.flag_2k = any(comp[0] != '' and comp[1] != '' for comp in self.component_list_2)

    # ------------------------------------------------------------------ сохранение

    def to_record(self) -> list:
        """Запись рецептуры для файла итерации (с учётом режима шифрования проекта)."""
        encrypted = self._write_encrypted()

        def enc(values):
            return [encode_value(v, encrypted) for v in values]

        def split(rows):
            names, masses, comments = [], [], []
            for row in rows:
                if isinstance(row, str):
                    names.append("")
                    masses.append("")
                    comments.append(row)
                else:
                    names.append(row[0])
                    masses.append(row[1])
                    comments.append(NONE_COMMENT)
            return names, masses, comments

        reactives, reactives_mass, list_comments = split(self.component_list)
        reactives_2, reactives_mass_2, list_comments_2 = split(self.component_list_2)

        experiment_params, experiment_value, needed_value, statuses = [], [], [], []
        for name, need, value, status in self.experiment_list:
            experiment_params.append(name)
            experiment_value.append(value)
            needed_value.append(need)
            statuses.append(status)

        properties = [self.price, self.suhoi, self.degree_pigm, self.okp, self.oil, self.const_pigm,
                      self.hiding_pigm, self.hiding_dry, self.philum, self.kokp, self.hiding_wet,
                      self.get_density()]

        configs = dict(self.configs)          # неизвестные ключи (position, …) сохраняются — C-04
        configs.update({
            'price_K': self.price_K,
            'accurate_density': self.accurate_density,
            "list_experiment_status": statuses,
            "recepture_color": self.recepture_color or TRANSPARENT,
            "list_comments": enc(list_comments),
            "list_comments_2": enc(list_comments_2),
            "okp_kokp": self.okp_kokp,
            "volume_suhoi": self.volume_suhoi,
            "encrypted": encrypted,
        })
        return [enc(reactives), enc(reactives_mass), enc(experiment_params), enc(experiment_value),
                enc([self.notes]), enc(needed_value), enc(properties), enc(reactives_2), enc(reactives_mass_2),
                configs]

    def save(self, event=None, save_as=None):
        if save_as is not None:
            self.iteration = save_as[0]
            self.name = save_as[1]
            self.configs.pop("position", None)   # копия занимает своё место в конце итерации
            self.encrypted = None                # режим — по проекту (итерация того же проекта)

        self.all_count(notify=False)
        record = self.to_record()
        with SqliteDict(paths.saves_path(self.project, self.iteration)) as mydict:
            # Порядок карточек мог измениться на экране проектов, пока окно было открыто — берём текущий из файла
            current = mydict.get(self.name)
            if save_as is None and isinstance(current, list) and current and isinstance(current[-1], dict):
                if "position" in current[-1]:
                    record[-1]["position"] = current[-1]["position"]
                    self.configs["position"] = current[-1]["position"]
            mydict[self.name] = record
            mydict.commit()
        self.exists = True

    def delete(self):
        """Удалить безвозвратно (C-18: несохранённую рецептуру — без ошибки)."""
        with SqliteDict(paths.saves_path(self.project, self.iteration)) as mydict:
            mydict.pop(self.name, None)
            mydict.commit()
        self.exists = False

    def delete_to_trash(self):
        """Удалить в корзину (U-05). Возвращает TrashItem или None, если рецептура ещё не сохранялась."""
        from common import trash
        try:
            item = trash.delete_key(paths.saves_path(self.project, self.iteration), self.name,
                                    kind=trash.KIND_RECIPE,
                                    label=f"{self.project} / {self.iteration} / {self.name}")
        except (KeyError, FileNotFoundError):
            item = None
        self.exists = False
        return item

    # ------------------------------------------------------------------ расчёт

    def get_count_dict(self) -> dict:
        return {
            "Цена": self.price,
            "Маслоемкость 1-го рода": self.oil,
            "Масс.д.н.в": self.suhoi,
            "Объем.д.н.в": self.volume_suhoi,
            "ОКП": self.okp,
            "КОКП": self.kokp,
            "ОКП/КОКП": self.okp_kokp,
            "Укрывистость пигментов": self.hiding_pigm,
            "Укрывистость мокрой пленки": self.hiding_wet,
            "Укрывистость сухой пленки": self.hiding_dry,
            "Филум пигментов": self.philum,
            "Плотность": self.get_density(),
            "Степень пигментирования": self.degree_pigm,
            "Константа наполнения": self.const_pigm,
        }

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
            rows = zip([*self.component_list, *self.component_list_2], [*self.category_list, *self.category_list_2])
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

    def unresolved_names(self) -> List[str]:
        """Строки с названием, которое не найдено в базе (не участвуют в расчёте)."""
        rows = [*self.component_list, *self.component_list_2] if self.flag_2k else list(self.component_list)
        cats = [*self.category_list, *self.category_list_2] if self.flag_2k else list(self.category_list)
        return [row[0].strip() for row, cat in zip(rows, cats)
                if isinstance(row, tuple) and len(row) == 2 and row[0].strip() and not cat]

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

        notify=False — не вызывать on_calc_error. Подробности — в calc_errors, failed_properties,
        problems и unresolved.
        """
        self.count_mass()
        self.create_category_objs()
        result = calculate(self.components, self.solids_mode,
                           price_k=to_decimal(str(self.price_K), Decimal(1)),
                           measured_density=to_decimal(str(self.accurate_density)))
        for prop, attr in _PROPERTY_ATTRS.items():
            setattr(self, attr, getattr(result.properties, prop))

        self.calc_errors = list(result.errors)
        self.problems = {c.name: missing_params(c) for c in self.components if missing_params(c)}
        self.unresolved = self.unresolved_names()
        self.failed_properties = set()
        for error in self.calc_errors:
            self.failed_properties.update(CALC_ERRORS.get(error, ((), (), ""))[0])

        if not result.errors:
            return ""
        info_text = self.describe_errors()
        if notify and self.on_calc_error is not None:
            self.on_calc_error(info_text)
        return info_text

    def describe_errors(self) -> str:
        """Понятный текст ошибок расчёта: какая характеристика и у какого компонента что не указано."""
        lines = []
        for error in self.calc_errors:
            _attrs, params, _title = CALC_ERRORS.get(error, ((), (), ""))
            culprits = [f"«{name}» — {', '.join(PARAM_NAMES.get(p, p) for p in missing if p in params)}"
                        for name, missing in self.problems.items() if any(p in params for p in missing)]
            if culprits:
                lines.append(f"{error}: не указано у " + "; ".join(culprits) + ".")
            else:
                lines.append(f"{error}.")
        if self.unresolved:
            lines.append("Нет в «Моей лаборатории» (не учитываются в расчёте): "
                         + ", ".join(f"«{n}»" for n in self.unresolved) + ".")
        return "\n".join(lines)

    def count_delta_e_color(self) -> str:
        """ΔE (CIE76) между цветом проекта и рецептуры; '' — если один из цветов не задан (прозрачный)."""
        if not self.recepture_color or not self.project_color:
            return ""
        try:
            alfa1 = self.project_color[1:3]
            rgb1 = [int(self.project_color[i:i + 2], 16) / 255 for i in (3, 5, 7)]
            alfa2 = self.recepture_color[1:3]
            rgb2 = [int(self.recepture_color[i:i + 2], 16) / 255 for i in (3, 5, 7)]
        except (ValueError, TypeError):
            return ""
        if alfa1 == "00" or alfa2 == "00":
            return ""

        lab1 = [round(v, 1) for v in color_kit.rgb2lab(rgb1)]
        lab2 = [round(v, 1) for v in color_kit.rgb2lab(rgb2)]
        delta = sum((a - b) ** 2 for a, b in zip(lab1, lab2)) ** 0.5
        return str(round(delta, 2)).replace(".", ",")
