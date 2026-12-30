import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "./client";
import {
  assignAdminSupportTicket,
  changeAdminUserRole,
  getAdminOrganization,
  getAdminUser,
  getAdminOverview,
  isPlatformAdminRole,
  listAdminAuditLogs,
  listAdminContactSubmissions,
  listAdminOrganizations,
  listAdminOrgEntitlements,
  listAdminAdministrators,
  listAdminUsers,
  listAllAdminAdministrators,
  patchAdminGlobalFlag,
  patchAdminOrgEntitlement,
  patchAdminProduct,
  reactivateAdminUser,
  reopenAdminSupportTicket,
  resolveAdminSupportTicket,
  signOutAdminUser,
  startAdminSupportTicket,
  suspendAdminUser,
} from "./admin";

vi.mock("./client", () => ({ apiRequest: vi.fn() }));
const mock = vi.mocked(apiRequest);

beforeEach(() => {
  vi.clearAllMocks();
  mock.mockResolvedValue({} as never);
});

describe("platform admin role gate", () => {
  it("admits only super_admin and admin", () => {
    expect(isPlatformAdminRole("super_admin")).toBe(true);
    expect(isPlatformAdminRole("admin")).toBe(true);
    expect(isPlatformAdminRole("manager")).toBe(false);
    expect(isPlatformAdminRole("user")).toBe(false);
    expect(isPlatformAdminRole("owner")).toBe(false);
    expect(isPlatformAdminRole(undefined)).toBe(false);
    expect(isPlatformAdminRole(null)).toBe(false);
    expect(isPlatformAdminRole("")).toBe(false);
  });
});

describe("super-admin API helpers", () => {
  it("uses the platform-admin routes", async () => {
    await getAdminOverview();
    expect(mock).toHaveBeenCalledWith("/super-admin/overview");
    await listAdminOrganizations();
    expect(mock).toHaveBeenCalledWith("/super-admin/customers?limit=100&offset=0");
    await getAdminOrganization("org 1");
    expect(mock).toHaveBeenCalledWith("/super-admin/customers/org%201");
    await listAdminAuditLogs(25);
    expect(mock).toHaveBeenCalledWith("/super-admin/audit-logs?limit=25");
  });

  it("patches products, entitlements and feature flags with encoded keys", async () => {
    await patchAdminProduct("ai chat", { status: "maintenance", reason: "incident" });
    expect(mock).toHaveBeenCalledWith("/super-admin/products/ai%20chat", {
      method: "PATCH",
      body: { status: "maintenance", reason: "incident" },
    });
    await listAdminOrgEntitlements("org/1");
    expect(mock).toHaveBeenCalledWith("/super-admin/customers/org%2F1/entitlements");
    await patchAdminOrgEntitlement("org/1", "ai chat", false, "non-payment review");
    expect(mock).toHaveBeenCalledWith("/super-admin/customers/org%2F1/entitlements/ai%20chat", {
      method: "PATCH",
      body: { enabled: false, reason: "non-payment review" },
    });
    await patchAdminOrgEntitlement("org-1", "ai-chat", true);
    expect(mock).toHaveBeenCalledWith("/super-admin/customers/org-1/entitlements/ai-chat", {
      method: "PATCH",
      body: { enabled: true },
    });
    await patchAdminGlobalFlag("new ui", { enabled: false, rollout_percentage: 25 });
    expect(mock).toHaveBeenCalledWith("/super-admin/feature-flags/new%20ui", {
      method: "PATCH",
      body: { enabled: false, rollout_percentage: 25 },
    });
  });

  it("lists platform users paginated, with an optional encoded search", async () => {
    await listAdminUsers();
    expect(mock).toHaveBeenCalledWith("/super-admin/users?limit=50&offset=0");
    await listAdminUsers(50, 100, "  a+b@example.test ");
    expect(mock).toHaveBeenCalledWith(
      "/super-admin/users?limit=50&offset=100&q=a%2Bb%40example.test",
    );
    await listAdminUsers(50, 0, "   ");
    expect(mock).toHaveBeenCalledWith("/super-admin/users?limit=50&offset=0");
  });

  it("loads one platform user's detail with an encoded user id", async () => {
    await getAdminUser("user/1");
    expect(mock).toHaveBeenCalledWith("/super-admin/users/user%2F1");
  });

  it("posts per-user account controls with an encoded user id", async () => {
    await suspendAdminUser("user/1");
    expect(mock).toHaveBeenCalledWith("/super-admin/users/user%2F1/suspend", {
      method: "POST",
      body: {},
    });
    await reactivateAdminUser("user-1");
    expect(mock).toHaveBeenCalledWith("/super-admin/users/user-1/reactivate", {
      method: "POST",
      body: {},
    });
    await signOutAdminUser("user-1");
    expect(mock).toHaveBeenCalledWith("/super-admin/users/user-1/sign-out", {
      method: "POST",
      body: {},
    });
    await changeAdminUserRole("user-1", "manager");
    expect(mock).toHaveBeenCalledWith("/super-admin/users/user-1/role", {
      method: "POST",
      body: { role: "manager" },
    });
  });

  it("lists platform administrators paginated, with an optional encoded search", async () => {
    await listAdminAdministrators();
    expect(mock).toHaveBeenCalledWith("/super-admin/administrators?limit=50&offset=0");
    await listAdminAdministrators(200, 200, "  a+b@example.test ");
    expect(mock).toHaveBeenCalledWith(
      "/super-admin/administrators?limit=200&offset=200&q=a%2Bb%40example.test",
    );
  });

  it("loads every administrator across pages, not just the first page", async () => {
    const admin = (id: string) => ({
      id,
      email: `${id}@example.test`,
      full_name: null,
      role: "admin",
      status: "active",
    });
    mock.mockImplementation(async (path: string) => {
      if (path.endsWith("offset=0")) {
        return { items: [admin("admin-1"), admin("admin-2")], total: 3, limit: 200, offset: 0 };
      }
      return { items: [admin("admin-3")], total: 3, limit: 200, offset: 2 };
    });
    const result = await listAllAdminAdministrators();
    expect(result.items.map((a) => a.id)).toEqual(["admin-1", "admin-2", "admin-3"]);
    expect(result.total).toBe(3);
    expect(mock).toHaveBeenCalledWith("/super-admin/administrators?limit=200&offset=0");
    expect(mock).toHaveBeenCalledWith("/super-admin/administrators?limit=200&offset=2");
  });

  it("stops paging the administrator directory on an empty page", async () => {
    mock.mockResolvedValue({ items: [], total: 5, limit: 200, offset: 0 } as never);
    const result = await listAllAdminAdministrators();
    expect(result.items).toEqual([]);
    expect(mock).toHaveBeenCalledTimes(1);
  });
});

describe("support inbox helper", () => {
  it("lists contact submissions paginated, with optional search and type", async () => {
    await listAdminContactSubmissions();
    expect(mock).toHaveBeenCalledWith("/super-admin/contact-submissions?limit=50&offset=0");
    await listAdminContactSubmissions(50, 50, "  a+b@example.test ", "demo");
    expect(mock).toHaveBeenCalledWith(
      "/super-admin/contact-submissions?limit=50&offset=50&q=a%2Bb%40example.test&type=demo",
    );
  });

  it("filters by ticket status and assignee", async () => {
    await listAdminContactSubmissions(50, 0, undefined, undefined, "in_progress", "admin-1");
    expect(mock).toHaveBeenCalledWith(
      "/super-admin/contact-submissions?limit=50&offset=0&status=in_progress&assigned_to=admin-1",
    );
  });

  it("filters by SLA state", async () => {
    await listAdminContactSubmissions(
      50,
      0,
      undefined,
      undefined,
      undefined,
      undefined,
      "breached",
    );
    expect(mock).toHaveBeenCalledWith(
      "/super-admin/contact-submissions?limit=50&offset=0&sla=breached",
    );
  });

  it("posts ticket start, resolve, reopen and assign to the workflow routes", async () => {
    await startAdminSupportTicket("ticket/1");
    expect(mock).toHaveBeenCalledWith("/super-admin/contact-submissions/ticket%2F1/start", {
      method: "POST",
      body: {},
    });
    await resolveAdminSupportTicket("ticket-1", "Answered by email.");
    expect(mock).toHaveBeenCalledWith("/super-admin/contact-submissions/ticket-1/resolve", {
      method: "POST",
      body: { note: "Answered by email." },
    });
    await resolveAdminSupportTicket("ticket-1");
    expect(mock).toHaveBeenCalledWith("/super-admin/contact-submissions/ticket-1/resolve", {
      method: "POST",
      body: {},
    });
    await reopenAdminSupportTicket("ticket-1");
    expect(mock).toHaveBeenCalledWith("/super-admin/contact-submissions/ticket-1/reopen", {
      method: "POST",
      body: {},
    });
    await assignAdminSupportTicket("ticket-1", "admin-1");
    expect(mock).toHaveBeenCalledWith("/super-admin/contact-submissions/ticket-1/assign", {
      method: "POST",
      body: { assignee_user_id: "admin-1" },
    });
    await assignAdminSupportTicket("ticket-1", null);
    expect(mock).toHaveBeenCalledWith("/super-admin/contact-submissions/ticket-1/assign", {
      method: "POST",
      body: { assignee_user_id: null },
    });
  });
});
