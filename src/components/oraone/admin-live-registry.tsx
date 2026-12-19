import { useCallback, useEffect, useState } from "react";
import {
  getAdminEntitlementsOverview,
  listAdminGlobalFlags,
  listAdminOrganizations,
  listAdminOrgEntitlements,
  listAdminProducts,
  patchAdminGlobalFlag,
  patchAdminOrgEntitlement,
  patchAdminProduct,
  type AdminGlobalFlag,
  type AdminOrgEntitlement,
  type AdminProduct,
} from "@/lib/api/admin";
import { ConfirmWrite, Empty, Panel, Table } from "./admin-live-shared";
import { adminErrorMessage, num, useLoad } from "./admin-live-helpers";

// Registry editors for the live admin console: product registry,
// organization entitlements, and global feature flags. Every write goes
// through ConfirmWrite and is only reflected after the server confirms
// it. Split out of admin-live.tsx as a pure refactor; the public names
// are re-exported from admin-live.tsx.

// backend/app/database/models/product.py). The server validates again and
// refuses anything else; these lists only shape the controls.
const PRODUCT_STATUSES = [
  "coming_soon",
  "preview",
  "beta",
  "ga",
  "active",
  "deprecated",
  "maintenance",
  "internal",
  "disabled",
];
const PRODUCT_VISIBILITIES = ["visible", "hidden", "internal"];

type ProductDraft = { status: string; visibility: string; default_enabled: boolean };

function productDraft(p: AdminProduct): ProductDraft {
  return { status: p.status, visibility: p.visibility, default_enabled: p.default_enabled };
}

function ProductsEditor({ initial }: { initial: AdminProduct[] }) {
  const [rows, setRows] = useState(initial);
  const [drafts, setDrafts] = useState<Record<string, ProductDraft>>(() =>
    Object.fromEntries(initial.map((p) => [p.key, productDraft(p)])),
  );
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  if (rows.length === 0) return <Empty title="No records" text="The product registry is empty." />;
  return (
    <>
      <div className="admin-filter">
        <label>
          Reason for change (optional, recorded in the audit log){" "}
          <input
            type="text"
            value={reason}
            maxLength={200}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
      </div>
      {notice && (
        <p role="status" className="text-sm">
          {notice}
        </p>
      )}
      <Table
        columns={["Product", "Status", "Visibility", "Default access", "Version", "Change"]}
        emptyText="The product registry is empty."
        rows={rows.map((p) => {
          const draft = drafts[p.key] ?? productDraft(p);
          const name = p.display_name ?? p.name;
          const changes: string[] = [];
          if (draft.status !== p.status) changes.push(`status ${p.status} → ${draft.status}`);
          if (draft.visibility !== p.visibility)
            changes.push(`visibility ${p.visibility} → ${draft.visibility}`);
          if (draft.default_enabled !== p.default_enabled)
            changes.push(
              `default access ${p.default_enabled ? "enabled" : "off"} → ${draft.default_enabled ? "enabled" : "off"}`,
            );
          const setDraft = (patch: Partial<ProductDraft>) =>
            setDrafts((d) => ({ ...d, [p.key]: { ...draft, ...patch } }));
          return {
            id: p.id,
            cells: [
              name,
              <select
                key="status"
                aria-label={`${name} status`}
                value={draft.status}
                onChange={(e) => setDraft({ status: e.target.value })}
              >
                {[...new Set([p.status, ...PRODUCT_STATUSES])].map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>,
              <select
                key="visibility"
                aria-label={`${name} visibility`}
                value={draft.visibility}
                onChange={(e) => setDraft({ visibility: e.target.value })}
              >
                {[...new Set([p.visibility, ...PRODUCT_VISIBILITIES])].map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>,
              <select
                key="default"
                aria-label={`${name} default access`}
                value={draft.default_enabled ? "enabled" : "off"}
                onChange={(e) => setDraft({ default_enabled: e.target.value === "enabled" })}
              >
                <option value="enabled">Enabled by default</option>
                <option value="off">Off by default</option>
              </select>,
              p.version ?? "—",
              <ConfirmWrite
                key="save"
                triggerLabel="Save"
                triggerDisabled={changes.length === 0}
                title={`Update ${name}?`}
                description={`This changes ${changes.join("; ")} for every organization, effective immediately. The server re-checks your platform role and records the change in the audit log.`}
                confirmLabel="Save product"
                onConfirm={async () => {
                  const result = await patchAdminProduct(p.key, {
                    ...(draft.status !== p.status ? { status: draft.status } : {}),
                    ...(draft.visibility !== p.visibility ? { visibility: draft.visibility } : {}),
                    ...(draft.default_enabled !== p.default_enabled
                      ? { default_enabled: draft.default_enabled }
                      : {}),
                    ...(reason.trim() ? { reason: reason.trim() } : {}),
                  });
                  // Show exactly what the server stored, not the draft.
                  setRows((current) =>
                    current.map((row) => (row.key === p.key ? { ...row, ...result.after } : row)),
                  );
                  setDrafts((d) => ({ ...d, [p.key]: productDraft(result.after) }));
                  setNotice(`Saved. The server confirmed ${name} is now ${result.after.status}.`);
                }}
              />,
            ],
          };
        })}
      />
    </>
  );
}

export function AdminLiveProducts() {
  const state = useLoad(listAdminProducts);
  return (
    <Panel
      title="Product registry"
      summary="Products as stored in the platform registry. Status, visibility and default access can be changed here; every change asks for confirmation and is recorded in the audit log."
      state={state}
    >
      {(rows) => <ProductsEditor initial={rows} />}
    </Panel>
  );
}

function OrgEntitlementManager() {
  const orgsState = useLoad(useCallback(() => listAdminOrganizations(100, 0), []));
  const [organizationId, setOrganizationId] = useState("");
  // Rows/error are tagged with the organization they belong to, so
  // selecting another organization derives the loading state (and never
  // shows the previous organization's rows) without resetting state
  // inside the effect.
  const [entitlements, setEntitlements] = useState<{
    organizationId: string;
    rows: AdminOrgEntitlement[] | null;
    error: string | null;
  } | null>(null);
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!organizationId) return;
    let active = true;
    listAdminOrgEntitlements(organizationId)
      .then((data) => {
        if (active) setEntitlements({ organizationId, rows: data, error: null });
      })
      .catch((error: unknown) => {
        if (active)
          setEntitlements({
            organizationId,
            rows: null,
            error: adminErrorMessage(
              error,
              "Entitlements for this organization could not be loaded.",
            ),
          });
      });
    return () => {
      active = false;
    };
  }, [organizationId]);

  const current = entitlements?.organizationId === organizationId ? entitlements : null;
  const rows = current?.rows ?? null;
  const loadError = current?.error ?? null;
  const loadingRows = organizationId !== "" && current === null;

  const orgName =
    orgsState.kind === "ready"
      ? (orgsState.data.items.find((o) => o.id === organizationId)?.name ?? "this organization")
      : "this organization";

  return (
    <>
      <h3>Per-organization access</h3>
      <p className="admin-table-summary">
        Choose an organization to see its effective product access and set an explicit override.
        Product status can still block access (for example maintenance), whatever the override says.
      </p>
      {orgsState.kind === "loading" && (
        <p className="text-sm text-muted-foreground">Loading organizations…</p>
      )}
      {orgsState.kind === "error" && (
        <p role="alert" className="text-sm text-destructive">
          {orgsState.message}
        </p>
      )}
      {orgsState.kind === "ready" && (
        <>
          <div className="admin-filter">
            <label>
              Organization{" "}
              <select
                aria-label="Organization"
                value={organizationId}
                onChange={(e) => {
                  setOrganizationId(e.target.value);
                  setNotice(null);
                }}
              >
                <option value="">Select an organization</option>
                {orgsState.data.items.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Reason for change (optional, recorded in the audit log){" "}
              <input
                type="text"
                value={reason}
                maxLength={200}
                onChange={(e) => setReason(e.target.value)}
              />
            </label>
          </div>
          {orgsState.data.total > orgsState.data.items.length && (
            <p className="text-sm text-muted-foreground">
              The selector shows the first {orgsState.data.items.length} of{" "}
              {num(orgsState.data.total)} organizations.
            </p>
          )}
        </>
      )}
      {notice && (
        <p role="status" className="text-sm">
          {notice}
        </p>
      )}
      {loadingRows && <p className="text-sm text-muted-foreground">Loading entitlements…</p>}
      {loadError && (
        <p role="alert" className="text-sm text-destructive">
          {loadError}
        </p>
      )}
      {rows && !loadingRows && (
        <Table
          columns={["Product", "Effective access", "Override", "Change"]}
          emptyText="No products exist in the registry yet."
          rows={rows.map((p) => {
            const name = p.display_name ?? p.name;
            const nextEnabled = !(p.override_enabled ?? p.enabled);
            return {
              id: p.key,
              cells: [
                name,
                p.enabled
                  ? "Enabled"
                  : `Disabled${p.maintenance ? " (maintenance)" : p.coming_soon ? " (coming soon)" : ""}`,
                p.has_override
                  ? p.override_enabled
                    ? "Enabled by override"
                    : "Disabled by override"
                  : "None — follows default",
                <ConfirmWrite
                  key="toggle"
                  triggerLabel={nextEnabled ? "Enable" : "Disable"}
                  title={`${nextEnabled ? "Enable" : "Disable"} ${name} for ${orgName}?`}
                  description={`This saves an explicit ${nextEnabled ? "enabled" : "disabled"} override for ${orgName}, effective immediately. The server re-checks your platform role and records the change in the audit log.`}
                  confirmLabel={nextEnabled ? "Enable product" : "Disable product"}
                  onConfirm={async () => {
                    const result = await patchAdminOrgEntitlement(
                      organizationId,
                      p.key,
                      nextEnabled,
                      reason.trim() || undefined,
                    );
                    try {
                      // Re-read effective access; the PATCH answer alone does
                      // not say whether product status still blocks the org.
                      setEntitlements({
                        organizationId,
                        rows: await listAdminOrgEntitlements(organizationId),
                        error: null,
                      });
                      setNotice(
                        `Saved. The server confirmed the ${name} override for ${orgName} is ${result.enabled ? "enabled" : "disabled"}.`,
                      );
                    } catch (error) {
                      setEntitlements((previous) => ({
                        organizationId,
                        error: null,
                        rows: (previous?.rows ?? []).map((row) =>
                          row.key === p.key
                            ? { ...row, has_override: true, override_enabled: result.enabled }
                            : row,
                        ),
                      }));
                      setNotice(
                        `Saved — the server confirmed the ${name} override is ${result.enabled ? "enabled" : "disabled"} — but reloading effective access failed: ${adminErrorMessage(error, "unknown error")}`,
                      );
                    }
                  }}
                />,
              ],
            };
          })}
        />
      )}
    </>
  );
}

export function AdminLiveEntitlements() {
  const state = useLoad(getAdminEntitlementsOverview);
  return (
    <Panel
      title="Entitlements"
      summary="Effective product access across every organization, as resolved by the server. Per-organization overrides can be changed below; every change asks for confirmation and is recorded in the audit log."
      state={state}
    >
      {(d) => (
        <>
          <Table
            columns={["Product", "Status", "Enabled organizations", "Disabled", "Overrides"]}
            emptyText="No products exist in the registry yet."
            rows={d.products.map((p) => ({
              id: p.key,
              cells: [
                p.name,
                p.status,
                `${num(p.enabled_orgs)} of ${num(p.total_orgs)}`,
                num(p.disabled_orgs),
                num(p.overrides),
              ],
            }))}
          />
          <OrgEntitlementManager />
        </>
      )}
    </Panel>
  );
}

type FlagDraft = { enabled: boolean; rollout: string };

function FeatureFlagsEditor({ initial }: { initial: AdminGlobalFlag[] }) {
  const [rows, setRows] = useState(initial);
  const [drafts, setDrafts] = useState<Record<string, FlagDraft>>(() =>
    Object.fromEntries(
      initial.map((f) => [f.key, { enabled: f.enabled, rollout: String(f.rollout_percentage) }]),
    ),
  );
  const [notice, setNotice] = useState<string | null>(null);

  if (rows.length === 0)
    return <Empty title="No records" text="No global feature flags exist yet." />;
  return (
    <>
      {notice && (
        <p role="status" className="text-sm">
          {notice}
        </p>
      )}
      <Table
        columns={["Flag", "State", "Rollout", "Environment", "Change"]}
        emptyText="No global feature flags exist yet."
        rows={rows.map((f) => {
          const draft = drafts[f.key] ?? {
            enabled: f.enabled,
            rollout: String(f.rollout_percentage),
          };
          const rollout = Number(draft.rollout);
          const rolloutValid =
            draft.rollout.trim() !== "" &&
            Number.isInteger(rollout) &&
            rollout >= 0 &&
            rollout <= 100;
          const changes: string[] = [];
          if (draft.enabled !== f.enabled)
            changes.push(
              `state ${f.enabled ? "enabled" : "disabled"} → ${draft.enabled ? "enabled" : "disabled"}`,
            );
          if (rolloutValid && rollout !== f.rollout_percentage)
            changes.push(`rollout ${f.rollout_percentage}% → ${rollout}%`);
          const setDraft = (patch: Partial<FlagDraft>) =>
            setDrafts((d) => ({ ...d, [f.key]: { ...draft, ...patch } }));
          return {
            id: f.key,
            cells: [
              f.label,
              <label key="state">
                <input
                  type="checkbox"
                  aria-label={`${f.label} enabled`}
                  checked={draft.enabled}
                  onChange={(e) => setDraft({ enabled: e.target.checked })}
                />{" "}
                {draft.enabled ? "Enabled" : "Disabled"}
              </label>,
              <span key="rollout">
                <input
                  type="number"
                  min={0}
                  max={100}
                  step={1}
                  aria-label={`${f.label} rollout percentage`}
                  value={draft.rollout}
                  onChange={(e) => setDraft({ rollout: e.target.value })}
                />
                %{!rolloutValid && <span className="text-destructive"> Enter 0–100.</span>}
              </span>,
              f.environment,
              <ConfirmWrite
                key="save"
                triggerLabel="Save"
                triggerDisabled={!rolloutValid || changes.length === 0}
                title={`Update ${f.label}?`}
                description={`This changes ${changes.join("; ")} for the whole platform, effective immediately. The server re-checks your platform role and records the change in the audit log.`}
                confirmLabel="Save flag"
                onConfirm={async () => {
                  const result = await patchAdminGlobalFlag(f.key, {
                    ...(draft.enabled !== f.enabled ? { enabled: draft.enabled } : {}),
                    ...(rollout !== f.rollout_percentage ? { rollout_percentage: rollout } : {}),
                  });
                  setRows((current) =>
                    current.map((row) =>
                      row.key === f.key
                        ? {
                            ...row,
                            enabled: result.enabled,
                            rollout_percentage: result.rollout_percentage,
                            environment: result.environment,
                          }
                        : row,
                    ),
                  );
                  setDrafts((d) => ({
                    ...d,
                    [f.key]: {
                      enabled: result.enabled,
                      rollout: String(result.rollout_percentage),
                    },
                  }));
                  setNotice(
                    `Saved. The server confirmed ${f.label} is ${result.enabled ? "enabled" : "disabled"} at ${result.rollout_percentage}% rollout.`,
                  );
                }}
              />,
            ],
          };
        })}
      />
    </>
  );
}

export function AdminLiveFeatureFlags() {
  const state = useLoad(listAdminGlobalFlags);
  return (
    <Panel
      title="Feature flags"
      summary="Global platform flags as stored on the server. Changes here apply platform-wide and ask for confirmation first; per-organization and beta cohort flags are managed on the Beta flags page (super-admin only)."
      state={state}
    >
      {(rows) => <FeatureFlagsEditor initial={rows} />}
    </Panel>
  );
}
