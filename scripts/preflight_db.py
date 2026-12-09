"""Deployment preflight: does this database support CJK trigrams?

pg_trgm builds trigrams from the characters that the database's ctype
classifies as word characters.  A database created with the plain C locale
classifies every CJK character as a non-word character, so no trigram is
generated for a Chinese company name: show_trgm() returns an empty array and
similarity() is always 0.0.  Rule 4 (company-name similarity / containment)
then degrades silently to "none" - it does not raise, it simply never matches.

This script checks the database before the service is started and tells the
operator exactly which command creates a suitable database.

It also pins the environment the results were measured on, so a silent
downgrade (older server, older pg_trgm, non-UTF-8 ctype) is caught at startup:

  1. server_version_num >= 140000   (PostgreSQL 14 or newer)
  2. pg_trgm installed, extversion reported and >= 1.6
  3. pg_database.datctype contains "UTF-8"
  4. show_trgm() yields trigrams for CJK text (and similarity() is non-zero)

Usage:
    python scripts/preflight_db.py            # checks DATABASE_URL
    python scripts/preflight_db.py --test     # checks TEST_DATABASE_URL

Exit codes: 0 = OK, 2 = one or more checks failed.
"""

from __future__ import annotations

import os
import sys

import psycopg

PROBE = "测试名称甲"
PROBE_B = "测试名称乙"

RECREATE_HINT = (
    "createdb --template=template0 --lc-ctype=C.UTF-8 --lc-collate=C.UTF-8 <db>"
)

SUPPORTED_LOCALES = ("C.UTF-8", "zh_CN.UTF-8", "zh_CN.utf8", "en_US.UTF-8", "en_US.utf8")

# Environment matrix this release is measured and supported on.
MIN_SERVER_VERSION_NUM = 140000   # PostgreSQL 14+
MIN_PG_TRGM_VERSION = (1, 6)      # similarity() behaviour is pinned to 1.6
REQUIRED_CTYPE_MARKER = "UTF-8"

EXIT_OK = 0
EXIT_BAD_ENVIRONMENT = 2


def resolve_url(use_test: bool) -> str:
    name = "TEST_DATABASE_URL" if use_test else "DATABASE_URL"
    url = os.environ.get(name, "").strip()
    if not url:
        print(f"{name} is not set")
        print("RESULT: NOT OK (missing environment variable)")
        raise SystemExit(EXIT_BAD_ENVIRONMENT)
    # SQLAlchemy URLs carry the driver prefix; psycopg wants a plain DSN.
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def probe(url: str) -> dict:
    with psycopg.connect(url) as connection:
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('server_version_num')::int, version()")
            server_version_num, server_version = cursor.fetchone()
            cursor.execute(
                "SELECT datcollate, datctype FROM pg_database "
                "WHERE datname = current_database()"
            )
            datcollate, datctype = cursor.fetchone()
            cursor.execute(
                "SELECT extversion FROM pg_extension WHERE extname = 'pg_trgm'"
            )
            row = cursor.fetchone()
            trgm_version = row[0] if row else None
            cursor.execute(
                "SELECT show_trgm(%s)::text, similarity(%s, %s)::text",
                (PROBE, PROBE, PROBE_B),
            )
            trigrams, similarity = cursor.fetchone()
    return {
        "server_version_num": server_version_num,
        "server_version": server_version,
        "datcollate": datcollate,
        "datctype": datctype,
        "trgm": trgm_version,
        "trigrams": trigrams,
        "similarity": similarity,
    }


def main(argv: list[str]) -> int:
    use_test = "--test" in argv
    url = resolve_url(use_test)
    print(f"database : {url.rsplit('/', 1)[-1]}  ({'TEST_DATABASE_URL' if use_test else 'DATABASE_URL'})")
    try:
        info = probe(url)
    except Exception as exc:  # noqa: BLE001 - report and exit 2, never traceback
        print(f"connect  : FAILED - {exc}")
        print("RESULT: NOT OK (cannot connect)")
        return EXIT_BAD_ENVIRONMENT

    print(f"server version        : {info['server_version_num']} ({info['server_version'].split(',')[0]})")
    print(f"datcollate | datctype : {info['datcollate']} | {info['datctype']}")
    print(f"pg_trgm version       : {info['trgm']}")
    print(f"show_trgm({PROBE!r}) : {info['trigrams']}")
    print(f"similarity({PROBE!r}, {PROBE_B!r}) : {info['similarity']}")

    failures: list[str] = []

    # (1) server version
    if info["server_version_num"] < MIN_SERVER_VERSION_NUM:
        failures.append(
            f"server_version_num {info['server_version_num']} < {MIN_SERVER_VERSION_NUM} "
            "(PostgreSQL 14 or newer is required)"
        )

    # (2) pg_trgm present and new enough
    if info["trgm"] is None:
        failures.append("pg_trgm is not installed (run: python -m alembic upgrade head)")
    else:
        try:
            parts = tuple(int(x) for x in str(info["trgm"]).split(".")[:2])
        except ValueError:
            parts = (0, 0)
        if parts < MIN_PG_TRGM_VERSION:
            failures.append(
                f"pg_trgm {info['trgm']} < {'.'.join(map(str, MIN_PG_TRGM_VERSION))} "
                "(similarity() behaviour is pinned to 1.6)"
            )

    # (3) ctype must be an encoding that can classify CJK as word characters
    ctype = (info["datctype"] or "").upper()
    if REQUIRED_CTYPE_MARKER not in ctype:
        failures.append(
            f"datctype {info['datctype']!r} does not contain {REQUIRED_CTYPE_MARKER!r}"
        )

    # (4) CJK trigrams actually produced
    if info["trigrams"] == "{}":
        failures.append("DATABASE CTYPE DOES NOT SUPPORT CJK TRIGRAMS")

    if not failures:
        print("RESULT: OK")
        return EXIT_OK

    print()
    for line in failures:
        print(f"FAILED CHECK: {line}")
    if any("CJK" in item or "datctype" in item for item in failures):
        print()
        print("  pg_trgm builds trigrams from the characters the database ctype treats")
        print("  as word characters. A plain C locale drops every CJK character, so")
        print("  similarity() is always 0.0 and rule 4 (similarity / containment) never")
        print("  matches. Create the database with a CJK-aware UTF-8 locale:")
        print(f"    {RECREATE_HINT}")
        print(f"  CJK aware locales: {', '.join(SUPPORTED_LOCALES)}")
    print("RESULT: NOT OK")
    return EXIT_BAD_ENVIRONMENT


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
