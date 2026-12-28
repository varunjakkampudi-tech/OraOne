"""Loop behaviour of backend/worker.py: poll, commit, retry, shutdown.

Claiming and idempotency live in the services each loop calls (escalation
delivery, daily-report sends, the stuck-job sweep, the webhook outbox) and
are covered by their own tests. What was untested is the worker shell
itself: that a failed pass never kills a loop, that commits happen only
after a successful pass, that re-runs spawn only after the sweep commits,
that shutdown is prompt even mid-interval, and that main() always runs its
cleanup — including when a loop has died, which is the exact case
_stop_if_a_loop_dies exists for.
"""

from __future__ import annotations

import asyncio
import sys
import types
import uuid
from contextlib import asynccontextmanager

import pytest

import worker
from app.services.stuck_jobs import SweepResult


class FakeSession:
    def __init__(self, events: list[str]) -> None:
        self._events = events
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1
        self._events.append("commit")


def install_fake_session(
    monkeypatch, events: list[str]
) -> tuple[FakeSession, list[str]]:
    session = FakeSession(events)
    reasons: list[str] = []

    @asynccontextmanager
    async def fake_service_session(maker, *, reason: str):
        reasons.append(reason)
        yield session

    monkeypatch.setattr(worker, "service_session", fake_service_session)
    return session, reasons


@pytest.mark.parametrize(
    "loop_name",
    [
        "_deliver_escalations",
        "_sweep_stuck_jobs",
        "_deliver_daily_reports",
        "_prune_error_events_daily",
    ],
)
async def test_loop_with_stop_already_set_runs_no_pass(monkeypatch, loop_name):
    events: list[str] = []
    _, reasons = install_fake_session(monkeypatch, events)
    stop = asyncio.Event()
    stop.set()

    await asyncio.wait_for(getattr(worker, loop_name)(stop), timeout=1)

    assert reasons == []
    assert events == []


async def test_escalation_loop_polls_commits_and_stops(monkeypatch):
    events: list[str] = []
    session, reasons = install_fake_session(monkeypatch, events)
    stop = asyncio.Event()
    calls = 0

    async def deliver_due(_session):
        nonlocal calls
        calls += 1
        stop.set()
        return {"sent": 1, "failed": 0}

    monkeypatch.setattr(worker.escalation_service, "deliver_due", deliver_due)

    await asyncio.wait_for(worker._deliver_escalations(stop), timeout=1)

    assert calls == 1
    assert session.commits == 1
    assert reasons == ["worker_escalations"]


async def test_escalation_loop_survives_a_failed_pass_and_retries(monkeypatch):
    events: list[str] = []
    session, _ = install_fake_session(monkeypatch, events)
    monkeypatch.setattr(worker, "ESCALATION_INTERVAL_SECONDS", 0.01)
    stop = asyncio.Event()
    calls = 0

    async def deliver_due(_session):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database unavailable")
        stop.set()
        return {"sent": 0, "failed": 0}

    monkeypatch.setattr(worker.escalation_service, "deliver_due", deliver_due)

    await asyncio.wait_for(worker._deliver_escalations(stop), timeout=2)

    assert calls == 2
    # The failed pass must not commit; only the successful retry does.
    assert session.commits == 1


async def test_shutdown_during_the_interval_wait_is_prompt(monkeypatch):
    events: list[str] = []
    install_fake_session(monkeypatch, events)
    monkeypatch.setattr(worker, "ESCALATION_INTERVAL_SECONDS", 3600)
    stop = asyncio.Event()
    polled = asyncio.Event()

    async def deliver_due(_session):
        polled.set()
        return {"sent": 0, "failed": 0}

    monkeypatch.setattr(worker.escalation_service, "deliver_due", deliver_due)

    task = asyncio.create_task(worker._deliver_escalations(stop))
    await asyncio.wait_for(polled.wait(), timeout=1)
    stop.set()
    # Returns at once instead of sleeping out the hour-long interval.
    await asyncio.wait_for(task, timeout=1)


async def test_daily_report_loop_polls_and_commits(monkeypatch):
    events: list[str] = []
    session, reasons = install_fake_session(monkeypatch, events)
    stop = asyncio.Event()

    async def deliver(_session):
        stop.set()
        return {"sent": 2, "failed": 0}

    monkeypatch.setattr(worker, "deliver_due_daily_reports", deliver)

    await asyncio.wait_for(worker._deliver_daily_reports(stop), timeout=1)

    assert session.commits == 1
    assert reasons == ["worker_daily_reports"]


async def test_prune_loop_polls_and_commits(monkeypatch):
    events: list[str] = []
    session, reasons = install_fake_session(monkeypatch, events)
    stop = asyncio.Event()

    async def prune(_session):
        stop.set()
        return {"error_events": 3}

    monkeypatch.setattr(worker, "prune_retention", prune)

    await asyncio.wait_for(worker._prune_error_events_daily(stop), timeout=1)

    # prune_retention commits itself; the loop must not commit a second time
    # on top of a pass it did not own.
    assert session.commits == 0
    assert reasons == ["worker_prune_retention"]


async def test_sweep_spawns_reruns_only_after_the_claim_commits(monkeypatch):
    events: list[str] = []
    session, reasons = install_fake_session(monkeypatch, events)
    stop = asyncio.Event()
    document_id, crawl_id = uuid.uuid4(), uuid.uuid4()
    integration_id, job_id = uuid.uuid4(), uuid.uuid4()

    async def sweep_stuck(_session):
        stop.set()
        return SweepResult(
            documents_requeued=[document_id],
            crawls_requeued=[crawl_id],
            syncs_requeued=[(integration_id, job_id)],
        )

    monkeypatch.setattr(worker.stuck_jobs, "sweep_stuck", sweep_stuck)

    document_module = types.ModuleType("app.services.document_processing")

    async def process_document(received_id):
        events.append(f"document:{received_id}")

    document_module.process_document = process_document
    crawler_module = types.ModuleType("app.services.website_crawler")

    async def run_crawl(received_id):
        events.append(f"crawl:{received_id}")

    crawler_module.run_crawl = run_crawl
    sync_module = types.ModuleType("app.services.sync_service")

    async def run_sync(received_integration, *, trigger, job_id):
        events.append(f"sync:{received_integration}:{job_id}:{trigger.value}")

    sync_module.run_sync = run_sync
    monkeypatch.setitem(sys.modules, document_module.__name__, document_module)
    monkeypatch.setitem(sys.modules, crawler_module.__name__, crawler_module)
    monkeypatch.setitem(sys.modules, sync_module.__name__, sync_module)

    await asyncio.wait_for(worker._sweep_stuck_jobs(stop), timeout=1)
    # Let the spawned re-run tasks execute.
    for _ in range(5):
        await asyncio.sleep(0)

    assert session.commits == 1
    assert reasons == ["worker_stuck_sweep"]
    assert events[0] == "commit"
    assert set(events[1:]) == {
        f"document:{document_id}",
        f"crawl:{crawl_id}",
        f"sync:{integration_id}:{job_id}:scheduled",
    }


async def test_sweep_failure_spawns_nothing_and_retries(monkeypatch):
    events: list[str] = []
    session, _ = install_fake_session(monkeypatch, events)
    monkeypatch.setattr(worker, "SWEEP_INTERVAL_SECONDS", 0.01)
    stop = asyncio.Event()
    calls = 0

    async def sweep_stuck(_session):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database unavailable")
        stop.set()
        return SweepResult()

    monkeypatch.setattr(worker.stuck_jobs, "sweep_stuck", sweep_stuck)

    await asyncio.wait_for(worker._sweep_stuck_jobs(stop), timeout=2)

    assert calls == 2
    assert session.commits == 1


async def test_stop_if_a_loop_dies_sets_stop_for_a_dead_loop():
    stop = asyncio.Event()

    async def dies():
        raise RuntimeError("loop died")

    dead = asyncio.create_task(dies())
    await asyncio.sleep(0.05)
    assert dead.done()

    await asyncio.wait_for(
        worker._stop_if_a_loop_dies(stop, [("escalations", dead)]), timeout=1
    )

    assert stop.is_set()
    assert isinstance(dead.exception(), RuntimeError)


async def test_stop_if_a_loop_dies_leaves_healthy_loops_alone():
    stop = asyncio.Event()
    release = asyncio.Event()

    async def healthy():
        await release.wait()

    task = asyncio.create_task(healthy())
    watcher = asyncio.create_task(
        worker._stop_if_a_loop_dies(stop, [("escalations", task)])
    )
    await asyncio.sleep(0.05)
    assert not watcher.done()
    assert not stop.is_set()

    stop.set()
    await asyncio.wait_for(watcher, timeout=1)
    release.set()
    await task


def install_fake_main_parts(
    monkeypatch,
    events: list[str],
    *,
    dying: str | None = None,
    scheduler_starts: bool = True,
):
    monkeypatch.setattr(worker, "init_engine", lambda: events.append("init_engine"))
    monkeypatch.setattr(worker, "WATCH_INTERVAL_SECONDS", 0.01)

    def make_owned_loop(name: str):
        async def owned() -> None:
            events.append(f"{name}:start")
            if name == dying:
                raise RuntimeError(f"{name} died")
            await asyncio.Event().wait()

        return owned

    owned_tasks: dict[str, asyncio.Task] = {}

    def start_scheduler():
        events.append("start_scheduler")
        if not scheduler_starts:
            return None
        owned_tasks["workflow-scheduler"] = asyncio.create_task(
            make_owned_loop("workflow-scheduler")()
        )
        return owned_tasks["workflow-scheduler"]

    def start_outbox_worker():
        events.append("start_outbox_worker")
        owned_tasks["webhook-outbox"] = asyncio.create_task(
            make_owned_loop("webhook-outbox")()
        )
        return owned_tasks["webhook-outbox"]

    monkeypatch.setattr(worker, "start_scheduler", start_scheduler)
    monkeypatch.setattr(worker, "start_outbox_worker", start_outbox_worker)

    def make_loop(name: str):
        async def loop(stop: asyncio.Event) -> None:
            events.append(f"{name}:start")
            if name == dying:
                raise RuntimeError(f"{name} died")
            await stop.wait()
            events.append(f"{name}:exit")

        return loop

    for name in (
        "_prune_error_events_daily",
        "_deliver_escalations",
        "_sweep_stuck_jobs",
        "_deliver_daily_reports",
    ):
        monkeypatch.setattr(worker, name, make_loop(name))

    async def stop_scheduler():
        events.append("stop_scheduler")
        task = owned_tasks.get("workflow-scheduler")
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def stop_outbox_worker():
        events.append("stop_outbox_worker")
        task = owned_tasks.get("webhook-outbox")
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def dispose_engine():
        events.append("dispose_engine")

    monkeypatch.setattr(worker, "stop_scheduler", stop_scheduler)
    monkeypatch.setattr(worker, "stop_outbox_worker", stop_outbox_worker)
    monkeypatch.setattr(worker, "dispose_engine", dispose_engine)


async def test_main_starts_everything_and_cleans_up_on_shutdown(monkeypatch):
    events: list[str] = []
    install_fake_main_parts(monkeypatch, events)

    async def request_shutdown(stop, _loop_tasks):
        # Let the four loop tasks start, then act like SIGTERM arrived.
        await asyncio.sleep(0.05)
        stop.set()

    monkeypatch.setattr(worker, "_stop_if_a_loop_dies", request_shutdown)

    await asyncio.wait_for(worker.main(), timeout=2)

    assert events[:3] == ["init_engine", "start_scheduler", "start_outbox_worker"]
    assert events[-3:] == ["stop_scheduler", "stop_outbox_worker", "dispose_engine"]
    for name in (
        "_prune_error_events_daily",
        "_deliver_escalations",
        "_sweep_stuck_jobs",
        "_deliver_daily_reports",
    ):
        assert f"{name}:start" in events
        assert f"{name}:exit" in events


async def test_main_still_cleans_up_when_a_loop_has_died(monkeypatch):
    events: list[str] = []
    install_fake_main_parts(monkeypatch, events, dying="_deliver_escalations")

    async def stop_after_death(stop, _loop_tasks):
        # Mirror _stop_if_a_loop_dies: notice the dead loop, request stop.
        await asyncio.sleep(0.05)
        stop.set()

    monkeypatch.setattr(worker, "_stop_if_a_loop_dies", stop_after_death)

    await asyncio.wait_for(worker.main(), timeout=2)

    assert events[-3:] == ["stop_scheduler", "stop_outbox_worker", "dispose_engine"]
    # The surviving loops were awaited to a clean exit, not abandoned.
    assert "_prune_error_events_daily:exit" in events
    assert "_sweep_stuck_jobs:exit" in events
    assert "_deliver_daily_reports:exit" in events


@pytest.mark.parametrize("dying", ["workflow-scheduler", "webhook-outbox"])
async def test_main_stops_for_restart_when_scheduler_or_outbox_dies(monkeypatch, dying):
    """The scheduler and outbox loops are watched like every other loop.

    Regression: they used to run unwatched, so their death left a healthy-
    looking container with scheduled workflows / webhook delivery stopped.
    Uses the real _stop_if_a_loop_dies heartbeat.
    """
    events: list[str] = []
    install_fake_main_parts(monkeypatch, events, dying=dying)

    await asyncio.wait_for(worker.main(), timeout=2)

    assert events[-3:] == ["stop_scheduler", "stop_outbox_worker", "dispose_engine"]
    # The four owned loops were stopped cleanly, not abandoned.
    for name in (
        "_prune_error_events_daily",
        "_deliver_escalations",
        "_sweep_stuck_jobs",
        "_deliver_daily_reports",
    ):
        assert f"{name}:exit" in events


async def test_main_stops_for_restart_when_scheduler_never_starts(monkeypatch):
    events: list[str] = []
    install_fake_main_parts(monkeypatch, events, scheduler_starts=False)

    await asyncio.wait_for(worker.main(), timeout=2)

    assert events[-3:] == ["stop_scheduler", "stop_outbox_worker", "dispose_engine"]
