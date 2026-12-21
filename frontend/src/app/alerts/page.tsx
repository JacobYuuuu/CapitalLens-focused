"use client";
/** Alerts: create, pause, edit and delete price and valuation alerts, and see what fired. */
import clsx from "clsx";
import { Pause, Play, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { CompanyLogo } from "@/components/CompanyLogo";
import { useWorkspace } from "@/components/Workspace";
import { Badge, Button, Card, DataTable, ErrorState, Loading, Notice, NumInput, PageHeader, PctInput } from "@/components/ui";
import { type AlertKind, type AlertRow, type AlertsOut, fmtAlertValue, notifyAlertsChanged, utc } from "@/lib/alerts";
import { api } from "@/lib/api";
import { usd } from "@/lib/format";
import { useApi } from "@/lib/hooks";

const STATUS: Record<AlertRow["status"], { tone: "neutral" | "accent" | "warn" | "neg"; label: string }> = {
  triggered: { tone: "accent", label: "Condition met" }, watching: { tone: "neutral", label: "Watching" },
  paused: { tone: "neutral", label: "Paused" }, unavailable: { tone: "warn", label: "Unavailable" },
};
const when = (iso: string) => utc(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const inputCls = "h-[30px] rounded-[4px] border border-line bg-panel-2 px-2 text-[12.5px] outline-none transition-colors focus:border-accent focus:ring-2 focus:ring-accent/20";

export default function AlertsPage() {
  const { refreshMs } = useWorkspace();
  const { data, error, reload } = useApi<AlertsOut>("/alerts", { refreshMs: refreshMs ?? 5 * 60_000 });
  const [msg, setMsg] = useState<string | null>(null);
  const kinds = data?.kinds ?? [];
  const unit = (k: string) => kinds.find((x) => x.key === k)?.unit ?? "usd";

  const act = async (f: () => Promise<unknown>) => { setMsg(null); try { await f(); reload(); notifyAlertsChanged(); } catch (e) { setMsg((e as Error).message); } };

  return (
    <>
      <PageHeader title="Alerts" description="Price, daily-move, P/E and DCF-upside alerts. They are checked on the server each time the app refreshes quotes (every 2 minutes while the market is open, otherwise every 5 minutes) and when this page loads. An alert fires once when its condition becomes true and again only after the condition has cleared. Nothing is emailed." />
      {error ? <ErrorState message={error} onRetry={reload} /> : !data ? <Loading rows={6} label="Checking alerts…" /> : (
        <div className="space-y-3">
          <NewAlert kinds={kinds} onCreated={() => { reload(); notifyAlertsChanged(); }} />
          {msg && <Notice tone="warn">{msg}</Notice>}

          <Card title="Your alerts" subtitle={`Last checked ${when(data.checked_at)}`} bodyClass="p-0">
            {data.alerts.length === 0 ? <p className="px-3 py-4 text-[12.5px] text-muted">No alerts yet.</p> : (
              <DataTable dense rows={data.alerts} rowKey={(a) => String(a.id)} ariaLabel="Alerts" initialSort={{ key: "ticker", dir: 1 }}
                rowClass={(a) => (a.active ? undefined : "opacity-60")}
                columns={[
                  { key: "ticker", label: "Company", sort: (a) => a.ticker, render: (a) => <span className="flex items-center gap-1.5"><CompanyLogo ticker={a.ticker} size={16} /><span className="num font-medium">{a.ticker}</span>{a.is_demo && <Badge tone="warn">Demo</Badge>}</span> },
                  { key: "cond", label: "Condition", sort: (a) => a.description, render: (a) => (
                    <div>
                      <ThresholdEdit row={a} unit={unit(a.kind)} onSave={(v) => act(() => api.patch(`/alerts/${a.id}`, { threshold: v }))} />
                      {(a.dcf_basis || a.note) && <div className="text-[11px] text-muted">{[a.dcf_basis && `vs ${a.dcf_basis}`, a.note].filter(Boolean).join(" · ")}</div>}
                    </div>
                  ) },
                  { key: "value", label: "Now", align: "right", sort: (a) => a.value, render: (a) => <span className="num">{fmtAlertValue(unit(a.kind), a.value, unit(a.kind) === "pct")}</span>,
                    title: "Current value of the watched metric" },
                  { key: "dist", label: "To trigger", align: "right", sort: (a) => a.distance, title: "How far the metric still has to move: % of the current value for prices and P/E, percentage points for % metrics",
                    render: (a) => <span className="num text-fg-2">{a.distance === null ? "—" : a.distance === 0 ? "met" : unit(a.kind) === "pct" ? `${(a.distance * 100).toFixed(1)} pts` : `${(a.distance * 100).toFixed(1)}%`}</span> },
                  { key: "price", label: "Price", align: "right", sort: (a) => a.price, render: (a) => <span className="num text-fg-2">{usd(a.price)}</span> },
                  { key: "status", label: "Status", sort: (a) => a.status, render: (a) => <span title={a.reason ?? undefined}><Badge tone={STATUS[a.status].tone}>{STATUS[a.status].label}</Badge></span> },
                  { key: "last", label: "Last fired", sort: (a) => a.last_triggered_at ?? "", render: (a) => <span className="text-[11.5px] text-muted">{a.last_triggered_at ? when(a.last_triggered_at) : "never"}</span> },
                  { key: "act", label: <span className="sr-only">Actions</span>, align: "right", render: (a) => (
                    <span className="inline-flex gap-0.5">
                      <button aria-label={a.active ? `Pause ${a.description}` : `Resume ${a.description}`} title={a.active ? "Pause" : "Resume"} onClick={() => act(() => api.patch(`/alerts/${a.id}`, { active: !a.active }))}
                        className="rounded p-1 text-faint transition-colors hover:text-fg">{a.active ? <Pause size={13} /> : <Play size={13} />}</button>
                      <button aria-label={`Delete ${a.description}`} title="Delete" onClick={() => { if (window.confirm(`Delete the ${a.ticker} alert "${a.description}" and its history?`)) act(() => api.del(`/alerts/${a.id}`)); }}
                        className="rounded p-1 text-faint transition-colors hover:text-neg"><Trash2 size={13} /></button>
                    </span>
                  ) },
                ]} />
            )}
            {data.alerts.some((a) => a.status === "unavailable") && (
              <p className="border-t border-line px-3 py-2 text-[11.5px] text-muted">Unavailable: {data.alerts.filter((a) => a.status === "unavailable").map((a) => `${a.ticker} ${a.description.toLowerCase()} (${a.reason})`).join("; ")}</p>
            )}
          </Card>

          <Card title="Fired" subtitle="Most recent first · the value and data time that caused each one" bodyClass="p-0">
            {data.events.length === 0 ? <p className="px-3 py-4 text-[12.5px] text-muted">Nothing has fired yet.</p> : (
              <table className="tbl dense">
                <thead><tr><th className="w-[150px] text-left">When</th><th className="text-left">Alert</th><th className="w-[170px] text-left">Data as of</th></tr></thead>
                <tbody>
                  {data.events.map((e) => (
                    <tr key={e.id}>
                      <td className="text-muted">{when(e.triggered_at)}</td>
                      <td>{e.message}</td>
                      <td className="num text-muted">{e.data_as_of ? e.data_as_of.slice(0, 16).replace("T", " ") : "—"}{e.is_demo && <span className="text-warn-fg"> · demo</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

function ThresholdEdit({ row, unit, onSave }: { row: AlertRow; unit: AlertKind["unit"]; onSave: (v: number) => void }) {
  const [editing, setEditing] = useState<number | null>(null);
  if (editing === null) return <button className="text-left hover:text-accent" title="Change the level" onClick={() => setEditing(row.threshold)}>{row.description}</button>;
  return (
    <span className="inline-flex items-center gap-1">
      {unit === "pct" ? <PctInput value={editing} onChange={setEditing} ariaLabel="New level" className="w-[80px]" /> : <NumInput value={editing} onChange={setEditing} ariaLabel="New level" suffix={unit === "x" ? "x" : undefined} className="w-[96px]" />}
      <Button size="sm" onClick={() => { onSave(editing); setEditing(null); }}>Save</Button>
      <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
    </span>
  );
}

function NewAlert({ kinds, onCreated }: { kinds: AlertKind[]; onCreated: () => void }) {
  const { ticker: active } = useWorkspace();
  const [ticker, setTicker] = useState(active);
  const [kind, setKind] = useState("price_below");
  const [level, setLevel] = useState<number | null>(null);
  const [modelId, setModelId] = useState<string>("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const k = kinds.find((x) => x.key === kind);
  const t = ticker.trim().toUpperCase();
  const { data: q } = useApi<{ price: number; change_pct: number | null; is_demo: boolean }>(t ? `/quote/${t}` : null);
  const { data: models } = useApi<{ id: number; name: string; version: number; headline: { value_per_share?: number } | null }[]>(k?.valuation && t ? `/models?kind=dcf&ticker=${t}` : null);
  // A sensible starting level for the chosen alert type, until the user types one.
  const suggested = !k ? 0 : k.unit === "usd" ? (q ? Math.round(q.price * (kind === "price_above" ? 1.1 : 0.9) * 100) / 100 : 0)
    : kind === "move_abs" ? 0.03 : kind === "upside_above" ? 0.2 : kind === "upside_below" ? -0.1 : kind === "pe_below" ? 15 : 30;
  const value = level ?? suggested;

  const submit = async () => {
    setBusy(true); setErr(null);
    try {
      await api.post("/alerts", { ticker: t, kind, threshold: value, model_id: k?.valuation && modelId ? Number(modelId) : null, note });
      setLevel(null); setNote(""); onCreated();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <Card title="New alert">
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-[11.5px] text-muted">Ticker
          <input aria-label="Alert ticker" value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} className={clsx(inputCls, "num w-[90px] uppercase")} />
        </label>
        <label className="flex flex-col gap-1 text-[11.5px] text-muted">When
          <select aria-label="Alert type" value={kind} onChange={(e) => { setKind(e.target.value); setLevel(null); }} className={clsx(inputCls, "w-[190px]")}>
            {kinds.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11.5px] text-muted">{k?.unit === "usd" ? "Price ($)" : k?.unit === "x" ? "P/E" : "Level"}
          {k?.unit === "pct" ? <PctInput value={value} onChange={setLevel} ariaLabel="Alert level" className="w-[96px]" />
            : <NumInput value={value} onChange={setLevel} ariaLabel="Alert level" suffix={k?.unit === "x" ? "x" : undefined} className="w-[110px]" />}
        </label>
        {k?.valuation && (
          <label className="flex flex-col gap-1 text-[11.5px] text-muted">DCF value from
            <select aria-label="DCF basis" value={modelId} onChange={(e) => setModelId(e.target.value)} className={clsx(inputCls, "w-[220px]")}>
              <option value="">Default DCF model (recomputed each check)</option>
              {(models ?? []).map((m) => <option key={m.id} value={m.id}>{m.name} v{m.version}{m.headline?.value_per_share ? ` · ${usd(m.headline.value_per_share)}` : ""}</option>)}
            </select>
          </label>
        )}
        <label className="flex min-w-[160px] flex-1 flex-col gap-1 text-[11.5px] text-muted">Note (optional)
          <input aria-label="Alert note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. add to position" className={inputCls} />
        </label>
        <Button onClick={submit} disabled={busy || !t || !k}><Plus size={13} /> Add alert</Button>
      </div>
      <p className="mt-2 text-[11.5px] text-muted">
        {k?.help}{q && <> · <span className="num">{t}</span> now <span className="num">{usd(q.price)}</span>{q.is_demo && <span className="text-warn-fg"> (demo data)</span>}</>}
        {k?.valuation && <> · Saved DCF models come from the DCF page&apos;s <span className="font-medium">Saved models</span> menu.</>}
      </p>
      {err && <div className="mt-2"><Notice tone="warn">{err}</Notice></div>}
    </Card>
  );
}
