import { apiRequest } from "./client";

// A website chat widget connects one assistant (agent) to a website.
// The public key identifies the widget in the embed script; it is not a secret.

export type WidgetStatus = "draft" | "published" | "paused";

export type Widget = {
  id: string;
  public_key: string;
  name: string;
  status: WidgetStatus;
  agent_id: string | null;
  position?: string;
  domains: string[];
  embed_snippet: string | null;
  settings: Record<string, unknown>;
  theme: Record<string, unknown>;
  published_at: string | null;
  // True when this deployment refuses to load a widget without an allowed-domain list.
  allowed_domains_required: boolean;
};

export type WidgetList = { items: Widget[]; total: number };

export type WidgetAnalytics = {
  widget_id: string;
  status: string;
  sessions: number;
  by_event: Record<string, number>;
  // Newest recorded embed load. Null until a real visit reaches the widget.
  last_loaded_at: string | null;
};

export function getWidgetAnalytics(widgetId: string) {
  return apiRequest<WidgetAnalytics>(`/widgets/${widgetId}/analytics`);
}

export function listWidgets(projectId: string) {
  return apiRequest<WidgetList>("/widgets?limit=100", { projectId });
}

export function createWidget(
  projectId: string,
  input: { name: string; agent_id: string; domains: string[] },
) {
  return apiRequest<Widget>("/widgets", {
    method: "POST",
    projectId,
    body: { ...input, widget_type: "bubble", position: "bottom-right", auth_mode: "public" },
  });
}

/** Widget theme keys (WidgetTheme); PUT replaces the object wholesale. */
export type WidgetThemePatch = {
  primary_color?: string;
  secondary_color?: string;
  background_color?: string;
  text_color?: string;
  bubble_color?: string;
  mode?: string;
  font_family?: string | null;
  radius?: string;
  logo_url?: string | null;
  avatar_url?: string | null;
  launcher_icon?: string | null;
};

/** Widget settings keys (WidgetSettings); PUT replaces the object wholesale. */
export type WidgetSettingsPatch = {
  company_name?: string | null;
  agent_name?: string;
  welcome_message?: string;
  input_placeholder?: string;
  suggested_questions?: string[];
  show_branding?: boolean;
  collect_leads?: boolean;
  lead_fields?: string[];
  allow_file_upload?: boolean;
  enable_escalation?: boolean;
  offline_message?: string | null;
  popup_delay_seconds?: number;
  languages?: string[];
  rate_limit_per_min?: number;
};

/**
 * Save widget branding. PUT /widgets/{id} replaces theme/settings wholesale
 * (missing keys fall back to backend defaults), so the current objects are
 * merged with the edited fields and sent back in full.
 */
export function updateWidgetBranding(
  widget: Widget,
  patch: { theme?: WidgetThemePatch; settings?: WidgetSettingsPatch; position?: string },
) {
  return apiRequest<Widget>(`/widgets/${widget.id}`, {
    method: "PUT",
    body: {
      ...(patch.position ? { position: patch.position } : {}),
      theme: { ...(widget.theme ?? {}), ...(patch.theme ?? {}) },
      settings: { ...(widget.settings ?? {}), ...(patch.settings ?? {}) },
    },
  });
}

export function updateWidgetDomains(widgetId: string, domains: string[]) {
  return apiRequest<Widget>(`/widgets/${widgetId}`, { method: "PUT", body: { domains } });
}

export function setWidgetPublished(widgetId: string, publish: boolean) {
  return apiRequest<Widget>(`/widgets/${widgetId}/publish?publish=${publish ? "true" : "false"}`, {
    method: "POST",
  });
}
