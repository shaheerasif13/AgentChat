from __future__ import annotations
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_", env_file=".env", extra="ignore"
    )
    database_url: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5432/AgentChat"
    )
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    chat_page_size: int = 50
    chat_page_size_max: int = 200
    initial_criteria: dict = {}


@lru_cache
def get_settings() -> Settings:
    return Settings()
