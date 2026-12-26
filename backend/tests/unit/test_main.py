from pathlib import Path

import pytest

from app.config.settings import Settings
from app.main import create_app


def test_create_app_with_debug_enabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_name="ReVia API",
        app_description="Intelligent Vehicle Routing and Optimization",
        app_version="0.1.0",
        environment="development",
        debug=True,
    )

    application = create_app(settings)

    assert application.debug is True


def test_create_app_with_debug_disabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_name="ReVia API",
        app_description="Intelligent Vehicle Routing and Optimization",
        app_version="0.1.0",
        environment="production",
        debug=False,
    )

    application = create_app(settings)

    assert application.debug is False


def test_create_app_uses_custom_settings_metadata(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_name="ReVia Custom API",
        app_description="Custom routing optimization service",
        app_version="1.2.3",
        environment="development",
        debug=True,
    )

    application = create_app(settings)

    assert application.title == "ReVia Custom API"
    assert application.description == "Custom routing optimization service"
    assert application.version == "1.2.3"
    assert application.debug is True