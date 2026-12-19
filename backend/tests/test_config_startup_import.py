"""Start-up import must not circular-import when DATABASE_URL is set.

Regression: ``app.core.config`` applies console overrides during its own
import, and the override loader mapped the environment through
``settings`` -- which does not exist yet at that point. With
``DATABASE_URL`` set (CI, production containers) every process died at
import: pytest collection failed and Gunicorn workers never booted.
Local runs without ``DATABASE_URL`` never hit it.

These tests import the config in a fresh interpreter, exactly like a
starting process, with an unreachable database URL: the override load
must warn and continue, never block start-up.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _import_config(environment: str | None) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql://ci:ci@127.0.0.1:1/oraone",
        "JWT_SECRET_KEY": "ci-only-jwt-secret-key-change-me-32-bytes-long",
        "PYTHONPATH": str(BACKEND_ROOT),
    }
    if environment is None:
        env.pop("ENVIRONMENT", None)
    else:
        env["ENVIRONMENT"] = environment
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "from app.core.config import settings; "
            "from app.core import config_overrides; "
            "print(config_overrides._console_environment()); "
            "print(settings.environment)",
        ],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize(
    ("environment", "bucket", "canonical"),
    [
        ("development", "local", "development"),
        ("test", "local", "test"),
        ("production", "production", "production"),
        ("staging", "production", "staging"),
        (None, "production", "production"),
    ],
)
def test_config_imports_with_database_url_set(
    environment: str | None, bucket: str, canonical: str
) -> None:
    result = _import_config(environment)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-2:] == [bucket, canonical]
