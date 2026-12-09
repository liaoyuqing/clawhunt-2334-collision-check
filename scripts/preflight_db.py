"""Deployment preflight: does this database support CJK trigrams?

pg_trgm builds trigrams from the characters that the database's ctype
classifies as word characters.  A database created with the plain C locale
classifies every CJK character as a non-word character, so no trigram is
generated for a Chinese company name: show_trgm() returns an empty array and
similarity() is always 0.0.  Rule 4 (company-name similarity / containment)
then degrades silently to "none" - it does not raise, it simply never matches.

This script checks the database before the service is started and tells the
operator exactly which command creates a suitable database.

Usage:
    python scripts/preflight_db.py            # checks DATABASE_URL
    python scripts/preflight_db.py --test     # checks TEST_DATABASE_URL

Exit codes: 0 = OK, 2 = the database cannot support CJK trigrams.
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


def resolve_url(use_test: bool) -> str:
    name = "TEST_DATABASE_URL" if use_test else "DATABASE_URL"
    url = os.environ.get(name, "").strip()
    if not url:
        raise SystemExit(f"{name} is not set")
    # SQLAlchemy URLs carry the driver prefix; psycopg wants a plain DSN.
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def probe(url: str) -> dict:
    with psycopg.connect(url) as connection:
        connection.autocommit = True
        with connection.cursor() as cursor:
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
        return 2

    print(f"datcollate | datctype : {info['datcollate']} | {info['datctype']}")
    print(f"pg_trgm version       : {info['trgm']}")
    print(f"show_trgm({PROBE!r}) : {info['trigrams']}")
    print(f"similarity({PROBE!r}, {PROBE_B!r}) : {info['similarity']}")

    if info["trgm"] is None:
        print("pg_trgm is not installed in this database (run: alembic upgrade head).")
        print("RESULT: NOT OK (pg_trgm missing)")
        return 2

    if info["trigrams"] == "{}":
        print()
        print("DATABASE CTYPE DOES NOT SUPPORT CJK TRIGRAMS")
        print(f"  datctype = {info['datctype']!r}: pg_trgm generates no trigram for CJK text,")
        print("  therefore similarity() is always 0.0 and rule 4 never matches.")
        print("  Create the database with a CJK-aware UTF-8 locale:")
        print(f"    {RECREATE_HINT}")
        print(f"  CJK aware locales: {', '.join(SUPPORTED_LOCALES)}")
        print("RESULT: NOT OK (no CJK trigrams)")
        return 2

    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
