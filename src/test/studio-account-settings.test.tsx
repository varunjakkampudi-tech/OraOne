import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getCaptchaConfig,
  listSessions,
  logoutAll,
  requestEmailChange,
  revokeSession,
  verifyEmailChange,
  type AuthSession,
} from "@/lib/api/auth";
import { ApiError } from "@/lib/api/client";
import { EmailChangeSection, SessionsSection } from "@/components/oraone/studio-more";
import { simplifyUserAgent } from "@/lib/session-device";

vi.mock("@/lib/api/auth", () => ({
  getMe: vi.fn(),
  getCaptchaConfig: vi.fn(),
  listSessions: vi.fn(),
  logoutAll: vi.fn(),
  requestEmailChange: vi.fn(),
  revokeSession: vi.fn(),
  verifyEmailChange: vi.fn(),
}));

vi.mock("@/lib/api/account", () => ({
  updateProfileName: vi.fn(),
  exportAccountData: vi.fn(),
  deleteAccount: vi.fn(),
}));

const configMock = vi.mocked(getCaptchaConfig);
const listMock = vi.mocked(listSessions);
const revokeMock = vi.mocked(revokeSession);
const requestChangeMock = vi.mocked(requestEmailChange);
const verifyChangeMock = vi.mocked(verifyEmailChange);
const logoutAllMock = vi.mocked(logoutAll);

const CURRENT: AuthSession = {
  id: "session-current",
  created_at: "2026-12-18T04:00:00Z",
  last_seen_at: "2026-12-18T06:00:00Z",
  user_agent:
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36",
  current: true,
};
const OTHER: AuthSession = {
  id: "session-other",
  created_at: "2026-12-17T04:00:00Z",
  last_seen_at: "2026-12-17T05:00:00Z",
  user_agent:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
  current: false,
};

beforeEach(() => {
  configMock.mockResolvedValue({ enabled: false, site_key: null });
});

afterEach(() => {
  vi.clearAllMocks();
  vi.useRealTimers();
});

describe("simplifyUserAgent", () => {
  it("labels common browsers and devices without echoing the raw string", () => {
    expect(simplifyUserAgent(CURRENT.user_agent)).toBe("Chrome on macOS");
    expect(simplifyUserAgent(OTHER.user_agent)).toBe("Safari on iPhone");
    expect(simplifyUserAgent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Firefox/140.0")).toBe(
      "Firefox on Windows",
    );
    expect(simplifyUserAgent(null)).toBe("Unknown device");
    expect(simplifyUserAgent("SomeCustomAgent/1.0")).toBe("Unknown device");
  });
});

describe("EmailChangeSection", () => {
  it("requests a code, verifies it, and reports sign-out everywhere", async () => {
    requestChangeMock.mockResolvedValue({ message: "Code sent" });
    verifyChangeMock.mockResolvedValue({ message: "Email changed" });
    const onSignedOut = vi.fn();
    render(<EmailChangeSection currentEmail="old@example.com" onSignedOut={onSignedOut} />);

    fireEvent.change(screen.getByLabelText("New email address"), {
      target: { value: "new@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    await waitFor(() =>
      expect(requestChangeMock).toHaveBeenCalledWith({ new_email: "new@example.com" }),
    );

    fireEvent.change(await screen.findByLabelText("Code sent to your new email"), {
      target: { value: "123456" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Verify and change email" }));
    await waitFor(() => expect(verifyChangeMock).toHaveBeenCalledWith({ code: "123456" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      /signed out everywhere, including this device/i,
    );
    expect(screen.getByRole("status")).toHaveTextContent(/new@example\.com/);

    // Auto-redirect to sign-in after the message has been shown.
    await waitFor(() => expect(onSignedOut).toHaveBeenCalledTimes(1), { timeout: 4500 });
    // The redirect waits a real 3s, so this test needs more than the 5s
    // default under load; it timed out in a full-suite run.
  }, 15_000);

  it("refuses the current address without calling the API", async () => {
    render(<EmailChangeSection currentEmail="old@example.com" onSignedOut={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("New email address"), {
      target: { value: "OLD@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/already your account email/i);
    expect(requestChangeMock).not.toHaveBeenCalled();
  });

  it("keeps the code step open with an honest error when verification fails", async () => {
    requestChangeMock.mockResolvedValue({ message: "Code sent" });
    verifyChangeMock.mockRejectedValue(new ApiError(400, "That code is invalid or has expired."));
    const onSignedOut = vi.fn();
    render(<EmailChangeSection currentEmail="old@example.com" onSignedOut={onSignedOut} />);
    fireEvent.change(screen.getByLabelText("New email address"), {
      target: { value: "new@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    fireEvent.change(await screen.findByLabelText("Code sent to your new email"), {
      target: { value: "000000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Verify and change email" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid or has expired/i);
    expect(screen.getByLabelText("Code sent to your new email")).toBeInTheDocument();
    expect(onSignedOut).not.toHaveBeenCalled();
  });
});

describe("SessionsSection", () => {
  it("lists devices with a Current badge and revokes another session after confirm", async () => {
    listMock.mockResolvedValue([CURRENT, OTHER]);
    revokeMock.mockResolvedValue({ message: "Revoked" });
    render(<SessionsSection onSignedOut={vi.fn()} />);

    expect(await screen.findByText("Chrome on macOS")).toBeInTheDocument();
    expect(screen.getByText("Safari on iPhone")).toBeInTheDocument();
    expect(screen.getByText("Current")).toBeInTheDocument();
    expect(screen.getAllByText(/Signed in/)).toHaveLength(2);
    expect(screen.getAllByText(/Last active/)).toHaveLength(2);

    const signOutButtons = screen.getAllByRole("button", { name: "Sign out" });
    fireEvent.click(signOutButtons[1] as HTMLElement);
    expect(screen.getByText("Sign out this session?")).toBeInTheDocument();
    expect(revokeMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Yes, sign out" }));

    await waitFor(() => expect(revokeMock).toHaveBeenCalledWith("session-other"));
    await waitFor(() => expect(screen.queryByText("Safari on iPhone")).not.toBeInTheDocument());
    expect(screen.getByRole("status")).toHaveTextContent(/has been signed out/i);
  });

  it("signs this device out when the current session is revoked", async () => {
    listMock.mockResolvedValue([CURRENT]);
    revokeMock.mockResolvedValue({ message: "Revoked" });
    const onSignedOut = vi.fn();
    render(<SessionsSection onSignedOut={onSignedOut} />);
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(screen.getByText(/Sign out this device\?/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Yes, sign out" }));
    await waitFor(() => expect(revokeMock).toHaveBeenCalledWith("session-current"));
    await waitFor(() => expect(onSignedOut).toHaveBeenCalledTimes(1));
  });

  it("degrades honestly when the sessions API is unavailable, and retries", async () => {
    listMock
      .mockRejectedValueOnce(new ApiError(404, "Sessions are not available yet."))
      .mockResolvedValueOnce([CURRENT]);
    render(<SessionsSection onSignedOut={vi.fn()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/not available yet/i);
    // Sign-out-everywhere stays available even when the list cannot load.
    expect(screen.getByRole("button", { name: "Sign out everywhere" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Chrome on macOS")).toBeInTheDocument();
  });

  it("shows an empty state and keeps sign-out-everywhere working", async () => {
    listMock.mockResolvedValue([]);
    logoutAllMock.mockResolvedValue({ message: "Signed out" });
    const onSignedOut = vi.fn();
    render(<SessionsSection onSignedOut={onSignedOut} />);
    expect(await screen.findByText(/No active sessions were returned/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign out everywhere" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, sign out everywhere" }));
    await waitFor(() => expect(logoutAllMock).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(onSignedOut).toHaveBeenCalledTimes(1));
  });
});
