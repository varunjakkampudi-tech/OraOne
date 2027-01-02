"""Tenant isolation over HTTP, beyond agents.

``test_phase5_org_isolation.py`` proves the agent routes against a live
Postgres, but that proof is skipped wherever Postgres is unreachable — which
is most developer machines and the preview environment. This module extends
the same guarantee to the rest of the tenant-scoped surface (conversations
and messages, leads, knowledge bases and documents, API keys, webhooks,
projects, widgets, workflows, integrations, websites, escalations and
team members)
and runs everywhere: no database, no network.

How it stays honest without Postgres: the session below is an in-memory
store that *evaluates the real SQLAlchemy statements* the routes and
repositories build — joins, ``EXISTS`` subqueries, counts and group-bys
included — against seeded rows from two organizations. It does not script
answers. If a route dropped its ``organization_id`` filter, the foreign
row would match, be returned or mutated, and the test would fail. Caller
identity is injected through the same dependency overrides the scenario
tests use, acting as an owner of organization A; every record under attack
belongs to organization B, and each resource also gets an own-organization
positive control so a 404 cannot pass merely because a route is broken.

Database-level row-level security enforces tenant isolation in
production (since the 27 December 2026 ``oraone_app`` cutover):
``org_context`` stamps ``app.org_id`` / ``app.user_id`` fail-closed for
the policies, and application-level scoping remains the first line of
defence. The last tests pin that seam (the stamp, org resolution from
membership, and refusal of a foreign ``X-Project-Id``).
"""

from __future__ import annotations

import itertools
import operator
import re
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import (
    BinaryExpression,
    BindParameter,
    BooleanClauseList,
    Grouping,
    Label,
    TextClause,
    UnaryExpression,
)
from sqlalchemy.sql.selectable import Exists, Join, Subquery

from scenario_support import ORG_A, ORG_B, PROJECT_A, USER, record_permissions

from app.api.api_keys import routes as api_key_routes
from app.api.escalations import routes as escalation_routes
from app.api.knowledge import routes as knowledge_routes
from app.api.leads import routes as lead_routes
from app.api.projects import routes as project_routes
from app.api.team import routes as team_routes
from app.api.v2 import routes as v2_routes
from app.api.webhooks import routes as webhook_routes
from app.api.websites import routes as website_routes
from app.api.widgets import routes as widget_routes
from app.api.workflows import routes as workflow_routes
from app.database.models.agent import Agent, AgentStatus, AgentType
from app.database.models.api_key import ApiKey
from app.database.models.conversation import (
    Conversation,
    ConversationChannel,
    ConversationStatus,
)
from app.database.models.document import Document, DocumentStatus
from app.database.models.document_chunk import DocumentChunk
from app.database.models.escalation import Escalation
from app.database.models.integration import (
    Integration,
    IntegrationStatus,
    IntegrationType,
)
from app.database.models.knowledge_base import KnowledgeBase, KnowledgeBaseStatus
from app.database.models.lead import Lead, LeadStatus, LeadTemperature
from app.database.models.message import Message, MessageSender
from app.database.models.organization import Organization, OrgPlan
from app.database.models.organization_invitation import (
    InvitationStatus,
    OrganizationInvitation,
)
from app.database.models.organization_member import (
    MemberRole,
    MemberStatus,
    OrganizationMember,
)
from app.database.models.project import Project, ProjectStatus
from app.database.models.user import User, UserRole, UserStatus
from app.database.models.webhook import WebhookDelivery, WebhookEndpoint
from app.database.models.website import Website
from app.database.models.widget import Widget
from app.database.models.widget_domain import WidgetDomain
from app.database.models.widget_session import WidgetSession
from app.database.models.workflow import (
    Workflow,
    WorkflowRun,
    WorkflowStatus,
    WorkflowStep,
    WorkflowTrigger,
    StepType,
)
from app.database.session import get_db
from app.middleware.org_context import OrgContext, get_current_organization
from app.middleware.project_context import ProjectContext, get_current_project

pytestmark = pytest.mark.critical

PROJECT_B = uuid.UUID("bbbbbbbb-0000-4000-8000-0000000000b1")
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

_MODELS = [
    Agent,
    ApiKey,
    Conversation,
    Document,
    DocumentChunk,
    Escalation,
    Integration,
    KnowledgeBase,
    Lead,
    Message,
    Organization,
    OrganizationInvitation,
    OrganizationMember,
    Project,
    User,
    WebhookDelivery,
    WebhookEndpoint,
    Website,
    Widget,
    WidgetDomain,
    WidgetSession,
    Workflow,
    WorkflowRun,
    WorkflowStep,
]


# ───────────────────── in-memory evaluating session ─────────────────────


class _Row(tuple):
    """A projected result row: tuple access plus attribute access by label."""

    def __new__(cls, values, names):
        return super().__new__(cls, values)

    def __init__(self, values, names):
        self._names = list(names)

    def __getattr__(self, name):
        try:
            return self[self._names.index(name)]
        except ValueError:
            raise AttributeError(name) from None


class _Scalars:
    def __init__(self, items):
        self._items = list(items)

    def all(self):
        return list(self._items)

    def first(self):
        return self._items[0] if self._items else None

    def __iter__(self):
        return iter(self._items)


class _Result:
    def __init__(self, rows, rowcount=None):
        self._rows = list(rows)
        self.rowcount = len(self._rows) if rowcount is None else rowcount

    def all(self):
        return list(self._rows)

    def scalars(self):
        return _Scalars(self._rows)

    def scalar(self):
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def first(self):
        return self._rows[0] if self._rows else None

    def one_or_none(self):
        return self._rows[0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


class InMemorySession:
    """Just enough AsyncSession, evaluating real statements against seeded rows.

    Supported: entity/column/aggregate selects, joins, correlated EXISTS,
    group-by, count subqueries, delete statements, and text statements
    (recorded, for the RLS session stamp). Anything else raises, so a route
    that starts issuing a shape this harness cannot judge fails loudly
    instead of passing on a scripted answer.
    """

    def __init__(self) -> None:
        self._by_table = {m.__tablename__: m for m in _MODELS}
        self.rows: dict[type, list] = {m: [] for m in _MODELS}
        self.commits = 0
        self.text_statements: list[tuple[str, dict]] = []

    # -- seeding / unit-of-work surface ----------------------------------
    def seed(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        for stamp in ("created_at", "updated_at"):
            if hasattr(row, stamp) and getattr(row, stamp) is None:
                setattr(row, stamp, NOW)
        self.rows[type(row)].append(row)
        return row

    def add(self, row) -> None:
        if not any(existing is row for existing in self.rows[type(row)]):
            self.seed(row)

    async def delete(self, row) -> None:
        self.rows[type(row)] = [r for r in self.rows[type(row)] if r is not row]

    async def get(self, model, pk):
        return next((r for r in self.rows[model] if r.id == pk), None)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        return None

    async def refresh(self, row, _attrs=None) -> None:
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        for stamp in ("created_at", "updated_at"):
            if hasattr(row, stamp) and getattr(row, stamp) is None:
                setattr(row, stamp, NOW)

    # -- statement execution ---------------------------------------------
    async def scalar(self, stmt, params=None):
        rows = self._evaluate(stmt)
        return rows[0] if rows else None

    async def scalars(self, stmt, params=None):
        return _Scalars(self._evaluate(stmt))

    async def execute(self, stmt, params=None):
        if isinstance(stmt, TextClause):
            bound = {
                key: param.value
                for key, param in getattr(stmt, "_bindparams", {}).items()
            }
            bound.update(params or {})
            self.text_statements.append((str(stmt), bound))
            return _Result([])
        if stmt.is_delete:
            model = self._by_table[stmt.table.name]
            kept, removed = [], 0
            for row in self.rows[model]:
                ctx = {stmt.table.name: row}
                if all(self._matches(c, ctx) for c in stmt._where_criteria):
                    removed += 1
                else:
                    kept.append(row)
            self.rows[model] = kept
            return _Result([], rowcount=removed)
        if stmt.is_update:
            model = self._by_table[stmt.table.name]
            changed = 0
            for row in self.rows[model]:
                ctx = {stmt.table.name: row}
                if all(self._matches(c, ctx) for c in stmt._where_criteria):
                    for column, value in stmt._values.items():
                        setattr(row, column.key, self._value(value, ctx))
                    changed += 1
            return _Result([], rowcount=changed)
        return _Result(self._evaluate(stmt))

    # -- evaluation --------------------------------------------------------
    def _evaluate(self, stmt, outer: dict | None = None) -> list:
        outer = outer or {}
        froms = stmt.get_final_froms()
        # count(*) over a subquery, e.g. the widget list total.
        if len(froms) == 1 and isinstance(froms[0], Subquery):
            inner = self._evaluate(froms[0].element, outer)
            return [len(inner)]

        tables: list[str] = []
        onclauses = []
        for frm in froms:
            self._collect_from(frm, tables, onclauses)

        pools = []
        for table in tables:
            if table in outer:  # correlated reference: pinned to the outer row
                pools.append([outer[table]])
            else:
                pools.append(self.rows[self._by_table[table]])
        contexts = []
        for combo in itertools.product(*pools) if pools else [()]:
            ctx = dict(zip(tables, combo))
            ctx.update({k: v for k, v in outer.items() if k not in ctx})
            if all(self._matches(c, ctx) for c in onclauses) and all(
                self._matches(c, ctx) for c in stmt._where_criteria
            ):
                contexts.append(ctx)

        descriptions = stmt.column_descriptions
        group_by = list(getattr(stmt, "_group_by_clauses", ()) or ())
        if group_by:
            groups: dict[tuple, list] = {}
            for ctx in contexts:
                key = tuple(self._value(clause, ctx) for clause in group_by)
                groups.setdefault(key, []).append(ctx)
            projected = [
                self._project(descriptions, group) for group in groups.values()
            ]
        elif self._is_aggregate(descriptions):
            projected = [self._project(descriptions, contexts)]
        else:
            projected = [self._project(descriptions, [ctx]) for ctx in contexts]

        if getattr(stmt, "_distinct", False):
            seen, unique = set(), []
            for item in projected:
                marker = item if not isinstance(item, _Row) else tuple(item)
                marker = id(marker) if not isinstance(marker, tuple) else marker
                if marker not in seen:
                    seen.add(marker)
                    unique.append(item)
            projected = unique

        offset = self._bound(getattr(stmt, "_offset", None)) or 0
        limit = self._bound(getattr(stmt, "_limit", None))
        if offset:
            projected = projected[offset:]
        if limit is not None:
            projected = projected[:limit]
        return projected

    def _collect_from(self, frm, tables, onclauses) -> None:
        if isinstance(frm, Join):
            self._collect_from(frm.left, tables, onclauses)
            self._collect_from(frm.right, tables, onclauses)
            if frm.onclause is not None:
                onclauses.append(frm.onclause)
        elif isinstance(frm, Subquery):
            raise AssertionError(f"unsupported subquery FROM: {frm!r}")
        else:
            tables.append(frm.name)

    @staticmethod
    def _bound(value):
        if isinstance(value, BindParameter):
            return value.value
        return value

    def _is_aggregate(self, descriptions) -> bool:
        return any(
            getattr(desc["expr"], "name", None)
            in {"count", "sum", "max", "min", "avg", "coalesce"}
            for desc in descriptions
        )

    def _project(self, descriptions, contexts):
        if len(descriptions) == 1:
            desc = descriptions[0]
            if getattr(desc["expr"], "key", None) == "*":  # EXISTS (SELECT *)
                return True
            if desc.get("entity") is not None and desc["expr"] is desc["entity"]:
                return contexts[0][desc["entity"].__tablename__]
            return self._expr_value(desc["expr"], contexts)
        values = [self._expr_value(desc["expr"], contexts) for desc in descriptions]
        return _Row(values, [desc["name"] for desc in descriptions])

    def _expr_value(self, expr, contexts):
        if type(expr).__name__ == "FunctionFilter":
            filtered = [c for c in contexts if self._matches(expr.criterion, c)]
            return self._expr_value(expr.func, filtered)
        if isinstance(expr, Label):
            return self._expr_value(expr.element, contexts)
        name = getattr(expr, "name", None)
        if name in {"count", "sum", "max", "min", "avg", "coalesce"}:
            raw_clauses = getattr(expr, "clauses", None)
            clauses = list(raw_clauses) if raw_clauses is not None else []
            if name == "count":
                return len(contexts)
            if name == "coalesce":
                value = self._expr_value(clauses[0], contexts)
                return value if value is not None else self._value(clauses[1], {})
            values = [
                v
                for v in (self._value(clauses[0], c) for c in contexts)
                if v is not None
            ]
            if not values:
                return None
            return {"sum": sum, "max": max, "min": min}.get(
                name, lambda vs: sum(vs) / len(vs)
            )(values)
        if isinstance(expr, type) and expr in self.rows:
            return contexts[0][expr.__tablename__]
        return self._value(expr, contexts[0] if contexts else {})

    def _value(self, expr, ctx):
        if isinstance(expr, BindParameter):
            return expr.value
        if isinstance(expr, (Grouping, Label)):
            return self._value(expr.element, ctx)
        if type(expr).__name__ in {"True_", "False_", "Null"}:
            return {"True_": True, "False_": False, "Null": None}[type(expr).__name__]
        if isinstance(expr, Exists):
            return bool(self._evaluate(expr.element, ctx))
        name = getattr(expr, "name", None)
        if name == "lower":
            value = self._value(list(expr.clauses)[0], ctx)
            return value.lower() if isinstance(value, str) else value
        if name in {"count", "sum", "max", "min", "avg", "coalesce"}:
            return self._expr_value(expr, [ctx])
        table = getattr(expr, "table", None)
        key = getattr(expr, "key", None)
        if table is not None and key is not None:
            row = ctx.get(table.name)
            if row is None:
                raise AssertionError(f"unbound column {expr!r} in {sorted(ctx)}")
            return getattr(row, key)
        if key is not None:  # instrumented attribute without a table handle
            for row in ctx.values():
                if hasattr(row, key):
                    return getattr(row, key)
        raise AssertionError(f"cannot evaluate {expr!r}")

    def _matches(self, expr, ctx) -> bool:
        if isinstance(expr, Grouping):
            return self._matches(expr.element, ctx)
        if isinstance(expr, Exists):
            return bool(self._evaluate(expr.element, ctx))
        if isinstance(expr, BooleanClauseList):
            results = [self._matches(clause, ctx) for clause in expr.clauses]
            return any(results) if expr.operator is operators.or_ else all(results)
        if isinstance(expr, UnaryExpression):
            if expr.operator is operators.inv:
                return not self._matches(expr.element, ctx)
            raise AssertionError(f"unsupported unary clause {expr!r}")
        if isinstance(expr, BinaryExpression):
            left = self._value(expr.left, ctx)
            op = expr.operator
            if op in (operators.in_op, operators.not_in_op):
                options = self._value(expr.right, ctx)
                found = left in list(options)
                return found if op is operators.in_op else not found
            right = self._value(expr.right, ctx)
            if op is operator.eq:
                return left == right
            if op is operator.ne:
                return left != right
            if op is operators.is_:
                return left is right
            if op is operators.is_not:
                return left is not right
            if op in (
                operators.like_op,
                operators.ilike_op,
                operators.not_like_op,
                operators.not_ilike_op,
            ):
                if left is None or right is None:
                    return False
                flags = (
                    re.IGNORECASE
                    if op in (operators.ilike_op, operators.not_ilike_op)
                    else 0
                )
                matched = re.fullmatch(self._like_regex(right), str(left), flags)
                positive = op in (operators.like_op, operators.ilike_op)
                return bool(matched) if positive else not matched
            if left is None or right is None:
                return False
            if op is operator.lt:
                return left < right
            if op is operator.le:
                return left <= right
            if op is operator.gt:
                return left > right
            if op is operator.ge:
                return left >= right
        raise AssertionError(f"unsupported clause {expr!r}")

    @staticmethod
    def _like_regex(pattern: str) -> str:
        out, i = [], 0
        while i < len(pattern):
            char = pattern[i]
            if char == "\\" and i + 1 < len(pattern):
                out.append(re.escape(pattern[i + 1]))
                i += 2
            elif char == "%":
                out.append(".*")
                i += 1
            elif char == "_":
                out.append(".")
                i += 1
            else:
                out.append(re.escape(char))
                i += 1
        return "".join(out)


# ───────────────────── two-organization world ─────────────────────


def _seed_world(session: InMemorySession) -> SimpleNamespace:
    """One of everything per organization; B's rows are the attack targets."""
    w = SimpleNamespace(session=session)
    for label, org, project_id in (("a", ORG_A, PROJECT_A), ("b", ORG_B, PROJECT_B)):
        user = session.seed(
            User(
                id=USER if label == "a" else uuid.uuid4(),
                auth_subject=f"sub-{label}",
                email=f"{label}@example.test",
                full_name=f"Owner {label.upper()}",
                role=UserRole.user,
                status=UserStatus.active,
            )
        )
        session.seed(
            Organization(
                id=org,
                name=f"Org {label.upper()}",
                slug=f"org-{label}",
                plan=OrgPlan.free,
                owner_user_id=user.id,
                settings={},
            )
        )
        member = session.seed(
            OrganizationMember(
                organization_id=org,
                user_id=user.id,
                role=MemberRole.owner,
                status=MemberStatus.active,
                joined_at=NOW,
            )
        )
        invite = session.seed(
            OrganizationInvitation(
                organization_id=org,
                email=f"invitee-{label}@example.test",
                role=MemberRole.member,
                token=f"digest-{label}",
                status=InvitationStatus.pending,
                expires_at=NOW + timedelta(days=7),
            )
        )
        project = session.seed(
            Project(
                id=project_id,
                organization_id=org,
                name=f"Project {label.upper()}",
                slug=f"project-{label}",
                status=ProjectStatus.active,
                is_default=True,
                settings={},
            )
        )
        agent = session.seed(
            Agent(
                organization_id=org,
                project_id=project_id,
                name=f"Agent {label.upper()}",
                type=AgentType.chat,
                status=AgentStatus.active,
                model="test/model",
            )
        )
        conversation = session.seed(
            Conversation(
                organization_id=org,
                project_id=project_id,
                agent_id=agent.id,
                channel=ConversationChannel.chat,
                status=ConversationStatus.active,
                title=f"Conversation {label.upper()}",
                customer_name=f"Customer {label.upper()}",
                started_at=NOW,
                extra={},
                tags=[],
            )
        )
        message = session.seed(
            Message(
                conversation_id=conversation.id,
                sender=MessageSender.customer,
                message=f"secret message {label}",
                token_count=3,
                metadata_={},
            )
        )
        lead = session.seed(
            Lead(
                organization_id=org,
                project_id=project_id,
                conversation_id=conversation.id,
                name=f"Lead {label.upper()}",
                email=f"lead-{label}@example.test",
                source="widget",
                status=LeadStatus.new,
                temperature=LeadTemperature.hot,
                score=90,
                extra={},
            )
        )
        kb = session.seed(
            KnowledgeBase(
                organization_id=org,
                project_id=project_id,
                name=f"KB {label.upper()}",
                status=KnowledgeBaseStatus.active,
            )
        )
        document = session.seed(
            Document(
                knowledge_base_id=kb.id,
                organization_id=org,
                project_id=project_id,
                filename=f"{label}-handbook.txt",
                file_type="text/plain",
                file_size=10,
                storage_key=f"org-{label}/handbook.txt",
                status=DocumentStatus.processed,
                source="upload",
                version=1,
                suggested_questions=[],
                tags=[],
                doc_metadata={},
            )
        )
        chunk = session.seed(
            DocumentChunk(
                document_id=document.id,
                organization_id=org,
                knowledge_base_id=kb.id,
                project_id=project_id,
                chunk_index=0,
                content=f"chunk {label}",
                chunk_metadata={},
                embedding=[0.1, 0.2],
            )
        )
        api_key = session.seed(
            ApiKey(
                organization_id=org,
                project_id=project_id,
                name=f"Key {label.upper()}",
                prefix=f"ora_{label}prefix",
                key_hash=f"hash-{label}",
                scopes=["agents:read"],
            )
        )
        webhook = session.seed(
            WebhookEndpoint(
                organization_id=org,
                project_id=project_id,
                url=f"https://hooks-{label}.example.test/oraone",
                description=f"Webhook {label.upper()}",
                secret_ciphertext=f"ciphertext-{label}",
                status="active",
                events=["lead.generated"],
                failure_count=0,
            )
        )
        widget = session.seed(
            Widget(
                organization_id=org,
                project_id=project_id,
                public_key=f"wgt_{label}publickey",
                name=f"Widget {label.upper()}",
                status="draft",
                widget_type="bubble",
                position="bottom-right",
                auth_mode="public",
                agent_id=agent.id,
                knowledge_base_id=kb.id,
                theme={},
                settings={},
            )
        )
        workflow = session.seed(
            Workflow(
                organization_id=org,
                project_id=project_id,
                name=f"Workflow {label.upper()}",
                status=WorkflowStatus.active,
                trigger_type=WorkflowTrigger.manual,
                trigger_config={},
                run_count=0,
                success_count=0,
            )
        )
        session.seed(
            WorkflowStep(
                workflow_id=workflow.id,
                organization_id=org,
                order_index=0,
                type=StepType.ai_prompt,
                name="Step",
                config={},
            )
        )
        integration = session.seed(
            Integration(
                organization_id=org,
                project_id=project_id,
                provider=f"provider-{label}",
                type=IntegrationType.crm,
                status=IntegrationStatus.connected,
                config={},
            )
        )
        website = session.seed(
            Website(
                organization_id=org,
                project_id=project_id,
                knowledge_base_id=kb.id,
                name=f"Website {label.upper()}",
                base_url=f"https://site-{label}.example.test",
                status="ready",
                crawl_mode="entire",
                max_depth=2,
                max_pages=50,
                crawl_frequency="manual",
                respect_robots=True,
                render_js=False,
                crawl_delay_ms=0,
                max_concurrency=0,
                include_paths=[],
                exclude_paths=[],
                allowed_domains=[],
                auth_config={},
                pages_count=0,
            )
        )
        escalation = session.seed(
            Escalation(
                organization_id=org,
                project_id=project_id,
                conversation_id=conversation.id,
                channel="chat",
                question=f"Question {label.upper()}",
                has_contact=False,
                status="open",
                internal_notes=[],
                notify_status="pending",
                notify_attempts=0,
                next_attempt_at=NOW,
                notified_addresses=[],
            )
        )
        for name, row in {
            "user": user,
            "member": member,
            "invite": invite,
            "project": project,
            "agent": agent,
            "conversation": conversation,
            "message": message,
            "lead": lead,
            "kb": kb,
            "document": document,
            "chunk": chunk,
            "api_key": api_key,
            "webhook": webhook,
            "widget": widget,
            "workflow": workflow,
            "integration": integration,
            "website": website,
            "escalation": escalation,
        }.items():
            setattr(w, f"{name}_{label}", row)
    return w


@pytest.fixture
def world(monkeypatch):
    """Org A's owner, over HTTP, with both organizations seeded."""
    # Entitlement/subscription lookups are a different boundary; keep the
    # real RBAC matrix and drop only the database-backed posture check.
    record_permissions(monkeypatch, [])
    session = InMemorySession()
    seeded = _seed_world(session)

    async def _org():
        return OrgContext(
            user_id=USER,
            auth_subject="sub-a",
            organization_id=ORG_A,
            membership_role="owner",
        )

    async def _project():
        return ProjectContext(
            user_id=USER,
            organization_id=ORG_A,
            membership_role="owner",
            project_id=PROJECT_A,
            project_slug="project-a",
            is_default_project=True,
        )

    app = FastAPI()
    for router in (
        v2_routes.router,
        lead_routes.router,
        knowledge_routes.router,
        api_key_routes.router,
        webhook_routes.router,
        project_routes.router,
        widget_routes.router,
        workflow_routes.router,
        website_routes.router,
        escalation_routes.router,
        team_routes.router,
    ):
        app.include_router(router)
    app.dependency_overrides[get_current_organization] = _org
    app.dependency_overrides[get_current_project] = _project
    app.dependency_overrides[get_db] = lambda: session
    seeded.client = TestClient(app)
    return seeded


def _ids(items, key="id"):
    return {item[key] for item in items}


# ───────────────────── conversations & messages ─────────────────────


def test_conversations_and_messages_are_invisible_across_orgs(world):
    client, conv_b = world.client, world.conversation_b

    assert client.get(f"/api/v2/conversations/{conv_b.id}").status_code == 404
    assert client.get(f"/api/v2/conversations/{conv_b.id}/messages").status_code == 404
    posted = client.post(
        f"/api/v2/conversations/{conv_b.id}/messages",
        json={"sender": "agent", "message": "intrusion"},
    )
    assert posted.status_code == 404
    assert [m.message for m in world.session.rows[Message]] == [
        "secret message a",
        "secret message b",
    ]

    # Creating a thread on the other org's agent is refused the same way.
    created = client.post(
        "/api/v2/conversations",
        json={"agent_id": str(world.agent_b.id), "channel": "chat"},
    )
    assert created.status_code == 404
    assert len(world.session.rows[Conversation]) == 2

    listing = client.get("/api/v2/conversations")
    assert listing.status_code == 200, listing.text
    assert _ids(listing.json()) == {str(world.conversation_a.id)}

    # Search must not become a side channel into the other org's titles or
    # message bodies (the EXISTS subquery is correlated to the caller's org).
    for term in ("Conversation B", "secret message b"):
        found = client.get("/api/v2/conversations", params={"q": term})
        assert found.status_code == 200, found.text
        assert found.json() == []
    own_search = client.get("/api/v2/conversations", params={"q": "secret message a"})
    assert _ids(own_search.json()) == {str(world.conversation_a.id)}

    # Positive control: the caller's own conversation and messages work.
    own = client.get(f"/api/v2/conversations/{world.conversation_a.id}")
    assert own.status_code == 200, own.text
    assert own.json()["message_count"] == 1
    messages = client.get(f"/api/v2/conversations/{world.conversation_a.id}/messages")
    assert [m["message"] for m in messages.json()] == ["secret message a"]


# ───────────────────── leads ─────────────────────


def test_leads_are_invisible_and_immutable_across_orgs(world):
    client, lead_b = world.client, world.lead_b

    assert client.get(f"/api/leads/{lead_b.id}").status_code == 404
    assert client.get(f"/api/leads/{lead_b.id}/conversation").status_code == 404
    patched = client.patch(f"/api/leads/{lead_b.id}", json={"name": "Taken over"})
    assert patched.status_code == 404
    assert lead_b.name == "Lead B"
    assert client.delete(f"/api/leads/{lead_b.id}").status_code == 404
    assert lead_b.deleted_at is None

    listing = client.get("/api/leads")
    assert listing.status_code == 200, listing.text
    assert _ids(listing.json()) == {str(world.lead_a.id)}

    stats = client.get("/api/leads/stats")
    assert stats.status_code == 200, stats.text
    assert stats.json()["total"] == 1
    assert stats.json()["new"] == 1

    own = client.get(f"/api/leads/{world.lead_a.id}")
    assert own.status_code == 200, own.text
    assert own.json()["name"] == "Lead A"


# ───────────────────── knowledge bases & documents ─────────────────────


def test_knowledge_bases_and_documents_are_isolated_across_orgs(world):
    client = world.client
    kb_b, doc_b = world.kb_b, world.document_b

    assert client.get(f"/api/knowledge-bases/{kb_b.id}").status_code == 404
    renamed = client.put(f"/api/knowledge-bases/{kb_b.id}", json={"name": "Stolen"})
    assert renamed.status_code == 404
    assert kb_b.name == "KB B"
    assert client.delete(f"/api/knowledge-bases/{kb_b.id}").status_code == 404
    assert kb_b.deleted_at is None

    kb_list = client.get("/api/knowledge-bases")
    assert kb_list.status_code == 200, kb_list.text
    assert _ids(kb_list.json()["items"]) == {str(world.kb_a.id)}
    assert kb_list.json()["total"] == 1

    assert client.get(f"/api/documents/{doc_b.id}").status_code == 404
    assert client.get(f"/api/documents/{doc_b.id}/chunks").status_code == 404
    assert client.post(f"/api/documents/{doc_b.id}/process").status_code == 404
    assert doc_b.status is DocumentStatus.processed
    assert client.delete(f"/api/documents/{doc_b.id}").status_code == 404
    assert doc_b.deleted_at is None

    doc_list = client.get("/api/documents")
    assert doc_list.status_code == 200, doc_list.text
    assert _ids(doc_list.json()["items"]) == {str(world.document_a.id)}
    assert doc_list.json()["total"] == 1

    # Filtering by the other org's knowledge base yields nothing, not its docs.
    filtered = client.get("/api/documents", params={"knowledge_base_id": str(kb_b.id)})
    assert filtered.json()["items"] == []
    assert filtered.json()["total"] == 0

    # Uploading into the other org's knowledge base is refused before storage.
    upload = client.post(
        "/api/documents/upload",
        data={"knowledge_base_id": str(kb_b.id)},
        files={"file": ("evil.txt", b"evil", "text/plain")},
    )
    assert upload.status_code == 404
    assert len(world.session.rows[Document]) == 2

    stats = client.get("/api/knowledge/stats")
    assert stats.status_code == 200, stats.text
    assert stats.json() == {
        "total_knowledge_bases": 1,
        "total_documents": 1,
        "total_chunks": 1,
        "total_embeddings": 1,
    }

    own = client.get(f"/api/documents/{world.document_a.id}")
    assert own.status_code == 200, own.text
    assert own.json()["chunk_count"] == 1
    chunks = client.get(f"/api/documents/{world.document_a.id}/chunks")
    assert [c["content"] for c in chunks.json()] == ["chunk a"]


# ───────────────────── API keys & webhooks ─────────────────────


def test_api_keys_and_webhooks_are_isolated_across_orgs(world):
    client = world.client

    keys = client.get("/api/api-keys")
    assert keys.status_code == 200, keys.text
    assert _ids(keys.json()["keys"]) == {str(world.api_key_a.id)}
    assert client.delete(f"/api/api-keys/{world.api_key_b.id}").status_code == 404
    assert world.api_key_b.deleted_at is None

    hooks = client.get("/api/webhooks")
    assert hooks.status_code == 200, hooks.text
    assert _ids(hooks.json()["webhooks"]) == {str(world.webhook_a.id)}

    hook_b = world.webhook_b
    patched = client.patch(
        f"/api/webhooks/{hook_b.id}", json={"description": "redirected"}
    )
    assert patched.status_code == 404
    assert hook_b.description == "Webhook B"
    assert client.post(f"/api/webhooks/{hook_b.id}/rotate").status_code == 404
    assert hook_b.secret_ciphertext == "ciphertext-b"
    assert client.post(f"/api/webhooks/{hook_b.id}/test").status_code == 404
    assert client.get(f"/api/webhooks/{hook_b.id}/deliveries").status_code == 404
    assert client.delete(f"/api/webhooks/{hook_b.id}").status_code == 404
    assert hook_b.deleted_at is None
    assert world.session.rows[WebhookDelivery] == []


# ───────────────────── projects ─────────────────────


def test_projects_are_isolated_across_orgs(world):
    client, project_b = world.client, world.project_b

    assert client.get(f"/api/projects/{project_b.id}").status_code == 404
    patched = client.patch(f"/api/projects/{project_b.id}", json={"name": "Stolen"})
    assert patched.status_code == 404
    assert project_b.name == "Project B"
    assert client.delete(f"/api/projects/{project_b.id}").status_code == 404
    assert project_b.deleted_at is None

    listing = client.get("/api/projects")
    assert listing.status_code == 200, listing.text
    assert _ids(listing.json()["items"]) == {str(PROJECT_A)}
    assert listing.json()["total"] == 1

    own = client.get(f"/api/projects/{PROJECT_A}")
    assert own.status_code == 200, own.text
    assert own.json()["resource_counts"]["conversations"] == 1


# ───────────────────── widgets ─────────────────────


def test_widgets_are_isolated_across_orgs(world):
    client, widget_b = world.client, world.widget_b

    assert client.get(f"/api/widgets/{widget_b.id}").status_code == 404
    updated = client.put(f"/api/widgets/{widget_b.id}", json={"name": "Stolen"})
    assert updated.status_code == 404
    assert widget_b.name == "Widget B"
    assert client.post(f"/api/widgets/{widget_b.id}/publish").status_code == 404
    assert widget_b.status == "draft"
    assert client.post(f"/api/widgets/{widget_b.id}/regenerate-key").status_code == 404
    assert widget_b.public_key == "wgt_bpublickey"
    assert client.get(f"/api/widgets/{widget_b.id}/analytics").status_code == 404
    assert client.delete(f"/api/widgets/{widget_b.id}").status_code == 404
    assert widget_b.deleted_at is None

    listing = client.get("/api/widgets")
    assert listing.status_code == 200, listing.text
    assert _ids(listing.json()["items"]) == {str(world.widget_a.id)}
    assert listing.json()["total"] == 1

    # A new widget may not be bound to the other org's agent or knowledge base.
    for refs in (
        {"agent_id": str(world.agent_b.id)},
        {"knowledge_base_id": str(world.kb_b.id)},
    ):
        created = client.post("/api/widgets", json={"name": "Trojan", **refs})
        assert created.status_code == 422, created.text
    assert len(world.session.rows[Widget]) == 2

    own = client.get(f"/api/widgets/{world.widget_a.id}")
    assert own.status_code == 200, own.text
    assert own.json()["name"] == "Widget A"


# ───────────────────── workflows & integrations ─────────────────────


def test_workflows_and_integrations_are_isolated_across_orgs(world):
    client, workflow_b = world.client, world.workflow_b

    assert client.get(f"/api/workflows/{workflow_b.id}").status_code == 404
    patched = client.patch(f"/api/workflows/{workflow_b.id}", json={"name": "Stolen"})
    assert patched.status_code == 404
    assert workflow_b.name == "Workflow B"
    assert (
        client.post(f"/api/workflows/{workflow_b.id}/run", json={}).status_code == 404
    )
    assert world.session.rows[WorkflowRun] == []
    assert client.get(f"/api/workflows/{workflow_b.id}/runs").status_code == 404
    assert client.delete(f"/api/workflows/{workflow_b.id}").status_code == 404
    assert workflow_b.deleted_at is None

    listing = client.get("/api/workflows")
    assert listing.status_code == 200, listing.text
    assert _ids(listing.json()["items"]) == {str(world.workflow_a.id)}
    assert listing.json()["total"] == 1

    integrations = client.get("/api/v2/integrations")
    assert integrations.status_code == 200, integrations.text
    assert _ids(integrations.json()) == {str(world.integration_a.id)}
    deleted = client.delete(f"/api/v2/integrations/{world.integration_b.id}")
    assert deleted.status_code == 404
    assert world.integration_b.deleted_at is None

    own = client.get(f"/api/workflows/{world.workflow_a.id}")
    assert own.status_code == 200, own.text
    assert len(own.json()["steps"]) == 1


# ───────────────────── websites ─────────────────────


def test_websites_are_isolated_across_orgs(world):
    client, website_b = world.client, world.website_b

    assert client.get(f"/api/websites/{website_b.id}").status_code == 404
    updated = client.put(f"/api/websites/{website_b.id}", json={"name": "Stolen"})
    assert updated.status_code == 404
    assert website_b.name == "Website B"
    assert client.post(f"/api/websites/{website_b.id}/crawl").status_code == 404
    assert client.post(f"/api/websites/{website_b.id}/pause").status_code == 404
    assert website_b.status == "ready"
    assert client.get(f"/api/websites/{website_b.id}/pages").status_code == 404
    assert client.delete(f"/api/websites/{website_b.id}").status_code == 404
    assert website_b.deleted_at is None

    listing = client.get("/api/websites")
    assert listing.status_code == 200, listing.text
    assert _ids(listing.json()["items"]) == {str(world.website_a.id)}
    assert listing.json()["total"] == 1

    own = client.get(f"/api/websites/{world.website_a.id}")
    assert own.status_code == 200, own.text
    assert own.json()["name"] == "Website A"


# ───────────────────── escalations ─────────────────────


def test_escalations_are_isolated_across_orgs(world):
    client, escalation_b = world.client, world.escalation_b

    assert client.get(f"/api/escalations/{escalation_b.id}").status_code == 404
    assigned = client.post(
        f"/api/escalations/{escalation_b.id}/assign",
        json={"user_id": str(USER)},
    )
    assert assigned.status_code == 404
    assert escalation_b.assigned_user_id is None
    noted = client.post(
        f"/api/escalations/{escalation_b.id}/notes", json={"text": "intrusion"}
    )
    assert noted.status_code == 404
    assert escalation_b.internal_notes == []
    assert client.post(f"/api/escalations/{escalation_b.id}/resolve").status_code == 404
    assert client.post(f"/api/escalations/{escalation_b.id}/reopen").status_code == 404
    assert escalation_b.status == "open"

    listing = client.get("/api/escalations")
    assert listing.status_code == 200, listing.text
    assert _ids(listing.json()) == {str(world.escalation_a.id)}

    summary = client.get("/api/escalations/summary")
    assert summary.status_code == 200, summary.text
    assert summary.json()["open"] == 1
    assert summary.json()["overdue"] == 0

    own = client.get(f"/api/escalations/{world.escalation_a.id}")
    assert own.status_code == 200, own.text


# ───────────────────── team members & invitations ─────────────────────


def test_team_members_and_invitations_are_isolated_across_orgs(world):
    client = world.client

    members = client.get("/api/team/members")
    assert members.status_code == 200, members.text
    assert _ids(members.json()["items"]) == {str(world.member_a.id)}
    assert members.json()["total"] == 1

    invites = client.get("/api/team/invitations")
    assert invites.status_code == 200, invites.text
    assert _ids(invites.json()["items"]) == {str(world.invite_a.id)}

    # Pagination: total is the full org count, not the page size, and
    # out-of-range page sizes are rejected instead of clamped silently.
    page = client.get("/api/team/members", params={"limit": 1, "offset": 1})
    assert page.status_code == 200, page.text
    assert page.json()["items"] == []
    assert page.json()["total"] == 1
    assert page.json()["limit"] == 1 and page.json()["offset"] == 1
    assert client.get("/api/team/members", params={"limit": 0}).status_code == 422
    assert client.get("/api/team/members", params={"limit": 201}).status_code == 422
    assert client.get("/api/team/invitations", params={"offset": -1}).status_code == 422

    member_b = world.member_b
    patched = client.patch(f"/api/team/members/{member_b.id}", json={"role": "viewer"})
    assert patched.status_code == 404
    assert member_b.role is MemberRole.owner
    assert client.delete(f"/api/team/members/{member_b.id}").status_code == 404
    assert member_b.deleted_at is None
    assert member_b.status is MemberStatus.active

    assert (
        client.delete(f"/api/team/invitations/{world.invite_b.id}").status_code == 404
    )
    assert world.invite_b.status is InvitationStatus.pending


# ───────────────────── existence must not leak ─────────────────────


@pytest.mark.parametrize(
    "path_template,foreign_attr",
    [
        ("/api/v2/conversations/{id}", "conversation_b"),
        ("/api/leads/{id}", "lead_b"),
        ("/api/documents/{id}", "document_b"),
        ("/api/knowledge-bases/{id}", "kb_b"),
        ("/api/projects/{id}", "project_b"),
        ("/api/widgets/{id}", "widget_b"),
        ("/api/workflows/{id}", "workflow_b"),
        ("/api/escalations/{id}", "escalation_b"),
        ("/api/websites/{id}", "website_b"),
    ],
)
def test_foreign_id_is_indistinguishable_from_missing_id(
    world, path_template, foreign_attr
):
    """A foreign id and a random id must answer identically — same status,
    same body — so probing cannot confirm that another org's record exists."""
    foreign = world.client.get(path_template.format(id=getattr(world, foreign_attr).id))
    missing = world.client.get(path_template.format(id=uuid.uuid4()))
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


def test_client_supplied_org_identifiers_are_ignored(world):
    """Tenant scope comes from the verified identity, never from the request:
    org ids smuggled in headers or query params change nothing."""
    spoofed = {"X-Org-Id": str(ORG_B), "X-Organization-Id": str(ORG_B)}
    leads = world.client.get(
        "/api/leads",
        headers=spoofed,
        params={"organization_id": str(ORG_B), "org_id": str(ORG_B)},
    )
    assert leads.status_code == 200, leads.text
    assert _ids(leads.json()) == {str(world.lead_a.id)}

    documents = world.client.get(
        "/api/documents", headers=spoofed, params={"organization_id": str(ORG_B)}
    )
    assert _ids(documents.json()["items"]) == {str(world.document_a.id)}


# ───────────────────── identity resolution & the RLS seam ─────────────────────


async def test_org_context_resolves_from_membership_and_stamps_rls_session():
    """``get_current_organization`` derives the tenant from membership rows
    (not the token, not the request) and stamps ``app.org_id`` /
    ``app.user_id`` for the RLS policies."""
    from app.middleware.org_context import get_current_organization

    session = InMemorySession()
    _seed_world(session)
    request = SimpleNamespace(state=SimpleNamespace(), scope={})

    ctx = await get_current_organization(
        request, claims={"sub": "sub-a"}, session=session
    )
    assert ctx.organization_id == ORG_A
    assert ctx.user_id == USER
    assert ctx.membership_role == "owner"

    stamps = {params.get("v") for _, params in session.text_statements}
    assert str(ORG_A) in stamps
    assert str(USER) in stamps
    assert all("set_config" in text for text, _ in session.text_statements)

    with pytest.raises(HTTPException) as exc:
        await get_current_organization(
            request, claims={"sub": "nobody"}, session=session
        )
    assert exc.value.status_code == 409


async def test_foreign_project_header_is_refused():
    """``X-Project-Id`` may only select a project inside the caller's org."""
    from app.middleware.project_context import get_current_project

    session = InMemorySession()
    _seed_world(session)
    request = SimpleNamespace(state=SimpleNamespace(), scope={})
    ctx = OrgContext(
        user_id=USER,
        auth_subject="sub-a",
        organization_id=ORG_A,
        membership_role="owner",
    )

    with pytest.raises(HTTPException) as exc:
        await get_current_project(
            request, ctx=ctx, session=session, x_project_id=str(PROJECT_B)
        )
    assert exc.value.status_code == 404

    own = await get_current_project(
        request, ctx=ctx, session=session, x_project_id=str(PROJECT_A)
    )
    assert own.project_id == PROJECT_A

    default = await get_current_project(
        request, ctx=ctx, session=session, x_project_id=None
    )
    assert default.project_id == PROJECT_A
