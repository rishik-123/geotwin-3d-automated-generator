import { describe, it, expect } from "vitest";
import { formatBytes, formatShortDate } from "../utils/formatters";

describe("formatters", () => {
  it("formats bytes into B, KB, and MB", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
  });

  it("formats valid ISO dates and returns raw string for invalid dates", () => {
    expect(formatShortDate("not-a-date")).toBe("not-a-date");
    expect(formatShortDate("2026-12-24T00:00:00Z")).toContain("2026");
  });
});
