from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HOMESERVER_")

    database_url: str
    home_lat: float
    home_lon: float
    weather_interval_minutes: int = 15
    weather_max_age_minutes: int = 45
    host: str = "127.0.0.1"
    port: int = 8000


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
