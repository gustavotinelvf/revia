
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config.settings import Settings


def test_settings_use_default_values(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    monkeypatch.chdir(tmp_path)

    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_DESCRIPTION", raising=False)
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)

    settings = Settings()

    assert settings.app_name == "ReVia API"
    assert settings.app_description == "Intelligent Vehicle Routing and Optimization"
    assert settings.app_version == "0.1.0"
    assert settings.environment == "development"
    assert settings.debug is False


def test_settings_load_environment_variables(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    monkeypatch.chdir(tmp_path)

    monkeypatch.setenv("APP_NAME", "ReVia Test")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEBUG", "false")

    settings = Settings()

    assert settings.app_name == "ReVia Test"
    assert settings.environment == "production"
    assert settings.debug is False


def test_settings_reject_invalid_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    monkeypatch.chdir(tmp_path)

    monkeypatch.setenv("ENVIRONMENT", "testing")

    with pytest.raises(ValidationError):
        Settings()
