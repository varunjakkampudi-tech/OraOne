import { describe, expect, it } from "vitest";
import { simplifyUserAgent } from "./session-device";

describe("simplifyUserAgent", () => {
  it("labels common browser and device combinations", () => {
    expect(
      simplifyUserAgent(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
      ),
    ).toBe("Chrome on Windows");
    expect(
      simplifyUserAgent(
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1",
      ),
    ).toBe("Safari on iPhone");
    expect(
      simplifyUserAgent("Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"),
    ).toBe("Firefox on Linux");
    expect(
      simplifyUserAgent(
        "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36",
      ),
    ).toBe("Chrome on Android");
  });

  it("prefers Edge and Opera over the Chrome token they also carry", () => {
    expect(
      simplifyUserAgent(
        "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0",
      ),
    ).toBe("Edge on Windows");
    expect(
      simplifyUserAgent(
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 OPR/114.0",
      ),
    ).toBe("Opera on macOS");
  });

  it("falls back honestly when parts are missing", () => {
    expect(simplifyUserAgent(null)).toBe("Unknown device");
    expect(simplifyUserAgent(undefined)).toBe("Unknown device");
    expect(simplifyUserAgent("")).toBe("Unknown device");
    expect(simplifyUserAgent("curl/8.7.1")).toBe("Unknown device");
    expect(simplifyUserAgent("Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X)")).toBe("iPad");
  });
});
