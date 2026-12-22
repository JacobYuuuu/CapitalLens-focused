"use client";
/** The five sections of the FP&A workspace. Every figure comes from the backend; nothing here computes financials
 *  beyond formatting, except the waterfall's running totals for drawing. */
import clsx from "clsx";
import { ChevronDown, Trash2, Upload } from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, gridProps, LegendDot, SERIES, textTick, TipCard, useMounted } from "@/components/charts/common";
import { Button, Card, DataTable, ErrorState, Formula, Loading, Notice, NumInput, PctInput, Segmented, Stat, StatGrid } from "@/components/ui";
import { api } from "@/lib/api";
import { fin, pct, signedPct } from "@/lib/format";
import {
  type Dataset, type Dept, type DriverA, type DriverDefaults, type DriverOut, type Forecast, fmtKpi, type Kpi, kpiGood, type Levers,
  METHOD_LABELS, monthLabel, type Overview, toBase64, type VarRow, type VolumeRate, type VrSplit, type Waterfall,
} from "@/lib/fpa";
import { useApi, useLivePost } from "@/lib/hooks";

const money = (x: number | null | undefined) => (x === null || x === undefined ? "—" : Math.abs(x) < 0.5 ? "0" : fin(x, 0));
const favTone = (f: boolean | null | undefined) => (f === null || f === undefined ? undefined : f ? "text-pos" : "text-neg");
const sel = "num h-[28px] rounded-[4px] border border-line bg-panel-2 px-1.5 text-[12.5px] outline-none transition-colors focus:border-accent focus:ring-2 focus:ring-accent/20";

function periodLabel(o: Overview) {
  const ms = o.period_months;
  const span = ms.length > 1 ? `${monthLabel(ms[0])} – ${monthLabel(ms[ms.length - 1])}` : monthLabel(ms[0]);
  return o.period === "ytd" ? `year to date, ${span}` : o.period === "quarter" ? `quarter to date, ${span}` : span;
}

function FavFlag({ r }: { r: VarRow }) {
  if (r.favorable === null) return <span className="text-faint">—</span>;
  return (
    <span className={clsx("inline-flex items-center gap-1 text-[11px] font-medium", r.favorable ? "text-pos" : "text-neg")} title={r.material ? "Material variance" : undefined}>
      {r.favorable ? "F" : "U"}{r.material && <span aria-label="material" className="h-1.5 w-1.5 rounded-full bg-current" />}
    </span>
  );
}

const SUBTOTAL_RULE: Record<string, string> = {
  total_revenue: "the sum of the revenue lines", total_cogs: "the sum of the cost-of-revenue lines", gross_profit: "total revenue − total cost of revenue",
  total_opex: "the sum of the departments", operating_profit: "gross profit − total operating expenses",
};
const signed = (x: number) => `${x >= 0 ? "+" : "−"}${money(Math.abs(x))}`;

/** The arithmetic behind one row of the variance table, in the order an analyst would check it. */
function VarianceMath({ r, threshold }: { r: VarRow; threshold: number }) {
  const pctOk = r.variance_pct !== null && Math.abs(r.variance_pct) >= 0.05;
  const amtOk = Math.abs(r.variance) >= threshold;
  return (
    <div className="num space-y-0.5 text-[11.5px] leading-relaxed text-fg-2">
      {SUBTOTAL_RULE[r.key] && <div className="text-muted">{r.label} is {SUBTOTAL_RULE[r.key]}.</div>}
      <div>Variance = actual {money(r.actual)} − budget {money(r.budget)} = <b>{signed(r.variance)}</b></div>
      <div>Variance % = {signed(r.variance)} ÷ |{money(r.budget)}| = <b>{signedPct(r.variance_pct, 1)}</b>{r.variance_pct === null && " (budget is zero)"}</div>
      <div>Profit impact = {r.better === "higher" ? "variance" : "−variance (a cost above budget lowers profit)"} = <b>{signed(r.profit_impact)}</b> → {r.favorable === null ? "no variance" : r.favorable ? "favorable" : "unfavorable"}</div>
      <div>Material if |variance %| ≥ 5% ({pctOk ? "yes" : "no"}) and |variance| ≥ {money(threshold)}, 0.5% of budgeted revenue ({amtOk ? "yes" : "no"}) → <b>{r.material ? "material" : "not material"}</b></div>
    </div>
  );
}

const qty = (x: number) => fin(x, Math.abs(x) < 100 ? 1 : 0);
const rate = (x: number) => fin(x, Math.abs(x) < 100 ? 2 : 0);

function SplitMath({ s, qLabel, rLabel }: { s: VrSplit; qLabel: string; rLabel: string }) {
  return (
    <div className="num space-y-0.5 text-[11.5px] leading-relaxed text-fg-2">
      <div>Volume = ({qty(s.actual_qty)} − {qty(s.budget_qty)}) {qLabel} × budget {rLabel} {rate(s.budget_rate)} = <b>{signed(s.volume_effect)}</b></div>
      <div>Rate = ({rate(s.actual_rate)} − {rate(s.budget_rate)}) {rLabel} × actual {qty(s.actual_qty)} {qLabel} = <b>{signed(s.rate_effect)}</b></div>
      <div>Volume + rate = {signed(s.volume_effect + s.rate_effect)} = variance {signed(s.variance)}{s.ties ? " ✓" : ""}</div>
    </div>
  );
}

function VolumeRateCard({ v, units, period }: { v: VolumeRate; units: string; period: string }) {
  const tone = (impact: number) => (Math.abs(impact) < 0.5 ? undefined : impact > 0 ? "text-pos" : "text-neg");
  return (
    <Card className="mt-3" title="Volume and rate" subtitle={`Why revenue and personnel cost differ from budget, ${period} · ${units}`}>
      <div className="grid gap-4 2xl:grid-cols-2">
        <div className="min-w-0">
          <div className="mb-1.5 text-[12.5px] font-medium text-fg">{v.revenue ? `${v.revenue.line} revenue = customer-months × ARPU` : "Recurring revenue"}</div>
          {v.revenue ? (
            <>
              <table className="tbl dense mb-2">
                <thead><tr><th /><th className="text-right">Customer-months</th><th className="text-right">ARPU</th><th className="text-right">Revenue</th></tr></thead>
                <tbody>
                  <tr><td>Actual</td><td className="num text-right">{qty(v.revenue.actual_qty)}</td><td className="num text-right">{rate(v.revenue.actual_rate)}</td><td className="num text-right">{money(v.revenue.actual)}</td></tr>
                  <tr><td>Budget</td><td className="num text-right text-muted">{qty(v.revenue.budget_qty)}</td><td className="num text-right text-muted">{rate(v.revenue.budget_rate)}</td><td className="num text-right text-muted">{money(v.revenue.budget)}</td></tr>
                  <tr className="sub"><td>Effect on revenue</td><td className={clsx("num text-right", tone(v.revenue.volume_profit_impact))}>{signed(v.revenue.volume_effect)}</td><td className={clsx("num text-right", tone(v.revenue.rate_profit_impact))}>{signed(v.revenue.rate_effect)}</td><td className="num text-right">{signed(v.revenue.variance)}</td></tr>
                </tbody>
              </table>
              <SplitMath s={v.revenue} qLabel="customer-months" rLabel="ARPU" />
            </>
          ) : <p className="text-[12px] text-muted">{v.revenue_note}</p>}
        </div>
        <div className="min-w-0">
          <div className="mb-1.5 text-[12.5px] font-medium text-fg">Personnel cost = FTE-months × cost per FTE-month</div>
          {v.personnel ? (
            <>
              <div className="overflow-x-auto">
                <table className="tbl dense mb-2 min-w-[400px]">
                  <thead><tr><th>Department</th><th className="text-right">FTE-months</th><th className="text-right">Cost / FTE-mo.</th><th className="text-right">Volume</th><th className="text-right">Rate</th><th className="text-right">Variance</th></tr></thead>
                  <tbody>
                    {[...v.personnel.departments, { ...v.personnel.total, department: "Total" }].map((d) => (
                      <tr key={d.department} className={d.department === "Total" ? "sub" : undefined}>
                        <td>{d.department}</td>
                        <td className="num text-right leading-tight">{qty(d.actual_qty)}<div className="text-[10.5px] text-faint">{qty(d.budget_qty)}</div></td>
                        <td className="num text-right leading-tight">{rate(d.actual_rate)}<div className="text-[10.5px] text-faint">{rate(d.budget_rate)}</div></td>
                        <td className={clsx("num text-right", tone(d.volume_profit_impact))}>{signed(d.volume_effect)}</td>
                        <td className={clsx("num text-right", tone(d.rate_profit_impact))}>{signed(d.rate_effect)}</td>
                        <td className="num text-right">{signed(d.variance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mb-1 text-[11px] text-muted">Actual above budget (grey). A cost above budget keeps its own sign and is coloured red.</p>
              <div className="num space-y-0.5 text-[11.5px] leading-relaxed text-fg-2">
                <div>Each department: volume = (actual − budget FTE-months) × budget cost per FTE-month; rate = (actual − budget cost per FTE-month) × actual FTE-months.</div>
                <div>Total = sum of departments: volume <b>{signed(v.personnel.total.volume_effect)}</b> + rate <b>{signed(v.personnel.total.rate_effect)}</b> = variance {signed(v.personnel.total.variance)}{v.personnel.total.ties ? " ✓" : ""}</div>
                <div className="text-muted">On blended totals the split would be volume {signed(v.personnel.total.blended_volume_effect)} and rate {signed(v.personnel.total.blended_rate_effect)}. The {signed(v.personnel.total.mix_effect)} difference is mix: heads sitting in teams with a different cost per FTE than the budget&apos;s blend.</div>
              </div>
            </>
          ) : <p className="text-[12px] text-muted">{v.personnel_note}</p>}
        </div>
      </div>
      <div className="mt-2"><Formula label="Convention">{v.convention}</Formula></div>
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------ budget vs actual
export function BudgetTab({ o }: { o: Overview }) {
  const r = Object.fromEntries(o.variance.rows.map((x) => [x.key, x])) as Record<string, VarRow>;
  const kp = Object.fromEntries(o.kpis.series.map((k) => [k.key, k])) as Record<string, Kpi>;
  const mi = o.months.indexOf(o.month);
  const gm = (x: "actual" | "budget") => r.gross_profit[x] / r.total_revenue[x];
  const [view, setView] = useState<"actual" | "budget" | "variance">("actual");
  const [openRow, setOpenRow] = useState<string | null>(null);
  const hc = kp.headcount, cu = kp.customers;
  return (
    <>
      <StatGrid className="mb-3 grid-cols-2 md:grid-cols-3 2xl:grid-cols-6">
        <Stat label="Revenue" value={money(r.total_revenue.actual)} tone={favTone(r.total_revenue.favorable)} sub={`${signedPct(r.total_revenue.variance_pct, 1)} vs budget ${money(r.total_revenue.budget)}`} />
        <Stat label="Gross margin" value={pct(gm("actual"), 1)} sub={`budget ${pct(gm("budget"), 1)} · ${((gm("actual") - gm("budget")) * 1e4).toFixed(0)} bp`} tone={favTone(gm("actual") === gm("budget") ? null : gm("actual") > gm("budget"))} />
        <Stat label="Operating expenses" value={money(r.total_opex.actual)} tone={favTone(r.total_opex.favorable)} sub={`${signedPct(r.total_opex.variance_pct, 1)} vs budget ${money(r.total_opex.budget)}`} />
        <Stat label="Operating profit" value={money(r.operating_profit.actual)} tone={favTone(r.operating_profit.favorable)} sub={`${r.operating_profit.variance >= 0 ? "+" : "−"}${money(Math.abs(r.operating_profit.variance))} vs budget ${money(r.operating_profit.budget)}`} />
        {hc ? <Stat label={`Headcount, ${monthLabel(o.month)}`} value={fmtKpi(hc, hc.actual[mi])} sub={`budget ${fmtKpi(hc, hc.budget[mi])}`} />
          : <Stat label="Headcount" value="n/a" sub="no Headcount rows in the data" />}
        {cu ? <Stat label={`Customers, ${monthLabel(o.month)}`} value={fmtKpi(cu, cu.actual[mi])} tone={favTone(kpiGood(cu, cu.actual[mi], cu.budget[mi]))} sub={`budget ${fmtKpi(cu, cu.budget[mi])}`} />
          : <Stat label="Operating margin" value={pct(r.operating_profit.actual / r.total_revenue.actual, 1)} sub={`budget ${pct(r.operating_profit.budget / r.total_revenue.budget, 1)}`} />}
      </StatGrid>

      <div className="grid gap-3 2xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <Card title="Budget vs actual" subtitle={`${periodLabel(o)} · ${o.dataset.units} · F favorable, U unfavorable, dot = material · click a line for its arithmetic`} bodyClass="p-0">
          <div className="overflow-x-auto">
            <table className="tbl dense min-w-[560px]">
              <thead><tr><th /><th className="text-right">Actual</th><th className="text-right">Budget</th><th className="text-right">Variance</th><th className="text-right">Var. %</th><th className="text-center">F / U</th></tr></thead>
              <tbody>
                {o.variance.rows.map((x) => (
                  <Fragment key={x.key}>
                    <tr className={clsx(x.level === 1 && "sub", x.level === 2 && "total", "cursor-pointer")} onClick={() => setOpenRow(openRow === x.key ? null : x.key)}>
                      <td className={clsx(x.level === 0 && "pl-5")}>
                        <button className="inline-flex items-center gap-1 text-left hover:text-accent" aria-expanded={openRow === x.key} onClick={(e) => { e.stopPropagation(); setOpenRow(openRow === x.key ? null : x.key); }}>
                          <ChevronDown size={11} className={clsx("shrink-0 text-faint transition-transform", openRow === x.key ? "rotate-0" : "-rotate-90")} />{x.label}
                        </button>
                      </td>
                      <td className="num text-right">{money(x.actual)}</td>
                      <td className="num text-right text-muted">{money(x.budget)}</td>
                      <td className={clsx("num text-right", favTone(x.favorable))}>{money(x.variance)}</td>
                      <td className={clsx("num text-right", favTone(x.favorable))}>{signedPct(x.variance_pct, 1)}</td>
                      <td className="text-center"><FavFlag r={x} /></td>
                    </tr>
                    {openRow === x.key && (
                      <tr><td colSpan={6} className="bg-panel-2 pl-8"><VarianceMath r={x} threshold={o.material_threshold} /></td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <div className="px-3 py-2">
            <Formula label="Conventions">
              Variance = actual − budget. Revenue and profit above budget are favorable; costs above budget are unfavorable, so a cost&apos;s
              variance is shown with its own sign but coloured by its effect on profit. {o.material_rule}
            </Formula>
          </div>
        </Card>

        <div className="min-w-0 space-y-3">
          <Card title="Operating profit bridge" subtitle={`Budget to actual, ${periodLabel(o)}${o.waterfall.ties ? " · ties ✓" : ""}`}>
            <WaterfallChart wf={o.waterfall} />
            <Formula label="How the bridge is built">
              Budget operating profit {money(o.waterfall.start)} + each line&apos;s profit impact (revenue: actual − budget; costs: budget − actual)
              = actual operating profit {money(o.waterfall.end)}.
            </Formula>
          </Card>
          <Card title="What moved" subtitle="Generated from the variances; the reasons are for management to add">
            <ul className="list-disc space-y-1 pl-4 text-[12.5px] leading-relaxed text-fg-2">{o.commentary.map((c) => <li key={c}>{c}</li>)}</ul>
          </Card>
        </div>
      </div>

      <VolumeRateCard v={o.volume_rate} units={o.dataset.units} period={periodLabel(o)} />

      <Card className="mt-3" title="KPI tracking" subtitle="Actual (top) vs budget (grey) by month · green better than budget, red worse" bodyClass="p-0">
        <div className="overflow-x-auto">
          <table className="tbl dense min-w-[980px]">
            <thead><tr><th>KPI</th>{o.months.map((m) => <th key={m} className="text-right">{monthLabel(m)}</th>)}</tr></thead>
            <tbody>
              {o.kpis.series.map((k) => (
                <tr key={k.key}>
                  <td className="whitespace-nowrap">{k.label}</td>
                  {o.months.map((m, i) => (
                    <td key={m} className={clsx("num text-right leading-tight", m === o.month && "bg-accent-soft")}>
                      <div className={favTone(kpiGood(k, k.actual[i], k.budget[i]))}>{fmtKpi(k, k.actual[i])}</div>
                      <div className="text-[10.5px] text-faint">{fmtKpi(k, k.budget[i])}</div>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className="mt-3" title="Monthly P&L" subtitle={`${o.dataset.units} · actuals through ${monthLabel(o.last_actual)}`} bodyClass="p-0"
        actions={<Segmented ariaLabel="Monthly P&L view" value={view} onChange={setView} options={[{ value: "actual", label: "Actual" }, { value: "budget", label: "Budget" }, { value: "variance", label: "Variance" }]} />}>
        <div className="overflow-x-auto">
          <table className="tbl dense min-w-[1100px]">
            <thead><tr><th />{o.statement.months.map((m) => <th key={m} className="text-right">{monthLabel(m)}</th>)}<th className="text-right">Total</th></tr></thead>
            <tbody>
              {o.statement.lines.map((ln) => {
                const vals = ln.budget.map((b, i) => (view === "budget" ? b : ln.actual[i] === null ? null : view === "actual" ? ln.actual[i] : (ln.actual[i] as number) - (b ?? 0)));
                const known = vals.filter((v): v is number => v !== null);
                return (
                  <tr key={ln.key} className={clsx(ln.level === 1 && "sub", ln.level === 2 && "total")}>
                    <td className={clsx("whitespace-nowrap", ln.level === 0 && "pl-5")}>{ln.label}</td>
                    {vals.map((v, i) => {
                      const good = view === "variance" && v !== null && Math.abs(v) > 0.5 ? (ln.better === "higher" ? v > 0 : v < 0) : null;
                      return <td key={i} className={clsx("num text-right", favTone(good))}>{money(v)}</td>;
                    })}
                    <td className="num text-right">{money(known.reduce((s, v) => s + v, 0))}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {view !== "budget" && <p className="px-3 py-1.5 text-[11.5px] text-muted">Open months show — (not yet reported); the total covers closed months only.</p>}
      </Card>
    </>
  );
}

function WaterfallChart({ wf }: { wf: Waterfall }) {
  const mounted = useMounted();
  const data = useMemo(() => {
    let run = wf.start;
    const d = [{ label: "Budget", range: [Math.min(0, wf.start), Math.max(0, wf.start)], v: wf.start, t: "total" }];
    for (const s of wf.steps) {
      d.push({ label: s.label, range: [Math.min(run, run + s.value), Math.max(run, run + s.value)], v: s.value, t: s.value >= 0 ? "pos" : "neg" });
      run += s.value;
    }
    d.push({ label: "Actual", range: [Math.min(0, wf.end), Math.max(0, wf.end)], v: wf.end, t: "total" });
    return d;
  }, [wf]);
  if (!mounted) return <div style={{ height: data.length * 24 + 30 }} />;
  return (
    <div style={{ height: data.length * 24 + 30 }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ left: 4, right: 52, top: 4, bottom: 4 }}>
          <CartesianGrid {...gridProps} horizontal={false} />
          <XAxis type="number" {...axisProps} tickFormatter={(x) => fin(x, 0)} domain={["auto", "auto"]} />
          <YAxis type="category" dataKey="label" {...axisProps} width={156} tick={textTick} interval={0} />
          <ReferenceLine x={0} stroke="var(--border-strong)" />
          <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => active && payload?.[0] ? (
            <TipCard title={String(payload[0].payload.label)}>{payload[0].payload.t === "total" ? "Operating profit " : "Profit impact "}<span className="num">{fin(payload[0].payload.v, 0)}</span></TipCard>
          ) : null} />
          <Bar dataKey="range" barSize={14} isAnimationActive={false}>
            {data.map((d, i) => <Cell key={i} fill={d.t === "total" ? "var(--fg-2)" : d.t === "pos" ? "var(--pos)" : "var(--neg)"} />)}
            <LabelList dataKey="v" content={(p) => {
              const x = Number(p.x), w = Number(p.width), y = Number(p.y), h = Number(p.height);
              const v = Number(p.value);
              return <text x={Math.max(x, x + w) + 4} y={y + h / 2} dominantBaseline="central" className="num" style={{ fontSize: 11, fill: "var(--fg-2)" }}>{fin(v, 0)}</text>;
            }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ departments & headcount
export function DepartmentsTab({ o }: { o: Overview }) {
  const mounted = useMounted();
  const [pick, setPick] = useState<string | null>(null);
  const d = o.departments.find((x) => x.department === pick) ?? o.departments[0];
  const op = o.variance.rows.find((r) => r.key === "total_opex")!;
  const tot = { a: op.actual, b: op.budget };
  const chart = o.months.map((m, i) => ({ m, actual: d.monthly_actual[i], budget: d.monthly_budget[i] }));
  return (
    <>
      <div className="grid gap-3 2xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <Card title="Department spending" subtitle={`${periodLabel(o)} · ${o.dataset.units} · click a department for its detail · sortable`} bodyClass="p-0">
          <DataTable<Dept> dense ariaLabel="Department spending" rows={o.departments} rowKey={(x) => x.department} onRowClick={(x) => setPick(x.department)}
            rowClass={(x) => (x.department === d.department ? "bg-accent-soft" : undefined)} initialSort={{ key: "actual", dir: -1 }}
            columns={[
              { key: "department", label: "Department", sort: (x) => x.department, render: (x) => x.department },
              { key: "actual", label: "Actual", align: "right", sort: (x) => x.actual, render: (x) => <span className="num">{money(x.actual)}</span> },
              { key: "budget", label: "Budget", align: "right", sort: (x) => x.budget, render: (x) => <span className="num text-muted">{money(x.budget)}</span> },
              { key: "variance", label: "Variance", align: "right", sort: (x) => x.variance, render: (x) => <span className={clsx("num", favTone(x.favorable))}>{money(x.variance)}</span> },
              { key: "pct", label: "Var. %", align: "right", sort: (x) => x.variance_pct, render: (x) => <span className={clsx("num", favTone(x.favorable))}>{signedPct(x.variance_pct, 1)}</span> },
              { key: "hc", label: "FTE act. / bud.", align: "right", sort: (x) => x.headcount_actual, render: (x) => <span className="num">{x.headcount_actual ?? "—"} <span className="text-muted">/ {x.headcount_budget ?? "—"}</span></span> },
              { key: "cpf", label: "Cost / FTE", align: "right", title: "Personnel cost annualized ÷ average actual headcount", sort: (x) => x.cost_per_fte, render: (x) => <span className="num">{money(x.cost_per_fte)}</span> },
            ]}
            footer={<tr className="total"><td>Total</td><td className="num text-right">{money(tot.a)}</td><td className="num text-right">{money(tot.b)}</td><td className={clsx("num text-right", favTone(tot.a === tot.b ? null : tot.a < tot.b))}>{money(tot.a - tot.b)}</td><td className="num text-right">{signedPct(tot.b ? (tot.a - tot.b) / tot.b : null, 1)}</td><td /><td /></tr>} />
        </Card>

        <Card title={d.department} subtitle={`Line items, ${periodLabel(o)}`} bodyClass="p-0">
          <table className="tbl dense">
            <thead><tr><th>Line item</th><th className="text-right">Actual</th><th className="text-right">Budget</th><th className="text-right">Variance</th><th className="text-right">Var. %</th></tr></thead>
            <tbody>
              {d.items.map((it) => {
                const f = Math.abs(it.variance) < 1e-9 ? null : it.variance < 0;
                return <tr key={it.line_item}><td>{it.line_item}{it.personnel && <span className="ml-1.5 text-[10.5px] text-muted">personnel</span>}</td><td className="num text-right">{money(it.actual)}</td><td className="num text-right text-muted">{money(it.budget)}</td><td className={clsx("num text-right", favTone(f))}>{money(it.variance)}</td><td className={clsx("num text-right", favTone(f))}>{signedPct(it.variance_pct, 1)}</td></tr>;
              })}
            </tbody>
          </table>
          <div className="px-3 pb-2 pt-3">
            <div className="mb-1 flex gap-3"><LegendDot color="var(--s1)" label="Actual" /><LegendDot color="var(--border-strong)" label="Budget" /></div>
            <div className="h-[170px]">
              {mounted && (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chart} margin={{ left: 0, right: 4, top: 4, bottom: 0 }} barGap={1}>
                    <CartesianGrid {...gridProps} vertical={false} />
                    <XAxis dataKey="m" {...axisProps} tickFormatter={(m) => monthLabel(m).slice(0, 3)} interval={0} />
                    <YAxis {...axisProps} width={44} tickFormatter={(x) => fin(x, 0)} />
                    <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => active && payload?.length ? (
                      <TipCard title={monthLabel(String(payload[0].payload.m))}>
                        <div>Actual <span className="num">{money(payload[0].payload.actual)}</span></div>
                        <div className="text-muted">Budget <span className="num">{money(payload[0].payload.budget)}</span></div>
                      </TipCard>) : null} />
                    <Bar dataKey="budget" fill="var(--border-strong)" barSize={8} isAnimationActive={false} />
                    <Bar dataKey="actual" fill="var(--s1)" barSize={8} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>
        </Card>
      </div>

      <Card className="mt-3" title="Headcount (FTE at month end)" subtitle="Closed months show actual; open months show budget in grey · hover a cell for both" bodyClass="p-0">
        {!o.headcount.available ? <p className="px-3 py-3 text-[12.5px] text-muted">This dataset has no Headcount rows. Add rows with category Headcount, a department and the FTE count.</p> : (
          <div className="overflow-x-auto">
            <table className="tbl dense min-w-[900px]">
              <thead><tr><th>Department</th>{o.headcount.months.map((m) => <th key={m} className="text-right">{monthLabel(m)}</th>)}<th className="text-right">vs budget</th></tr></thead>
              <tbody>
                {[...o.headcount.departments, {
                  department: "Total",
                  actual: o.headcount.months.map((_, i) => (o.headcount.departments.every((x) => x.actual[i] !== null) ? o.headcount.departments.reduce((s, x) => s + (x.actual[i] ?? 0), 0) : null)),
                  budget: o.headcount.months.map((_, i) => o.headcount.departments.reduce((s, x) => s + (x.budget[i] ?? 0), 0)),
                }].map((x) => {
                  const li = o.headcount.months.indexOf(o.last_actual);
                  const gap = x.actual[li] !== null && x.budget[li] !== null ? (x.actual[li] as number) - (x.budget[li] as number) : null;
                  return (
                    <tr key={x.department} className={x.department === "Total" ? "total" : undefined}>
                      <td className="whitespace-nowrap">{x.department}</td>
                      {o.headcount.months.map((m, i) => (
                        <td key={m} className="num text-right" title={`Actual ${x.actual[i] ?? "—"} · budget ${x.budget[i] ?? "—"}`}>
                          {x.actual[i] !== null ? fin(x.actual[i], 0) : <span className="text-faint">{x.budget[i] === null ? "—" : fin(x.budget[i], 0)}</span>}
                        </td>
                      ))}
                      <td className="num text-right">{gap === null ? "—" : `${gap > 0 ? "+" : ""}${fin(gap, 0)}`}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

// ------------------------------------------------------------------------------------------------ rolling forecast
export function ForecastTab({ ds, o }: { ds: string; o: Overview }) {
  const [method, setMethod] = useState<"run_rate" | "trend" | "attainment" | "budget">("run_rate");
  const [lookback, setLookback] = useState(3);
  const [horizon, setHorizon] = useState(12);
  const body = useMemo(() => ({ method, lookback: Math.min(lookback, o.actual_months.length), horizon }), [method, lookback, horizon, o.actual_months.length]);
  const { data: f, error, loading } = useLivePost<Forecast>(`/fpa/${ds}/forecast`, body, 150);
  return (
    <>
      <Card className="mb-3" bodyClass="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2">
        <Segmented ariaLabel="Forecast method" value={method} onChange={setMethod} options={Object.entries(METHOD_LABELS).map(([value, label]) => ({ value: value as typeof method, label }))} />
        <label className="flex items-center gap-1.5 text-[12.5px] text-fg-2">Look-back
          <select aria-label="Look-back months" value={lookback} onChange={(e) => setLookback(Number(e.target.value))} className={sel}>
            {[1, 3, 6, 12].filter((n) => n <= o.actual_months.length).map((n) => <option key={n} value={n}>{n} months</option>)}
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-[12.5px] text-fg-2">Horizon
          <select aria-label="Forecast horizon" value={horizon} onChange={(e) => setHorizon(Number(e.target.value))} className={sel}>
            {[6, 12, 18, 24].map((n) => <option key={n} value={n}>{n} months</option>)}
          </select>
        </label>
        <span className="text-[12px] text-muted">{f?.description}</span>
        {loading && <span className="text-[11px] text-muted">Recalculating…</span>}
      </Card>
      {error && <div className="mb-3"><ErrorState message={error} /></div>}
      {!f ? (!error && <Loading rows={8} />) : (
        <>
          <div className="grid gap-3 lg:grid-cols-2">
            {(["total_revenue", "operating_profit"] as const).map((k) => <ForecastChart key={k} f={f} k={k} />)}
          </div>
          <div className="mt-3 grid gap-3 2xl:grid-cols-[minmax(0,1fr)_minmax(0,0.8fr)]">
            <Card title="Full-year outlook" subtitle={`FY ${o.months[0].slice(0, 4)}: ${f.fiscal_year.closed.length} closed month(s) + ${f.fiscal_year.remaining.length} forecast · ${o.dataset.units}`} bodyClass="p-0">
              <div className="overflow-x-auto">
                <table className="tbl dense min-w-[560px]">
                  <thead><tr><th /><th className="text-right">YTD actual</th><th className="text-right">Forecast rest</th><th className="text-right">FY outlook</th><th className="text-right">FY budget</th><th className="text-right">vs budget</th></tr></thead>
                  <tbody>
                    {f.lines.map((ln) => {
                      const v = ln.outlook_vs_budget;
                      const better = (o.variance.rows.find((r) => r.key === ln.key)?.better ?? "higher") === "higher";
                      const good = v === null || Math.abs(v) < 0.5 ? null : better ? v > 0 : v < 0;
                      return (
                        <tr key={ln.key} className={clsx(ln.level === 1 && "sub", ln.level === 2 && "total")}>
                          <td className={clsx("whitespace-nowrap", ln.level === 0 && "pl-5")}>{ln.label}</td>
                          <td className="num text-right">{money(ln.ytd_actual)}</td><td className="num text-right">{money(ln.rest_of_year)}</td>
                          <td className="num text-right font-medium">{money(ln.full_year_outlook)}</td><td className="num text-right text-muted">{money(ln.full_year_budget)}</td>
                          <td className={clsx("num text-right", favTone(good))}>{money(v)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Card>
            <Card title="Which method has been most accurate?" subtitle={f.accuracy[0] ? `Each method forecast ${f.accuracy[0].months.map(monthLabel).join(", ")} using only earlier months` : "Not enough closed months to test"} bodyClass="p-0">
              {f.accuracy.length > 0 && (
                <table className="tbl dense">
                  <thead><tr><th>Method</th><th className="text-right" title="Mean absolute % error of monthly revenue">Revenue error</th><th className="text-right" title="Mean absolute % error of monthly operating expenses">Opex error</th><th className="text-right" title="Mean absolute operating profit error ÷ average revenue">Profit error</th></tr></thead>
                  <tbody>
                    {[...f.accuracy].sort((a, b) => (a.operating_profit_error_pct_revenue ?? Infinity) - (b.operating_profit_error_pct_revenue ?? Infinity)).map((x) => (
                      <tr key={x.method} className={x.method === method ? "bg-accent-soft" : undefined}>
                        <td><button className="hover:text-accent" onClick={() => setMethod(x.method as typeof method)}>{METHOD_LABELS[x.method]}</button></td>
                        <td className="num text-right">{pct(x.revenue_mape, 1)}</td><td className="num text-right">{pct(x.opex_mape, 1)}</td><td className="num text-right">{pct(x.operating_profit_error_pct_revenue, 1)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <p className="px-3 py-2 text-[11.5px] text-muted">Three months is a small test: a method that did well recently may not keep doing so. Profit error is scaled by revenue because profit can be near zero.</p>
            </Card>
          </div>
          <Card className="mt-3" title="Monthly forecast" subtitle={`${METHOD_LABELS[f.method]} · ${o.dataset.units}`} bodyClass="p-0">
            <div className="overflow-x-auto">
              <table className="tbl dense min-w-[1000px]">
                <thead><tr><th />{f.months.map((m) => <th key={m} className="text-right">{monthLabel(m)}</th>)}<th className="text-right">Total</th></tr></thead>
                <tbody>
                  {f.lines.map((ln) => (
                    <tr key={ln.key} className={clsx(ln.level === 1 && "sub", ln.level === 2 && "total")}>
                      <td className={clsx("whitespace-nowrap", ln.level === 0 && "pl-5")}>{ln.label}</td>
                      {ln.forecast.map((v, i) => <td key={i} className="num text-right">{money(v)}</td>)}
                      <td className="num text-right">{money(ln.forecast.reduce((s, v) => s + v, 0))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {f.months.some((m) => !o.months.includes(m)) && (method === "budget" || method === "attainment") && (
              <p className="px-3 py-1.5 text-[11.5px] text-muted">Months beyond the budget year reuse the same calendar month&apos;s budget, as no plan exists for them yet.</p>
            )}
          </Card>
        </>
      )}
    </>
  );
}

function ForecastChart({ f, k }: { f: Forecast; k: "total_revenue" | "operating_profit" }) {
  const mounted = useMounted();
  const all = [...f.history_months, ...f.months];
  const fc = f.lines.find((l) => l.key === k)!.forecast;
  const nh = f.history_months.length;
  const data = all.map((m, i) => ({
    m, actual: i < nh ? f.history[k][i] : null,
    forecast: i === nh - 1 ? f.history[k][i] : i >= nh ? fc[i - nh] : null,
    budget: f.budget_path[k][i],
  }));
  return (
    <Card title={k === "total_revenue" ? "Revenue" : "Operating profit"} subtitle="Monthly · actual, forecast and budget"
      actions={<span className="flex gap-3"><LegendDot line color="var(--s1)" label="Actual" /><LegendDot line color="var(--s2)" label="Forecast" /><LegendDot line color="var(--border-strong)" label="Budget" /></span>}>
      <div className="h-[220px]">
        {mounted && (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ left: 0, right: 8, top: 6, bottom: 0 }}>
              <CartesianGrid {...gridProps} vertical={false} />
              <XAxis dataKey="m" {...axisProps} tickFormatter={monthLabel} minTickGap={24} />
              <YAxis {...axisProps} width={52} tickFormatter={(x) => fin(x, 0)} />
              {k === "operating_profit" && <ReferenceLine y={0} stroke="var(--border-strong)" />}
              <Tooltip content={({ active, payload }) => active && payload?.length ? (
                <TipCard title={monthLabel(String(payload[0].payload.m))}>
                  {payload[0].payload.actual !== null && <div>Actual <span className="num">{money(payload[0].payload.actual)}</span></div>}
                  {payload[0].payload.actual === null && payload[0].payload.forecast !== null && <div>Forecast <span className="num">{money(payload[0].payload.forecast)}</span></div>}
                  <div className="text-muted">Budget <span className="num">{money(payload[0].payload.budget)}</span></div>
                </TipCard>) : null} />
              <Line dataKey="budget" stroke="var(--border-strong)" strokeDasharray="3 3" strokeWidth={1.5} dot={false} isAnimationActive={false} />
              <Line dataKey="actual" stroke="var(--s1)" strokeWidth={2} dot={false} isAnimationActive={false} connectNulls={false} />
              <Line dataKey="forecast" stroke="var(--s2)" strokeWidth={2} strokeDasharray="5 3" dot={false} isAnimationActive={false} connectNulls={false} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------ driver plan
function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="grid grid-cols-[1fr_100px] items-center gap-2 text-[12.5px]" title={hint}>
      <span className={clsx("text-fg-2", hint && "cursor-help underline decoration-line-strong decoration-dotted underline-offset-2")}>{label}</span>{children}
    </label>
  );
}

export function DriverTab({ ds, units }: { ds: string; units: string }) {
  const { data: d, error: dErr, reload } = useApi<DriverDefaults>(`/fpa/${ds}/drivers`);
  const [a, setA] = useState<DriverA | null>(null);
  const [lev, setLev] = useState<Record<"upside" | "downside", Levers> | null>(null);
  const [from, setFrom] = useState<DriverDefaults | null>(null);
  if (d !== from) { setFrom(d); setA(d ? d.assumptions : null); setLev(d ? d.scenarios : null); }
  const body = useMemo(() => (a && lev ? { assumptions: a, scenarios: lev } : null), [a, lev]);
  const { data: out, error, loading } = useLivePost<DriverOut>("/fpa/drivers", body, 250);
  const mounted = useMounted();
  if (dErr) return <ErrorState message={dErr} onRetry={reload} />;
  if (!d || !a || !lev) return <Loading rows={10} label="Deriving drivers from the actuals…" />;
  const set = <K extends keyof DriverA>(k: K, v: DriverA[K]) => setA({ ...a, [k]: v });
  const setDept = (i: number, p: Partial<DriverA["departments"][number]>) => set("departments", a.departments.map((x, j) => (j === i ? { ...x, ...p } : x)));
  const setLever = (s: "upside" | "downside", k: keyof Levers, v: number) => setLev({ ...lev, [s]: { ...lev[s], [k]: v } });
  const cust = a.revenue_mode === "customers";
  const p = out?.plan;
  const sm = p?.summary;
  const R = d.rationale;
  const scen = out ? (["downside", "base", "upside"] as const).filter((k) => out.scenarios[k]) : [];
  const leverRows: [keyof Levers, string, "x" | "pp"][] = cust
    ? [["new_customers", "New customers ×", "x"], ["churn", "Churn ×", "x"], ["arpu_growth", "ARPU growth, + pp", "pp"], ["hiring", "Hiring pace ×", "x"]]
    : [["revenue_growth", "Monthly growth, + pp", "pp"], ["hiring", "Hiring pace ×", "x"]];

  return (
    <div className="grid gap-3 xl:grid-cols-[440px_minmax(0,1fr)]">
      <div className="min-w-0 space-y-3">
        <Card title="Revenue drivers" subtitle={`Plan starts ${monthLabel(a.start_month)}, the month after the last close · hover a label for its source`}
          actions={<Button size="sm" variant="ghost" onClick={() => { setA(d.assumptions); setLev(d.scenarios); }}>Reset</Button>}>
          <div className="space-y-1.5">
            <Field label="Plan length">
              <select aria-label="Plan length" value={a.months} onChange={(e) => set("months", Number(e.target.value))} className={sel}>
                {[6, 12, 18, 24].map((n) => <option key={n} value={n}>{n} months</option>)}
              </select>
            </Field>
            {cust ? (
              <>
                <Field label="Starting customers" hint={R.start_customers}><NumInput ariaLabel="Starting customers" value={Math.round(a.start_customers)} step={10} onChange={(v) => set("start_customers", Math.max(0, v))} /></Field>
                <Field label="New customers / month" hint={R.new_customers_per_month}><NumInput ariaLabel="New customers per month" value={Math.round(a.new_customers_per_month * 10) / 10} step={1} onChange={(v) => set("new_customers_per_month", Math.max(0, v))} /></Field>
                <Field label="Monthly churn" hint={R.churn_monthly}><PctInput ariaLabel="Monthly churn" value={a.churn_monthly} step={0.1} onChange={(v) => set("churn_monthly", Math.min(0.5, Math.max(0, v)))} /></Field>
                <Field label={`Revenue / customer / month (${units})`} hint={R.arpu_monthly}><NumInput ariaLabel="ARPU" value={Math.round(a.arpu_monthly * 1000) / 1000} step={0.05} onChange={(v) => set("arpu_monthly", Math.max(0, v))} /></Field>
                <Field label="Price growth per year" hint={R.arpu_growth_annual}><PctInput ariaLabel="ARPU growth" value={a.arpu_growth_annual} step={0.5} onChange={(v) => set("arpu_growth_annual", v)} /></Field>
                <Field label="Other revenue, % of recurring" hint={R.other_revenue_pct}><PctInput ariaLabel="Other revenue" value={a.other_revenue_pct} step={0.5} onChange={(v) => set("other_revenue_pct", Math.max(0, v))} /></Field>
              </>
            ) : (
              <>
                <Notice>{R.mode}</Notice>
                <Field label={`Starting monthly revenue (${units})`} hint={R.start_revenue_monthly}><NumInput ariaLabel="Starting revenue" value={Math.round(a.start_revenue_monthly)} step={10} onChange={(v) => set("start_revenue_monthly", Math.max(0, v))} /></Field>
                <Field label="Monthly growth" hint={R.revenue_growth_monthly}><PctInput ariaLabel="Monthly growth" value={a.revenue_growth_monthly} step={0.1} onChange={(v) => set("revenue_growth_monthly", v)} /></Field>
              </>
            )}
            <Field label="Cost of revenue, % of revenue" hint={R.cogs_pct}><PctInput ariaLabel="Cost of revenue" value={a.cogs_pct} step={0.5} onChange={(v) => set("cogs_pct", Math.min(0.95, Math.max(0, v)))} /></Field>
          </div>
        </Card>

        <Card title="Headcount and spending plan" subtitle={R.headcount} bodyClass="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[400px] text-[12px]">
              <thead><tr className="text-[10.5px] text-muted"><th className="px-3 pb-1 pt-2 text-left font-medium">Department</th><th className="pb-1 pt-2 text-right font-medium">Start FTE</th><th className="pb-1 pt-2 text-right font-medium">Hires/mo</th><th className="pb-1 pt-2 text-right font-medium" title="Annual attrition">Attr.</th><th className="pb-1 pt-2 text-right font-medium" title={R.cost_per_fte}>Cost/FTE</th><th className="pb-1 pr-3 pt-2 text-right font-medium" title={R.non_personnel}>Other/mo</th></tr></thead>
              <tbody>
                {a.departments.map((x, i) => (
                  <tr key={x.name} className="border-t border-line">
                    <td className="px-3 py-1 text-fg-2">{x.name}</td>
                    <td className="w-[60px] px-[2px]"><NumInput ariaLabel={`${x.name} starting headcount`} value={x.start_headcount} step={1} onChange={(v) => setDept(i, { start_headcount: Math.max(0, v) })} /></td>
                    <td className="w-[58px] px-[2px]"><NumInput ariaLabel={`${x.name} hires per month`} value={x.hires_per_month} step={0.25} onChange={(v) => setDept(i, { hires_per_month: Math.max(0, v) })} /></td>
                    <td className="w-[54px] px-[2px]"><PctInput compact ariaLabel={`${x.name} attrition`} value={x.attrition_annual} step={1} onChange={(v) => setDept(i, { attrition_annual: Math.min(0.9, Math.max(0, v)) })} /></td>
                    <td className="w-[64px] px-[2px]"><NumInput ariaLabel={`${x.name} cost per FTE`} value={x.cost_per_fte} step={5} onChange={(v) => setDept(i, { cost_per_fte: Math.max(0, v) })} /></td>
                    <td className="w-[64px] py-[3px] pl-[2px] pr-3"><NumInput ariaLabel={`${x.name} other spending`} value={x.non_personnel_monthly} step={5} onChange={(v) => setDept(i, { non_personnel_monthly: Math.max(0, v) })} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="px-3 py-2 text-[11.5px] text-muted">Cost per FTE is annual and fully loaded, in {units}. Attrition of 12% a year is an assumption, not taken from the data.</p>
        </Card>

        <Card title="Scenario levers" subtitle="Applied to the drivers above; base uses them unchanged" bodyClass="p-0">
          <table className="w-full text-[12px]">
            <thead><tr className="text-[10.5px] text-muted"><th className="px-3 pb-1 pt-2 text-left font-medium">Lever</th><th className="pb-1 pt-2 text-right font-medium">Downside</th><th className="pb-1 pr-3 pt-2 text-right font-medium">Upside</th></tr></thead>
            <tbody>
              {leverRows.map(([k, label, kind]) => (
                <tr key={k} className="border-t border-line">
                  <td className="px-3 py-1 text-fg-2">{label}</td>
                  {(["downside", "upside"] as const).map((s) => (
                    <td key={s} className={clsx("w-[86px] py-[3px] pl-[2px]", s === "upside" && "pr-3")}>
                      {kind === "x" ? <NumInput ariaLabel={`${s} ${label}`} value={lev[s][k]} step={0.05} suffix="x" onChange={(v) => setLever(s, k, Math.max(0, v))} />
                        : <PctInput ariaLabel={`${s} ${label}`} value={lev[s][k]} step={0.5} onChange={(v) => setLever(s, k, v)} />}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>

      <div className="min-w-0 space-y-3">
        {error && <ErrorState message={error} />}
        {!p || !sm ? (!error && <Loading rows={10} />) : (
          <>
            <StatGrid className="grid-cols-2 md:grid-cols-3 2xl:grid-cols-6">
              <Stat label={`Revenue, ${p.months.length} months`} value={money(sm.revenue)} sub={`exit ARR ${money(sm.exit_arr)}`} />
              <Stat label="Gross margin" value={pct(sm.gross_margin, 1)} sub={`gross profit ${money(sm.gross_profit)}`} />
              <Stat label="Operating profit" value={money(sm.operating_profit)} tone={sm.operating_profit >= 0 ? "text-pos" : "text-neg"} sub={`margin ${pct(sm.operating_margin, 1)}`} />
              <Stat label="Operating expenses" value={money(sm.opex)} sub={`${pct(sm.opex / sm.revenue, 1)} of revenue`} />
              <Stat label="Ending headcount" value={sm.ending_headcount === null ? "—" : fin(sm.ending_headcount, 0)} sub={`revenue / FTE ${money(sm.revenue_per_fte)}`} />
              <Stat label="Ending customers" value={sm.ending_customers === null ? "n/a" : fin(sm.ending_customers, 0)} sub={cust ? `from ${fin(a.start_customers, 0)}` : "growth mode"} />
            </StatGrid>

            <Card title="Scenarios" subtitle={`${units} · ${loading ? "recalculating…" : "change a lever to compare"}`} bodyClass="p-0"
              actions={<span className="flex gap-3">{scen.map((k, i) => <LegendDot key={k} line color={SERIES[[2, 0, 1][i]]} label={k[0].toUpperCase() + k.slice(1)} />)}</span>}>
              <div className="grid gap-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                <table className="tbl dense self-start">
                  <thead><tr><th />{scen.map((k) => <th key={k} className="text-right capitalize">{k}</th>)}</tr></thead>
                  <tbody>
                    {([["revenue", "Revenue"], ["gross_profit", "Gross profit"], ["opex", "Operating expenses"], ["operating_profit", "Operating profit"]] as const).map(([k, l]) => (
                      <tr key={k} className={k === "operating_profit" ? "total" : undefined}><td>{l}</td>{scen.map((s) => <td key={s} className="num text-right">{money(out!.scenarios[s].summary[k])}</td>)}</tr>
                    ))}
                    <tr><td>Operating margin</td>{scen.map((s) => <td key={s} className="num text-right">{pct(out!.scenarios[s].summary.operating_margin, 1)}</td>)}</tr>
                    <tr><td>Exit ARR</td>{scen.map((s) => <td key={s} className="num text-right">{money(out!.scenarios[s].summary.exit_arr)}</td>)}</tr>
                    {cust && <tr><td>Ending customers</td>{scen.map((s) => <td key={s} className="num text-right">{fin(out!.scenarios[s].summary.ending_customers, 0)}</td>)}</tr>}
                    <tr><td>Ending headcount</td>{scen.map((s) => <td key={s} className="num text-right">{fin(out!.scenarios[s].summary.ending_headcount, 0)}</td>)}</tr>
                  </tbody>
                </table>
                <div className="h-[230px] px-2 py-2">
                  {mounted && (
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={p.months.map((m, i) => ({ m, ...Object.fromEntries(scen.map((s) => [s, out!.scenarios[s].operating_profit[i]])) }))} margin={{ left: 0, right: 8, top: 6, bottom: 0 }}>
                        <CartesianGrid {...gridProps} vertical={false} />
                        <XAxis dataKey="m" {...axisProps} tickFormatter={monthLabel} minTickGap={24} />
                        <YAxis {...axisProps} width={48} tickFormatter={(x) => fin(x, 0)} />
                        <ReferenceLine y={0} stroke="var(--border-strong)" />
                        <Tooltip content={({ active, payload }) => active && payload?.length ? (
                          <TipCard title={`Operating profit, ${monthLabel(String(payload[0].payload.m))}`}>
                            {scen.map((s) => <div key={s} className="capitalize">{s} <span className="num">{money(payload[0].payload[s])}</span></div>)}
                          </TipCard>) : null} />
                        {scen.map((s, i) => <Line key={s} dataKey={s} stroke={SERIES[[2, 0, 1][i]]} strokeWidth={2} dot={false} isAnimationActive={false} />)}
                      </LineChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </div>
              <p className="border-t border-line px-3 py-1.5 text-[11.5px] text-muted">Monthly operating profit by scenario. Scenarios change the levers only; every other driver is shared.</p>
            </Card>

            <Card title="Monthly plan (base case)" subtitle={units} bodyClass="p-0">
              <div className="overflow-x-auto">
                <table className="tbl dense min-w-[980px]">
                  <thead><tr><th />{p.months.map((m) => <th key={m} className="text-right">{monthLabel(m)}</th>)}<th className="text-right">Total</th></tr></thead>
                  <tbody>
                    {cust && <PlanRow label="Customers (end)" vals={p.customers as number[]} end />}
                    <PlanRow label="Revenue" vals={p.revenue} cls="sub" />
                    <PlanRow label="− Cost of revenue" vals={p.cogs.map((x) => -x)} />
                    <PlanRow label="Gross profit" vals={p.gross_profit} cls="sub" />
                    {p.departments.map((x) => <PlanRow key={x.name} label={`− ${x.name}`} vals={x.total.map((v) => -v)} />)}
                    <PlanRow label="Operating profit" vals={p.operating_profit} cls="total" />
                    {p.headcount && <PlanRow label="Headcount (end)" vals={p.headcount} end cls="sep" />}
                  </tbody>
                </table>
              </div>
              <div className="px-3 py-2">
                <Formula label="Formulas">
                  Customers<sub>t</sub> = customers<sub>t−1</sub> × (1 − churn) + new. Recurring revenue = average customers × revenue per customer, which grows at the annual price rate.
                  Headcount<sub>t</sub> = headcount<sub>t−1</sub> × (1 − attrition ÷ 12) + hires; personnel cost = average headcount × cost per FTE ÷ 12.
                  Operating profit = revenue × (1 − cost of revenue %) − personnel − other spending.
                </Formula>
              </div>
            </Card>
          </>
        )}
      </div>
    </div>
  );
}

function PlanRow({ label, vals, cls, end }: { label: string; vals: number[]; cls?: string; end?: boolean }) {
  return (
    <tr className={cls}>
      <td className="whitespace-nowrap">{label}</td>
      {vals.map((v, i) => <td key={i} className="num text-right">{money(v)}</td>)}
      <td className="num text-right">{end ? money(vals[vals.length - 1]) : money(vals.reduce((s, v) => s + v, 0))}</td>
    </tr>
  );
}

// ------------------------------------------------------------------------------------------------ data & uploads
export function DataTab({ sets, current, onPick, onChanged }: { sets: Dataset[]; current: string; onPick: (id: string) => void; onChanged: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [units, setUnits] = useState("$000");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "err"; text: string; warnings?: string[] } | null>(null);
  const upload = async () => {
    if (!file) return;
    setBusy(true); setMsg(null);
    try {
      const res = await api.post<Dataset & { warnings: string[] }>("/fpa/datasets", { name: name || file.name.replace(/\.[^.]+$/, ""), units, filename: file.name, content_b64: await toBase64(file) });
      setMsg({ tone: "ok", text: `Uploaded ${res.name}: ${res.rows.toLocaleString()} rows.`, warnings: res.warnings });
      onChanged(); onPick(res.id); setFile(null); setName("");
    } catch (e) {
      setMsg({ tone: "err", text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };
  const remove = async (d: Dataset) => {
    if (!window.confirm(`Delete the dataset "${d.name}"? This cannot be undone.`)) return;
    try { await api.del(`/fpa/datasets/${d.id}`); if (current === d.id) onPick("demo"); onChanged(); } catch (e) { setMsg({ tone: "err", text: (e as Error).message }); }
  };
  return (
    <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="min-w-0 space-y-3">
        <Card title="Datasets" subtitle="The demo company is built in; uploads are saved in the database" bodyClass="p-0">
          <table className="tbl dense">
            <thead><tr><th>Name</th><th>Source</th><th className="text-right">Rows</th><th>Units</th><th /></tr></thead>
            <tbody>
              {sets.map((d) => (
                <tr key={d.id} className={d.id === current ? "bg-accent-soft" : undefined}>
                  <td className="font-medium">{d.name}</td>
                  <td className="text-[12px] text-muted">{d.is_demo ? "Fictional demo data" : `${d.filename} · ${d.created_at?.slice(0, 10)}`}</td>
                  <td className="num text-right">{d.rows.toLocaleString()}</td><td>{d.units}</td>
                  <td className="whitespace-nowrap text-right">
                    <Button size="sm" variant="ghost" disabled={d.id === current} onClick={() => onPick(d.id)}>{d.id === current ? "Current" : "Open"}</Button>
                    {!d.is_demo && <button aria-label={`Delete ${d.name}`} onClick={() => remove(d)} className="ml-1 align-middle text-faint transition-colors hover:text-neg"><Trash2 size={13} /></button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        <Card title="Upload budget and actuals" subtitle="CSV or Excel (.xlsx), up to 5 MB and 50,000 rows">
          <div className="space-y-2 text-[12.5px]">
            <input aria-label="File" type="file" accept=".csv,.xlsx,.xlsm" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setMsg(null); }}
              className="block w-full text-[12.5px] text-fg-2 file:mr-3 file:h-[28px] file:rounded-[4px] file:border file:border-line file:bg-panel-2 file:px-2.5 file:text-[12.5px] file:text-fg-2 hover:file:border-line-strong" />
            <div className="flex flex-wrap items-center gap-2">
              <input aria-label="Dataset name" placeholder="Dataset name (optional)" value={name} onChange={(e) => setName(e.target.value)}
                className="h-[28px] min-w-0 flex-1 rounded-[4px] border border-line bg-panel-2 px-2 text-[12.5px] outline-none transition-colors focus:border-accent focus:ring-2 focus:ring-accent/20" />
              <select aria-label="Units" value={units} onChange={(e) => setUnits(e.target.value)} className={sel}>
                {["$", "$000", "$m"].map((u) => <option key={u} value={u}>{u}</option>)}
              </select>
              <Button size="sm" disabled={!file || busy} onClick={upload}><Upload size={13} /> {busy ? "Uploading…" : "Upload"}</Button>
            </div>
            {msg && (msg.tone === "err" ? <Notice tone="warn"><span className="font-medium">Not uploaded.</span> {msg.text}</Notice> : (
              <Notice>{msg.text}{msg.warnings && msg.warnings.length > 0 && <ul className="mt-1 list-disc pl-4">{msg.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}</Notice>
            ))}
          </div>
        </Card>
      </div>
      <Card title="File format" subtitle="One row per month, scenario and line" actions={<a href="/api/fpa/template.csv" download className="text-[12.5px] font-medium text-accent hover:underline">Download template</a>} bodyClass="p-0">
        <table className="tbl dense">
          <thead><tr><th>Column</th><th>What it holds</th></tr></thead>
          <tbody>
            <tr><td className="num">month</td><td>YYYY-MM (dates such as 2026-01-31 or &quot;Jan 2026&quot; also work)</td></tr>
            <tr><td className="num">scenario</td><td>Budget or Actual (Plan and Actuals are accepted)</td></tr>
            <tr><td className="num">category</td><td>Revenue, COGS, Opex, Headcount or KPI</td></tr>
            <tr><td className="num">department</td><td>Required for Opex and Headcount rows; blank for Revenue and COGS</td></tr>
            <tr><td className="num">line_item</td><td>e.g. Subscription, Hosting, Personnel. For KPIs use Customers, New customers, Churned customers</td></tr>
            <tr><td className="num">amount</td><td>A number; costs positive (all-negative costs are flipped); (123) is read as −123; headcount in FTEs</td></tr>
          </tbody>
        </table>
        <ul className="list-disc space-y-1 px-3 py-2 pl-7 text-[12px] text-muted">
          <li>The budget defines the fiscal year; a month counts as closed once it has Actual revenue or cost rows.</li>
          <li>Personnel lines are recognized by name (personnel, salaries, wages, payroll, compensation, benefits) to compute cost per FTE.</li>
          <li>The driver plan uses customers × revenue per customer when Customers KPIs and a subscription or recurring revenue line exist; otherwise it plans from revenue growth.</li>
          <li>Rows that cannot be read are reported by row number and nothing is saved.</li>
        </ul>
      </Card>
    </div>
  );
}
