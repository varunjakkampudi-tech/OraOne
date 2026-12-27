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
    migration = _load_migration("20261224_0088_chunks_org_not_null.py")
    assert migration.revision == "0088_chunks_org_not_null"
    assert migration.down_revision == "0087_booking_notification_log"
    # Both parents are backfilled before orphans are deleted, and the
    # delete only removes rows that are still unreachable.
    assert "FROM public.documents" in migration.BACKFILL_FROM_DOCUMENTS
    assert "FROM public.website_pages" in migration.BACKFILL_FROM_WEBSITES
    assert "organization_id IS NULL" in migration.DELETE_ORPHANS
    source = (
        BACKEND / "alembic" / "versions" / "20261224_0088_chunks_org_not_null.py"
    ).read_text()
    upgrade = source.split("def upgrade()")[1].split("def downgrade()")[0]
    assert upgrade.index("BACKFILL_FROM_DOCUMENTS") < upgrade.index("DELETE_ORPHANS")
    assert upgrade.index("DELETE_ORPHANS") < upgrade.index("nullable=False")


def test_every_migration_revision_id_fits_alembic_version_column() -> None:
    # alembic_version.version_num is VARCHAR(32): a longer revision id
    # fails the upgrade when Alembic writes the version row (the first
    # 0088 id was 33 characters and failed CI exactly that way).
    import ast

    versions = BACKEND / "alembic" / "versions"
    for path in sorted(versions.glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in tree.body:
            target = None
            if isinstance(node, ast.AnnAssign):
                target = node.target
            elif isinstance(node, ast.Assign) and node.targets:
                target = node.targets[0]
            if isinstance(target, ast.Name) and target.id == "revision":
                revision = ast.literal_eval(node.value)
                assert len(revision) <= 32, f"{path.name}: {revision!r} over 32 chars"


def test_migration_0088_orphan_report_is_a_read_only_dry_run() -> None:
    migration = _load_migration("20261224_0088_chunks_org_not_null.py")
    import re

    report = migration.ORPHAN_REPORT_SQL.strip().upper()
    assert report.startswith("SELECT")
    for keyword in ("UPDATE", "DELETE", "INSERT", "ALTER", "DROP"):
        assert not re.search(rf"\b{keyword}\b", report)
    for column in (
        "null_organization_chunks",
        "backfill_from_documents",
        "backfill_from_websites",
        "orphans_to_delete",
    ):
        assert column in migration.ORPHAN_REPORT_SQL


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
    assert (
        "bash -s -- deploy $GITHUB_SHA ${{ steps.archive.outputs.sha256 }}" in workflow
    )
    # Archive is bound to the exact SHA and checksum-verified on the host.
    assert "git rev-parse HEAD" in workflow
    assert "git archive --format=tar.gz" in workflow and '"$GITHUB_SHA"' in workflow
    remote = (REPO / "scripts" / "deploy-remote.sh").read_text()
    assert "ARCHIVE_SHA256_ARG" in remote
    assert "release archive checksum mismatch; refusing to extract" in remote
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
    # Owner approval recorded 2026-12-27 with expiry; not a fix claim.
    assert "Approved by repository owner on 2026-12-27" in register
    assert "Re-evaluate by 2027-01-24" in register
    assert "Pending — owner decision required" not in register


def test_risk_register_reconciled_with_advisory() -> None:
    register = (REPO / "docs" / "security" / "RISK_EXCEPTIONS.md").read_text()
    # Severity and fix status match GHSA-rr9w-vmjp-9cg9, not "unknown".
    assert "Medium" in register and "5.7" in register
    assert "13.1.0" in register
    assert "not on PyPI" in register
    assert "Unknown (advisory severity not recorded" not in register
    # A concrete re-evaluation date; owner approval recorded 2026-12-27.
    assert "2027-01-24" in register
    assert "Approved by repository owner on 2026-12-27" in register
    assert "Pending — owner decision required" not in register
    index = (REPO / "docs" / "README.md").read_text()
    assert "Accepted risk exceptions" not in index


def test_rls_docs_match_migration_0088_and_enforced_state() -> None:
    rls = (REPO / "docs" / "security" / "ROW-LEVEL-SECURITY.md").read_text()
    # 0088 already backfilled; the stage-1 note must not say otherwise.
    assert "backfill before cutover" not in rls
    assert "0088_chunks_org_not_null" in rls
    # Cutover done 27 December 2026: docs claim enforcement, dated, and the
    # architecture doc agrees (no stale "inert" claim remains).
    assert "enforcing in production since the cutover on" in rls
    assert "not yet enforcing" not in rls
    system = (REPO / "docs" / "architecture" / "SYSTEM.md").read_text()
    assert "enforcing in production since the 27 December 2026" in system
    assert "inert until the `oraone_app` role cutover" not in system
    # Compose encodes the app role so a deploy cannot silently revert to
    # the superuser connection; migrations stay on the owner role.
    compose = (REPO / "docker-compose.prod.yml").read_text()
    assert "oraone_app:${APP_DB_PASSWORD" in compose
    assert "oraone_admin:${DB_PASSWORD" in compose
    # The sentinel default only lets CI render the Compose config; it can
    # never authenticate, and the deploy script refuses when the real
    # APP_DB_PASSWORD is unset, so a missing value still fails closed.
    assert "app-db-password-not-set" in compose
    deploy = (REPO / "scripts" / "deploy-remote.sh").read_text()
    assert 'read_env_key "$LIVE/.env.production" APP_DB_PASSWORD' in deploy
    assert "app-db-password-not-set" in deploy


def test_rls_cutover_check_script_is_readonly_and_fail_closed() -> None:
    script = (REPO / "backend" / "scripts" / "rls_cutover_check.py").read_text()
    assert "readonly=True" in script
    assert 'user != "oraone_app"' in script
    assert "rolbypassrls" in script
    assert "relforcerowsecurity" in script
    assert "unstamped" in script
    # DSN comes from the environment only; nothing prints it.
    assert "RLS_CHECK_DATABASE_URL" in script
    assert "print(_dsn" not in script and "print(raw" not in script
