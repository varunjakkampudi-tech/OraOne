"""Gunicorn worker sizing is pinned to container limits, not the host.

Regression: the default used the host core count, so on a shared VM the
backend (limited to 1.0 CPU / 1G in Compose) could spawn 8 workers, each
with its own database pool. Empty template values (``GUNICORN_WORKERS=``)
also crashed ``int("")`` at boot.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

CONF = Path(__file__).resolve().parents[1] / "gunicorn.conf.py"


def load_conf(monkeypatch, env: dict[str, str]):
    for key in list(env):
        monkeypatch.setenv(key, env[key])
    spec = importlib.util.spec_from_file_location("gunicorn_conf_under_test", CONF)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_explicit_worker_count_is_used(monkeypatch):
    conf = load_conf(monkeypatch, {"GUNICORN_WORKERS": "2"})
    assert conf.workers == 2


def test_empty_template_values_fall_back_instead_of_crashing(monkeypatch):
    conf = load_conf(
        monkeypatch,
        {
            "GUNICORN_WORKERS": "",
            "GUNICORN_TIMEOUT_SECONDS": "",
            "GUNICORN_MAX_REQUESTS": "",
            "GUNICORN_LOG_LEVEL": "",
        },
    )
    assert 1 <= conf.workers <= conf._MAX_WORKERS
    assert conf.timeout == 120
    assert conf.max_requests == 2000
    assert conf.loglevel == "info"


def test_invalid_and_absurd_values_are_bounded(monkeypatch):
    assert load_conf(monkeypatch, {"GUNICORN_WORKERS": "many"}).workers >= 1
    assert load_conf(monkeypatch, {"GUNICORN_WORKERS": "0"}).workers >= 1
    assert load_conf(monkeypatch, {"GUNICORN_WORKERS": "999"}).workers == 32


def test_effective_cpus_reads_cgroup_v2_quota(tmp_path, monkeypatch):
    conf = load_conf(monkeypatch, {"GUNICORN_WORKERS": "2"})
    cpu_max = tmp_path / "cpu.max"
    cpu_max.write_text("100000 100000\n")  # 1.0 CPU, the Compose default
    assert conf._effective_cpus(cpu_max_path=str(cpu_max)) == pytest.approx(1.0)
    cpu_max.write_text("50000 100000\n")
    assert conf._effective_cpus(cpu_max_path=str(cpu_max)) == pytest.approx(0.5)
    cpu_max.write_text("max 100000\n")
    # Unlimited quota falls through to affinity/host, never below a fraction.
    assert conf._effective_cpus(cpu_max_path=str(cpu_max)) >= 0.1


def test_memory_cap_budgets_workers_within_the_limit(tmp_path, monkeypatch):
    conf = load_conf(monkeypatch, {"GUNICORN_WORKERS": "2"})
    memory_max = tmp_path / "memory.max"
    memory_max.write_text(str(1024 * 1024 * 1024))  # 1G, the Compose default
    # (1G - 256M reserve) // 256M per worker = 3; CPU sizing (2) wins below.
    assert conf._memory_capped_workers(memory_max_path=str(memory_max)) == 3
    memory_max.write_text("max")
    assert conf._memory_capped_workers(memory_max_path=str(memory_max)) is None


def test_compose_default_limits_yield_two_workers(monkeypatch):
    conf = load_conf(monkeypatch, {"GUNICORN_WORKERS": "2"})
    monkeypatch.setattr(conf, "_effective_cpus", lambda: 1.0)
    monkeypatch.setattr(conf, "_memory_capped_workers", lambda: 3)
    assert conf._default_workers() == 2
    # More CPU without more memory stays memory-capped.
    monkeypatch.setattr(conf, "_effective_cpus", lambda: 4.0)
    assert conf._default_workers() == 3
