import { describe, expect, it } from "vitest";
import { fmtMacro, macroTicks, windowObs } from "@/lib/macro";

describe("macro helpers", () => {
  it("windows from the series' last date", () => {
    const obs: [string, number][] = [["2020-01-01", 1], ["2024-12-01", 2], ["2025-12-18", 3], ["2026-12-18", 4]];
    expect(windowObs(obs, "1Y").map((o) => o[0])).toEqual(["2025-12-18", "2026-12-18"]);
    expect(windowObs(obs, "Max")).toHaveLength(4);
  });
  it("formats units and missing values", () => {
    expect(fmtMacro(4.137, "%")).toBe("4.14%");
    expect(fmtMacro(0.17, "pp", true)).toBe("+0.17pp");
    expect(fmtMacro(-0.88, "pp", true)).toBe("-0.88pp");
    expect(fmtMacro(71.5, "$/bbl")).toBe("$71.50");
    expect(fmtMacro(null, "%")).toBe("—");
  });
  it("year ticks on long spans, month ticks on short ones", () => {
    const y = macroTicks(Date.UTC(2016, 5, 1), Date.UTC(2026, 11, 18));
    expect(y.ticks.map(y.format)).toEqual(["2018", "2020", "2022", "2024", "2026"]);
    const m = macroTicks(Date.UTC(2025, 11, 18), Date.UTC(2026, 11, 18));
    expect(m.ticks.length).toBeGreaterThan(3);
    expect(m.format(m.ticks[0])).toMatch(/^[A-Z][a-z]{2} '\d\d$/);
  });
});
