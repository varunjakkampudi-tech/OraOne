import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "./client";
import {
  getAdminOrganization,
  getAdminOverview,
  isPlatformAdminRole,
  listAdminAuditLogs,
  listAdminContactSubmissions,
  listAdminOrganizations,
  listAdminOrgEntitlements,
  listAdminUsers,
  patchAdminGlobalFlag,
  patchAdminOrgEntitlement,
  patchAdminProduct,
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
});
