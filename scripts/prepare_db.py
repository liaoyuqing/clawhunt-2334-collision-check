"""Create the target database when missing (helper for local reproduction).

Usage:
    python scripts/prepare_db.py            # uses DATABASE_URL

It connects to the maintenance database of the same server with the same
credentials, creates the database when absent and then prints its name.
Secrets are never echoed: only the database name is printed.
"""

from __future__ import annotations

import os
import sys

from sqlalchemy.engine import make_url


def main() -> int:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    url = make_url(raw)
    if not url.database:
        print("DATABASE_URL has no database name", file=sys.stderr)
        return 2

    import psycopg

    name = url.database
    conn_kwargs = {
        "host": url.host,
        "port": url.port,
        "user": url.username,
        "password": url.password,
        "dbname": "postgres",
    }
    with psycopg.connect(**conn_kwargs, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{name}"')
            print(f"created database: {name}")
        else:
            print(f"database already present: {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
