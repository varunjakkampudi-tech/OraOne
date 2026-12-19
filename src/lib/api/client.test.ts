import { describe, expect, it } from "vitest";
import { validationDetailMessage } from "./client";

describe("validationDetailMessage", () => {
  it("joins the msg of each FastAPI validation error", () => {
    const detail = [
      {
        loc: ["body", "url"],
        msg: "Private and internal hosts are not allowed",
        type: "value_error",
      },
      { loc: ["body", "name"], msg: "Field required", type: "missing" },
    ];
    expect(validationDetailMessage(detail)).toBe(
      "Private and internal hosts are not allowed. Field required",
    );
  });

  it("skips entries without a usable msg", () => {
    expect(validationDetailMessage([{ loc: ["body"] }, { msg: "Too long" }])).toBe("Too long");
  });

  it("returns null for shapes that are not validation arrays", () => {
    expect(validationDetailMessage("plain text")).toBeNull();
    expect(validationDetailMessage({ message: "nested" })).toBeNull();
    expect(validationDetailMessage([])).toBeNull();
    expect(validationDetailMessage([{ loc: ["body"] }])).toBeNull();
  });
});
