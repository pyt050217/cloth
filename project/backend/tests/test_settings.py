"""settings.py：环境变量读取与校验。

约束（AGENTS.md / MVD R9）：配置只从环境变量读；缺失时报出变量名；
报错与 repr 中不得出现任何密钥值；不得回退到 api.deepseek.com。
"""

import pytest

from app.settings import (
    SettingsError,
    load_database_url,
    load_deepseek_settings,
)

SECRET_KEY = "sk-test-SECRET-do-not-print"


def _env(**overrides):
    base = {
        "DATABASE_URL": "postgresql://u:p@localhost:5432/ai_wardrobe",
        "TEST_DATABASE_URL": "postgresql://u:p@localhost:5432/ai_wardrobe_test",
        "DEEPSEEK_BASE_URL": "http://192.168.0.12:3000/v1",
        "DEEPSEEK_API_KEY": SECRET_KEY,
        "DEEPSEEK_MODEL": "deepseek-v4.1-flash",
    }
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}


def test_database_url_missing_raises_naming_the_variable():
    with pytest.raises(SettingsError) as exc:
        load_database_url(env={})

    assert "DATABASE_URL" in str(exc.value)


def test_database_url_missing_does_not_leak_other_values():
    env = _env(DATABASE_URL=None)

    with pytest.raises(SettingsError) as exc:
        load_database_url(env=env)

    assert SECRET_KEY not in str(exc.value)


def test_database_url_is_returned_when_present():
    env = _env()

    assert load_database_url(env=env) == env["DATABASE_URL"]


def test_database_url_blank_counts_as_missing():
    with pytest.raises(SettingsError):
        load_database_url(env=_env(DATABASE_URL="   "))


def test_deepseek_settings_read_all_three_variables():
    settings = load_deepseek_settings(env=_env())

    assert settings.base_url == "http://192.168.0.12:3000/v1"
    assert settings.api_key == SECRET_KEY
    assert settings.model == "deepseek-v4.1-flash"


def test_deepseek_base_url_trailing_slash_is_stripped():
    settings = load_deepseek_settings(
        env=_env(DEEPSEEK_BASE_URL="http://192.168.0.12:3000/v1/")
    )

    assert settings.base_url == "http://192.168.0.12:3000/v1"


@pytest.mark.parametrize(
    "missing",
    ["DEEPSEEK_BASE_URL", "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL"],
)
def test_deepseek_settings_name_each_missing_variable(missing):
    with pytest.raises(SettingsError) as exc:
        load_deepseek_settings(env=_env(**{missing: None}))

    assert missing in str(exc.value)


def test_deepseek_settings_error_does_not_leak_key():
    with pytest.raises(SettingsError) as exc:
        load_deepseek_settings(env=_env(DEEPSEEK_MODEL=None))

    assert SECRET_KEY not in str(exc.value)


def test_public_deepseek_endpoint_is_rejected():
    with pytest.raises(SettingsError) as exc:
        load_deepseek_settings(
            env=_env(DEEPSEEK_BASE_URL="https://api.deepseek.com")
        )

    assert "api.deepseek.com" in str(exc.value)
    assert SECRET_KEY not in str(exc.value)


def test_api_key_never_appears_in_repr_or_str():
    settings = load_deepseek_settings(env=_env())

    assert SECRET_KEY not in repr(settings)
    assert SECRET_KEY not in str(settings)
