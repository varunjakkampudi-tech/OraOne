import { describe, expect, it } from "vitest";
import { constantStatus, isChannelPageKey } from "@/lib/studio-os";

describe("channel setup page key", () => {
  it.each(["website-chat", "whatsapp", "instagram", "voice"])(
    "accepts %s",
    (key) => {
      expect(isChannelPageKey(key)).toBe(true);
    },
  );

  it.each(["", "chat", "website", "WhatsApp", "sms", "website-chat/extra"])(
    "rejects %s",
    (key) => {
      expect(isChannelPageKey(key)).toBe(false);
    },
  );
});

describe("roadmap area status inside the studio", () => {
  it("reads an available area as available today", () => {
    expect(constantStatus("available")).toEqual({
      label: "Available today",
      tone: "available",
    });
  });

  it("keeps every other roadmap status in the planned tone with its site label", () => {
    expect(constantStatus("active")).toEqual({
      label: "Free beta",
      tone: "planned",
    });
    expect(constantStatus("beta")).toEqual({ label: "Beta", tone: "planned" });
    expect(constantStatus("in-development")).toEqual({
      label: "In development",
      tone: "planned",
    });
    expect(constantStatus("planned")).toEqual({
      label: "Planned",
      tone: "planned",
    });
    expect(constantStatus("vision")).toEqual({
      label: "Long-term vision",
      tone: "planned",
    });
  });
});
