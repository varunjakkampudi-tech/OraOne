import { afterEach, describe, expect, it, vi } from "vitest";
import { consumeLastCapturedError, describeError } from "./error-capture";

describe("describeError", () => {
  it("keeps the message of a plain error", () => {
    expect(describeError(new Error("database unreachable"))).toContain("database unreachable");
  });

  it("expands the cause chain instead of dropping it", () => {
    const inner = new Error("connection refused");
    const outer = new Error("request failed", { cause: inner });
    const text = describeError(outer);
    expect(text).toContain("request failed");
    expect(text).toContain("caused by:");
    expect(text).toContain("connection refused");
  });

  it("appends a numeric status when the error carries one", () => {
    const error = Object.assign(new Error("upstream"), { status: 502 });
    expect(describeError(error)).toContain("(status 502)");
    const coded = Object.assign(new Error("upstream"), { statusCode: 503 });
    expect(describeError(coded)).toContain("(status 503)");
  });

  it("describes non-error values without throwing", () => {
    expect(describeError("plain failure")).toBe("plain failure");
    expect(describeError({ code: "E_CONN" })).toBe('{"code":"E_CONN"}');
    expect(describeError(null)).toBe("");
    expect(describeError(undefined)).toBe("");
    const circular: Record<string, unknown> = {};
    circular["self"] = circular;
    expect(describeError(circular)).toBe("[object Object]");
  });

  it("caps very long descriptions", () => {
    const error = new Error("x".repeat(20_000));
    expect(describeError(error).length).toBeLessThanOrEqual(8_000);
  });
});

describe("consumeLastCapturedError", () => {
  afterEach(() => {
    vi.useRealTimers();
    consumeLastCapturedError();
  });

  it("returns a captured error once, then clears it", () => {
    const error = new Error("captured");
    globalThis.dispatchEvent(new ErrorEvent("error", { error }));
    expect(consumeLastCapturedError()).toBe(error);
    expect(consumeLastCapturedError()).toBeUndefined();
  });

  it("forgets captures older than the five-second window", () => {
    vi.useFakeTimers();
    const error = new Error("stale");
    globalThis.dispatchEvent(new ErrorEvent("error", { error }));
    vi.advanceTimersByTime(5_001);
    expect(consumeLastCapturedError()).toBeUndefined();
  });
});
