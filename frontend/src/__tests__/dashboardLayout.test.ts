import { describe, expect, it } from "vitest";
import { DEFAULT_LAYOUT, move, normalize } from "@/components/dashboard/layout";

describe("dashboard layout", () => {
  it("adds new widgets, drops unknown ones and enforces minimum widths", () => {
    const out = normalize([{ id: "sectors", visible: false, width: "third" }, { id: "gone", visible: true, width: "full" }, { id: "sectors", visible: true, width: "full" }]);
    expect(out[0]).toEqual({ id: "sectors", visible: false, width: "twoThirds" }); // heatmap needs two thirds
    expect(out.map((x) => x.id)).not.toContain("gone");
    expect(out).toHaveLength(DEFAULT_LAYOUT.length);
    expect(normalize(null)).toEqual(DEFAULT_LAYOUT);
  });
  it("moves widgets and ignores moves past either end", () => {
    const l = DEFAULT_LAYOUT;
    expect(move(l, "watchlist", -1).slice(0, 3).map((x) => x.id)).toEqual(["kpis", "watchlist", "market"]);
    expect(move(l, "kpis", -1)).toBe(l);
  });
});
