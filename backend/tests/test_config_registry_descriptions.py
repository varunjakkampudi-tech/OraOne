"""Registry descriptions must match the defaults the code actually uses.

The admin configuration console shows these descriptions to operators, so a
stale default (for example claiming an enforcement switch is off by
default) can lead to a misconfigured deployment. Each test pairs the
description with the behaviour it describes.
"""

from types import SimpleNamespace

from app.core.config_registry import BY_NAME


def test_authz_enforce_descriptions_state_environment_default():
    for name in ("AUTHZ_ENFORCE_SUBSCRIPTION", "AUTHZ_ENFORCE_QUOTAS"):
        description = BY_NAME[name].description
        assert "Off by default" not in description
        assert "Unset or empty: on outside development-like environments" in description
        assert "(development, dev, local, test) and off in them" in description
        assert "set false explicitly to disable" in description


def test_authz_enforce_flag_unset_follows_environment(monkeypatch):
    from app.core.config import settings
    from app.services.authorization.common import _enforce_flag

    for name in ("AUTHZ_ENFORCE_SUBSCRIPTION", "AUTHZ_ENFORCE_QUOTAS"):
        monkeypatch.delenv(name, raising=False)
        assert _enforce_flag(name) is settings.is_production
        monkeypatch.setenv(name, "")
        assert _enforce_flag(name) is settings.is_production
        monkeypatch.setenv(name, "false")
        assert _enforce_flag(name) is False


def test_environment_description_lists_development_values_and_fail_closed():
    from app.core.config import (
        is_development_environment,
        is_production_environment,
    )

    description = BY_NAME["ENVIRONMENT"].description
    assert "Only development, dev, local and test" in description
    assert "unset, empty, staging, prod, production and any other value" in description
    assert "treated as production-like" in description

    for value in ("development", "dev", "local", "test"):
        assert is_development_environment(value) is True
    for value in (None, "", "staging", "prod", "production", "unknown"):
        assert is_production_environment(value) is True


def test_smtp_port_description_matches_code_default(monkeypatch):
    from app.services import email_service

    description = BY_NAME["SMTP_PORT"].description
    assert "Default 465" in description
    assert "587" not in description

    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.delenv("SMTP_PORT", raising=False)
    config = email_service._smtp_config()
    assert config is not None
    assert config["port"] == 465


def test_allow_dev_password_login_description_requires_exact_development(
    monkeypatch,
):
    from app.services import auth_service

    description = BY_NAME["ALLOW_DEV_PASSWORD_LOGIN"].description
    assert "ENVIRONMENT is exactly development" in description
    assert "Refused in every other environment" in description

    monkeypatch.setenv("ALLOW_DEV_PASSWORD_LOGIN", "true")
    monkeypatch.setattr(auth_service.settings, "environment", "local")
    assert auth_service._dev_password_login_allowed() is False
    monkeypatch.setattr(auth_service.settings, "environment", "development")
    assert auth_service._dev_password_login_allowed() is True


def test_widget_daily_cap_description_matches_override_semantics(monkeypatch):
    from app.services import widget_service

    description = BY_NAME["WIDGET_DAILY_AI_MESSAGE_CAP"].description
    assert "Default 100" in description
    assert "a widget setting overrides this value" in description
    assert "-1 disables this per-widget cap" in description
    assert "lower cap" not in description

    monkeypatch.setenv("WIDGET_DAILY_AI_MESSAGE_CAP", "100")
    widget = SimpleNamespace(settings={"daily_ai_message_cap": 250})
    assert widget_service.widget_daily_ai_cap(widget) == 250
    widget.settings = {"daily_ai_message_cap": -1}
    assert widget_service.widget_daily_ai_cap(widget) == -1
