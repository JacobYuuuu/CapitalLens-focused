import { describe, expect, it } from "vitest";
import { changeLabel, changeValue, headlineText } from "@/components/SavedModels";

describe("saved model labels", () => {
  it("formats rate inputs as percentages and others as numbers", () => {
    expect(changeLabel("assumptions.revenue_growth[0]")).toBe("revenue growth [1]");
    expect(changeValue("assumptions.revenue_growth[0]", 0.12)).toBe("12.00%");
    expect(changeValue("assumptions.shares", 572.72)).toBe("572.72");
    expect(changeValue("assumptions.net_debt", -7224.21)).toBe("-7,224");
    expect(changeValue("use_calc_wacc", false)).toBe("off");
    expect(changeValue("x", null)).toBe("—");
  });
  it("summarises each kind of model", () => {
    expect(headlineText("lbo", { irr: 0.114, moic: 1.72, entry_multiple: 26 })).toContain("IRR 11.4%");
    expect(headlineText("merger", { target: "ACLD", offer_price: 242.67, accretion_y1: -0.526 })).toContain("vs ACLD");
    expect(headlineText("dcf", null)).toBe("");
  });
});
