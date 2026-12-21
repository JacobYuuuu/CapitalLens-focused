"use client";
import { FileDown } from "lucide-react";
import { useState } from "react";
import { BudgetTab, DataTab, DepartmentsTab, DriverTab, ForecastTab } from "@/components/fpa/tabs";
import { Badge, ErrorState, Loading, PageHeader, Segmented } from "@/components/ui";
import { type Dataset, monthLabel, type Overview } from "@/lib/fpa";
import { useApi, useLocalStorage } from "@/lib/hooks";

type Tab = "bva" | "dept" | "fc" | "drv" | "data";
const sel = "num h-[28px] rounded-[4px] border border-line bg-panel-2 px-1.5 text-[12.5px] outline-none transition-colors focus:border-accent focus:ring-2 focus:ring-accent/20";
const linkBtn = "inline-flex h-[28px] items-center gap-1.5 rounded-[5px] border border-line bg-panel px-2.5 text-[12.5px] font-medium text-fg-2 transition-colors hover:border-line-strong hover:text-fg";

export default function FpaPage() {
  const [ds, setDs] = useLocalStorage("cl.fpa.dataset", "demo");
  const [tab, setTab] = useLocalStorage<Tab>("cl.fpa.tab", "bva");
  const [month, setMonth] = useState<string | null>(null);
  const [period, setPeriod] = useState<"month" | "quarter" | "ytd">("ytd");
  const { data: sets, reload: reloadSets } = useApi<Dataset[]>("/fpa/datasets");
  const known = !sets || sets.some((s) => s.id === ds);
  const dsId = known ? ds : "demo";
  const q = new URLSearchParams({ period, ...(month ? { month } : {}) });
  const { data: o, error, reload, loading } = useApi<Overview>(`/fpa/${dsId}/overview?${q}`);
  const pick = (id: string) => { setDs(id); setMonth(null); };

  const header = (
    <PageHeader
      title={<>FP&amp;A workspace <span className="num text-muted">·</span> {o?.dataset.name ?? "…"}</>}
      meta={o && (
        <span className="flex flex-wrap items-center gap-2 text-[11.5px] text-muted">
          {o.dataset.is_demo ? <Badge tone="warn" title={o.dataset.note}>DEMO DATA · fictional company</Badge> : <Badge>{o.dataset.note}</Badge>}
          <span>Actuals through {monthLabel(o.last_actual)} · budget {monthLabel(o.months[0])}–{monthLabel(o.months[o.months.length - 1])} · amounts in {o.dataset.units}</span>
        </span>
      )}
      description="Budget vs actual with favorable and unfavorable variances, department spending, rolling forecasts, and a driver-based plan with headcount and scenarios.">
      {loading && <span className="text-[11px] text-muted">Loading…</span>}
      <select aria-label="Dataset" value={dsId} onChange={(e) => pick(e.target.value)} className={sel}>
        {(sets ?? [{ id: "demo", name: "Lumen Ridge Software" } as Dataset]).map((s) => <option key={s.id} value={s.id}>{s.name}{s.is_demo ? " (demo)" : ""}</option>)}
      </select>
      {o && (
        <>
          <select aria-label="Month" value={o.month} onChange={(e) => setMonth(e.target.value)} className={sel}>
            {o.actual_months.filter((m) => o.months.includes(m)).map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
          </select>
          <Segmented ariaLabel="Period" value={period} onChange={setPeriod} options={[{ value: "month", label: "Month" }, { value: "quarter", label: "QTD" }, { value: "ytd", label: "YTD" }]} />
          <a className={linkBtn} href={`/api/fpa/${dsId}/report.xlsx?month=${o.month}`} download><FileDown size={13} /> Excel</a>
          <a className={linkBtn} href={`/api/fpa/${dsId}/report.pdf?month=${o.month}`} download><FileDown size={13} /> PDF</a>
        </>
      )}
    </PageHeader>
  );

  return (
    <>
      {header}
      <div className="mb-3">
        <Segmented ariaLabel="Section" size="md" value={tab} onChange={setTab} options={[
          { value: "bva", label: "Budget vs actual" }, { value: "dept", label: "Departments & headcount" }, { value: "fc", label: "Rolling forecast" },
          { value: "drv", label: "Driver plan & scenarios" }, { value: "data", label: "Data & uploads" },
        ]} />
      </div>
      {tab === "data" ? (
        <DataTab sets={sets ?? []} current={dsId} onPick={pick} onChanged={reloadSets} />
      ) : error ? (
        <ErrorState message={error} onRetry={reload} />
      ) : !o ? (
        <Loading rows={10} label="Loading the plan…" />
      ) : tab === "bva" ? (
        <BudgetTab o={o} />
      ) : tab === "dept" ? (
        <DepartmentsTab o={o} />
      ) : tab === "fc" ? (
        <ForecastTab ds={dsId} o={o} />
      ) : (
        <DriverTab ds={dsId} units={o.dataset.units} />
      )}
    </>
  );
}
