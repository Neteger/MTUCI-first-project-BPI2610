from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    secret_key: str
    bot_api_key: str
    public_base_url: str = "http://127.0.0.1:8000"
    group_name: str = "БПИ2610"


@lru_cache
def get_settings() -> Settings:
    return Settings()
