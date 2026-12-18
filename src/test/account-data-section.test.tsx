import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AccountDataSection } from "@/components/oraone/studio-more";
import { ApiError } from "@/lib/api/client";
import { deleteAccount, exportAccountData } from "@/lib/api/account";

vi.mock("@/lib/api/account", () => ({
  updateProfileName: vi.fn(),
  exportAccountData: vi.fn(),
  deleteAccount: vi.fn(),
}));

const exportMock = vi.mocked(exportAccountData);
const deleteMock = vi.mocked(deleteAccount);

afterEach(() => {
  vi.clearAllMocks();
  vi.restoreAllMocks();
});

describe("AccountDataSection", () => {
  it("downloads the account export as JSON and states its scope", async () => {
    exportMock.mockResolvedValue({
      format_version: 1,
      exported_at: "2026-12-18T00:00:00Z",
      account: {
        id: "u1",
        email: "ada@example.com",
        full_name: "Ada",
        avatar_url: null,
        role: "owner",
        status: "active",
        is_email_verified: true,
        created_at: null,
        last_login_at: null,
      },
      signup_consents: [],
      organizations: [],
      scope: ["account profile"],
      excluded: ["secrets are never exported"],
    });
    const createObjectURL = vi.fn(() => "blob:export");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    const clicks: { download: string; href: string }[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicks.push({ download: this.download, href: this.href });
    });

    render(<AccountDataSection email="ada@example.com" />);
    expect(screen.getByText(/never includes secrets/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Download my data (JSON)" }));

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(/downloaded/));
    expect(exportMock).toHaveBeenCalledTimes(1);
    expect(clicks).toEqual([{ download: "oraone-account-export.json", href: "blob:export" }]);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:export");
    vi.unstubAllGlobals();
  });

  it("shows an honest error when the export fails", async () => {
    exportMock.mockRejectedValue(new ApiError(403, "This account is not active."));
    render(<AccountDataSection email="ada@example.com" />);
    fireEvent.click(screen.getByRole("button", { name: "Download my data (JSON)" }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("This account is not active."),
    );
  });

  it("requires the account email plus DELETE, then surfaces a 409 blocker", async () => {
    deleteMock.mockRejectedValue(
      new ApiError(
        409,
        "You own workspace(s) with other active members (acme). Transfer ownership or remove the other members before deleting your account.",
      ),
    );
    render(<AccountDataSection email="ada@example.com" />);
    expect(screen.getByText(/not a claim that every copy is hard-erased/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete my account…" }));

    const submit = screen.getByRole("button", { name: "Delete my account" });
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Type your account email to confirm"), {
      target: { value: "ada@example.com" },
    });
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Type DELETE to confirm"), {
      target: { value: "delete" },
    });
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Type DELETE to confirm"), {
      target: { value: "DELETE" },
    });
    expect(submit).toBeEnabled();

    fireEvent.click(submit);
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/Deletion blocked: You own workspace/),
    );
    expect(deleteMock).toHaveBeenCalledWith("ada@example.com");
  });

  it("shows the retention note and counts after a confirmed deletion", async () => {
    deleteMock.mockResolvedValue({
      message: "Your account has been deleted.",
      deleted_at: "2026-12-18T00:00:00Z",
      organizations_deleted: 1,
      memberships_removed: 2,
      api_keys_revoked: 3,
      invitations_revoked: 0,
      retention_note:
        "Signup-consent and audit records are retained without your name or email. Permanent erasure of retained records and backups follows the retention policy.",
    });
    const onDeleted = vi.fn();
    render(<AccountDataSection email="ada@example.com" onDeleted={onDeleted} />);
    fireEvent.click(screen.getByRole("button", { name: "Delete my account…" }));
    fireEvent.change(screen.getByLabelText("Type your account email to confirm"), {
      target: { value: "Ada@Example.com" },
    });
    fireEvent.change(screen.getByLabelText("Type DELETE to confirm"), {
      target: { value: "DELETE" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Delete my account" }));

    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(/retained without your name or email/),
    );
    expect(screen.getByText(/Workspaces deleted: 1/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to sign-in" })).toHaveAttribute(
      "href",
      "/auth/sign-in",
    );
    expect(onDeleted).toHaveBeenCalledTimes(1);
  });
});
