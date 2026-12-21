import { afterEach, describe, expect, it, vi } from "vitest";
import {
  DRAFT_KEY,
  EMPTY_DRAFT,
  draftServerSnapshot,
  draftSnapshot,
  loadDraft,
  parseDraft,
  subscribeDraft,
  writeDraft,
} from "./onboarding-shared";

afterEach(() => {
  window.sessionStorage.clear();
  vi.restoreAllMocks();
});

describe("onboarding draft store", () => {
  it("parses a stored draft over the empty defaults", () => {
    expect(parseDraft(null)).toEqual(EMPTY_DRAFT);
    expect(parseDraft("not json")).toEqual(EMPTY_DRAFT);
    expect(parseDraft(JSON.stringify({ name: "Asha", purpose: "Other" }))).toEqual({
      ...EMPTY_DRAFT,
      name: "Asha",
      purpose: "Other",
    });
  });

  it("writes through to session storage and notifies subscribers", () => {
    const listener = vi.fn();
    const unsubscribe = subscribeDraft(listener);
    const draft = { ...EMPTY_DRAFT, workspaceName: "Acme" };

    expect(writeDraft(draft)).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(draftSnapshot()).toBe(JSON.stringify(draft));
    expect(loadDraft()).toEqual(draft);
    expect(window.sessionStorage.getItem(DRAFT_KEY)).toBe(JSON.stringify(draft));

    unsubscribe();
    expect(writeDraft(EMPTY_DRAFT)).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("reports blocked storage instead of throwing, so callers can fall back to memory", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(writeDraft({ ...EMPTY_DRAFT, name: "Asha" })).toBe(false);
  });

  it("has an empty server snapshot so hydration matches", () => {
    expect(draftServerSnapshot()).toBeNull();
  });
});
