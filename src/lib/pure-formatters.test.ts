import { describe, expect, it } from "vitest";
import { downloadLabel } from "@/lib/admin-logs";
import { ApiError, messageOf } from "@/lib/api/client";
import { formatSampleNumber, formatSamplePercent } from "@/lib/oraone";
import { cn } from "@/lib/utils";

describe("class name helper", () => {
  it("joins truthy class values and drops falsy ones", () => {
    expect(cn("px-4", "py-2")).toBe("px-4 py-2");
    expect(cn("px-4", false, null, undefined, "")).toBe("px-4");
    expect(cn()).toBe("");
    expect(cn(["px-4", "py-2"], { "font-bold": true, hidden: false })).toBe("px-4 py-2 font-bold");
  });

  it("lets a later conflicting utility win", () => {
    expect(cn("px-2", "px-4")).toBe("px-4");
    expect(cn("text-sm text-red-500", "text-base")).toBe("text-red-500 text-base");
  });
});

describe("sample number formatting", () => {
  it("groups numbers the Indian way", () => {
    expect(formatSampleNumber(0)).toBe("0");
    expect(formatSampleNumber(999)).toBe("999");
    expect(formatSampleNumber(1000)).toBe("1,000");
    expect(formatSampleNumber(100000)).toBe("1,00,000");
    expect(formatSampleNumber(12345678)).toBe("1,23,45,678");
  });

  it("shows percents with one decimal place", () => {
    expect(formatSamplePercent(0)).toBe("0.0%");
    expect(formatSamplePercent(50)).toBe("50.0%");
    expect(formatSamplePercent(12.34)).toBe("12.3%");
    expect(formatSamplePercent(99.96)).toBe("100.0%");
  });
});

describe("download and error wording", () => {
  it("names the download format in plain words", () => {
    expect(downloadLabel("json")).toBe("Download JSON");
    expect(downloadLabel("csv")).toBe("Download CSV");
  });

  it("prefers the server message and never surfaces a raw non-API error", () => {
    expect(messageOf(new ApiError(422, "Check the email address."), "fallback")).toBe(
      "Check the email address.",
    );
    expect(messageOf(new Error("internal detail"), "fallback")).toBe("fallback");
    expect(messageOf(undefined, "fallback")).toBe("fallback");
    expect(messageOf({ message: "looks like an error" }, "fallback")).toBe("fallback");
  });
});
