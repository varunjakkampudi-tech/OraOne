import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiDownload } from "./client";
import { exportLeadsCsv } from "./leads";

vi.mock("./client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./client")>();
  return { ...actual, apiDownload: vi.fn(), apiRequest: vi.fn() };
});

const mockDownload = vi.mocked(apiDownload);

describe("exportLeadsCsv", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockDownload.mockResolvedValue({
      blob: new Blob(["name,email\n"], { type: "text/csv" }),
      filename: "oraone-leads-20261228.csv",
    });
  });

  it("downloads the workspace export with the project scope", async () => {
    const result = await exportLeadsCsv("project-1");
    expect(mockDownload).toHaveBeenCalledWith("/leads/export.csv", {
      projectId: "project-1",
    });
    expect(result.filename).toBe("oraone-leads-20261228.csv");
  });

  it("passes the current status filter so the file matches the list", async () => {
    await exportLeadsCsv("project-1", "qualified");
    expect(mockDownload).toHaveBeenCalledWith("/leads/export.csv?status=qualified", {
      projectId: "project-1",
    });
  });
});
