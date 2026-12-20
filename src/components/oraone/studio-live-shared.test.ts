import { describe, expect, it } from "vitest";
import { channelKey, channelLabel, LEAD_STATUS_NAME } from "./studio-live-shared";

describe("studio live shared labels", () => {
  it("defaults a missing channel to the website", () => {
    expect(channelKey(null)).toBe("chat");
    expect(channelLabel(undefined)).toBe("Website");
    expect(channelLabel("WhatsApp")).toBe("WhatsApp");
    expect(channelLabel("custom")).toBe("Custom");
  });
  it("names every lead status in plain language", () => {
    expect(Object.values(LEAD_STATUS_NAME)).toEqual([
      "New",
      "Contacted",
      "Qualified",
      "Won",
      "Lost",
    ]);
  });
});
