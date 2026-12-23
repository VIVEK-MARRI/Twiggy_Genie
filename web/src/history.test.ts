import { describe, expect, it } from "vitest";
import { startedOn } from "./components/ChatHistory";

describe("startedOn", () => {
  const now = new Date(2026, 11, 22, 15, 0);
  it("says Today for any time today", () => {
    expect(startedOn(new Date(2026, 11, 22, 0, 5).toISOString(), now)).toBe("Today");
  });
  it("says Yesterday across midnight, even a few minutes apart", () => {
    expect(startedOn(new Date(2026, 11, 21, 23, 59).toISOString(), new Date(2026, 11, 22, 0, 1))).toBe("Yesterday");
  });
  it("gives the date for older chats", () => {
    expect(startedOn(new Date(2026, 11, 1, 12, 0).toISOString(), now)).toMatch(/1/);
  });
});
