"""Runtime configuration. Secrets and connection strings come from the environment only."""

from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(RuntimeError):
    """Raised when a required environment variable is missing."""


@dataclass(frozen=True)
class Settings:
    database_url: str
    phone_hash_salt: str


def load_settings() -> Settings:
    url = os.environ.get("DATABASE_URL", "").strip()
    salt = os.environ.get("PHONE_HASH_SALT", "").strip()
    if not url:
        raise ConfigError("DATABASE_URL is not set")
    if not salt:
        raise ConfigError("PHONE_HASH_SALT is not set")
    return Settings(database_url=url, phone_hash_salt=salt)

