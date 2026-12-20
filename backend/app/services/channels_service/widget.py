"""Widget binding, domain allow-list and installation verification."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.widget import Widget, WidgetStatus, WidgetType
from app.database.models.widget_domain import WidgetDomain
from app.database.models.widget_event import WidgetEvent
from app.services import widget_service


# ─────────────────────────── widget binding ───────────────────────────


async def ensure_widget(session: AsyncSession, agent: Agent) -> Widget:
    """Find-or-create the Widget that backs this agent's embeddable channels.

    A single widget per agent is enough — it carries the public_key, theme,
    settings and domain allow-list used by every embed surface.
    """
    widget = await session.scalar(
        select(Widget)
        .where(Widget.organization_id == agent.organization_id)
        .where(Widget.agent_id == agent.id)
        .where(Widget.deleted_at.is_(None))
        .order_by(Widget.created_at.asc())
        .limit(1)
    )
    if widget is not None:
        return widget

    cfg = agent.config
    widget = Widget(
        organization_id=agent.organization_id,
        project_id=agent.project_id,
        public_key=_new_key(),
        name=f"{agent.name} Widget",
        status=WidgetStatus.draft,
        widget_type=WidgetType.bubble,
        agent_id=agent.id,
        theme={"primary_color": "#4F46E5", "bubble_color": "#4F46E5", "mode": "auto"},
        settings={
            "agent_name": agent.name,
            "welcome_message": (
                cfg.greeting
                if cfg and cfg.greeting
                else "Hi! 👋 How can I help you today?"
            ),
        },
    )
    session.add(widget)
    await session.flush()
    return widget


def _new_key() -> str:
    from app.database.models.widget import _gen_public_key

    return _gen_public_key()


# ─────────────────────────── domains ───────────────────────────


async def get_domains(session: AsyncSession, widget: Widget) -> list[str]:
    return await widget_service.widget_domains(session, widget.id)


async def set_domains(
    session: AsyncSession, widget: Widget, domains: list[str]
) -> list[str]:
    """Replace the widget's domain allow-list with the normalised input."""
    wanted: list[str] = []
    seen = set()
    for d in domains or []:
        host = widget_service.normalize_domain(d)
        if host and host not in seen:
            seen.add(host)
            wanted.append(host)

    current = {
        row.domain: row
        for row in (
            await session.scalars(
                select(WidgetDomain).where(WidgetDomain.widget_id == widget.id)
            )
        ).all()
    }
    # Remove dropped, add new.
    for host, row in current.items():
        if host not in seen:
            await session.delete(row)
    for host in wanted:
        if host not in current:
            session.add(WidgetDomain(widget_id=widget.id, domain=host))
    await session.flush()
    return wanted


# ─────────────────────────── verification ───────────────────────────


async def verify_installation(session: AsyncSession, widget: Widget) -> dict:
    """Has the widget ever loaded on a real page? Pull it from telemetry."""
    total = (
        await session.scalar(
            select(func.count(WidgetEvent.id)).where(WidgetEvent.widget_id == widget.id)
        )
        or 0
    )
    last_seen = await session.scalar(
        select(func.max(WidgetEvent.created_at)).where(
            WidgetEvent.widget_id == widget.id
        )
    )
    loaded = (
        await session.scalar(
            select(func.count(WidgetEvent.id))
            .where(WidgetEvent.widget_id == widget.id)
            .where(WidgetEvent.event == "loaded")
        )
        or 0
    )
    return {
        "installed": bool(loaded),
        "events_count": int(total),
        "loads_count": int(loaded),
        "last_seen": last_seen,
    }
