import { render, screen } from "@testing-library/react";
import type { AnchorHTMLAttributes, ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { homePage } from "@/content/site/home";
import { HomePage } from "@/routes/index";

vi.mock("@tanstack/react-router", async () => {
  const { createElement } = await import("react");
  return {
    createFileRoute: () => (options: unknown) => options,
    Link: ({
      children,
      to,
      ...props
    }: { children?: ReactNode; to?: string } & AnchorHTMLAttributes<HTMLAnchorElement>) =>
      createElement("a", { href: typeof to === "string" ? to : "#", ...props }, children),
  };
});

describe("rendered home page punctuation", () => {
  it("renders each use-case problem with its single terminal period", () => {
    const { container } = render(<HomePage />);

    for (const item of homePage.useCases) {
      expect(screen.getByText(item.problem)).toBeInTheDocument();
      expect(screen.queryByText(`${item.problem}.`)).not.toBeInTheDocument();
    }
    expect(container.textContent ?? "").not.toMatch(/\.\.(?!\.)/);
  });
});
