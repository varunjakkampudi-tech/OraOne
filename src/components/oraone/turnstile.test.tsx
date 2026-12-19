import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getCaptchaConfig, requestEmailCode } from "@/lib/api/auth";
import { EmailCodeForm } from "./email-code";
import { useTurnstile } from "./use-turnstile";

vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => vi.fn(),
}));

vi.mock("@/lib/api/auth", () => ({
  getCaptchaConfig: vi.fn(),
  requestEmailCode: vi.fn(),
  verifyEmailCode: vi.fn(),
  getIdentity: vi.fn(),
  getLegalVersions: vi.fn(),
}));

const configMock = vi.mocked(getCaptchaConfig);
const requestMock = vi.mocked(requestEmailCode);

type RenderOptions = {
  sitekey: string;
  callback: (token: string) => void;
};

function installTurnstile(token = "tok-123") {
  const renderWidget = vi.fn((_el: HTMLElement, options: RenderOptions) => {
    options.callback(token);
    return "widget-1";
  });
  const remove = vi.fn();
  const reset = vi.fn();
  window.turnstile = { render: renderWidget, remove, reset };
  return { renderWidget, remove, reset };
}

function Harness({ onSubmit }: { onSubmit: (token: string | null, guard: string) => void }) {
  const turnstile = useTurnstile("test-action");
  return (
    <div>
      {turnstile.element}
      <button type="button" onClick={() => onSubmit(turnstile.token, turnstile.guardMessage)}>
        Submit harness
      </button>
      <p>{turnstile.required ? "required" : "not-required"}</p>
    </div>
  );
}

afterEach(() => {
  vi.clearAllMocks();
  delete window.turnstile;
  document.head.querySelectorAll("script[data-oraone-turnstile]").forEach((el) => el.remove());
});

describe("Turnstile widget", () => {
  it("renders nothing and lets the form submit when disabled", async () => {
    configMock.mockResolvedValue({ enabled: false, site_key: null });
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    await waitFor(() => expect(configMock).toHaveBeenCalled());
    expect(screen.queryByRole("group", { name: "Security check" })).not.toBeInTheDocument();
    expect(document.head.querySelector("script[data-oraone-turnstile]")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Submit harness" }));
    expect(onSubmit).toHaveBeenCalledWith(null, "");
  });

  it("renders nothing when the captcha config endpoint is absent", async () => {
    configMock.mockRejectedValue(new Error("404"));
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    await waitFor(() => expect(configMock).toHaveBeenCalled());
    expect(screen.queryByRole("group", { name: "Security check" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Submit harness" }));
    expect(onSubmit).toHaveBeenCalledWith(null, "");
  });

  it("renders explicitly with the site key and hands over the token when enabled", async () => {
    configMock.mockResolvedValue({ enabled: true, site_key: "site-key-1" });
    const { renderWidget, remove } = installTurnstile("tok-enabled");
    const onSubmit = vi.fn();
    const { unmount } = render(<Harness onSubmit={onSubmit} />);
    await waitFor(() => expect(renderWidget).toHaveBeenCalled());
    expect(renderWidget.mock.calls[0]?.[1]).toMatchObject({
      sitekey: "site-key-1",
      action: "test-action",
    });
    expect(screen.getByText("required")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Submit harness" }));
    expect(onSubmit).toHaveBeenCalledWith("tok-enabled", "");
    unmount();
    expect(remove).toHaveBeenCalledWith("widget-1");
  });

  it("blocks submission until the check is completed when enabled", async () => {
    configMock.mockResolvedValue({ enabled: true, site_key: "site-key-1" });
    window.turnstile = { render: vi.fn(() => "widget-1"), remove: vi.fn(), reset: vi.fn() };
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    await waitFor(() => expect(screen.getByText("required")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Submit harness" }));
    expect(onSubmit).toHaveBeenCalledWith(
      null,
      "Complete the security check above, then submit again.",
    );
  });

  it("shows an honest retry when the script fails to load, then recovers", async () => {
    configMock.mockResolvedValue({ enabled: true, site_key: "site-key-1" });
    render(<Harness onSubmit={vi.fn()} />);
    const script = await waitFor(() => {
      const el = document.head.querySelector("script[data-oraone-turnstile]");
      expect(el).not.toBeNull();
      return el as HTMLScriptElement;
    });
    expect(script.src).toContain("challenges.cloudflare.com/turnstile");
    fireEvent.error(script);
    expect(await screen.findByRole("alert")).toHaveTextContent(/security check couldn't load/i);

    fireEvent.click(screen.getByRole("button", { name: "Retry security check" }));
    const retryScript = await waitFor(() => {
      const el = document.head.querySelector("script[data-oraone-turnstile]");
      expect(el).not.toBeNull();
      return el as HTMLScriptElement;
    });
    const { renderWidget } = installTurnstile("tok-after-retry");
    fireEvent.load(retryScript);
    await waitFor(() => expect(renderWidget).toHaveBeenCalled());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("EmailCodeForm Turnstile wiring", () => {
  it("passes the token to the email-code request when enabled", async () => {
    configMock.mockResolvedValue({ enabled: true, site_key: "site-key-1" });
    installTurnstile("tok-sign-in");
    requestMock.mockResolvedValue({ message: "Code sent" });
    render(<EmailCodeForm mode="sign-in" />);
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "person@example.com" },
    });
    await waitFor(() => expect(window.turnstile?.render).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /Email me a code/ }));
    await waitFor(() =>
      expect(requestMock).toHaveBeenCalledWith({
        email: "person@example.com",
        turnstile_token: "tok-sign-in",
      }),
    );
    expect(await screen.findByLabelText("Sign-in code")).toBeInTheDocument();
  });

  it("submits without a token field when disabled, as before", async () => {
    configMock.mockResolvedValue({ enabled: false, site_key: null });
    requestMock.mockResolvedValue({ message: "Code sent" });
    render(<EmailCodeForm mode="sign-in" />);
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "person@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Email me a code/ }));
    await waitFor(() => expect(requestMock).toHaveBeenCalledWith({ email: "person@example.com" }));
    expect(await screen.findByLabelText("Sign-in code")).toBeInTheDocument();
  });
});
