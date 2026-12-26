from functools import lru_cache
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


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