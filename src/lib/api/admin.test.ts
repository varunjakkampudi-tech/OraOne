import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "./client";
import {
  getAdminOrganization,
  getAdminOverview,
  isPlatformAdminRole,
  listAdminAuditLogs,
  listAdminOrganizations,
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
});
