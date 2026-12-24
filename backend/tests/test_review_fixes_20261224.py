"""Regression pins for the 24 December 2026 detailed-review fixes.

Covers: RLS cutover step 2 (migration 0088), the pinned deploy host
key + exact-SHA CI gate + SHA argument in deploy.yml, and the single
registered pip-audit exception. These are static contract tests; the
live behaviour is exercised by CI (migrations upgrade head against
PostgreSQL, the security audit job, and the manual deploy itself).
"""

import importlib.util
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent


def _load_migration(name: str):
    path = BACKEND / "alembic" / "versions" / name
    spec = importlib.util.spec_from_file_location(name.removesuffix(".py"), path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_0088_backfills_then_tightens_document_chunks_org() -> None:
    migration = _load_migration("20261224_0088_document_chunks_org_not_null.py")
    assert migration.revision == "0088_document_chunks_org_not_null"
    assert migration.down_revision == "0087_booking_notification_log"
    # Both parents are backfilled before orphans are deleted, and the
    # delete only removes rows that are still unreachable.
    assert "FROM public.documents" in migration.BACKFILL_FROM_DOCUMENTS
    assert "FROM public.website_pages" in migration.BACKFILL_FROM_WEBSITES
    assert "organization_id IS NULL" in migration.DELETE_ORPHANS
    source = (
        BACKEND
        / "alembic"
        / "versions"
        / "20261224_0088_document_chunks_org_not_null.py"
    ).read_text()
    upgrade = source.split("def upgrade()")[1].split("def downgrade()")[0]
    assert upgrade.index("BACKFILL_FROM_DOCUMENTS") < upgrade.index("DELETE_ORPHANS")
    assert upgrade.index("DELETE_ORPHANS") < upgrade.index("nullable=False")


def test_document_chunk_model_org_is_not_null() -> None:
    from app.database.models.document_chunk import DocumentChunk

    column = DocumentChunk.__table__.c.organization_id
    assert column.nullable is False


def test_deploy_workflow_pins_host_key_and_passes_sha() -> None:
    workflow = (REPO / ".github" / "workflows" / "deploy.yml").read_text()
    # Pinned host key, fail closed, never trust-on-first-use.
    assert "DEPLOY_KNOWN_HOSTS" in workflow
    assert "ssh-keyscan -H" not in workflow
    assert "StrictHostKeyChecking=yes" in workflow
    # deploy-remote.sh refuses to run without the commit SHA argument.
    assert "bash -s -- deploy $GITHUB_SHA" in workflow
    # Exact-SHA CI gate before the deploy job.
    assert "verify-ci:" in workflow
    assert "needs: verify-ci" in workflow
    assert "head_sha=$GITHUB_SHA" in workflow


def test_single_registered_pip_audit_exception() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    assert ci.count("--ignore-vuln") == 1
    assert "--ignore-vuln CVE-2026-137940" in ci
    # The stale ignore removed on 2026-12-24 must not creep back.
    assert "CVE-2026-25990" not in ci
    register = (REPO / "docs" / "security" / "RISK_EXCEPTIONS.md").read_text()
    assert "CVE-2026-137940" in register
    # Recorded honestly as pending, not as an approved exception.
    assert "Pending — owner decision required" in register
