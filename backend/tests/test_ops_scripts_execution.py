"""Sandboxed execution tests for the operator scripts in ``scripts/``.

Unlike string-matching contract tests, these run the real shell scripts
end to end in a temporary directory: ``docker``/``curl``/``date`` are
stub executables placed first on ``PATH`` that log every invocation and
behave according to ``STUB_*`` environment variables, while ``gpg``,
``tar``, ``flock`` and ``sha256sum`` are the real tools so encryption,
archiving, locking and checksums are genuinely exercised. Nothing here
touches a real container, network, production path or credential: the
passphrase and webhook below are test fixtures, the webhook host is
``example.invalid`` and ``curl`` itself is stubbed.

``scripts/deploy-remote.sh`` defaults to production paths (``/srv/apps/oraone/...``),
so only its refusal guards -- which exit before touching the filesystem
or Docker -- are executed. ``scripts/verify.sh`` derives its root from
its own location, so it is copied byte-for-byte into the sandbox (the
copy is asserted identical) and run against stub Python/bun/npm tools.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
SCRIPTS = REPO / "scripts"
BASH = shutil.which("bash")
FIXED_TS = "20261226T120000Z"
FIXTURE_PASSPHRASE = "unit-test-passphrase-fixture"
FIXTURE_WEBHOOK = "https://example.invalid/hook"
REVISION = "0088_test"

pytestmark = pytest.mark.skipif(
    BASH is None, reason="bash is required to execute the operator scripts"
)


def _require_tools(*names: str) -> None:
    missing = [name for name in names if shutil.which(name) is None]
    if missing:
        pytest.skip(f"required tool(s) not on PATH: {', '.join(missing)}")


@dataclass
class Sandbox:
    """A temp root with a stub bin dir, stub log and isolated HOME/TMPDIR."""

    root: Path
    bin: Path = field(init=False)
    log: Path = field(init=False)
    tmpdir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "stub.log"
        self.tmpdir = self.root / "tmp"
        self.tmpdir.mkdir()
        gnupg_home = self.root / "gnupg"
        gnupg_home.mkdir(mode=0o700)

    def stub(self, name: str, body: str) -> Path:
        path = self.bin / name
        path.write_text(f"#!{BASH}\n{body}\n")
        path.chmod(0o755)
        return path

    def env(
        self,
        extra: dict[str, str] | None = None,
        *,
        path: str | None = None,
    ) -> dict[str, str]:
        # Built from scratch so ambient ORAONE_*/STUB_* values from the
        # developer or CI environment can never leak into a script run.
        env = {
            "PATH": path or f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            "HOME": str(self.root),
            "TMPDIR": str(self.tmpdir),
            "GNUPGHOME": str(self.root / "gnupg"),
            "STUB_LOG": str(self.log),
            "LC_ALL": "C",
        }
        env.update(extra or {})
        return env

    def run(
        self,
        script: Path,
        args: tuple[str, ...] = (),
        extra_env: dict[str, str] | None = None,
        *,
        cwd: Path | None = None,
        path: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        assert BASH is not None
        return subprocess.run(
            [BASH, str(script), *args],
            cwd=cwd or self.root,
            env=self.env(extra_env, path=path),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def log_text(self) -> str:
        return self.log.read_text() if self.log.exists() else ""

    def log_lines(self, prefix: str | None = None) -> list[str]:
        lines = self.log_text().splitlines()
        if prefix is None:
            return lines
        return [line for line in lines if line.startswith(prefix)]


def _stub_curl(sb: Sandbox) -> None:
    # Records argv and the stdin config separately so tests can prove the
    # webhook URL travels via stdin, never via the argument list.
    sb.stub(
        "curl",
        'printf \'curl %s\\n\' "$*" >> "$STUB_LOG"\n'
        "printf 'curl-stdin-begin\\n' >> \"$STUB_LOG\"\n"
        'cat >> "$STUB_LOG"\n'
        "printf 'curl-stdin-end\\n' >> \"$STUB_LOG\"\n"
        'exit "${STUB_CURL_EXIT:-0}"',
    )


def _stub_fixed_date(sb: Sandbox) -> None:
    real_date = shutil.which("date")
    assert real_date is not None
    sb.stub(
        "date",
        'case "$*" in *"+%Y%m%dT%H%M%SZ"*)\n'
        f"  printf '%s\\n' '{FIXED_TS}'\n"
        "  ;;\n"
        "  *)\n"
        f'    exec "{real_date}" "$@"\n'
        "    ;;\n"
        "esac",
    )


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


# ───────────────────────────── backup.sh ─────────────────────────────


def _stub_docker_for_backup(sb: Sandbox) -> None:
    sb.stub(
        "docker",
        r"""
printf 'docker %s\n' "$*" >> "$STUB_LOG"
case "$1" in
  inspect)
    printf '%s\n' "${STUB_PG_RUNNING:-true}"
    ;;
  volume)
    if [ "${STUB_MISSING_VOLUME:-}" = "$3" ]; then exit 1; fi
    ;;
  exec)
    case "$*" in
      *pg_dump*)
        case "${STUB_PG_DUMP_MODE:-ok}" in
          fail) exit 3 ;;
          empty) ;;
          badheader) printf 'not-a-dump' ;;
          *) printf 'PGDMP-fixture-custom-dump' ;;
        esac
        ;;
      *psql*)
        printf '%s\n' "${STUB_ALEMBIC_REVISION:-0088_test}"
        ;;
      *) exit 9 ;;
    esac
    ;;
  run)
    volume=""
    host_work=""
    out=""
    prev=""
    for arg in "$@"; do
      case "$prev" in
        -v)
          case "$arg" in
            *:/data:ro) volume="${arg%%:*}" ;;
            *:/backup) host_work="${arg%%:*}" ;;
          esac
          ;;
        -czf) out="$(basename "$arg")" ;;
      esac
      prev="$arg"
    done
    if [ "${STUB_ARCHIVE_FAIL_VOLUME:-}" = "$volume" ]; then exit 4; fi
    stage="$host_work/.stub-stage-$volume"
    mkdir -p "$stage"
    printf 'fixture content of %s\n' "$volume" > "$stage/file.txt"
    tar -czf "$host_work/$out" -C "$stage" .
    rm -rf "$stage"
    ;;
  *) exit 9 ;;
esac
""",
    )


@dataclass
class BackupSandbox:
    sb: Sandbox
    env: dict[str, str]
    live: Path
    backup_dir: Path
    passphrase_file: Path

    @property
    def output(self) -> Path:
        return self.backup_dir / f"oraone-backup-{FIXED_TS}.tar.gpg"


def _backup_sandbox(tmp_path: Path) -> BackupSandbox:
    _require_tools("gpg", "tar", "flock", "sha256sum", "stat", "readlink", "date")
    sb = Sandbox(tmp_path)
    _stub_docker_for_backup(sb)
    _stub_curl(sb)
    _stub_fixed_date(sb)
    live = tmp_path / "live"
    live.mkdir()
    (live / ".image-tag").write_text("abc1234\n")
    secret_dir = tmp_path / "secret"
    secret_dir.mkdir(mode=0o700)
    passphrase_file = secret_dir / "passphrase.txt"
    passphrase_file.write_text(FIXTURE_PASSPHRASE + "\n")
    passphrase_file.chmod(0o600)
    backup_dir = tmp_path / "backups"
    env = {
        "ORAONE_HOME": str(live),
        "ORAONE_BACKUP_DIR": str(backup_dir),
        "ORAONE_BACKUP_PASSPHRASE_FILE": str(passphrase_file),
        "ORAONE_ALERT_WEBHOOK_URL": FIXTURE_WEBHOOK,
    }
    return BackupSandbox(sb, env, live, backup_dir, passphrase_file)


def _seed_old_backup(backup_dir: Path, name: str, *, sidecar: bool = True) -> Path:
    path = backup_dir / name
    path.write_bytes(b"old-backup-fixture")
    if sidecar:
        Path(f"{path}.sha256").write_text(f"{'0' * 64}  {name}\n")
    return path


def _decrypt_bundle(
    sb: Sandbox, backup: Path, passphrase_file: Path
) -> dict[str, bytes]:
    gpg = shutil.which("gpg")
    assert gpg is not None
    result = subprocess.run(
        [
            gpg,
            "--batch",
            "--yes",
            "--decrypt",
            "--passphrase-file",
            str(passphrase_file),
            str(backup),
        ],
        env=sb.env(),
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as bundle:
        return {
            member.name: bundle.extractfile(member).read()  # type: ignore[union-attr]
            for member in bundle.getmembers()
        }


def test_backup_success_publishes_encrypted_bundle_sidecar_and_alert(
    tmp_path: Path,
) -> None:
    ctx = _backup_sandbox(tmp_path)
    ctx.backup_dir.mkdir(mode=0o755)
    keep_newest_old = _seed_old_backup(
        ctx.backup_dir, "oraone-backup-20200103T000000Z.tar.gpg"
    )
    pruned = [
        _seed_old_backup(ctx.backup_dir, f"oraone-backup-2020010{day}T000000Z.tar.gpg")
        for day in (1, 2)
    ]
    other_mode = _seed_old_backup(
        ctx.backup_dir, "oraone-predeploy-20200101T000000Z.tar.gpg"
    )
    non_matching = _seed_old_backup(
        ctx.backup_dir, "oraone-backup-manual.tar.gpg", sidecar=False
    )
    symlink_target = tmp_path / "symlink-target"
    symlink_target.write_bytes(b"must survive")
    pattern_symlink = ctx.backup_dir / "oraone-backup-20190101T000000Z.tar.gpg"
    pattern_symlink.symlink_to(symlink_target)
    post_record = tmp_path / "post-record.txt"
    post_script = tmp_path / "post.sh"
    post_script.write_text(
        f"#!{BASH}\n"
        f'printf \'%s\\n\' "$1" >> "{post_record}"\n'
        # Retention must not have run yet when the post-command runs.
        f'if [ -e "{pruned[0]}" ]; then echo retention-pending >> "{post_record}"; fi\n'
    )
    post_script.chmod(0o755)
    env = {
        **ctx.env,
        "ORAONE_BACKUP_KEEP": "2",
        "ORAONE_BACKUP_POST_COMMAND": f'"{post_script}" "$1"',
    }

    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _mode(ctx.backup_dir) == 0o700  # pre-existing loose dir tightened
    assert ctx.output.is_file() and _mode(ctx.output) == 0o600
    sidecar = Path(f"{ctx.output}.sha256")
    digest = hashlib.sha256(ctx.output.read_bytes()).hexdigest()
    assert sidecar.read_text() == f"{digest}  {ctx.output.name}\n"
    assert _mode(sidecar) == 0o600
    # Retention: newest 2 scheduled backups kept; only exact-pattern
    # regular files of this mode pruned, with their sidecars.
    assert keep_newest_old.exists()
    for old in pruned:
        assert not old.exists()
        assert not Path(f"{old}.sha256").exists()
    assert other_mode.exists() and non_matching.exists()
    assert (
        pattern_symlink.is_symlink() and symlink_target.read_bytes() == b"must survive"
    )
    # Post-command received the published path, before retention ran.
    assert post_record.read_text().splitlines() == [
        str(ctx.output),
        "retention-pending",
    ]
    # The bundle really decrypts to exactly the five expected files.
    members = _decrypt_bundle(ctx.sb, ctx.output, ctx.passphrase_file)
    assert sorted(members) == [
        "database.dump",
        "manifest.txt",
        "oraone_caddy_config.tar.gz",
        "oraone_caddy_data.tar.gz",
        "oraone_uploads.tar.gz",
    ]
    assert members["database.dump"].startswith(b"PGDMP")
    manifest = members["manifest.txt"].decode()
    assert f"created_utc={FIXED_TS}" in manifest
    assert "mode=scheduled" in manifest
    assert "image_tag=abc1234" in manifest
    assert f"alembic_revision={REVISION}" in manifest
    # Docker was driven exactly through dump + three volume archives.
    docker_log = ctx.sb.log_lines("docker ")
    assert any(
        "inspect" in line and "oraone-prod-postgres" in line for line in docker_log
    )
    assert sum("pg_dump" in line for line in docker_log) == 1
    for volume in ("oraone_uploads", "oraone_caddy_data", "oraone_caddy_config"):
        assert any(f"volume inspect {volume}" in line for line in docker_log)
        assert any(f"{volume}:/data:ro" in line for line in docker_log)
    # Alert: one ok ping; URL only in the stdin config, never in argv.
    curl_argv = ctx.sb.log_lines("curl ")
    assert len(curl_argv) == 1
    assert FIXTURE_WEBHOOK not in curl_argv[0]
    assert '"status":"ok"' in curl_argv[0]
    assert f'url = "{FIXTURE_WEBHOOK}"' in ctx.sb.log_text()
    assert list(ctx.sb.tmpdir.iterdir()) == []  # work dir cleaned up


def test_backup_predeploy_mode_names_and_prunes_only_predeploy(
    tmp_path: Path,
) -> None:
    ctx = _backup_sandbox(tmp_path)
    ctx.backup_dir.mkdir(mode=0o700)
    old_predeploy = _seed_old_backup(
        ctx.backup_dir, "oraone-predeploy-20200101T000000Z.tar.gpg"
    )
    old_scheduled = _seed_old_backup(
        ctx.backup_dir, "oraone-backup-20200101T000000Z.tar.gpg"
    )
    env = {**ctx.env, "ORAONE_BACKUP_PREDEPLOY_KEEP": "1"}

    result = ctx.sb.run(SCRIPTS / "backup.sh", ("--pre-deploy",), env)

    assert result.returncode == 0, result.stdout + result.stderr
    output = ctx.backup_dir / f"oraone-predeploy-{FIXED_TS}.tar.gpg"
    assert output.is_file()
    assert not old_predeploy.exists()
    assert old_scheduled.exists()
    manifest = _decrypt_bundle(ctx.sb, output, ctx.passphrase_file)[
        "manifest.txt"
    ].decode()
    assert "mode=predeploy" in manifest


def test_backup_unknown_argument_is_usage_error_without_side_effects(
    tmp_path: Path,
) -> None:
    ctx = _backup_sandbox(tmp_path)
    result = ctx.sb.run(SCRIPTS / "backup.sh", ("--bogus",), ctx.env)
    assert result.returncode == 2
    assert "usage:" in result.stderr
    assert ctx.sb.log_lines() == []
    assert not ctx.backup_dir.exists()


@pytest.mark.parametrize("keep", ["0", "-1", "10001", "abc", "1.5"])
def test_backup_invalid_retention_count_refuses_before_any_work(
    tmp_path: Path, keep: str
) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "ORAONE_BACKUP_KEEP": keep}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert "retention count" in result.stdout
    assert ctx.sb.log_lines("docker ") == []  # docker never consulted
    assert '"status":"failed"' in ctx.sb.log_text()  # failure alert sent
    assert not ctx.backup_dir.exists()


@pytest.mark.parametrize(
    "override",
    [
        {"ORAONE_BACKUP_DIR": ""},
        {"ORAONE_BACKUP_PASSPHRASE_FILE": ""},
        {"ORAONE_BACKUP_DIR": "relative/backups"},
        {"ORAONE_BACKUP_PASSPHRASE_FILE": "relative/passphrase.txt"},
        {"ORAONE_HOME": "relative/live"},
    ],
)
def test_backup_missing_or_relative_paths_refuse(
    tmp_path: Path, override: dict[str, str]
) -> None:
    ctx = _backup_sandbox(tmp_path)
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env={**ctx.env, **override})
    assert result.returncode == 1
    assert ctx.sb.log_lines("docker ") == []
    assert not ctx.backup_dir.exists()


def test_backup_dir_inside_live_copy_refuses(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "ORAONE_BACKUP_DIR": str(ctx.live / "backups")}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert "outside the live copy" in result.stdout
    assert not (ctx.live / "backups").exists()


def test_backup_passphrase_inside_backup_dir_refuses(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {
        **ctx.env,
        "ORAONE_BACKUP_PASSPHRASE_FILE": str(ctx.backup_dir / "passphrase.txt"),
    }
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert "outside both" in result.stdout
    assert ctx.sb.log_lines("docker ") == []


@pytest.mark.parametrize("content,mode", [("fixture\n", 0o644), ("  \n", 0o600)])
def test_backup_unusable_passphrase_file_refuses(
    tmp_path: Path, content: str, mode: int
) -> None:
    ctx = _backup_sandbox(tmp_path)
    ctx.passphrase_file.write_text(content)
    ctx.passphrase_file.chmod(mode)
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=ctx.env)
    assert result.returncode == 1
    assert "passphrase file" in result.stdout
    assert ctx.sb.log_lines("docker ") == []  # refused before docker inspect
    assert not ctx.backup_dir.exists()
    # Failure still pings the alert webhook exactly once.
    assert '"status":"failed"' in ctx.sb.log_text()


def test_backup_dry_run_ready_creates_nothing_and_only_inspects(
    tmp_path: Path,
) -> None:
    ctx = _backup_sandbox(tmp_path)
    result = ctx.sb.run(SCRIPTS / "backup.sh", ("--dry-run",), ctx.env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DRY RUN: prerequisites look ready." in result.stdout
    assert str(ctx.output) in result.stdout
    assert not ctx.backup_dir.exists()
    docker_log = ctx.sb.log_lines("docker ")
    assert len(docker_log) == 1 and "inspect" in docker_log[0]
    assert ctx.sb.log_lines("curl ") == []  # dry-run never alerts


def test_backup_dry_run_reports_problems_and_exits_nonzero(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    ctx.passphrase_file.chmod(0o644)
    env = {**ctx.env, "STUB_PG_RUNNING": "false"}
    result = ctx.sb.run(SCRIPTS / "backup.sh", ("--dry-run",), env)
    assert result.returncode == 1
    assert "passphrase file: PROBLEM" in result.stdout
    assert "container NOT running" in result.stdout
    assert "2 prerequisite problem(s)" in result.stdout
    assert not ctx.backup_dir.exists()


def test_backup_dry_run_existing_output_is_a_problem(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    ctx.backup_dir.mkdir(mode=0o700)
    ctx.output.write_bytes(b"already here")
    result = ctx.sb.run(SCRIPTS / "backup.sh", ("--dry-run",), ctx.env)
    assert result.returncode == 1
    assert "already exists" in result.stdout
    assert ctx.output.read_bytes() == b"already here"


def test_backup_missing_tool_fails_dry_run_and_real_run(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    # Restricted PATH: every tool the script needs except gpg, plus stubs.
    restricted = tmp_path / "restricted-bin"
    restricted.mkdir()
    for tool in (
        "grep",
        "stat",
        "readlink",
        "id",
        "du",
        "cut",
        "tar",
        "sha256sum",
        "flock",
        "basename",
        "cat",
        "chmod",
        "mkdir",
        "rm",
        "mv",
        "mktemp",
        "sort",
        "cmp",
        "head",
        "ls",
        "dirname",
    ):
        source = shutil.which(tool)
        assert source is not None, tool
        (restricted / tool).symlink_to(source)
    for stub_name in ("docker", "curl", "date"):
        (restricted / stub_name).symlink_to(ctx.sb.bin / stub_name)
    path = str(restricted)

    dry = ctx.sb.run(SCRIPTS / "backup.sh", ("--dry-run",), ctx.env, path=path)
    assert dry.returncode == 1
    assert "tool missing:" in dry.stdout and "gpg" in dry.stdout
    assert not ctx.backup_dir.exists()

    ctx.sb.log.unlink()  # forget the dry run's docker inspect
    real = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=ctx.env, path=path)
    assert real.returncode == 1
    assert "gpg is not on PATH" in real.stdout
    assert ctx.sb.log_lines("docker ") == []


def test_backup_postgres_not_running_refuses_before_creating_dir(
    tmp_path: Path,
) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "STUB_PG_RUNNING": "false"}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert "is not running" in result.stdout
    assert not ctx.backup_dir.exists()
    assert '"status":"failed"' in ctx.sb.log_text()


def test_backup_refuses_to_overwrite_existing_output(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    ctx.backup_dir.mkdir(mode=0o700)
    ctx.output.write_bytes(b"previous backup")
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=ctx.env)
    assert result.returncode == 1
    assert "refusing to overwrite" in result.stdout
    assert ctx.output.read_bytes() == b"previous backup"
    assert not any("pg_dump" in line for line in ctx.sb.log_lines("docker "))


def test_backup_lock_contention_refuses_concurrent_run(tmp_path: Path) -> None:
    fcntl = pytest.importorskip("fcntl")
    ctx = _backup_sandbox(tmp_path)
    ctx.backup_dir.mkdir(mode=0o700)
    lock_path = ctx.backup_dir / ".backup.lock"
    with lock_path.open("a+") as lock_handle:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=ctx.env)
    assert result.returncode == 1
    assert "another backup is already running" in result.stdout
    assert not any("pg_dump" in line for line in ctx.sb.log_lines("docker "))
    assert not ctx.output.exists()


@pytest.mark.parametrize(
    "dump_mode,message",
    [
        ("fail", "pg_dump failed"),
        ("empty", "pg_dump produced an empty file"),
        ("badheader", "missing PGDMP header"),
    ],
)
def test_backup_bad_pg_dump_publishes_nothing(
    tmp_path: Path, dump_mode: str, message: str
) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "STUB_PG_DUMP_MODE": dump_mode}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert message in result.stdout
    assert not ctx.output.exists()
    assert not Path(f"{ctx.output}.sha256").exists()
    assert [p.name for p in ctx.backup_dir.iterdir()] == [".backup.lock"]
    assert list(ctx.sb.tmpdir.iterdir()) == []


def test_backup_missing_volume_refuses_incomplete_backup(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "STUB_MISSING_VOLUME": "oraone_caddy_data"}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert "oraone_caddy_data does not exist" in result.stdout
    assert not ctx.output.exists()


def test_backup_archive_failure_publishes_nothing(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "STUB_ARCHIVE_FAIL_VOLUME": "oraone_uploads"}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert "archiving volume oraone_uploads failed" in result.stdout
    assert not ctx.output.exists()


def test_backup_invalid_alembic_revision_refuses_manifest(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "STUB_ALEMBIC_REVISION": "bad revision; injected=1"}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert "valid Alembic revision" in result.stdout
    assert not ctx.output.exists()


def test_backup_invalid_image_tag_becomes_unknown_in_manifest(
    tmp_path: Path,
) -> None:
    ctx = _backup_sandbox(tmp_path)
    (ctx.live / ".image-tag").write_text("bad tag\ninjected=1\n")
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=ctx.env)
    assert result.returncode == 0, result.stdout + result.stderr
    manifest = _decrypt_bundle(ctx.sb, ctx.output, ctx.passphrase_file)[
        "manifest.txt"
    ].decode()
    assert "image_tag=unknown" in manifest
    assert "injected" not in manifest


def test_backup_post_command_failure_keeps_backup_and_skips_retention(
    tmp_path: Path,
) -> None:
    ctx = _backup_sandbox(tmp_path)
    ctx.backup_dir.mkdir(mode=0o700)
    old = _seed_old_backup(ctx.backup_dir, "oraone-backup-20200101T000000Z.tar.gpg")
    env = {
        **ctx.env,
        "ORAONE_BACKUP_KEEP": "1",
        "ORAONE_BACKUP_POST_COMMAND": "exit 5",
    }
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 1
    assert "post-command failed" in result.stdout
    assert ctx.output.is_file()  # the backup itself is still published
    assert old.exists()  # retention deliberately not run
    assert '"status":"failed"' in ctx.sb.log_text()


def test_backup_alert_url_with_newline_is_never_pinged(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "ORAONE_ALERT_WEBHOOK_URL": "https://example.invalid/\nhook"}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "contains a newline; not pinging" in result.stdout
    assert ctx.sb.log_lines("curl ") == []


def test_backup_alert_failure_does_not_fail_the_backup(tmp_path: Path) -> None:
    ctx = _backup_sandbox(tmp_path)
    env = {**ctx.env, "STUB_CURL_EXIT": "7"}
    result = ctx.sb.run(SCRIPTS / "backup.sh", extra_env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert ctx.output.is_file()
    assert "alert webhook ping failed (ignored)" in result.stdout


# ───────────────────────── restore-drill.sh ─────────────────────────


def _stub_docker_for_drill(sb: Sandbox) -> None:
    sb.stub(
        "docker",
        r"""
printf 'docker %s\n' "$*" >> "$STUB_LOG"
case "$1" in
  info)
    if [ "${STUB_DOCKER_INFO_FAIL:-0}" = "1" ]; then exit 1; fi
    ;;
  container)
    if [ "${STUB_CONTAINER_EXISTS:-0}" = "1" ]; then exit 0; fi
    exit 1
    ;;
  inspect)
    case "$*" in
      *Labels*) printf '%s\n' "${STUB_LABEL:-1}" ;;
      *State.Running*) printf '%s\n' "${STUB_DRILL_RUNNING:-true}" ;;
      *) exit 9 ;;
    esac
    ;;
  run)
    if [ "${STUB_RUN_FAIL:-0}" = "1" ]; then exit 1; fi
    printf 'fixture-container-id\n'
    ;;
  cp)
    if [ ! -f "$2" ]; then exit 1; fi
    ;;
  rm)
    if [ "${STUB_RM_FAIL:-0}" = "1" ]; then exit 1; fi
    ;;
  exec)
    case "$*" in
      *pg_isready*)
        if [ "${STUB_READY_FAIL:-0}" = "1" ]; then exit 1; fi
        ;;
      *pg_restore*)
        if [ "${STUB_RESTORE_FAIL:-0}" = "1" ]; then exit 3; fi
        ;;
      *psql*)
        sql="$(cat)"
        printf 'psql-sql %s\n' "$sql" >> "$STUB_LOG"
        case "$sql" in
          *current_database*)
            printf '%s\n' "${STUB_TARGET_DB:-oraone_drill}" ;;
          *'CREATE ROLE oraone_app'*)
            printf 'DO\n' ;;
          *alembic_version*)
            printf '%s\n' "${STUB_DB_REVISION:-0088_test}" ;;
          *pg_extension*)
            printf '%s\n' "${STUB_VECTOR_COUNT:-1}" ;;
          *'FROM "users"'*) printf '3\n' ;;
          *'FROM "agents"'*) printf '2\n' ;;
          *'FROM "conversations"'*) printf '5\n' ;;
          *'FROM "organizations"'*) printf '1\n' ;;
          *) exit 9 ;;
        esac
        ;;
      *) exit 9 ;;
    esac
    ;;
  *) exit 9 ;;
esac
""",
    )
    # Readiness retries must not make the failure-path tests sleep 30s.
    sb.stub("sleep", 'printf \'sleep %s\\n\' "$*" >> "$STUB_LOG"')


@dataclass
class DrillSandbox:
    sb: Sandbox
    env: dict[str, str]
    backup_file: Path
    passphrase_file: Path


def _volume_archive_bytes(name: str) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        payload = f"fixture content of {name}\n".encode()
        info = tarfile.TarInfo("file.txt")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def _drill_sandbox(
    tmp_path: Path,
    *,
    manifest_lines: list[str] | None = None,
    dump: bytes = b"PGDMP-fixture-custom-dump",
    omit: tuple[str, ...] = (),
    extra_entry: bool = False,
    symlink_manifest: bool = False,
    sidecar: str = "valid",  # valid | absent | mismatch | wrong-name
) -> DrillSandbox:
    _require_tools("gpg", "tar", "sha256sum", "stat")
    sb = Sandbox(tmp_path)
    _stub_docker_for_drill(sb)
    secret_dir = tmp_path / "secret"
    secret_dir.mkdir(mode=0o700)
    passphrase_file = secret_dir / "passphrase.txt"
    passphrase_file.write_text(FIXTURE_PASSPHRASE + "\n")
    passphrase_file.chmod(0o600)
    if manifest_lines is None:
        manifest_lines = [
            f"created_utc={FIXED_TS}",
            "mode=scheduled",
            "image_tag=abc1234",
            f"alembic_revision={REVISION}",
        ]
    entries: dict[str, bytes] = {
        "manifest.txt": ("\n".join(manifest_lines) + "\n").encode(),
        "database.dump": dump,
        "oraone_uploads.tar.gz": _volume_archive_bytes("oraone_uploads"),
        "oraone_caddy_data.tar.gz": _volume_archive_bytes("oraone_caddy_data"),
        "oraone_caddy_config.tar.gz": _volume_archive_bytes("oraone_caddy_config"),
    }
    if extra_entry:
        entries["unexpected.txt"] = b"surprise"
    bundle_buffer = io.BytesIO()
    with tarfile.open(fileobj=bundle_buffer, mode="w") as bundle:
        for name, payload in entries.items():
            if name in omit:
                continue
            if symlink_manifest and name == "manifest.txt":
                info = tarfile.TarInfo(name)
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/hostname"
                bundle.addfile(info)
                continue
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            bundle.addfile(info, io.BytesIO(payload))
    plain_bundle = tmp_path / "bundle.tar"
    plain_bundle.write_bytes(bundle_buffer.getvalue())
    backup_file = tmp_path / f"oraone-backup-{FIXED_TS}.tar.gpg"
    gpg = shutil.which("gpg")
    assert gpg is not None
    encrypted = subprocess.run(
        [
            gpg,
            "--batch",
            "--yes",
            "--symmetric",
            "--cipher-algo",
            "AES256",
            # Fixture only: skip S2K stretching so the suite stays fast.
            # The production-strength encryption in backup.sh is
            # exercised as-is by the backup tests above.
            "--s2k-mode",
            "0",
            "--passphrase-file",
            str(passphrase_file),
            "--output",
            str(backup_file),
            str(plain_bundle),
        ],
        env=sb.env(),
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert encrypted.returncode == 0, encrypted.stderr.decode(errors="replace")
    plain_bundle.unlink()
    if sidecar != "absent":
        digest = hashlib.sha256(backup_file.read_bytes()).hexdigest()
        if sidecar == "mismatch":
            digest = "0" * 64
        entry_name = (
            "some-other-backup.tar.gpg" if sidecar == "wrong-name" else backup_file.name
        )
        Path(f"{backup_file}.sha256").write_text(f"{digest}  {entry_name}\n")
    env = {"ORAONE_BACKUP_PASSPHRASE_FILE": str(passphrase_file)}
    return DrillSandbox(sb, env, backup_file, passphrase_file)


def _drill_container_name(sb: Sandbox) -> str:
    for line in sb.log_lines("docker run "):
        match = re.search(r"--name (\S+)", line)
        assert match is not None, line
        return match.group(1)
    raise AssertionError(f"docker run never logged:\n{sb.log_text()}")


def test_restore_drill_success_restores_into_disposable_container_only(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path)
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), ctx.env)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "DRILL PASSED" in result.stdout
    assert "checksum sidecar: verified" in result.stdout
    assert f"alembic revision: {REVISION} (matches manifest)" in result.stdout
    for table, count in (
        ("users", 3),
        ("agents", 2),
        ("conversations", 5),
        ("organizations", 1),
    ):
        assert f"table {table}: {count} rows" in result.stdout
    container = _drill_container_name(ctx.sb)
    assert re.fullmatch(r"oraone-restore-drill-\d+-[0-9a-f]{12}", container)
    assert container != "oraone-prod-postgres"
    run_line = ctx.sb.log_lines("docker run ")[0]
    assert "--network none" in run_line
    assert "--label oraone.restore-drill=1" in run_line
    assert "--env-file" in run_line
    assert "POSTGRES_PASSWORD=" not in run_line
    assert not re.search(r"POSTGRES_PASSWORD=[0-9a-f]{64}", ctx.sb.log_text())
    assert not re.search(r"POSTGRES_PASSWORD=[0-9a-f]{64}", result.stdout)
    for published in (" -p ", " --publish", "oraone_uploads:", "oraone_caddy"):
        assert published not in run_line
    log = ctx.sb.log_text()
    # Target identity is proven before the dump is copied or restored.
    assert log.index("current_database") < log.index("docker cp ")
    assert log.index("docker cp ") < log.index("pg_restore")
    # The app role exists before restore so dumped grant ACLs apply cleanly.
    assert log.index("CREATE ROLE oraone_app") < log.index("pg_restore")
    assert "--no-privileges" not in log
    assert "oraone_drill" in log
    # Cleanup removes exactly the labelled container it created.
    assert f"docker rm -f -v {container}" in log
    assert list(ctx.sb.tmpdir.iterdir()) == []


def test_restore_drill_keep_leaves_container_and_warns(tmp_path: Path) -> None:
    ctx = _drill_sandbox(tmp_path)
    result = ctx.sb.run(
        SCRIPTS / "restore-drill.sh", (str(ctx.backup_file), "--keep"), ctx.env
    )
    assert result.returncode == 0, result.stdout + result.stderr
    container = _drill_container_name(ctx.sb)
    assert f"keeping disposable container {container}" in result.stdout
    assert ctx.sb.log_lines("docker rm ") == []


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("--bogus",),
        ("one.tar.gpg", "two.tar.gpg"),
    ],
)
def test_restore_drill_usage_errors(tmp_path: Path, args: tuple[str, ...]) -> None:
    ctx = _drill_sandbox(tmp_path)
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", args, ctx.env)
    assert result.returncode == 2
    assert "usage:" in result.stderr
    assert ctx.sb.log_lines("docker ") == []


def test_restore_drill_missing_file_and_passphrase_guards(tmp_path: Path) -> None:
    ctx = _drill_sandbox(tmp_path)
    missing = ctx.sb.run(
        SCRIPTS / "restore-drill.sh", (str(tmp_path / "nope.tar.gpg"),), ctx.env
    )
    assert missing.returncode == 1
    assert "backup file not found" in missing.stdout

    no_passphrase = ctx.sb.run(
        SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), {}
    )
    assert no_passphrase.returncode == 1
    assert "ORAONE_BACKUP_PASSPHRASE_FILE is required" in no_passphrase.stdout

    relative = ctx.sb.run(
        SCRIPTS / "restore-drill.sh",
        (str(ctx.backup_file),),
        {"ORAONE_BACKUP_PASSPHRASE_FILE": "relative/passphrase.txt"},
    )
    assert relative.returncode == 1
    assert "must be an absolute path" in relative.stdout
    assert ctx.sb.log_lines("docker ") == []


def test_restore_drill_loose_passphrase_mode_refuses_before_docker(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path)
    ctx.passphrase_file.chmod(0o644)
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), ctx.env)
    assert result.returncode == 1
    assert "passphrase file" in result.stdout
    assert ctx.sb.log_lines("docker ") == []


def test_restore_drill_dry_run_ready_decrypts_and_starts_nothing(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path)
    before = ctx.backup_file.read_bytes()
    result = ctx.sb.run(
        SCRIPTS / "restore-drill.sh", (str(ctx.backup_file), "--dry-run"), ctx.env
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DRY RUN: prerequisites look ready." in result.stdout
    assert "checksum sidecar: verified" in result.stdout
    assert ctx.backup_file.read_bytes() == before
    assert ctx.sb.log_lines("docker ") == ["docker info"]


def test_restore_drill_dry_run_absent_sidecar_warns_but_passes(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path, sidecar="absent")
    result = ctx.sb.run(
        SCRIPTS / "restore-drill.sh", (str(ctx.backup_file), "--dry-run"), ctx.env
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "checksum sidecar absent" in result.stdout


@pytest.mark.parametrize("sidecar", ["mismatch", "wrong-name"])
def test_restore_drill_bad_sidecar_refuses_before_any_container(
    tmp_path: Path, sidecar: str
) -> None:
    ctx = _drill_sandbox(tmp_path, sidecar=sidecar)
    dry = ctx.sb.run(
        SCRIPTS / "restore-drill.sh", (str(ctx.backup_file), "--dry-run"), ctx.env
    )
    assert dry.returncode == 1
    assert "prerequisite problem(s)" in dry.stdout

    real = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), ctx.env)
    assert real.returncode == 1
    assert ctx.sb.log_lines("docker run ") == []
    assert ctx.sb.log_lines("docker rm ") == []


def test_restore_drill_docker_daemon_unreachable_refuses(tmp_path: Path) -> None:
    ctx = _drill_sandbox(tmp_path)
    env = {**ctx.env, "STUB_DOCKER_INFO_FAIL": "1"}
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), env)
    assert result.returncode == 1
    assert "docker daemon is not reachable" in result.stdout
    assert ctx.sb.log_lines("docker run ") == []


def test_restore_drill_existing_container_name_is_never_reused_or_removed(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path)
    env = {**ctx.env, "STUB_CONTAINER_EXISTS": "1"}
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), env)
    assert result.returncode == 1
    assert "refusing to reuse or remove" in result.stdout
    assert ctx.sb.log_lines("docker run ") == []
    assert ctx.sb.log_lines("docker rm ") == []


def test_restore_drill_wrong_passphrase_fails_decryption(tmp_path: Path) -> None:
    ctx = _drill_sandbox(tmp_path)
    ctx.passphrase_file.write_text("a-different-fixture-passphrase\n")
    ctx.passphrase_file.chmod(0o600)
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), ctx.env)
    assert result.returncode == 1
    assert "decryption failed" in result.stdout
    assert ctx.sb.log_lines("docker run ") == []


@pytest.mark.parametrize(
    "kwargs,message",
    [
        ({"extra_entry": True}, "unexpected entry"),
        ({"omit": ("oraone_uploads.tar.gz",)}, "exactly the five files"),
        ({"symlink_manifest": True}, "non-regular-file entry"),
        ({"dump": b"not-a-dump"}, "missing PGDMP header"),
        (
            {"manifest_lines": ["mode=scheduled", "image_tag=abc1234"]},
            "no alembic_revision",
        ),
        (
            {
                "manifest_lines": [
                    "mode=scheduled",
                    "alembic_revision=bad revision!",
                ]
            },
            "alembic_revision is malformed",
        ),
    ],
)
def test_restore_drill_invalid_bundle_refused_before_container(
    tmp_path: Path, kwargs: dict, message: str
) -> None:
    ctx = _drill_sandbox(tmp_path, **kwargs)
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), ctx.env)
    assert result.returncode == 1
    assert message in result.stdout
    assert ctx.sb.log_lines("docker run ") == []


def test_restore_drill_unknown_manifest_key_is_not_printed(tmp_path: Path) -> None:
    ctx = _drill_sandbox(
        tmp_path,
        manifest_lines=[
            f"created_utc={FIXED_TS}",
            "mode=scheduled",
            "image_tag=abc1234",
            f"alembic_revision={REVISION}",
            "note=should-never-appear-in-logs",
        ],
    )
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), ctx.env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ignoring unknown manifest key" in result.stdout
    assert "should-never-appear-in-logs" not in result.stdout


def test_restore_drill_wrong_target_database_refuses_restore(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path)
    env = {**ctx.env, "STUB_TARGET_DB": "oraone"}
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), env)
    assert result.returncode == 1
    assert "not the disposable" in result.stdout
    assert ctx.sb.log_lines("docker cp ") == []
    assert "pg_restore" not in ctx.sb.log_text()
    container = _drill_container_name(ctx.sb)
    assert f"docker rm -f -v {container}" in ctx.sb.log_text()


def test_restore_drill_container_never_ready_fails_and_cleans_up(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path)
    env = {**ctx.env, "STUB_READY_FAIL": "1"}
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), env)
    assert result.returncode == 1
    assert "did not become ready" in result.stdout
    assert len(ctx.sb.log_lines("sleep ")) == 30
    assert ctx.sb.log_lines("docker cp ") == []
    container = _drill_container_name(ctx.sb)
    assert f"docker rm -f -v {container}" in ctx.sb.log_text()


def test_restore_drill_pg_restore_failure_cleans_up(tmp_path: Path) -> None:
    ctx = _drill_sandbox(tmp_path)
    env = {**ctx.env, "STUB_RESTORE_FAIL": "1"}
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), env)
    assert result.returncode == 1
    assert "pg_restore failed" in result.stdout
    container = _drill_container_name(ctx.sb)
    assert f"docker rm -f -v {container}" in ctx.sb.log_text()


def test_restore_drill_revision_mismatch_fails_and_cleans_up(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path)
    env = {**ctx.env, "STUB_DB_REVISION": "0099_other"}
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), env)
    assert result.returncode == 1
    assert "does not match the backup manifest" in result.stdout
    container = _drill_container_name(ctx.sb)
    assert f"docker rm -f -v {container}" in ctx.sb.log_text()


def test_restore_drill_missing_pgvector_fails(tmp_path: Path) -> None:
    ctx = _drill_sandbox(tmp_path)
    env = {**ctx.env, "STUB_VECTOR_COUNT": "0"}
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), env)
    assert result.returncode == 1
    assert "pgvector extension missing" in result.stdout


def test_restore_drill_cleanup_refuses_unlabelled_container(
    tmp_path: Path,
) -> None:
    ctx = _drill_sandbox(tmp_path)
    env = {**ctx.env, "STUB_LABEL": "0"}
    result = ctx.sb.run(SCRIPTS / "restore-drill.sh", (str(ctx.backup_file),), env)
    # The drill itself passed, but unverifiable cleanup must fail the run
    # rather than remove a container it cannot prove it owns.
    assert "DRILL PASSED" in result.stdout
    assert result.returncode == 1
    assert "refusing to remove container" in result.stdout
    assert ctx.sb.log_lines("docker rm ") == []


# ───────────────────────── deploy-remote.sh ─────────────────────────
# Only refusal guards are executed: they exit before any filesystem or
# Docker access, which matters because the script hard-codes production
# paths (/srv/apps/oraone/app*, /tmp/oraone-release.tar.gz). Assertions are
# behavioural (exit code, no stub invocations) rather than exact message
# text, so wording changes in the deploy path do not break them. The
# successful deploy/rollback paths are intentionally not executed here;
# they would swap directories under /srv/apps/oraone.


def _deploy_sandbox(tmp_path: Path) -> Sandbox:
    sb = Sandbox(tmp_path)
    sb.stub("docker", 'printf \'docker %s\\n\' "$*" >> "$STUB_LOG"\nexit 9')
    _stub_curl(sb)
    return sb


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("bogus-mode",),
        ("deploy",),
        ("deploy", "ABC1234"),  # uppercase is not lowercase hex
        ("deploy", "not-hex!"),
        ("deploy", "abc123"),  # too short for a commit SHA
        ("deploy", "a" * 65),  # too long for a commit SHA
    ],
)
def test_deploy_remote_refusal_guards_exit_2_without_side_effects(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    sb = _deploy_sandbox(tmp_path)
    result = sb.run(SCRIPTS / "deploy-remote.sh", args)
    assert result.returncode == 2
    assert (result.stdout + result.stderr).strip() != ""
    assert sb.log_lines() == []


def test_deploy_remote_valid_sha_but_missing_archive_refuses(
    tmp_path: Path,
) -> None:
    # Safe only while the hard-coded archive path is absent: with an
    # archive and live env files present this would proceed to deploy.
    if Path("/tmp/oraone-release.tar.gz").exists():
        pytest.skip("release archive present on this host; not safe to execute")
    sb = _deploy_sandbox(tmp_path)
    result = sb.run(SCRIPTS / "deploy-remote.sh", ("deploy", "abc1234"))
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip() != ""
    assert sb.log_lines() == []


def test_deploy_remote_rollback_without_previous_copy_refuses(
    tmp_path: Path,
) -> None:
    # Safe only while there is no previous copy to swap in.
    if Path("/srv/apps/oraone/app-prev").exists():
        pytest.skip("previous copy present on this host; not safe to execute")
    sb = _deploy_sandbox(tmp_path)
    result = sb.run(SCRIPTS / "deploy-remote.sh", ("rollback",))
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip() != ""
    assert sb.log_lines() == []


# ───────────────────────────── verify.sh ─────────────────────────────


def _generic_tool_stub(sb: Sandbox, name: str, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(
        f"#!{BASH}\n"
        'printf \'%s %s\\n\' "$(basename "$0")" "$*" >> "$STUB_LOG"\n'
        'if [ -n "${STUB_FAIL_MATCH:-}" ]; then\n'
        '  case "$*" in *"$STUB_FAIL_MATCH"*) exit 3 ;; esac\n'
        "fi\n"
    )
    path.chmod(0o755)
    return path


@dataclass
class VerifySandbox:
    sb: Sandbox
    script: Path
    root: Path


def _verify_sandbox(
    tmp_path: Path,
    *,
    venv_layout: str = "bin",  # bin | scripts | both | none
    js_runner: str = "bun",  # bun | npm | none
) -> VerifySandbox:
    sb = Sandbox(tmp_path)
    root = tmp_path / "repo"
    scripts_dir = root / "scripts"
    scripts_dir.mkdir(parents=True)
    script = scripts_dir / "verify.sh"
    script.write_bytes((SCRIPTS / "verify.sh").read_bytes())
    assert script.read_bytes() == (SCRIPTS / "verify.sh").read_bytes()
    backend = root / "backend"
    backend.mkdir()
    if venv_layout in ("bin", "both"):
        _generic_tool_stub(sb, "python", backend / ".venv" / "bin")
    if venv_layout in ("scripts", "both"):
        _generic_tool_stub(sb, "python.exe", backend / ".venv" / "Scripts")
    if js_runner != "none":
        _generic_tool_stub(sb, js_runner, sb.bin)
    return VerifySandbox(sb, script, root)


def test_verify_runs_every_step_in_order(tmp_path: Path) -> None:
    ctx = _verify_sandbox(tmp_path)
    result = ctx.sb.run(ctx.script, cwd=ctx.root)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "verify: all checks passed." in result.stdout
    assert ctx.sb.log_lines() == [
        "python -m ruff check .",
        "python -m ruff format --check .",
        "python -m pytest -m smoke or critical -q -p no:cacheprovider",
        "python -m pytest -q -p no:cacheprovider",
        "bun run typecheck",
        "bun run lint",
        "bun run format:check",
        "bun run test",
    ]


def test_verify_stops_at_first_backend_failure(tmp_path: Path) -> None:
    ctx = _verify_sandbox(tmp_path)
    env = {"STUB_FAIL_MATCH": "ruff format"}
    result = ctx.sb.run(ctx.script, extra_env=env, cwd=ctx.root)
    assert result.returncode == 1
    assert "verify: FAILED at: backend: ruff format --check" in result.stderr
    assert ctx.sb.log_lines() == [
        "python -m ruff check .",
        "python -m ruff format --check .",
    ]


def test_verify_frontend_failure_after_backend_passes(tmp_path: Path) -> None:
    ctx = _verify_sandbox(tmp_path)
    env = {"STUB_FAIL_MATCH": "run test"}
    result = ctx.sb.run(ctx.script, extra_env=env, cwd=ctx.root)
    assert result.returncode == 1
    assert "verify: FAILED at: frontend: vitest" in result.stderr
    lines = ctx.sb.log_lines()
    assert lines[-1] == "bun run test"
    assert len(lines) == 8


def test_verify_falls_back_to_npm_without_bun(tmp_path: Path) -> None:
    ctx = _verify_sandbox(tmp_path, js_runner="npm")
    # Restricted PATH so a real bun on the host cannot be picked up.
    # verify.sh needs dirname (root) and bash (its backend steps); the
    # stubs need basename.
    for tool in ("basename", "dirname", "bash"):  # verify.sh runs bash -c
        source = shutil.which(tool)
        assert source is not None
        (ctx.sb.bin / tool).symlink_to(source)
    result = ctx.sb.run(ctx.script, cwd=ctx.root, path=str(ctx.sb.bin))
    assert result.returncode == 0, result.stdout + result.stderr
    lines = ctx.sb.log_lines()
    assert lines[-4:] == [
        "npm run typecheck",
        "npm run lint",
        "npm run format:check",
        "npm run test",
    ]


def test_verify_prefers_windows_venv_layout_when_present(tmp_path: Path) -> None:
    ctx = _verify_sandbox(tmp_path, venv_layout="both")
    result = ctx.sb.run(ctx.script, cwd=ctx.root)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = ctx.sb.log_lines()
    assert lines[0] == "python.exe -m ruff check ."
    assert not any(line.startswith("python -m") for line in lines)


def test_verify_without_python_refuses(tmp_path: Path) -> None:
    ctx = _verify_sandbox(tmp_path, venv_layout="none")
    # PATH holds only the bun stub (plus dirname, which verify.sh needs
    # to locate its root): no python/python3 anywhere.
    dirname = shutil.which("dirname")
    assert dirname is not None
    (ctx.sb.bin / "dirname").symlink_to(dirname)
    result = ctx.sb.run(ctx.script, cwd=ctx.root, path=str(ctx.sb.bin))
    assert result.returncode == 1
    assert "no Python interpreter found" in result.stderr
    assert ctx.sb.log_lines() == []


def test_verify_without_bun_or_npm_refuses(tmp_path: Path) -> None:
    ctx = _verify_sandbox(tmp_path, js_runner="none")
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    dirname = shutil.which("dirname")  # verify.sh locates its root with it
    assert dirname is not None
    (empty_bin / "dirname").symlink_to(dirname)
    result = ctx.sb.run(ctx.script, cwd=ctx.root, path=str(empty_bin))
    assert result.returncode == 1
    assert "neither bun nor npm" in result.stderr
    assert ctx.sb.log_lines() == []
