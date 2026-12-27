import { describe, expect, it } from "vitest";
import { isPrivatePath, isWorkspaceDestinationActive } from "@/lib/oraone";

describe("private path boundary", () => {
  it.each([
    "/app",
    "/app/inbox",
    "/admin",
    "/admin/config",
    "/auth",
    "/auth/sign-in",
    "/onboarding",
    "/onboarding/steps",
    "/studio",
    "/studio/leads",
    "/reset-password",
  ])("treats %s as private", (path) => {
    expect(isPrivatePath(path)).toBe(true);
  });

  it.each([
    "/",
    "/pricing",
    "/studios",
    "/studio-tour",
    "/authentication",
    "/admin-panel",
    "/apps",
    "/onboarding-guide",
    "/reset-password-help",
  ])("treats lookalike public path %s as public", (path) => {
    expect(isPrivatePath(path)).toBe(false);
  });
});

describe("workspace destination highlighting", () => {
  it("highlights the workspace home only on the home itself", () => {
    expect(isWorkspaceDestinationActive("/app", "/app")).toBe(true);
    expect(isWorkspaceDestinationActive("/app/", "/app")).toBe(true);
    expect(isWorkspaceDestinationActive("/app/inbox", "/app")).toBe(false);
    expect(isWorkspaceDestinationActive("/", "/app")).toBe(false);
  });

  it("highlights a section on itself and its nested pages", () => {
    expect(isWorkspaceDestinationActive("/app/inbox", "/app/inbox")).toBe(true);
    expect(isWorkspaceDestinationActive("/app/inbox/", "/app/inbox")).toBe(
      true,
    );
    expect(isWorkspaceDestinationActive("/app/inbox/123", "/app/inbox")).toBe(
      true,
    );
  });

  it("does not highlight a section for a lookalike prefix", () => {
    expect(isWorkspaceDestinationActive("/app/inboxes", "/app/inbox")).toBe(
      false,
    );
    expect(
      isWorkspaceDestinationActive("/app/inbox-archive", "/app/inbox"),
    ).toBe(false);
  });
});
