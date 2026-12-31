from __future__ import annotations

import math
from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlparse

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


def _validate_http_base_url(value: str, field_name: str) -> str:
    stripped = value.strip().rstrip("/")
    parsed = urlparse(stripped)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be a valid http:// or https:// base URL.")
    if parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ValueError(
            f"{field_name} must not contain credentials, query parameters, or fragments."
        )
    return stripped


def _validate_timeout(value: float, field_name: str, max_seconds: float) -> float:
    if (
        isinstance(value, bool)
        or not math.isfinite(value)
        or value <= 0
        or value > max_seconds
    ):
        raise ValueError(f"{field_name} must be a finite number in (0, {max_seconds}].")
    return float(value)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    app_name: str = "ReVia API"
    app_description: str = "Intelligent Vehicle Routing and Optimization"
    app_version: str = "0.1.0"

    environment: Literal["development", "production"] = "development"
    debug: bool = False

    geoapify_api_key: SecretStr | None = None
    geoapify_base_url: str = "https://api.geoapify.com"
    geoapify_timeout_seconds: float = 10.0

    osrm_base_url: str = "http://localhost:5000"
    osrm_timeout_seconds: float = 15.0

    @field_validator("geoapify_api_key", mode="before")
    @classmethod
    def normalize_geoapify_api_key(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            raw = value.get_secret_value().strip()
            return SecretStr(raw) if raw else None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value

    @field_validator("geoapify_base_url")
    @classmethod
    def validate_geoapify_base_url(cls, value: str) -> str:
        return _validate_http_base_url(value, "GEOAPIFY_BASE_URL")

    @field_validator("osrm_base_url")
    @classmethod
    def validate_osrm_base_url(cls, value: str) -> str:
        return _validate_http_base_url(value, "OSRM_BASE_URL")

    @field_validator("geoapify_timeout_seconds")
    @classmethod
    def validate_geoapify_timeout(cls, value: float) -> float:
        return _validate_timeout(value, "GEOAPIFY_TIMEOUT_SECONDS", 120.0)

    @field_validator("osrm_timeout_seconds")
    @classmethod
    def validate_osrm_timeout(cls, value: float) -> float:
        return _validate_timeout(value, "OSRM_TIMEOUT_SECONDS", 300.0)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        init_values = init_settings()
        env_values = env_settings()

        effective_environment = (
            init_values["environment"]
            if "environment" in init_values
            else env_values.get("environment")
        )
        if effective_environment == "production":
            return (init_settings, env_settings, file_secret_settings)

        return (init_settings, env_settings, dotenv_settings, file_secret_settings)

    @model_validator(mode="after")
    def validate_debug_for_environment(self) -> Self:
        if self.environment == "production" and self.debug:
            raise ValueError(
                "DEBUG cannot be enabled when ENVIRONMENT is 'production'."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
