"""Read-only RLS cutover verification. Run AFTER switching DATABASE_URL to
the non-owner ``oraone_app`` role (docs/security/ROW-LEVEL-SECURITY.md,
stage 3 step 3), and in rehearsal against a restored backup before that.

It never writes and never prints the connection string. Exit code is
non-zero (fail closed) unless every check passes:

1. Connected as ``oraone_app`` (not the owner/superuser).
2. That role is NOSUPERUSER and NOBYPASSRLS.
3. Every public table except ``alembic_version`` has RLS enabled AND forced
   and carries at least one policy.
4. An unstamped session (no ``app.org_id`` / ``app.bypass_rls``) reads zero
   rows from ``organizations`` and ``projects``.

Usage (DSN via environment only, never on the command line):
    RLS_CHECK_DATABASE_URL=postgresql://oraone_app:...@host/db \
        python backend/scripts/rls_cutover_check.py
Falls back to DATABASE_URL when RLS_CHECK_DATABASE_URL is unset. The
``postgresql+asyncpg://`` scheme used by the app is accepted.
"""

from __future__ import annotations

import os
import sys


def _dsn() -> str:
    raw = (
        os.environ.get("RLS_CHECK_DATABASE_URL") or os.environ.get("DATABASE_URL") or ""
    )
    if not raw:
        print("FAIL: set RLS_CHECK_DATABASE_URL (or DATABASE_URL) in the environment")
        raise SystemExit(2)
    return raw.replace("postgresql+asyncpg://", "postgresql://", 1)


def main() -> int:
    import psycopg2

    failures: list[str] = []
    conn = psycopg2.connect(_dsn())
    try:
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute("SELECT current_user")
            user = cur.fetchone()[0]
            print(f"connected as: {user}")
            if user != "oraone_app":
                failures.append(f"expected oraone_app, connected as {user}")

            cur.execute(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )
            row = cur.fetchone()
            if row is None or row[0] or row[1]:
                failures.append(f"role must be NOSUPERUSER NOBYPASSRLS, got {row}")
            else:
                print("role attributes: NOSUPERUSER NOBYPASSRLS")

            cur.execute(
                """
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                       (SELECT count(*) FROM pg_policies p
                         WHERE p.schemaname = 'public' AND p.tablename = c.relname)
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'r'
                  AND c.relname <> 'alembic_version'
                ORDER BY c.relname
                """
            )
            tables = cur.fetchall()
            uncovered = [t for t in tables if not (t[1] and t[2] and t[3] >= 1)]
            print(f"public tables checked: {len(tables)}")
            if uncovered:
                failures.append(
                    "tables without ENABLE+FORCE RLS and a policy: "
                    + ", ".join(t[0] for t in uncovered)
                )

            # Unstamped: make sure no context leaks into this session, then
            # tenant tables must read as empty.
            cur.execute(
                "SELECT current_setting('app.org_id', true), "
                "current_setting('app.bypass_rls', true)"
            )
            org_id, bypass = cur.fetchone()
            if org_id or bypass:
                failures.append("session unexpectedly carries RLS context; rerun fresh")
            for table in ("organizations", "projects"):
                cur.execute(f'SELECT count(*) FROM "{table}"')  # fixed names only
                count = cur.fetchone()[0]
                print(f"unstamped {table} rows visible: {count}")
                if count != 0:
                    failures.append(f"unstamped session sees {count} {table} rows")
    finally:
        conn.close()

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print("RLS CUTOVER CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
