from functools import lru_cache
from urllib.parse import quote
from zoneinfo import ZoneInfo

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Address of the hosted demo database. Only demo mode uses it: real data and tests stay on the db_ fields.
    hosted_address: str = Field("", validation_alias="DATABASE_URL")
    db_password: str = ""
    db_host: str = "127.0.0.1"
    db_port: int = 5435
    db_user: str = "pulso"
    db_name: str = "pulso"
    secret_key: str
    base_url: str = "http://localhost:8012"
    host: str = "127.0.0.1"
    port: int | None = None
    timezone: str = "Europe/Dublin"
    demo_mode: bool = False
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = False
    # Address of scripts/gmail_sender.gs. The hosted demo sends through it, since free hosting blocks SMTP.
    mail_webhook: str = ""
    mail_from: str = "Pulso <surveys@example.com>"

    @property
    def hosted_database(self) -> str:
        return self.hosted_address if self.demo_mode else ""

    @property
    def database(self) -> str:
        """The demo has a database of its own, so it never mixes with real data."""
        return f"{self.db_name}_demo" if self.demo_mode else self.db_name

    def database_url(self, name: str | None = None) -> str:
        if self.hosted_database:
            return "postgresql+psycopg://" + self.hosted_database.split("://", 1)[1]
        password = quote(self.db_password, safe="")
        return f"postgresql+psycopg://{self.db_user}:{password}@{self.db_host}:{self.db_port}/{name or self.database}"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@lru_cache
def settings() -> Settings:
    return Settings()
