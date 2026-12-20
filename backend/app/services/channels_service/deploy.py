"""Deploy payload: embed snippets, SDK methods and install guides."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.widget import WidgetStatus
from app.services import widget_service
from app.services.channels_service.channels import ensure_channels
from app.services.channels_service.widget import (
    ensure_widget,
    get_domains,
    verify_installation,
)


# ─────────────────────────── deploy payload ───────────────────────────


def sdk_methods() -> list[dict[str, str]]:
    return [
        {
            "name": "OraOne.init(options)",
            "description": "Optional boot hook — pass { user, context, autoOpen } once the script tag has loaded.",
        },
        {"name": "OraOne.open()", "description": "Open the chat panel."},
        {"name": "OraOne.close()", "description": "Close the chat panel."},
        {
            "name": "OraOne.startChat(message?)",
            "description": "Open chat and optionally send a first message.",
        },
        {
            "name": "OraOne.identifyUser(traits)",
            "description": "Attach name/email/phone so the agent recognises them everywhere.",
        },
        {
            "name": "OraOne.updateContext(data)",
            "description": "Merge live page/user context into the conversation.",
        },
        {
            "name": "OraOne.trackEvent(name, data)",
            "description": "Send a custom event (button clicks, page views, …).",
        },
        {
            "name": "OraOne.setLeadData(data)",
            "description": "Push qualified lead fields to your CRM pipeline.",
        },
        {
            "name": "OraOne.trackPurchase(data)",
            "description": "Record a purchase / conversion for attribution.",
        },
    ]


def build_snippets(public_key: str) -> dict[str, str]:
    base = widget_service.widget_cdn_base()
    api = widget_service.widget_api_base()
    api_attr = f' data-api="{api}"' if api and api != base else ""

    one_line = (
        f'<script src="{base}/widget.js" '
        f'data-widget-id="{public_key}"{api_attr} async></script>'
    )
    sdk = (
        f'<script src="{base}/widget.js" data-widget-id="{public_key}"{api_attr} async></script>\n'
        "<script>\n"
        "  window.addEventListener('load', function () {\n"
        "    // Tell the agent who this is — recognised across every channel:\n"
        "    OraOne.identifyUser({ name: 'Asha', email: 'asha@acme.com' });\n"
        "  });\n"
        "</script>"
    )
    npm_install = "npm install @oraone/widget"
    npm_import = (
        "import { OraOne } from '@oraone/widget';\n\n"
        f"OraOne.init({{ agentId: '{public_key}' }});"
    )
    return {
        "one_line": one_line,
        "sdk": sdk,
        "npm_install": npm_install,
        "npm_import": npm_import,
    }


def install_guides(public_key: str) -> list[dict[str, str]]:
    base = widget_service.widget_cdn_base()
    api = widget_service.widget_api_base()
    api_attr = f' data-api="{api}"' if api and api != base else ""
    tag = f'<script src="{base}/widget.js" data-widget-id="{public_key}"{api_attr} async></script>'

    react = (
        "// In your root component (e.g. App.jsx)\n"
        "import { useEffect } from 'react';\n\n"
        "export default function OraOneWidget() {\n"
        "  useEffect(() => {\n"
        "    const s = document.createElement('script');\n"
        f"    s.src = '{base}/widget.js';\n"
        f"    s.setAttribute('data-widget-id', '{public_key}');\n"
        + (f"    s.setAttribute('data-api', '{api}');\n" if api_attr else "")
        + "    s.async = true;\n"
        "    document.body.appendChild(s);\n"
        "    return () => { s.remove(); };\n"
        "  }, []);\n"
        "  return null;\n"
        "}"
    )
    nextjs = (
        "// app/layout.tsx (App Router) — add inside <body>\n"
        "import Script from 'next/script';\n\n"
        "<Script\n"
        f'  src="{base}/widget.js"\n'
        f'  data-widget-id="{public_key}"\n'
        + (f'  data-api="{api}"\n' if api_attr else "")
        + '  strategy="afterInteractive"\n'
        "/>"
    )
    vue = (
        "// In your main entry (main.js) or App.vue mounted()\n"
        "const s = document.createElement('script');\n"
        f"s.src = '{base}/widget.js';\n"
        f"s.setAttribute('data-widget-id', '{public_key}');\n"
        + (f"s.setAttribute('data-api', '{api}');\n" if api_attr else "")
        + "s.async = true;\n"
        "document.body.appendChild(s);"
    )
    angular = (
        "// In app.component.ts ngOnInit()\n"
        "ngOnInit(): void {\n"
        "  const s = document.createElement('script');\n"
        f"  s.src = '{base}/widget.js';\n"
        f"  s.setAttribute('data-widget-id', '{public_key}');\n"
        + (f"  s.setAttribute('data-api', '{api}');\n" if api_attr else "")
        + "  s.async = true;\n"
        "  document.body.appendChild(s);\n"
        "}"
    )
    wordpress = (
        "Appearance → Theme File Editor → footer.php, paste before </body>:\n\n"
        f"{tag}\n\n"
        'Or use a plugin like "Insert Headers and Footers" and paste the same line.'
    )
    shopify = (
        "Online Store → Themes → Edit code → layout/theme.liquid,\n"
        "paste just before </body>:\n\n"
        f"{tag}"
    )
    webflow = (
        "Project Settings → Custom Code → Footer Code, paste:\n\n"
        f"{tag}\n\n"
        "Publish the site to apply."
    )
    html = f"Paste this once, just before the closing </body> tag:\n\n{tag}"
    return [
        {"platform": "html", "label": "HTML", "language": "html", "code": html},
        {"platform": "react", "label": "React", "language": "jsx", "code": react},
        {"platform": "nextjs", "label": "Next.js", "language": "tsx", "code": nextjs},
        {"platform": "vue", "label": "Vue", "language": "js", "code": vue},
        {"platform": "angular", "label": "Angular", "language": "ts", "code": angular},
        {
            "platform": "wordpress",
            "label": "WordPress",
            "language": "text",
            "code": wordpress,
        },
        {
            "platform": "shopify",
            "label": "Shopify",
            "language": "text",
            "code": shopify,
        },
        {
            "platform": "webflow",
            "label": "Webflow",
            "language": "text",
            "code": webflow,
        },
    ]


def trigger_snippets() -> list[dict[str, str]]:
    return [
        {
            "name": "Button click → open chat",
            "language": "html",
            "code": (
                '<button onclick="OraOne.open()">Chat with us</button>\n\n'
                "<!-- Or start with a pre-filled question: -->\n"
                "<button onclick=\"OraOne.startChat('I need pricing help')\">Talk to sales</button>"
            ),
        },
        {
            "name": "Form submit → identify + follow-up",
            "language": "html",
            "code": (
                '<form id="lead-form">\n'
                '  <input name="name" placeholder="Name" />\n'
                '  <input name="email" type="email" placeholder="Email" />\n'
                '  <button type="submit">Get started</button>\n'
                "</form>\n"
                "<script>\n"
                "  document.getElementById('lead-form').addEventListener('submit', function (e) {\n"
                "    e.preventDefault();\n"
                "    const f = e.target;\n"
                "    OraOne.identifyUser({ name: f.name.value, email: f.email.value });\n"
                "    OraOne.setLeadData({ name: f.name.value, email: f.email.value, source: 'website-form' });\n"
                "    OraOne.startChat('I just signed up — what are my next steps?');\n"
                "  });\n"
                "</script>"
            ),
        },
    ]


async def build_deploy_info(session: AsyncSession, agent: Agent) -> dict:
    widget = await ensure_widget(session, agent)
    channels = await ensure_channels(session, agent)
    domains = await get_domains(session, widget)
    verification = await verify_installation(session, widget)

    embeddable_enabled = any(
        c.enabled for c in channels if c.channel in ("widget", "chat")
    )
    deploy_status = (
        "live"
        if widget.status == WidgetStatus.published and embeddable_enabled
        else ("paused" if widget.status == WidgetStatus.paused else "draft")
    )

    return {
        "agent_id": agent.id,
        "agent_name": agent.name,
        "public_key": widget.public_key,
        "widget_id": widget.id,
        "widget_status": widget.status,
        "deploy_status": deploy_status,
        "cdn_base": widget_service.widget_cdn_base(),
        "api_base": widget_service.widget_api_base(),
        "snippets": build_snippets(widget.public_key),
        "sdk_methods": sdk_methods(),
        "install_guides": install_guides(widget.public_key),
        "trigger_snippets": trigger_snippets(),
        "domains": domains,
        "verification": verification,
        "theme": widget.theme or {},
        "settings": widget.settings or {},
    }
