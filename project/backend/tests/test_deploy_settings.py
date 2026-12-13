"""部署准备：平台 LLM_* 回退、VISION_* 优先级、持久化目录与安全开关。

只测纯配置函数，不连接数据库、不访问网络。
"""

from __future__ import annotations

import pytest

from app.settings import (
    BACKEND_ROOT,
    RateLimitSettings,
    SettingsError,
    frontend_dist_root,
    is_deployed,
    load_deepseek_settings,
    load_rate_limit_settings,
    load_upload_root,
    load_vision_settings,
    parse_trusted_networks,
)

SECRET = "sk-platform-SECRET-do-not-print"


def test_deepseek_uses_platform_llm_url_and_key_when_own_values_absent():
    settings = load_deepseek_settings(
        env={
            "LLM_BASE_URL": "https://deploy.medscu.cn/llm/v1/",
            "LLM_API_KEY": SECRET,
            "DEEPSEEK_MODEL": "deepseek-v4.1-flash",
        }
    )

    assert settings.base_url == "https://deploy.medscu.cn/llm/v1"
    assert settings.api_key == SECRET
    assert settings.model == "deepseek-v4.1-flash"
    assert SECRET not in repr(settings)


def test_deepseek_own_values_win_over_platform_values():
    settings = load_deepseek_settings(
        env={
            "DEEPSEEK_BASE_URL": "http://192.168.0.12:3000/v1",
            "DEEPSEEK_API_KEY": "own-key",
            "DEEPSEEK_MODEL": "deepseek-v4.1-flash",
            "LLM_BASE_URL": "https://deploy.medscu.cn/llm/v1",
            "LLM_API_KEY": "platform-key",
        }
    )

    assert settings.base_url == "http://192.168.0.12:3000/v1"
    assert settings.api_key == "own-key"


def test_deepseek_missing_everything_names_both_variables():
    with pytest.raises(SettingsError) as exc:
        load_deepseek_settings(env={"DEEPSEEK_MODEL": "m"})

    assert "DEEPSEEK_BASE_URL" in str(exc.value)
    assert "LLM_BASE_URL" in str(exc.value)


def test_deepseek_model_is_still_required_with_the_platform_key():
    with pytest.raises(SettingsError) as exc:
        load_deepseek_settings(env={"LLM_BASE_URL": "https://x/v1", "LLM_API_KEY": SECRET})

    assert "DEEPSEEK_MODEL" in str(exc.value)


def test_deepseek_still_rejects_the_public_endpoint_even_via_platform_base():
    with pytest.raises(SettingsError) as exc:
        load_deepseek_settings(
            env={
                "LLM_BASE_URL": "https://api.deepseek.com/v1",
                "LLM_API_KEY": SECRET,
                "DEEPSEEK_MODEL": "m",
            }
        )

    assert "api.deepseek.com" in str(exc.value)


# ---- 视觉模型：独立 VISION_API_KEY 优先于平台 key ----


def test_vision_explicit_key_wins_over_platform_and_deepseek():
    settings = load_vision_settings(
        env={
            "VISION_BASE_URL": "https://v", "VISION_MODEL": "qwen3.5-27b",
            "VISION_API_KEY": "vision-own",
            "LLM_API_KEY": "platform",
            "DEEPSEEK_API_KEY": "deepseek",
        }
    )
    assert settings.api_key == "vision-own"


def test_vision_falls_back_to_the_platform_key():
    settings = load_vision_settings(
        env={
            "VISION_BASE_URL": "https://v", "VISION_MODEL": "qwen3.5-27b",
            "LLM_API_KEY": "platform",
            "DEEPSEEK_API_KEY": "deepseek",
        }
    )
    assert settings.api_key == "platform"


def test_vision_falls_back_to_deepseek_when_only_that_exists():
    settings = load_vision_settings(
        env={
            "VISION_BASE_URL": "https://v", "VISION_MODEL": "qwen3.5-27b",
            "DEEPSEEK_API_KEY": "deepseek",
        }
    )
    assert settings.api_key == "deepseek"


def test_vision_base_url_falls_back_to_llm_base_url():
    settings = load_vision_settings(
        env={
            "VISION_MODEL": "qwen3.5-27b",
            "LLM_BASE_URL": "https://deploy.medscu.cn/llm/v1",
            "LLM_API_KEY": "platform",
        }
    )
    assert settings.base_url == "https://deploy.medscu.cn/llm/v1"


def test_vision_still_requires_its_model_name():
    with pytest.raises(SettingsError) as exc:
        load_vision_settings(
            env={"LLM_BASE_URL": "https://v", "LLM_API_KEY": "platform"}
        )
    assert "VISION_MODEL" in str(exc.value)


def test_vision_repr_hides_platform_key():
    settings = load_vision_settings(
        env={
            "Vision_BASE_URL": "x",
            "VISION_BASE_URL": "https://v",
            "VISION_MODEL": "qwen3.5-27b",
            "LLM_API_KEY": SECRET,
        }
    )
    assert SECRET not in repr(settings)


# ---- 上传目录：部署平台持久化到 $DATA_DIR/uploads ----


def test_upload_root_uses_data_dir_when_deployed():
    root = load_upload_root(env={"DATA_DIR": "/data/app"})
    assert root == __import__("pathlib").Path("/data/app/uploads")


def test_explicit_upload_root_still_wins_in_deployment():
    root = load_upload_root(
        env={"DATA_DIR": "/data/app", "UPLOAD_ROOT": "/srv/photos"}
    )
    assert root == __import__("pathlib").Path("/srv/photos")


def test_upload_root_local_default_is_unchanged_without_data_dir():
    assert load_upload_root(env={}) == BACKEND_ROOT / "var" / "uploads"


def test_is_deployed_detects_data_dir_only():
    assert is_deployed({"DATA_DIR": "/data"}) is True
    assert is_deployed({"DATA_DIR": "   "}) is False
    assert is_deployed({}) is False


# ---- 前端静态托管开关 ----


def test_frontend_is_not_mounted_locally():
    assert frontend_dist_root(env={}) is None


def test_frontend_mounts_the_image_static_dir_when_deployed():
    assert frontend_dist_root(env={"DATA_DIR": "/data"}) == BACKEND_ROOT / "static"


def test_frontend_dist_env_points_at_an_explicit_directory(tmp_path):
    assert frontend_dist_root(env={"FRONTEND_DIST": str(tmp_path)}) == tmp_path


# ---- 限流配置 ----


def test_rate_limit_defaults_are_explicit():
    assert load_rate_limit_settings(env={}) == RateLimitSettings(
        limit=20, window_seconds=60
    )


def test_rate_limit_values_can_be_configured():
    settings = load_rate_limit_settings(
        env={"RATE_LIMIT_PER_MINUTE": "5", "RATE_LIMIT_WINDOW_SECONDS": "30"}
    )
    assert settings == RateLimitSettings(limit=5, window_seconds=30)


def test_zero_rate_limit_is_an_explicit_closure():
    assert load_rate_limit_settings(env={"RATE_LIMIT_PER_MINUTE": "0"}).limit == 0


@pytest.mark.parametrize(
    "env",
    [
        {"RATE_LIMIT_PER_MINUTE": "-1"},
        {"RATE_LIMIT_PER_MINUTE": "abc"},
        {"RATE_LIMIT_WINDOW_SECONDS": "0"},
    ],
)
def test_invalid_rate_limit_values_fail_closed(env):
    with pytest.raises(SettingsError):
        load_rate_limit_settings(env=env)


def test_trusted_networks_parse_cidrs_and_single_hosts():
    networks = parse_trusted_networks(["10.0.0.0/8", "172.16.0.5"])
    assert len(networks) == 2


def test_trusted_networks_reject_garbage():
    with pytest.raises(SettingsError):
        parse_trusted_networks(["not-an-ip"])


# ---- 可信代理默认值：部署信任私有网段，本地零信任 ----


def test_local_mode_trusts_no_proxy_header():
    from app.settings import trusted_proxy_cidrs

    assert trusted_proxy_cidrs(env={}) == ()


def test_deployed_mode_trusts_private_proxy_networks_by_default():
    from app.settings import trusted_proxy_cidrs

    entries = trusted_proxy_cidrs(env={"DATA_DIR": "/data"})

    assert "10.0.0.0/8" in entries
    assert "172.16.0.0/12" in entries
    assert "192.168.0.0/16" in entries


def test_explicit_trusted_proxies_override_the_deployed_default():
    from app.settings import trusted_proxy_cidrs

    assert trusted_proxy_cidrs(
        env={"DATA_DIR": "/data", "TRUSTED_PROXY_CIDRS": "35.0.0.0/8"}
    ) == ("35.0.0.0/8",)
