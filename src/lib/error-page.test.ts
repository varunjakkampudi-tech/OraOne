import { describe, expect, it } from "vitest";
import { renderErrorPage } from "./error-page";

describe("renderErrorPage", () => {
  it("is a self-contained page with a retry and a way home", () => {
    const html = renderErrorPage();
    expect(html.startsWith("<!doctype html>")).toBe(true);
    expect(html).toContain('<html lang="en-IN">');
    expect(html).toContain('<meta name="robots" content="noindex" />');
    expect(html).toContain("This page didn't load");
    expect(html).toContain("location.reload()");
    expect(html).toContain('href="/"');
    // No external assets: the page must render when the app itself is down.
    expect(html).not.toMatch(/src=|https?:\/\//);
  });
});
