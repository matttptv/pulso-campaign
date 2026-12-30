from functools import lru_cache
from urllib.parse import quote
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    db_password: str
    db_host: str = "127.0.0.1"
    db_port: int = 5435
    db_user: str = "pulso"
    db_name: str = "pulso"
    secret_key: str
    base_url: str = "http://localhost:8010"
    timezone: str = "Europe/Dublin"
    demo_mode: bool = False
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = False
    mail_from: str = "Pulso <surveys@example.com>"

    @property
    def database(self) -> str:
        """The demo has a database of its own, so it never mixes with real data."""
        return f"{self.db_name}_demo" if self.demo_mode else self.db_name

    def database_url(self, name: str | None = None) -> str:
        password = quote(self.db_password, safe="")
        return f"postgresql+psycopg://{self.db_user}:{password}@{self.db_host}:{self.db_port}/{name or self.database}"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@lru_cache
def settings() -> Settings:
    return Settings()
