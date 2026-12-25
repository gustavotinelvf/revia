from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ReVia API"
    app_description: str = "Intelligent Vehicle Routing and Optimization"
    app_version: str = "0.1.0"

    environment: Literal["development", "production"] = "development"
    debug: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()