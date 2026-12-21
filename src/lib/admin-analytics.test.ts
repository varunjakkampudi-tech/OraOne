import { describe, expect, it } from "vitest";
import { channelLabel, channelRows, formatCount, seriesMax, seriesTotal } from "./admin-analytics";

describe("channelLabel", () => {
  it("labels known channels and passes unknown ones through unchanged", () => {
    expect(channelLabel("chat")).toBe("Web chat");
    expect(channelLabel("whatsapp")).toBe("WhatsApp");
    expect(channelLabel("carrier-pigeon")).toBe("carrier-pigeon");
  });
});

describe("channelRows", () => {
  it("orders largest first with one-decimal shares of the total", () => {
    expect(channelRows({ chat: 30, whatsapp: 10, email: 60 })).toEqual([
      { channel: "email", label: "Email", count: 60, share: 60 },
      { channel: "chat", label: "Web chat", count: 30, share: 30 },
      { channel: "whatsapp", label: "WhatsApp", count: 10, share: 10 },
    ]);
    expect(channelRows({ chat: 1, email: 2 })[0]?.share).toBe(66.7);
  });

  it("breaks count ties by label so ordering is stable", () => {
    expect(channelRows({ whatsapp: 5, chat: 5 }).map((row) => row.channel)).toEqual([
      "chat",
      "whatsapp",
    ]);
  });

  it("drops zero, negative and non-finite counts instead of charting them", () => {
    expect(channelRows({ chat: 0, email: -3, sms: Number.NaN, voice: 4 })).toEqual([
      { channel: "voice", label: "Voice", count: 4, share: 100 },
    ]);
    expect(channelRows({})).toEqual([]);
  });
});

describe("series helpers", () => {
  const points = [
    { date: "2026-12-19", count: 3 },
    { date: "2026-12-20", count: 9 },
    { date: "2026-12-21", count: 0 },
  ];

  it("reports the largest value, never below 1", () => {
    expect(seriesMax(points)).toBe(9);
    expect(seriesMax([])).toBe(1);
    expect(seriesMax([{ date: "2026-12-21", count: 0 }])).toBe(1);
  });

  it("totals the series", () => {
    expect(seriesTotal(points)).toBe(12);
    expect(seriesTotal([])).toBe(0);
  });

  it("formats counts with grouping", () => {
    expect(formatCount(1234567)).toBe("1,234,567");
    expect(formatCount(0)).toBe("0");
  });
});
