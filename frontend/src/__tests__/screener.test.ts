import { describe, expect, it } from "vitest";
import { applyScreen, csvFor, fmtField, inputScale, type ScreenField, type ScreenRow } from "@/lib/screener";

const F = (key: string, fmt: ScreenField["fmt"]): ScreenField => ({ key, label: key, group: "g", fmt, description: "", higher_is_better: null, pit: false });
const fields = { pe: F("pe", "mult"), sector: F("sector", "text"), roic: F("roic", "pct"), market_cap: F("market_cap", "money") };
const row = (ticker: string, extra: Record<string, unknown>) => ({ ticker, name: ticker, sector: null, industry: null, price: 10, as_of: "2026-12-18", is_demo: true, ...extra }) as ScreenRow;
const rows = [row("A", { pe: 10, sector: "Energy", roic: 0.2 }), row("B", { pe: null, sector: "Energy", roic: 0.1 }), row("C", { pe: 30, sector: "Utilities", roic: null })];

describe("screener filters", () => {
  it("missing values fail numeric filters and are counted", () => {
    const { kept, missing } = applyScreen(rows, [{ field: "pe", op: "<=", value: 20 }], fields);
    expect(kept.map((r) => r.ticker)).toEqual(["A"]);
    expect(missing).toEqual({ pe: 1 });
  });
  it("sector filter is case-insensitive and empty thresholds are ignored", () => {
    expect(applyScreen(rows, [{ field: "sector", value: ["energy"] }], fields).kept.map((r) => r.ticker)).toEqual(["A", "B"]);
    expect(applyScreen(rows, [{ field: "pe", op: ">=", value: null }], fields).kept).toHaveLength(3);
  });
  it("combines filters with AND", () => {
    expect(applyScreen(rows, [{ field: "pe", op: ">", value: 5 }, { field: "roic", op: ">=", value: 0.15 }], fields).kept.map((r) => r.ticker)).toEqual(["A"]);
  });
});

describe("screener formatting", () => {
  it("shows a dash, never zero, for unavailable values", () => {
    expect(fmtField(fields.pe, null)).toBe("—");
    expect(fmtField(fields.roic, 0.153)).toBe("15.3%");
    expect(fmtField(fields.market_cap, 2500)).toBe("$2.5B");
  });
  it("threshold units", () => {
    expect(inputScale(fields.roic)).toEqual({ factor: 0.01, unit: "%" });
    expect(inputScale(fields.market_cap).factor).toBe(1000);
  });
  it("csv leaves missing cells blank and quotes commas", () => {
    const out = csvFor([{ key: "ticker", label: "Ticker" }, { key: "name", label: "Name" }, { key: "pe", label: "P/E" }], [row("B", { name: "Big, Inc", pe: null })]);
    expect(out).toBe('Ticker,Name,P/E\nB,"Big, Inc",');
  });
});
