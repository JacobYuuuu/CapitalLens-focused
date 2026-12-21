import { describe, expect, it } from "vitest";
import { fmtKpi, type Kpi, kpiGood, monthLabel } from "@/lib/fpa";

const k = (better: Kpi["better"], unit: Kpi["unit"] = "count"): Kpi => ({ key: "x", label: "X", unit, better, actual: [], budget: [] });

describe("FP&A helpers", () => {
  it("labels months compactly", () => {
    expect(monthLabel("2026-01")).toBe("Jan 26");
    expect(monthLabel("2027-12")).toBe("Dec 27");
  });
  it("judges KPIs by their direction, and never when data is missing", () => {
    expect(kpiGood(k("higher"), 10, 9)).toBe(true);
    expect(kpiGood(k("lower"), 10, 9)).toBe(false);
    expect(kpiGood(k("none"), 10, 9)).toBeNull();
    expect(kpiGood(k("higher"), null, 9)).toBeNull();
    expect(kpiGood(k("higher"), 9, 9)).toBeNull();
  });
  it("shows a dash, not zero, for unavailable KPIs", () => {
    expect(fmtKpi(k("higher", "pct"), null)).toBe("—");
    expect(fmtKpi(k("higher", "pct"), 0.1234)).toBe("12.3%");
    expect(fmtKpi(k("higher", "money_small"), 2.8271)).toBe("2.83");
    expect(fmtKpi(k("higher", "money"), 1234.4)).toBe("1,234");
  });
});
