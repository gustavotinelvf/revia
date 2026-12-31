from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config.settings import Settings, get_settings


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


def test_settings_allow_production_with_debug_disabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEBUG", "false")

    settings = Settings()

    assert settings.environment == "production"
    assert settings.debug is False


def test_settings_reject_production_with_debug_enabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEBUG", "true")

    with pytest.raises(
        ValidationError,
        match="DEBUG cannot be enabled when ENVIRONMENT is 'production'",
    ):
        Settings()


def test_settings_allow_development_with_debug_enabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)

    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEBUG", "true")

    settings = Settings()

    assert settings.environment == "development"
    assert settings.debug is True


def test_settings_allow_development_with_debug_disabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)

    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEBUG", "false")

    settings = Settings()

    assert settings.environment == "development"
    assert settings.debug is False


def test_settings_load_values_from_dotenv_in_development(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        'APP_NAME="ReVia Dotenv"\n'
        'APP_DESCRIPTION="Loaded from dotenv"\n'
        'APP_VERSION="0.2.0"\n'
        "ENVIRONMENT=development\n"
        "DEBUG=true\n",
        encoding="utf-8",
    )

    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_DESCRIPTION", raising=False)
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)

    settings = Settings()

    assert settings.app_name == "ReVia Dotenv"
    assert settings.app_description == "Loaded from dotenv"
    assert settings.app_version == "0.2.0"
    assert settings.environment == "development"
    assert settings.debug is True


def test_settings_environment_variables_take_precedence_over_dotenv(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        'APP_NAME="From Dotenv"\n'
        'APP_DESCRIPTION="Dotenv Description"\n'
        'APP_VERSION="0.2.0"\n'
        "ENVIRONMENT=development\n"
        "DEBUG=true\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("APP_NAME", "From OS")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.delenv("APP_DESCRIPTION", raising=False)
    monkeypatch.delenv("APP_VERSION", raising=False)

    settings = Settings()

    assert settings.app_name == "From OS"
    assert settings.app_description == "Dotenv Description"
    assert settings.app_version == "0.2.0"
    assert settings.environment == "development"
    assert settings.debug is False


def test_settings_ignore_dotenv_in_production_from_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        'APP_NAME="Local Dev App"\n'
        'APP_DESCRIPTION="Local Dev Description"\n'
        'APP_VERSION="9.9.9"\n'
        "ENVIRONMENT=development\n"
        "DEBUG=true\n",
        encoding="utf-8",
    )

    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_DESCRIPTION", raising=False)
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "production")

    try:
        get_settings.cache_clear()
        direct_settings = Settings()
        cached_settings = get_settings()
    finally:
        get_settings.cache_clear()

    for settings in (direct_settings, cached_settings):
        assert settings.environment == "production"
        assert settings.debug is False
        assert settings.app_name == "ReVia API"
        assert (
            settings.app_description == "Intelligent Vehicle Routing and Optimization"
        )
        assert settings.app_version == "0.1.0"


def test_settings_ignore_dotenv_in_production_direct_instantiation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        'APP_NAME="Local Dev App"\nDEBUG=true\n',
        encoding="utf-8",
    )

    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_DESCRIPTION", raising=False)
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)

    settings = Settings(environment="production")

    assert settings.environment == "production"
    assert settings.debug is False
    assert settings.app_name == "ReVia API"


def test_settings_reject_production_with_debug_enabled_direct_instantiation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(
        ValidationError,
        match="DEBUG cannot be enabled when ENVIRONMENT is 'production'",
    ):
        Settings(environment="production", debug=True)


def test_settings_are_immutable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(environment="production", debug=False)

    with pytest.raises(ValidationError):
        settings.debug = True  # pyright: ignore[reportAttributeAccessIssue]


def test_get_settings_caches_instance_until_cleared(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_NAME", "Cached API")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEBUG", "false")

    try:
        get_settings.cache_clear()
        first = get_settings()

        monkeypatch.setenv("APP_NAME", "Updated API")
        second = get_settings()

        assert first is second
        assert second.app_name == "Cached API"

        get_settings.cache_clear()
        third = get_settings()

        assert third is not first
        assert third.app_name == "Updated API"
    finally:
        get_settings.cache_clear()


def test_settings_geographic_defaults_and_secret_masking(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    for key in (
        "GEOAPIFY_API_KEY",
        "GEOAPIFY_BASE_URL",
        "GEOAPIFY_TIMEOUT_SECONDS",
        "OSRM_BASE_URL",
        "OSRM_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)

    default_settings = Settings()
    assert default_settings.geoapify_api_key is None
    assert default_settings.geoapify_base_url == "https://api.geoapify.com"
    assert default_settings.geoapify_timeout_seconds == 10.0
    assert default_settings.osrm_base_url == "http://localhost:5000"
    assert default_settings.osrm_timeout_seconds == 15.0

    secret = "my-private-geoapify-token-42"
    monkeypatch.setenv("GEOAPIFY_API_KEY", secret)
    monkeypatch.setenv("OSRM_BASE_URL", "http://127.0.0.1:5000/")
    monkeypatch.setenv("OSRM_TIMEOUT_SECONDS", "25.0")

    loaded = Settings()
    assert loaded.geoapify_api_key is not None
    assert loaded.geoapify_api_key.get_secret_value() == secret
    assert loaded.osrm_base_url == "http://127.0.0.1:5000"
    assert loaded.osrm_timeout_seconds == 25.0
    assert secret not in str(loaded)
    assert secret not in repr(loaded)


def test_settings_geographic_ignore_dotenv_in_production_and_blank_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        'GEOAPIFY_API_KEY="dev-only-key"\nOSRM_BASE_URL="http://dev-osrm:5000"\n',
        encoding="utf-8",
    )
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    monkeypatch.delenv("OSRM_BASE_URL", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEBUG", "false")

    prod_settings = Settings()
    assert prod_settings.geoapify_api_key is None
    assert prod_settings.osrm_base_url == "http://localhost:5000"

    monkeypatch.setenv("GEOAPIFY_API_KEY", "   ")
    blank_key_settings = Settings()
    assert blank_key_settings.geoapify_api_key is None


@pytest.mark.parametrize(
    ("env_key", "bad_value"),
    [
        ("OSRM_BASE_URL", "ftp://localhost:5000"),
        ("OSRM_BASE_URL", "http://user:pass@localhost:5000"),
        ("GEOAPIFY_BASE_URL", "https://api.geoapify.com?apiKey=leak"),
        ("GEOAPIFY_TIMEOUT_SECONDS", "0"),
        ("GEOAPIFY_TIMEOUT_SECONDS", "121"),
        ("OSRM_TIMEOUT_SECONDS", "-5"),
        ("OSRM_TIMEOUT_SECONDS", "301"),
    ],
)
def test_settings_reject_invalid_geographic_urls_and_timeouts(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    env_key: str,
    bad_value: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(env_key, bad_value)

    with pytest.raises(ValidationError):
        Settings()
