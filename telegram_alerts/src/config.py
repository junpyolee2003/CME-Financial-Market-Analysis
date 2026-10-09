"""Secrets from .env, behaviour from config/settings.yaml."""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Secrets(BaseSettings):
    """SecretStr keeps tokens out of repr() and therefore out of logs and tracebacks."""
    # env_ignore_empty: a blank line such as "API_ID=" means "not set", not an invalid value.
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore",
                                      env_ignore_empty=True)

    api_id: int | None = None
    api_hash: SecretStr | None = None
    session_string: SecretStr | None = None
    bot_token: SecretStr | None = None
    admin_chat_id: int | None = None
    team_chat_id: int | None = None
    anthropic_api_key: SecretStr | None = None

    def missing_for_live(self) -> list[str]:
        required = {"API_ID": self.api_id, "API_HASH": self.api_hash, "SESSION_STRING": self.session_string,
                    "BOT_TOKEN": self.bot_token, "TEAM_CHAT_ID": self.team_chat_id}
        return [name for name, value in required.items() if value in (None, "")]


class DedupeConfig(BaseModel):
    window_minutes: int = 10
    threshold: int = 88


class FormatConfig(BaseModel):
    body_max_chars: int = 700
    timezone: str = "Asia/Seoul"


class CatchUpConfig(BaseModel):
    individual_minutes: int = 30
    max_messages: int = 500


class RateLimitConfig(BaseModel):
    per_chat_per_minute: int = 20
    global_per_second: int = 30
    bundle_seconds: float = 5.0


class FallbackConfig(BaseModel):
    poll_seconds: float = 15.0
    grace_seconds: float = 20.0


class HealthConfig(BaseModel):
    quiet_minutes: dict[str, int | None] = {"marketfeed": 30, "financialjuice": 90, "WalterBloomberg": None}
    all_quiet_minutes: int = 30
    dead_letter_threshold: int = 3


class TranslationConfig(BaseModel):
    enabled: bool = False
    model: str = "claude-haiku-4-5-20251001"
    timeout_seconds: float = 8.0


class ChannelOptions(BaseModel):
    breaking_is_urgent: bool = True


class Settings(BaseModel):
    channels: list[str]
    channel_options: dict[str, ChannelOptions] = {}
    team_default_mode: str = "relevant"
    muted_products: list[str] = []
    dedupe: DedupeConfig = DedupeConfig()
    format: FormatConfig = FormatConfig()
    catch_up: CatchUpConfig = CatchUpConfig()
    ratelimit: RateLimitConfig = RateLimitConfig()
    fallback: FallbackConfig = FallbackConfig()
    health: HealthConfig = HealthConfig()
    translation: TranslationConfig = TranslationConfig()
    database: str = "data/alerts.sqlite3"

    def options(self, channel: str) -> ChannelOptions:
        return self.channel_options.get(channel, ChannelOptions())

    @property
    def database_path(self) -> Path:
        return ROOT / self.database


def load_settings(path: Path | None = None) -> Settings:
    raw = yaml.safe_load((path or ROOT / "config/settings.yaml").read_text(encoding="utf-8"))
    settings = Settings(**raw)
    if len(set(c.lower() for c in settings.channels)) != len(settings.channels):
        raise ValueError("Duplicate channel in config/settings.yaml")
    return settings
