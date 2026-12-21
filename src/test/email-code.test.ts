import { describe, expect, it } from "vitest";
import { RESEND_SECONDS, safeRedirect } from "@/lib/auth-redirect";

describe("passwordless sign-in rules", () => {
  it("returns to same-site pages only", () => {
    expect(safeRedirect("/studio/assistants/1")).toBe("/studio/assistants/1");
    expect(safeRedirect("/studio?tab=leads#top")).toBe("/studio?tab=leads#top");
    expect(safeRedirect("//evil.example")).toBe("/studio");
    expect(safeRedirect("https://evil.example")).toBe("/studio");
    expect(safeRedirect(null)).toBe("/studio");
    expect(safeRedirect(undefined)).toBe("/studio");
    expect(safeRedirect(42)).toBe("/studio");
    expect(safeRedirect("")).toBe("/studio");
    expect(safeRedirect("studio")).toBe("/studio");
  });
  it("rejects backslash and control-character protocol-relative bypasses", () => {
    // Browsers resolve each of these to another origin even though they
    // start with a single "/" and never contain "//".
    expect(safeRedirect("/\\evil.example")).toBe("/studio");
    expect(safeRedirect("/\\/evil.example")).toBe("/studio");
    expect(safeRedirect("/\\\\evil.example")).toBe("/studio");
    expect(safeRedirect("/\t/evil.example")).toBe("/studio");
    expect(safeRedirect("/\n/evil.example")).toBe("/studio");
    expect(safeRedirect("/\r/evil.example")).toBe("/studio");
  });
  it("waits 60 seconds before resending a code", () => {
    expect(RESEND_SECONDS).toBe(60);
  });
});
