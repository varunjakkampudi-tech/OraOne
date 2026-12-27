"""Guard: every environment variable the code reads is in an env template.

The four templates (root and backend, development and production) are the
operator-facing list of configuration. A variable the code reads but no
template lists is invisible to whoever deploys the stack, and a template
variable nothing reads is stale guidance. This test extracts the names the
repository actually reads and checks both directions.

Extraction is deliberately static (no application imports) and covers:

- Python literal reads in ``backend/app``, ``backend/scripts``,
  ``backend/alembic`` and the backend entry points, including the small
  helper wrappers (``_int_env``, ``_enforce_flag``, ``_value``,
  ``default_env`` specs) and ``*_ENV = "NAME"`` constants;
- the ``config_registry`` keys, with their declared environments;
- OAuth names built from a per-provider prefix in ``oauth_service``;
- seed-account password names listed in ``seed_dev_users``;
- ``process.env`` / ``import.meta.env`` reads in the web app, Vite and
  Playwright configuration, end-to-end specs and TypeScript scripts;
- shell inputs with defaults (``${NAME:-...}``) in ``scripts/*.sh``;
- Compose interpolation, the Caddyfile placeholder and Dockerfile
  ``ARG``/``ENV`` names.

Names that are read but must not appear in a template (platform variables,
one-time operator inputs, values the deploy tooling supplies) live in
``ALLOWLIST`` with the reason. Anything else missing from every template
fails here: add it to the template that matches where it is read.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent

TEMPLATES = {
    "root development": REPO / ".env.example",
    "root production": REPO / ".env.production.example",
    "backend development": BACKEND / ".env.example",
    "backend production": BACKEND / ".env.production.example",
}

# Read by the code, deliberately absent from every template.
ALLOWLIST = {
    "APP_VERSION": "Docker build argument; Compose derives it from IMAGE_TAG.",
    "BASE_URL": "Vite built-in exposed through import.meta.env.",
    "CI": "Set by the CI platform; Playwright reads it to forbid test.only.",
    "DEV": "Vite built-in exposed through import.meta.env.",
    "HOST": "Container-internal bind address set in frontend.Dockerfile.",
    "IMAGE_TAG": (
        "Exported by the deploy workflow and scripts/deploy-remote.sh; the "
        "root production template documents it in a note instead of setting it."
    ),
    "NODE_ENV": "Container-internal value set in frontend.Dockerfile.",
    "ORAONE_DEPLOY_BASE": (
        "Deploy-host base directory override read by "
        "scripts/deploy-remote.sh; defaults to /srv/apps/oraone and is "
        "supplied by the deploy tooling, not the app environment."
    ),
    "ORAONE_LIVE_EMAIL_RECIPIENTS": (
        "Pytest-only opt-in allowlist for live mail sends; kept out of the "
        "templates so it is never copied into a deployment."
    ),
    "ORAONE_LIVE_EMAIL_TEST": (
        "Pytest-only opt-in flag for live mail sends; kept out of the "
        "templates so it is never copied into a deployment."
    ),
    "PATH": "Container-internal value set in backend/Dockerfile.",
    "PYTEST_CURRENT_TEST": "Set by pytest itself while a test runs.",
    "RLS_CHECK_DATABASE_URL": (
        "One-time operator input for scripts/rls_cutover_check.py; it carries "
        "database credentials for the cutover check and must never sit in an "
        "env file."
    ),
    "PYTHONDONTWRITEBYTECODE": "Container-internal flag set in backend/Dockerfile.",
    "PYTHONUNBUFFERED": "Container-internal flag set in backend/Dockerfile.",
    "VERIFY_LOGIN_CODE": (
        "One-time sign-in code passed to the local verification script; a "
        "live code must never sit in an env file."
    ),
}

# Backend variables that exist only in the production template. Everything
# else in the development template must also be in the production one, so a
# variable added for local use cannot silently go missing in production.
BACKEND_PRODUCTION_ONLY = {
    "ORAONE_ALERT_WEBHOOK_URL": "Backup/deploy alerting runs on the server only.",
    "ORAONE_BACKUP_POST_COMMAND": "Backup hooks run on the server only.",
    "REDIS_PASSWORD": "Local Redis runs without a password; production requires one.",
}

_NAME = r"([A-Z][A-Z0-9_]*)"
_PYTHON_PATTERNS = (
    rf"""\bos\.getenv\(\s*["']{_NAME}["']""",
    rf"""\bos\.environ\.get\(\s*["']{_NAME}["']""",
    rf"""\bos\.environ\[\s*["']{_NAME}["']""",
    rf"""\b_int_env\(\s*["']{_NAME}["']""",
    rf"""\b_enforce_flag\(\s*["']{_NAME}["']""",
    rf"""\b_value\(\s*\w+,\s*["']{_NAME}["']""",
    rf"""\bsource\.get\(\s*["']{_NAME}["']""",
    rf"""^[A-Z][A-Z0-9_]*_ENV\s*=\s*["']{_NAME}["']""",
    rf""""default_env":\s*["']{_NAME}["']""",
    rf"""["']{_NAME}["']\s+(?:not\s+)?in\s+os\.environ""",
)
_JAVASCRIPT_PATTERNS = (
    rf"\bprocess\.env\.{_NAME}",
    rf"""\bprocess\.env\[\s*["']{_NAME}["']""",
    rf"\bimport\.meta\.env\.{_NAME}",
    rf"""\bimport\.meta\.env\[\s*["']{_NAME}["']""",
)


def _template_names(path: Path) -> list[str]:
    """Names a template sets; a leading ``#`` marks an optional commented entry."""
    names = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(rf"#?{_NAME}=", line)
        if match:
            names.append(match.group(1))
    return names


def _scan(paths, patterns, found: dict[str, set[str]]) -> None:
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in patterns:
            for match in re.finditer(pattern, text, re.MULTILINE):
                found.setdefault(match.group(1), set()).add(str(path.relative_to(REPO)))


def _registry_keys() -> dict[str, tuple[str, ...]]:
    """Config-registry key name -> declared environments (local/production)."""
    tree = ast.parse(
        (BACKEND / "app/core/config_registry.py").read_text(encoding="utf-8")
    )
    keys: dict[str, tuple[str, ...]] = {}
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", None) == "_key"
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            continue
        environments: tuple[str, ...] = ("local", "production")
        for keyword in node.keywords:
            if keyword.arg == "environments":
                environments = tuple(
                    value.value
                    for value in ast.walk(keyword.value)
                    if isinstance(value, ast.Constant) and isinstance(value.value, str)
                )
        keys[node.args[0].value] = environments
    return keys


def _code_names() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}

    python_files = [
        *(BACKEND / "app").rglob("*.py"),
        *(BACKEND / "scripts").rglob("*.py"),
        *(BACKEND / "alembic").rglob("*.py"),
        BACKEND / "server.py",
        BACKEND / "worker.py",
        BACKEND / "gunicorn.conf.py",
    ]
    _scan(python_files, _PYTHON_PATTERNS, found)

    for name in _registry_keys():
        found.setdefault(name, set()).add("backend/app/core/config_registry.py")

    oauth_source = (BACKEND / "app/services/oauth_service.py").read_text(
        encoding="utf-8"
    )
    for prefix in re.findall(rf'"env_prefix":\s*"{_NAME}"', oauth_source):
        for suffix in ("CLIENT_ID", "CLIENT_SECRET", "REDIRECT_URI"):
            found.setdefault(f"{prefix}_{suffix}", set()).add(
                "backend/app/services/oauth_service.py"
            )

    seed_source = (BACKEND / "scripts/seed_dev_users.py").read_text(encoding="utf-8")
    for name in re.findall(rf'\(\s*"[^"]+@[^"]*",\s*"{_NAME}"', seed_source):
        found.setdefault(name, set()).add("backend/scripts/seed_dev_users.py")

    javascript_files = [
        path
        for path in (REPO / "src").rglob("*")
        if path.suffix in {".ts", ".tsx"} and ".test." not in path.name
    ]
    javascript_files += [
        path for path in (REPO / "e2e").rglob("*") if path.suffix in {".ts", ".mjs"}
    ]
    javascript_files += [
        REPO / "vite.config.ts",
        REPO / "playwright.config.ts",
        *(REPO / "scripts").glob("*.ts"),
    ]
    _scan(javascript_files, _JAVASCRIPT_PATTERNS, found)

    _scan(
        (REPO / "scripts").glob("*.sh"),
        (rf"\$\{{{_NAME}[:?+\-=]",),
        found,
    )
    _scan(
        [REPO / "docker-compose.dev.yml", REPO / "docker-compose.prod.yml"],
        (rf"\$\{{{_NAME}",),
        found,
    )
    _scan([REPO / "Caddyfile"], (rf"\{{\${_NAME}",), found)
    _scan(
        [REPO / "frontend.Dockerfile", BACKEND / "Dockerfile"],
        (rf"^(?:ARG|ENV)\s+{_NAME}", rf"^    {_NAME}="),
        found,
    )
    return found


def _all_template_names() -> set[str]:
    names: set[str] = set()
    for path in TEMPLATES.values():
        names.update(_template_names(path))
    return names


def test_every_variable_the_code_reads_is_templated_or_allowlisted():
    missing = {
        name: sorted(locations)
        for name, locations in _code_names().items()
        if name not in _all_template_names() and name not in ALLOWLIST
    }
    assert not missing, (
        "environment variables read by the code but missing from every "
        f".env template (add them, or allowlist with a reason): {missing}"
    )


def test_no_template_variable_is_stale():
    code_names = _code_names()
    stale = {
        label: sorted(set(_template_names(path)) - set(code_names))
        for label, path in TEMPLATES.items()
    }
    stale = {label: names for label, names in stale.items() if names}
    assert not stale, f"template variables nothing reads: {stale}"


def test_allowlist_entries_are_current_and_explained():
    code_names = _code_names()
    templated = _all_template_names()
    for name, reason in ALLOWLIST.items():
        assert reason.strip(), f"allowlist entry {name} needs a reason"
        assert name in code_names, f"allowlist entry {name} is no longer read"
        assert name not in templated, (
            f"{name} is in a template now; remove it from the allowlist"
        )


def test_registry_keys_are_in_the_backend_template_for_their_environment():
    development = set(_template_names(TEMPLATES["backend development"]))
    production = set(_template_names(TEMPLATES["backend production"]))
    missing = {}
    for name, environments in _registry_keys().items():
        if "local" in environments and name not in development:
            missing.setdefault(name, []).append("backend/.env.example")
        if "production" in environments and name not in production:
            missing.setdefault(name, []).append("backend/.env.production.example")
    assert not missing, f"config-registry keys missing from templates: {missing}"


def test_backend_templates_stay_in_parity():
    development = set(_template_names(TEMPLATES["backend development"]))
    production = set(_template_names(TEMPLATES["backend production"]))
    assert development - production == set(), (
        "in backend/.env.example but missing from "
        f"backend/.env.production.example: {sorted(development - production)}"
    )
    assert production - development == set(BACKEND_PRODUCTION_ONLY), (
        "production-only backend variables changed; update "
        "BACKEND_PRODUCTION_ONLY with a reason, or add the variable to "
        f"backend/.env.example: {sorted(production - development)}"
    )


def test_templates_have_no_duplicate_entries():
    for label, path in TEMPLATES.items():
        names = _template_names(path)
        duplicates = sorted({name for name in names if names.count(name) > 1})
        assert not duplicates, f"{label} template repeats: {duplicates}"


def test_session_and_notification_overrides_are_in_both_backend_templates():
    # Regression: these were listed for development only, so a production
    # operator copying the production template never saw them.
    for label in ("backend development", "backend production"):
        names = set(_template_names(TEMPLATES[label]))
        for name in (
            "RATE_LIMIT_EMAIL_CHANGE_PER_15_MINUTES",
            "SUPPORT_NOTIFICATION_EMAIL",
            "WIDGET_SESSION_TTL_DAYS",
            "CONVERSATION_SHARE_TTL_DAYS",
        ):
            assert name in names, f"{name} missing from the {label} template"
