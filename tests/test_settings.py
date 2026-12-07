"""common.settings (параметры, единицы U-10) и common.secrets (совместимость формата)."""
import pytest

from common import paths, settings
from common.secrets import DEFAULT_KEY, Secrets

# Пароль "qwe", зашифрованный прежней реализацией Secrets (до рефакторинга).
LEGACY_PASSWORD_BLOB = bytes.fromhex(
    "529ce4ed4be3c7edbab4ea0cbd1a0be12f3c6fe2f7f63aa1d723cf5b994c79bf5d6f58d560158a874ebf93429b2c2142"
    "0f7178a46557f46f7887676a7d4c849cc6b9ca1b538d1625a5750a524c840f65a18a3d4e1a513b256caba724247a92b7"
    "11731e2626bb4d9da8eb18c3387b6bf975b24cba7b28")


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    return tmp_path / "data"


def test_secrets_legacy_blob_and_round_trip():
    s = Secrets()
    assert s.decrypt_data(LEGACY_PASSWORD_BLOB, password="qwe").decode() == DEFAULT_KEY
    with pytest.raises(ValueError):
        s.decrypt_data(LEGACY_PASSWORD_BLOB, password="неверный")
    with pytest.raises(ValueError):
        s.decrypt_data(b"short")
    for text in ("", "Иван", "x" * 1000):
        blob = s.encrypt_data(text, password="п")
        assert s.decrypt_data(blob, password="п").decode() == text
    assert s.encrypt_data("a") != s.encrypt_data("a")  # случайный IV


def test_config_params(data_dir):
    assert settings.get_config_param("name") is None
    settings.update_config_param("name", "Иван")
    settings.update_config_param("name", "Пётр")  # перезапись
    assert settings.get_config_param("name") == "Пётр"
    settings.update_config_param("database_path", "/x/base.db")
    assert settings.get_config_param("database_path") == "/x/base.db"  # хранится без шифрования
    assert settings.get_database_path() == "/x/base.db"
    assert not settings.is_user_created()
    settings.update_config_param("password", DEFAULT_KEY, password="1")
    assert settings.is_user_created()
    assert settings.get_config_param("password", password="1") == DEFAULT_KEY
    with pytest.raises(ValueError):
        settings.get_config_param("password", password="2")


def test_generic_params(data_dir):
    assert settings.get_param("theme") is None
    assert settings.get_param("theme", "auto") == "auto"
    settings.set_param("theme", "dark")
    settings.set_param("sizes", {"w": 1280, "h": 640})
    assert settings.get_param("theme") == "dark"
    assert settings.get_param("sizes") == {"w": 1280, "h": 640}
    # не пересекается с зашифрованными параметрами того же имени
    settings.update_config_param("theme", "secret")
    assert settings.get_param("theme") == "dark"
    assert settings.get_config_param("theme") == "secret"
    settings.set_param("theme", None)
    assert settings.get_param("theme", "auto") == "auto"


def test_units_u10():
    labels = [label for table in settings.CATEGORY_DICT.values() for label, *_ in table]
    joined = " | ".join(labels)
    assert "г/мл" not in joined and "мл³" not in joined and "м3" not in joined
    density = [label for label in labels if label.startswith("ρ")]
    assert density and all(label.endswith("г/см³") for label in density)
    assert "ПДК р.з., мг/м³" in labels


def test_category_shape_unchanged():
    for name, table in settings.CATEGORY_DICT.items():
        width = 3 if name == "Passport" else 6
        assert all(len(row) == width for row in table), name
    assert settings.get_columns("Solvents")[:3] == ["code", "name", "warehouse"]


def test_passport_table_view_and_typos():
    assert settings.get_category("Passport", table_view=True) == []  # раньше IndexError
    values = [v for table in settings.CATEGORY_DICT.values() for row in table if isinstance(row[2], list)
              for v in row[2]]
    assert not {"Ароматическй", "Сферическа", "Изоционат"} & set(values)
