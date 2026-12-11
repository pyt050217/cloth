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


# ---- 视觉模型配置（MVD 1.6）：独立配置 + 密钥回退 ----

def _vision_env(**overrides):
    env = {
        "VISION_BASE_URL": "http://192.168.0.12:3000/v1",
        "VISION_API_KEY": "vision-key",
        "VISION_MODEL": "qwen3.8-flash-next",
    }
    env.update(overrides)
    return {k: v for k, v in env.items() if v is not None}


def test_vision_settings_read_all_three_variables():
    from app.settings import load_vision_settings

    settings = load_vision_settings(env=_vision_env())

    assert settings.base_url == "http://192.168.0.12:3000/v1"
    assert settings.api_key == "vision-key"
    assert settings.model == "qwen3.8-flash-next"


def test_vision_api_key_falls_back_to_the_deepseek_key():
    from app.settings import load_vision_settings

    env = _vision_env(VISION_API_KEY="")
    env["DEEPSEEK_API_KEY"] = "deepseek-key"

    assert load_vision_settings(env=env).api_key == "deepseek-key"


def test_an_explicit_vision_key_wins_over_the_fallback():
    from app.settings import load_vision_settings

    env = _vision_env(VISION_API_KEY="explicit")
    env["DEEPSEEK_API_KEY"] = "deepseek-key"

    assert load_vision_settings(env=env).api_key == "explicit"


def test_missing_keys_fail_closed_and_name_the_variable():
    from app.settings import SettingsError, load_vision_settings

    with pytest.raises(SettingsError) as exc:
        load_vision_settings(env=_vision_env(VISION_API_KEY=""))
    assert "VISION_API_KEY" in str(exc.value)


@pytest.mark.parametrize("missing", ["VISION_BASE_URL", "VISION_MODEL"])
def test_vision_settings_name_each_missing_variable(missing):
    from app.settings import SettingsError, load_vision_settings

    with pytest.raises(SettingsError) as exc:
        load_vision_settings(env=_vision_env(**{missing: None}))
    assert missing in str(exc.value)


def test_vision_settings_repr_hides_the_key():
    from app.settings import load_vision_settings

    settings = load_vision_settings(env=_vision_env())

    assert "vision-key" not in repr(settings)
    assert "vision-key" not in str(settings)


def test_deepseek_settings_are_unaffected_by_vision_variables():
    from app.settings import load_deepseek_settings

    env = _vision_env(DEEPSEEK_BASE_URL="http://192.168.0.12:3000/v1",
                      DEEPSEEK_API_KEY="deepseek-key",
                      DEEPSEEK_MODEL="deepseek-v4.1-flash")

    settings = load_deepseek_settings(env=env)

    assert settings.model == "deepseek-v4.1-flash"
    assert settings.api_key == "deepseek-key"


# ---- 上传目录（P6）----

def test_upload_root_defaults_under_the_backend_root():
    from app.settings import BACKEND_ROOT, load_upload_root

    root = load_upload_root(env={})

    assert root == (BACKEND_ROOT / "var" / "uploads").resolve() or root == BACKEND_ROOT / "var" / "uploads"


def test_upload_root_relative_path_ignores_the_cwd(monkeypatch, tmp_path):
    from app.settings import BACKEND_ROOT, load_upload_root

    monkeypatch.chdir(tmp_path)

    root = load_upload_root(env={"UPLOAD_ROOT": "custom/uploads"})

    assert root == BACKEND_ROOT / "custom" / "uploads"


def test_upload_root_accepts_an_absolute_override():
    from app.settings import load_upload_root

    assert load_upload_root(env={"UPLOAD_ROOT": "/srv/wardrobe/uploads"}) == (
        __import__("pathlib").Path("/srv/wardrobe/uploads")
    )
