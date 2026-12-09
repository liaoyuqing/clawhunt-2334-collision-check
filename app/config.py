"""Runtime configuration. Secrets and connection strings come from the environment only.

Two rules make the deployment safe to start and safe to rotate:

1. A missing PHONE_HASH_SALT is a fatal startup error, never a defaulted value.
   Defaulting the salt would silently split the hash space, and every mobile
   number written before the default appeared would stop matching. The process
   refuses to start instead (ConfigError, exit code 78 = EX_CONFIG).
2. During a rotation PHONE_HASH_SALT_PREVIOUS may hold the old salt. Reads match
   a row whose hash equals the new OR the previous salt, and writes always use
   the new one, so a rolling re-hash window needs no downtime.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

EXIT_CONFIG = 78  # sysexits.h EX_CONFIG: configuration error


class ConfigError(RuntimeError):
    """Raised when a required environment variable is missing or malformed."""


@dataclass(frozen=True)
class Settings:
    database_url: str
    phone_hash_salt: str
    phone_hash_salt_previous: str = ""

    def salts(self) -> tuple[str, ...]:
        """Every salt a stored hash may legitimately carry, newest first."""
        if self.phone_hash_salt_previous:
            return (self.phone_hash_salt, self.phone_hash_salt_previous)
        return (self.phone_hash_salt,)


def load_settings() -> Settings:
    url = os.environ.get("DATABASE_URL", "").strip()
    salt = os.environ.get("PHONE_HASH_SALT", "").strip()
    previous = os.environ.get("PHONE_HASH_SALT_PREVIOUS", "").strip()
    if not url:
        raise ConfigError("DATABASE_URL is not set")
    if not salt:
        # No default on purpose: a defaulted salt silently breaks every stored hash.
        raise ConfigError(
            "PHONE_HASH_SALT is not set: refusing to start. Set the same salt the "
            "deployment already used for contact_mobile_hash; do not invent a new one."
        )
    if previous and previous == salt:
        raise ConfigError("PHONE_HASH_SALT_PREVIOUS equals PHONE_HASH_SALT")
    return Settings(
        database_url=url,
        phone_hash_salt=salt,
        phone_hash_salt_previous=previous,
    )
