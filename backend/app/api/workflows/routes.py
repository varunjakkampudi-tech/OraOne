"""Workflow Automation API (Phase 11).

OraOne workflows chain the org's own AI, knowledge bases and agents into
repeatable automations. Authors define an ordered list of steps; runs
execute them sequentially and record a per-step timeline.

Endpoints
---------
* ``GET    /api/workflows``                  — list workflows
* ``POST   /api/workflows``                  — create (with steps)
* ``GET    /api/workflows/{id}``             — workflow + steps
* ``PATCH  /api/workflows/{id}``             — update (optionally replace steps)
* ``DELETE /api/workflows/{id}``             — soft-delete
* ``POST   /api/workflows/{id}/run``         — trigger a run (background)
* ``GET    /api/workflows/{id}/runs``        — recent runs for a workflow
* ``GET    /api/workflows/runs/{run_id}``    — one run + its step timeline

Tenant-safe: every read/write is scoped to the caller's organization.

Implementation split into ``definitions`` (CRUD + analytics), ``runs``
(trigger/list/detail/approval), ``versions`` (history/rollback) and
``helpers``; this module assembles the router in the original
registration order and re-exports the endpoint functions so existing
imports keep working.
"""

from fastapi import APIRouter

from app.api.workflows import definitions, runs, versions
from app.api.workflows.definitions import (
    create_workflow,
    delete_workflow,
    get_workflow,
    list_workflows,
    update_workflow,
    workflow_analytics,
)
from app.api.workflows.helpers import (
    _VALID_STATUSES,
    _VALID_STEP_TYPES,
    _VALID_TRIGGERS,
    _detail,
    _materialise_steps,
    _repo,
    _snapshot,
    _validate_step,
    _validate_trigger,
    log,
)
from app.api.workflows.runs import decide_run, get_run, list_runs, run_workflow
from app.api.workflows.versions import list_versions, rollback_version
from app.services import usage_service

router = APIRouter(tags=["workflows"])
router.include_router(definitions.router)
router.include_router(runs.router)
router.include_router(versions.router)

__all__ = [
    "_VALID_STATUSES",
    "_VALID_STEP_TYPES",
    "_VALID_TRIGGERS",
    "_detail",
    "_materialise_steps",
    "_repo",
    "_snapshot",
    "_validate_step",
    "_validate_trigger",
    "create_workflow",
    "decide_run",
    "delete_workflow",
    "get_run",
    "get_workflow",
    "list_runs",
    "list_versions",
    "list_workflows",
    "log",
    "rollback_version",
    "router",
    "run_workflow",
    "update_workflow",
    "usage_service",
    "workflow_analytics",
]
