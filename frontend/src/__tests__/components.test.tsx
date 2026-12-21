import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Markdown } from "@/components/Markdown";
import { DataTable, Delta, Formula, PctInput, Segmented, SourceTag } from "@/components/ui";
import { divergingColor } from "@/components/charts/common";

afterEach(cleanup);

describe("PctInput", () => {
  function Harness({ initial, spy }: { initial: number; spy: (v: number) => void }) {
    const [v, setV] = useState(initial);
    return <PctInput ariaLabel="growth" value={v} onChange={(x) => { setV(x); spy(x); }} />;
  }
  it("displays a fraction as a percentage and reports edits as a fraction", () => {
    const spy = vi.fn();
    render(<Harness initial={0.125} spy={spy} />);
    const input = screen.getByLabelText("growth") as HTMLInputElement;
    expect(input.value).toBe("12.5");
    fireEvent.change(input, { target: { value: "20" } });
    expect(spy).toHaveBeenLastCalledWith(0.2);
  });
  it("ignores non-numeric drafts instead of sending NaN to the model", () => {
    const spy = vi.fn();
    render(<Harness initial={0.1} spy={spy} />);
    fireEvent.change(screen.getByLabelText("growth"), { target: { value: "" } });
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("Segmented", () => {
  it("marks the active option and calls onChange", () => {
    const onChange = vi.fn();
    render(<Segmented ariaLabel="method" value="perpetuity" onChange={onChange}
      options={[{ value: "perpetuity", label: "Perpetuity" }, { value: "exit_multiple", label: "Exit multiple" }]} />);
    expect(screen.getByRole("radio", { name: "Perpetuity" }).getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByRole("radio", { name: "Exit multiple" }));
    expect(onChange).toHaveBeenCalledWith("exit_multiple");
  });
});

describe("Formula disclosure", () => {
  it("reveals the underlying formula on demand", () => {
    render(<Formula label="Free cash flow"><span>FCF = NOPAT + D&A - CapEx - ΔNWC</span></Formula>);
    expect(screen.queryByText(/NOPAT \+ D&A/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Free cash flow/ }));
    expect(screen.getByText(/NOPAT \+ D&A/)).toBeTruthy();
  });
});

describe("Markdown renderer (assistant output)", () => {
  it("renders headings, tables and clickable [S#] citations", () => {
    const onCite = vi.fn();
    render(<Markdown onCite={onCite} text={"## Facts\n- Revenue grew 13% [S3]\n\n| Metric | Value |\n|---|---|\n| ROE | 35.1% |"} />);
    expect(screen.getByRole("heading", { name: "Facts" })).toBeTruthy();
    expect(screen.getByRole("cell", { name: "35.1%" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "[S3]" }));
    expect(onCite).toHaveBeenCalledWith("S3");
  });
  it("never injects raw HTML from model output", () => {
    const { container } = render(<Markdown text={'<img src=x onerror="alert(1)"> **bold**'} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain('<img src=x onerror="alert(1)">');
    expect(container.querySelector("strong")?.textContent).toBe("bold");
  });
});

describe("diverging heatmap colour", () => {
  it("is neutral at zero and blue/red by sign", () => {
    expect(divergingColor(0, 1)).toMatch(/ 0%, var\(--div-mid\)/);
    expect(divergingColor(null, 1)).toBe("var(--panel-2)");
    expect(divergingColor(0.8, 1)).toContain("var(--div-pos)");
    expect(divergingColor(-0.8, 1)).toContain("var(--div-neg)");
  });
});

describe("DataTable sorting", () => {
  const rows = [{ t: "AAA", pe: 20 }, { t: "BBB", pe: null }, { t: "CCC", pe: 12 }, { t: "DDD", pe: 35 }];
  const cols = [
    { key: "t", label: "Ticker", sort: (r: { t: string }) => r.t, render: (r: { t: string }) => r.t },
    { key: "pe", label: "P/E", align: "right" as const, sort: (r: { pe: number | null }) => r.pe, render: (r: { pe: number | null }) => String(r.pe ?? "NM") },
  ];
  const order = () => screen.getAllByRole("row").slice(1).map((r) => r.firstElementChild?.textContent);
  it("sorts numeric columns descending first, then ascending, with nulls always last", () => {
    render(<DataTable rows={rows} columns={cols} rowKey={(r) => r.t} />);
    fireEvent.click(screen.getByRole("button", { name: /P\/E/ }));
    expect(order()).toEqual(["DDD", "AAA", "CCC", "BBB"]);
    expect(screen.getByRole("columnheader", { name: /P\/E/ }).getAttribute("aria-sort")).toBe("descending");
    fireEvent.click(screen.getByRole("button", { name: /P\/E/ }));
    expect(order()).toEqual(["CCC", "AAA", "DDD", "BBB"]);
  });
  it("sorts text columns ascending first", () => {
    render(<DataTable rows={[...rows].reverse()} columns={cols} rowKey={(r) => r.t} />);
    fireEvent.click(screen.getByRole("button", { name: /Ticker/ }));
    expect(order()).toEqual(["AAA", "BBB", "CCC", "DDD"]);
  });
});

describe("Delta and SourceTag", () => {
  it("signs and colours changes, and shows a dash for missing values", () => {
    const { container, rerender } = render(<Delta value={0.0123} />);
    expect(container.textContent).toBe("+1.23%");
    expect(container.firstElementChild?.className).toContain("text-pos");
    rerender(<Delta value={-0.05} digits={1} />);
    expect(container.textContent).toBe("-5.0%");
    expect(container.firstElementChild?.className).toContain("text-neg");
    rerender(<Delta value={null} />);
    expect(container.textContent).toBe("—");
  });
  it("labels demo data and does not repeat a date already in the period", () => {
    render(<SourceTag source={{ name: "Demo provider", kind: "demo", retrieved_at: "2026-12-18T00:00:00" }} period="as of 2026-12-18" />);
    expect(screen.getByText("Demo data")).toBeTruthy();
    expect(screen.getAllByText(/2026-12-18/)).toHaveLength(1);
  });
});

describe("CompanyLogo", () => {
  it("shows the issuer icon for a known company and falls back to a monogram if it fails to load", async () => {
    const { CompanyLogo } = await import("@/components/CompanyLogo");
    const { container, rerender } = render(<CompanyLogo ticker="AAPL" />);
    const img = container.querySelector("img")!;
    expect(img.getAttribute("src")).toContain("apple.com");
    fireEvent.error(img);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toBe("AA");
    rerender(<CompanyLogo ticker="NVTK" />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toBe("NV");
  });
});

describe("Heatmap", () => {
  it("scales colour per column when asked, so small daily moves still show", async () => {
    const { Heatmap } = await import("@/components/charts/Heatmap");
    const { perfColor } = await import("@/components/charts/common");
    const { container } = render(<Heatmap rowLabels={["A", "B"]} colLabels={["1D", "1Y"]} values={[[0.01, 0.4], [-0.01, 0.1]]}
      color={perfColor} scale="column" format={(v) => String(v)} />);
    const cells = [...container.querySelectorAll("td")].map((td) => (td as HTMLElement).style.background);
    // the largest 1D move gets full intensity even though it is far smaller than the 1Y moves
    expect(cells[0]).toContain("46%");
    expect(cells[1]).toContain("46%");
  });
});
