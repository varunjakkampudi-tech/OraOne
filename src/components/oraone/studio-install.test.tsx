import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getAgent } from "@/lib/api/studio";
import { listWidgets } from "@/lib/api/widgets";
import { StudioInstall } from "./studio-install";

const workspace = vi.hoisted(() => ({
  current: { id: "ws-1" as string | null, error: "", loaded: true },
}));

vi.mock("@tanstack/react-router", async () => {
  const { createElement } = await import("react");
  return {
    Link: ({ to, children, className }: { to: string; children?: ReactNode; className?: string }) =>
      createElement("a", { href: to, className }, children),
  };
});

vi.mock("./studio", async () => {
  const { createElement, Fragment } = await import("react");
  return {
    StudioFrame: ({ children }: { children?: ReactNode }) =>
      createElement(Fragment, null, children),
  };
});

vi.mock("@/lib/studio-workspace", () => ({
  useStudioWorkspace: () => workspace.current,
}));

vi.mock("@/lib/api/studio", () => ({ getAgent: vi.fn() }));
vi.mock("@/lib/api/widgets", () => ({ createWidget: vi.fn(), listWidgets: vi.fn() }));
vi.mock("./product-guide", () => ({ ProductGuide: () => null }));
vi.mock("./studio-install-code", () => ({ InstallPanel: () => null }));
vi.mock("./studio-install-widget", () => ({
  WidgetBranding: () => null,
  WidgetSettings: () => null,
}));
vi.mock("./studio-install-publish", () => ({
  InstallCheck: () => null,
  Publishing: () => null,
}));

beforeEach(() => {
  workspace.current = { id: "ws-1", error: "", loaded: true };
  vi.mocked(getAgent).mockReset();
  vi.mocked(listWidgets).mockReset();
});

describe("StudioInstall load states", () => {
  it("shows the load error instead of loading forever when the assistant fails to load", async () => {
    vi.mocked(getAgent).mockRejectedValue(new Error("Service unavailable"));
    vi.mocked(listWidgets).mockResolvedValue({ items: [] } as never);

    render(<StudioInstall assistantId="agent-1" />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load this assistant.");
    expect(screen.queryByText(/Loading install options/)).not.toBeInTheDocument();
  });

  it("asks for a workspace first when none is selected", async () => {
    workspace.current = { id: null, error: "", loaded: true };

    render(<StudioInstall assistantId="agent-1" />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Create a workspace first.");
    expect(getAgent).not.toHaveBeenCalled();
  });
});
