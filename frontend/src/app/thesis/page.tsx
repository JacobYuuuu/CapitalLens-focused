"use client";
import clsx from "clsx";
import { Download, FileText, History, Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Markdown } from "@/components/Markdown";
import { useWorkspace } from "@/components/Workspace";
import { Badge, Button, Card, ErrorState, fieldCls, Loading, Notice, PageHeader } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { pct, signedPct, tone, usd } from "@/lib/format";
import { useApi, useLocalStorage } from "@/lib/hooks";
import { RATING_LABEL, weighted, type CompsSnapshot, type DcfSnapshot, type Rating, type Revision, type ThesisContent, type ThesisDetail, type ThesisSummary } from "@/lib/thesis";

export default function ThesisPage() {
  const { ticker } = useWorkspace();
  const { data: list, error, reload } = useApi<ThesisSummary[]>("/theses");
  const [selected, setSelected] = useLocalStorage<number | null>("cl.thesis.selected", null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const current = list?.find((t) => t.id === selected) ?? list?.[0] ?? null;

  const create = async () => {
    setBusy(true); setErr(null);
    try {
      const d = await api.post<ThesisDetail>("/theses", { ticker, title: `${ticker} investment thesis` });
      reload(); setSelected(d.id);
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-3">
      <PageHeader title="Thesis builder" description="Structured equity research notes with scenarios, price targets, imported DCF and comparables results, and a saved history of every revision." />
      {error && <ErrorState message={error} onRetry={reload} />}
      {err && <Notice tone="warn">{err}</Notice>}
      <div className="grid gap-3 xl:grid-cols-[240px_minmax(0,1fr)]">
        <Card title="Theses" className="xl:self-start" actions={<Button size="sm" variant="outline" onClick={create} disabled={busy}><Plus size={12} />New · {ticker}</Button>} bodyClass="p-0">
          {!list ? <div className="p-3"><Loading rows={3} /></div> : list.length === 0 ? (
            <p className="p-3 text-[12px] text-muted">No theses yet. Create one for the active company.</p>
          ) : (
            <ul className="max-h-[70vh] overflow-y-auto">
              {list.map((t) => (
                <li key={t.id}>
                  <button onClick={() => setSelected(t.id)} className={clsx("block w-full border-b border-line px-3 py-2 text-left transition-colors last:border-0",
                    current?.id === t.id ? "bg-accent-soft/70" : "hover:bg-row-hover")}>
                    <div className="flex items-center gap-1.5"><span className="num text-[12px] font-semibold">{t.ticker}</span>
                      <span className={clsx("rounded px-1 text-[10.5px] font-medium", t.rating === "buy" ? "bg-pos/10 text-pos" : t.rating === "sell" ? "bg-neg/10 text-neg" : "bg-panel-2 text-muted")}>{RATING_LABEL[t.rating]}</span>
                      {t.is_demo && <span className="text-[10px] text-warn">demo</span>}</div>
                    <div className="truncate text-[12px] text-fg-2">{t.title}</div>
                    <div className="num text-[10.5px] text-muted">v{t.version} · {t.updated_at.slice(0, 10)}{t.weighted_target !== null && ` · target ${usd(t.weighted_target)}`}</div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <div className="min-w-0">
          {current ? <Editor key={current.id} id={current.id} onChanged={reload} onDeleted={() => { setSelected(null); reload(); }} />
            : list && <Card bodyClass="p-6 text-center text-[13px] text-muted"><FileText className="mx-auto mb-2 text-faint" size={22} />Create a thesis for {ticker} to start.</Card>}
        </div>
      </div>
    </div>
  );
}

function Editor({ id, onChanged, onDeleted }: { id: number; onChanged: () => void; onDeleted: () => void }) {
  const { data: d, error, reload } = useApi<ThesisDetail>(`/theses/${id}`);
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!d) return <Loading rows={10} />;
  return <EditorBody key={`${d.id}-${d.version}`} d={d} onSaved={() => { reload(); onChanged(); }} onDeleted={onDeleted} />;
}

function EditorBody({ d, onSaved, onDeleted }: { d: ThesisDetail; onSaved: () => void; onDeleted: () => void }) {
  const [title, setTitle] = useState(d.title);
  const [c, setC] = useState<ThesisContent>(d.content);
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<{ tone: "info" | "warn"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [view, setView] = useState<Revision | null>(null);
  const dirty = title !== d.title || JSON.stringify(c) !== JSON.stringify(d.content);
  const w = weighted(c.scenarios);
  const price = d.current_price;

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const setSection = (k: string, v: string) => setC({ ...c, sections: { ...c.sections, [k]: v } });
  const setScen = (i: number, patch: Partial<ThesisContent["scenarios"][number]>) => setC({ ...c, scenarios: c.scenarios.map((s, j) => (j === i ? { ...s, ...patch } : s)) });

  const run = async (label: string, f: () => Promise<void>) => {
    setBusy(label); setMsg(null);
    try { await f(); } catch (e) { setMsg({ tone: "warn", text: (e as ApiError).message }); } finally { setBusy(null); }
  };
  const save = () => run("save", async () => {
    const r = await api.put<ThesisDetail>(`/theses/${d.id}`, { title, content: c, note });
    setMsg({ tone: "info", text: r.changed ? `Saved as version ${r.version}.` : "No changes to save." });
    setNote("");
    onSaved();
  });
  const importDcf = () => run("dcf", async () => {
    const raw = sessionStorage.getItem(`cl.dcf.${d.ticker}`);
    const snap = await api.post<DcfSnapshot>("/thesis-tools/import", { ticker: d.ticker, kind: "dcf", model: raw ? JSON.parse(raw) : null });
    setC((x) => ({ ...x, imports: { ...x.imports, dcf: snap } }));
    setMsg({ tone: "info", text: `Imported the ${snap.origin}. Save to keep it in the thesis history.` });
  });
  const importComps = () => run("comps", async () => {
    const raw = sessionStorage.getItem(`cl.comps.${d.ticker}`);
    const snap = await api.post<CompsSnapshot>("/thesis-tools/import", { ticker: d.ticker, kind: "comps", peers: raw ? JSON.parse(raw) : null });
    setC((x) => ({ ...x, imports: { ...x.imports, comps: snap } }));
    setMsg({ tone: "info", text: `Imported comparables against ${snap.peers.join(", ")}. Save to keep it.` });
  });
  const insertSummary = () => run("summary", async () => {
    const s = await api.get<{ text: string }>(`/thesis-tools/summary/${d.ticker}`);
    setC((x) => ({ ...x, sections: { ...x.sections, financials: (x.sections.financials ? x.sections.financials.trimEnd() + "\n\n" : "") + s.text } }));
  });
  const fillFromDcf = () => {
    const snap = c.imports.dcf;
    if (!snap) return;
    const by = Object.fromEntries(snap.scenarios.map((s) => [s.name.toLowerCase(), s]));
    setC({ ...c, scenarios: c.scenarios.map((s) => { const m = by[s.name.toLowerCase()]; return m && m.value_per_share !== null ? { ...s, target: Math.round(m.value_per_share * 100) / 100, probability: m.probability ?? s.probability } : s; }) });
  };
  const remove = () => run("delete", async () => {
    if (!window.confirm(`Delete "${d.title}" and all ${d.history.length} revisions? This cannot be undone.`)) return;
    await api.del(`/theses/${d.id}`);
    onDeleted();
  });
  const openRevision = (v: number) => run("rev", async () => setView(await api.get<Revision>(`/theses/${d.id}/revisions/${v}`)));

  return (
    <div className="grid gap-3 2xl:grid-cols-[minmax(0,1fr)_300px]">
      <div className="min-w-0 space-y-3">
        <Card bodyClass="space-y-3 p-3.5">
          <div className="flex flex-wrap items-center gap-2">
            <input aria-label="Thesis title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200}
              className={clsx(fieldCls, "h-9 min-w-[260px] flex-1 text-[16px] font-semibold")} />
            <span className="num rounded border border-line px-1.5 py-1 text-[12px] font-semibold">{d.ticker}</span>
            {d.is_demo && <Badge tone="warn">DEMO DATA</Badge>}
          </div>
          <div className="flex flex-wrap items-end gap-4">
            <Lbl label="Rating">
              <select aria-label="Rating" value={c.rating} onChange={(e) => setC({ ...c, rating: e.target.value as Rating })} className={clsx(fieldCls, "h-7 w-32 text-[12.5px]")}>
                {(["buy", "hold", "sell", "none"] as Rating[]).map((r) => <option key={r} value={r}>{RATING_LABEL[r]}</option>)}
              </select>
            </Lbl>
            <Lbl label="Time horizon">
              <select aria-label="Time horizon" value={c.horizon_months} onChange={(e) => setC({ ...c, horizon_months: Number(e.target.value) })} className={clsx(fieldCls, "h-7 w-32 text-[12.5px]")}>
                {[3, 6, 12, 18, 24, 36, 60].map((m) => <option key={m} value={m}>{m} months</option>)}
              </select>
            </Lbl>
            <Fig label="Price" value={price !== null ? usd(price) : "—"} />
            <Fig label="Weighted target" value={w.value !== null ? usd(w.value) : "—"} sub={w.issue ?? `${c.horizon_months}-month horizon`} subTone={w.issue ? "text-warn" : undefined} />
            <Fig label="Upside" value={w.value !== null && price ? signedPct(w.value / price - 1) : "—"} tone={w.value !== null && price ? tone(w.value / price - 1) : undefined} />
            <Fig label="DCF value" value={c.imports.dcf ? usd(c.imports.dcf.value_per_share) : "not imported"} />
            <Fig label="Comps implied" value={c.imports.comps?.blended_implied_price != null ? usd(c.imports.comps.blended_implied_price) : "not imported"} />
          </div>
        </Card>

        <Card title="Scenarios and price targets" subtitle="The weighted target needs a target for every scenario and probabilities that add up to 100%"
          actions={c.imports.dcf && c.imports.dcf.scenarios.length > 0 ? <Button size="sm" variant="outline" onClick={fillFromDcf}>Fill targets from DCF cases</Button> : undefined} bodyClass="overflow-x-auto p-0">
          <table className="w-full min-w-[640px] text-[12.5px]">
            <thead><tr className="border-b border-line text-[11px] text-muted">
              <th className="w-24 py-1.5 pl-3 text-left font-medium">Scenario</th><th className="w-28 text-right font-medium">Target</th><th className="w-24 text-right font-medium">Probability</th>
              <th className="w-20 text-right font-medium">vs price</th><th className="pl-3 text-left font-medium">What has to happen</th>
            </tr></thead>
            <tbody>
              {c.scenarios.map((s, i) => (
                <tr key={i} className="border-b border-line align-top last:border-0">
                  <td className="py-1.5 pl-3 font-medium">{s.name}</td>
                  <td className="py-1 pl-2"><input aria-label={`${s.name} target`} type="number" min={0} step={0.5} value={s.target ?? ""} placeholder="—"
                    onChange={(e) => setScen(i, { target: e.target.value === "" ? null : Math.max(0, parseFloat(e.target.value)) })} className={clsx(fieldCls, "num h-7 w-full text-right")} /></td>
                  <td className="py-1 pl-2"><div className="relative"><input aria-label={`${s.name} probability`} type="number" min={0} max={100} step={5} value={Math.round(s.probability * 1000) / 10}
                    onChange={(e) => { const v = parseFloat(e.target.value); if (Number.isFinite(v)) setScen(i, { probability: Math.min(100, Math.max(0, v)) / 100 }); }} className={clsx(fieldCls, "num h-7 w-full pr-5 text-right")} />
                    <span className="pointer-events-none absolute right-1.5 top-1/2 -translate-y-1/2 text-[11px] text-faint">%</span></div></td>
                  <td className={clsx("num py-1.5 text-right", s.target !== null && price ? tone(s.target / price - 1) : "text-muted")}>{s.target !== null && price ? signedPct(s.target / price - 1) : "—"}</td>
                  <td className="py-1 pl-3 pr-3"><textarea aria-label={`${s.name} narrative`} rows={1} value={s.narrative} onChange={(e) => setScen(i, { narrative: e.target.value })}
                    className={clsx(fieldCls, "min-h-7 w-full resize-y py-1 text-[12.5px] leading-snug")} /></td>
                </tr>
              ))}
              <tr className="bg-panel-2 font-medium">
                <td className="py-1.5 pl-3">Weighted</td><td className="num pr-2 text-right">{w.value !== null ? usd(w.value) : "—"}</td>
                <td className={clsx("num pr-2 text-right", Math.abs(w.sum - 1) > 1e-6 && "text-warn")}>{pct(w.sum, 0)}</td>
                <td className={clsx("num text-right", w.value !== null && price ? tone(w.value / price - 1) : "")}>{w.value !== null && price ? signedPct(w.value / price - 1) : "—"}</td><td />
              </tr>
            </tbody>
          </table>
        </Card>

        <div className="grid gap-3 lg:grid-cols-2">
          <ImportCard title="DCF valuation" busy={busy === "dcf"} onImport={importDcf} has={!!c.imports.dcf}
            hint="Uses the model as last shown on the DCF page this session (with your edits), or the default model.">
            {c.imports.dcf && <DcfView s={c.imports.dcf} />}
          </ImportCard>
          <ImportCard title="Comparable companies" busy={busy === "comps"} onImport={importComps} has={!!c.imports.comps}
            hint="Uses the peers you selected on the Comparables page this session, or the default peer set.">
            {c.imports.comps && <CompsView s={c.imports.comps} />}
          </ImportCard>
        </div>

        <Card title="Research note" subtitle="Plain text or Markdown. Keep facts and opinions apart: cite the figure, then give your view." bodyClass="divide-y divide-line p-0">
          {d.sections_meta.map((m) => (
            <div key={m.key} className="p-3.5">
              <div className="mb-1 flex items-center justify-between gap-2">
                <label htmlFor={`sec-${m.key}`} className="text-[13px] font-semibold">{m.label}</label>
                {m.key === "financials" && <Button size="sm" variant="ghost" disabled={busy === "summary"} onClick={insertSummary}>Insert data summary</Button>}
              </div>
              <textarea id={`sec-${m.key}`} value={c.sections[m.key] ?? ""} onChange={(e) => setSection(m.key, e.target.value)} placeholder={m.prompt}
                rows={Math.min(14, Math.max(3, (c.sections[m.key] ?? "").split("\n").length + 1))}
                className={clsx(fieldCls, "w-full resize-y py-2 text-[13px] leading-relaxed placeholder:text-faint")} />
            </div>
          ))}
        </Card>

        <div className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center gap-2 border-t border-line bg-bg/95 px-1 py-2 backdrop-blur">
          <span className={clsx("text-[12px]", dirty ? "text-warn" : "text-muted")}>{dirty ? "Unsaved changes" : `Saved · version ${d.version}`}</span>
          <input aria-label="Revision note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="What changed? (revision note)"
            className={clsx(fieldCls, "h-8 min-w-[220px] flex-1 text-[12.5px]")} />
          <Button onClick={save} disabled={!dirty || busy === "save"}><Save size={13} />Save version</Button>
          <a href={`/api/theses/${d.id}/export.md`} className="inline-flex h-8 items-center gap-1.5 rounded-[5px] border border-line px-2.5 text-[12.5px] text-fg-2 transition-colors hover:border-line-strong hover:text-fg"
            title={dirty ? "Exports the last saved version" : undefined}><Download size={13} />Markdown</a>
          <Button variant="ghost" onClick={remove} disabled={busy === "delete"} className="text-neg"><Trash2 size={13} />Delete</Button>
        </div>
        {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      </div>

      <div className="space-y-3">
        <Card title="Revision history" subtitle={`${d.history.length} saved version${d.history.length === 1 ? "" : "s"}`} bodyClass="p-0">
          <ol>
            {d.history.map((h, i) => {
              const prev = d.history[i + 1];
              const ratingChanged = prev && prev.rating !== h.rating;
              const tgtChanged = prev && prev.weighted_target !== h.weighted_target;
              return (
                <li key={h.version} className="border-b border-line px-3 py-2 last:border-0">
                  <div className="flex items-center justify-between gap-2">
                    <span className="num text-[12px] font-semibold">v{h.version}<span className="ml-1.5 font-normal text-muted">{h.created_at.slice(0, 16).replace("T", " ")}</span></span>
                    <button onClick={() => openRevision(h.version)} className="inline-flex items-center gap-1 text-[11.5px] text-accent hover:underline"><History size={11} />View</button>
                  </div>
                  <div className="text-[12px] text-fg-2">{h.note || "—"}</div>
                  <div className="num mt-0.5 text-[11px] text-muted">
                    <span className={clsx(ratingChanged && "font-semibold text-fg")}>{RATING_LABEL[h.rating]}</span>
                    {" · "}<span className={clsx(tgtChanged && "font-semibold text-fg")}>target {h.weighted_target !== null ? usd(h.weighted_target) : "—"}</span>
                    {h.price_at_save !== null && <> · price then {usd(h.price_at_save)}</>}
                  </div>
                </li>
              );
            })}
          </ol>
        </Card>
        {view && (
          <Card title={`Version ${view.version}`} subtitle={`${view.created_at.slice(0, 16).replace("T", " ")} · ${view.note}`}
            actions={<div className="flex gap-1">
              <Button size="sm" variant="outline" onClick={() => { setC(view.content); setNote(`Restored version ${view.version}`); setView(null); }}><RotateCcw size={12} />Restore</Button>
              <Button size="sm" variant="ghost" onClick={() => setView(null)}>Close</Button></div>} bodyClass="max-h-[60vh] space-y-2 overflow-y-auto p-3 text-[12.5px]">
            <div className="num text-[12px]">{RATING_LABEL[view.content.rating]} · target {view.weighted.value !== null ? usd(view.weighted.value) : "—"} · {view.content.horizon_months} months</div>
            {d.sections_meta.filter((m) => view.content.sections[m.key]?.trim()).map((m) => (
              <div key={m.key}><div className="t-label mb-0.5">{m.label}</div><div className="text-fg-2"><Markdown text={view.content.sections[m.key]} /></div></div>
            ))}
            <p className="text-[11px] text-muted">Restore loads this version into the editor; saving then creates a new version.</p>
          </Card>
        )}
      </div>
    </div>
  );
}

function Lbl({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="block"><span className="t-label mb-1 block">{label}</span>{children}</label>;
}

function Fig({ label, value, sub, tone: t, subTone }: { label: string; value: string; sub?: string; tone?: string; subTone?: string }) {
  return (
    <div className="min-w-[96px]">
      <div className="t-label">{label}</div>
      <div className={clsx("num text-[15px] font-semibold", t)}>{value}</div>
      {sub && <div className={clsx("max-w-[220px] truncate text-[11px]", subTone ?? "text-muted")} title={sub}>{sub}</div>}
    </div>
  );
}

function ImportCard({ title, hint, busy, has, onImport, children }: { title: string; hint: string; busy: boolean; has: boolean; onImport: () => void; children: React.ReactNode }) {
  return (
    <Card title={title} actions={<Button size="sm" variant="outline" onClick={onImport} disabled={busy}>{busy ? "Importing…" : has ? "Refresh" : "Import"}</Button>} bodyClass="p-3.5">
      {has ? children : <p className="text-[12px] text-muted">Not imported yet. The import saves a dated snapshot of the result, so later revisions keep what the thesis was based on.</p>}
      <p className="mt-1.5 text-[11px] text-faint">{hint}</p>
    </Card>
  );
}

function KV({ k, v, cls }: { k: string; v: React.ReactNode; cls?: string }) {
  return <div className="flex justify-between gap-3 py-0.5 text-[12.5px]"><span className="text-muted">{k}</span><span className={clsx("num", cls)}>{v}</span></div>;
}

function DcfView({ s }: { s: DcfSnapshot }) {
  return (
    <div>
      <KV k="Value per share" v={usd(s.value_per_share)} cls="font-semibold" />
      <KV k="Price at import" v={s.current_price !== null ? usd(s.current_price) : "—"} />
      <KV k="Upside" v={signedPct(s.upside)} cls={tone(s.upside)} />
      <KV k="WACC" v={pct(s.assumptions.wacc, 2)} />
      <KV k="Terminal" v={s.assumptions.terminal_method === "perpetuity" ? `perpetuity, g = ${pct(s.assumptions.terminal_growth, 1)}` : `${s.assumptions.exit_multiple.toFixed(1)}x EBITDA`} />
      <KV k="Terminal share of EV" v={pct(s.terminal_value_share, 0)} />
      {s.scenarios.length > 0 && <KV k="Cases" v={s.scenarios.map((x) => `${x.name} ${x.value_per_share !== null ? usd(x.value_per_share) : "—"}`).join(" · ")} />}
      <p className="mt-1.5 text-[11px] text-muted">{s.origin} · imported {s.imported_at.slice(0, 16).replace("T", " ")} UTC{s.is_demo && " · demo data"}</p>
    </div>
  );
}

function CompsView({ s }: { s: CompsSnapshot }) {
  return (
    <div>
      <KV k="Blended implied price" v={s.blended_implied_price !== null ? usd(s.blended_implied_price) : "—"} cls="font-semibold" />
      <KV k="Upside" v={signedPct(s.blended_upside)} cls={tone(s.blended_upside)} />
      {s.implied.filter((r) => r.implied_price_median !== null).map((r) => <KV key={r.label} k={`${r.label} (peer median ${r.peer_median !== null ? r.peer_median.toFixed(1) + "x" : "—"})`} v={usd(r.implied_price_median)} />)}
      <p className="mt-1.5 text-[11px] text-muted">Peers {s.peers.join(", ")}{s.skipped.length > 0 && ` (skipped ${s.skipped.join(", ")})`} · imported {s.imported_at.slice(0, 16).replace("T", " ")} UTC</p>
    </div>
  );
}
