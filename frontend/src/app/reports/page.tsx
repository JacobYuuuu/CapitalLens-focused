"use client";
import clsx from "clsx";
import { FileSpreadsheet, FileText } from "lucide-react";
import { useMemo, useState, useSyncExternalStore } from "react";
import { Button, Card, ErrorState, fieldCls, Notice, PageHeader } from "@/components/ui";
import { TickerPicker } from "@/components/TickerPicker";
import { useWorkspace } from "@/components/Workspace";
import { api, type Research, type SavedPortfolio } from "@/lib/api";
import { useApi } from "@/lib/hooks";

const noopSubscribe = () => () => {};

const CONTENTS: [string, string, string][] = [
  ["Executive summary", "Price, modelled value, upside, scenario range and key takeaways", "both"],
  ["Company financial overview", "Five fiscal years of statements, margins, returns and leverage", "both"],
  ["DCF valuation", "Projections, FCF build, WACC (CAPM), terminal value, EV-to-equity bridge", "both"],
  ["Sensitivity & scenarios", "WACC × terminal growth grid; bear/base/bull with probability weights", "both"],
  ["Comparable companies", "Peer multiples, median/mean, implied share prices, football field", "both"],
  ["Charts", "Revenue, margins, price history, FCF projection, valuation range", "PDF"],
  ["Key risks & assumptions", "Rule-based risk screens and every model assumption with its rationale", "both"],
  ["Portfolio metrics", "Return, volatility, Sharpe, beta, alpha, drawdown, positions (optional)", "both"],
  ["Live formulas", "The DCF sheet recalculates in Excel when you change the blue input cells", "Excel"],
  ["Sources", "Every data source, filing reference and retrieval timestamp", "both"],
];

export default function ReportsPage() {
  const { ticker } = useWorkspace();
  const { data: research } = useApi<Research>(`/company/${ticker}`);
  const profile = research?.profile;
  const { data: portfolios } = useApi<SavedPortfolio[]>("/portfolios");
  const [peers, setPeers] = useState<string[] | null>(null);
  const [pick, setPortfolioId] = useState<number | "" | null>(null);
  const portfolioId = pick ?? portfolios?.[0]?.id ?? "";
  // DCF model saved by the DCF page for this ticker (sessionStorage), read as an external store.
  const customRaw = useSyncExternalStore(noopSubscribe, () => sessionStorage.getItem(`cl.dcf.${ticker}`), () => null);
  const custom = useMemo(() => (customRaw ? JSON.parse(customRaw) : null), [customRaw]);
  const [useCustom, setUseCustom] = useState(true);
  const [busy, setBusy] = useState<"pdf" | "xlsx" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  // Reset ticker-specific choices when the active company changes (during render, not in an effect).
  const [forTicker, setForTicker] = useState(ticker);
  if (forTicker !== ticker) { setForTicker(ticker); setPeers(null); setDone(null); }
  const peerList = peers ?? profile?.default_peers ?? [];

  const go = async (format: "pdf" | "xlsx") => {
    setBusy(format); setErr(null); setDone(null);
    try {
      await api.download("/reports", { ticker, peers: peerList, dcf: useCustom && custom ? custom : null, portfolio_id: portfolioId === "" ? null : portfolioId, format }, `CapitalLens_${ticker}.${format}`);
      setDone(format === "pdf" ? "PDF report downloaded." : "Excel workbook downloaded.");
    } catch (e) { setErr((e as Error).message); }
    finally { setBusy(null); }
  };

  const label = "mb-1.5 text-[10.5px] font-medium uppercase tracking-[0.05em] text-muted";
  return (
    <>
      <PageHeader title="Report generator" description="Export an equity research report as PDF, or a formula-driven Excel workbook. Every figure is computed from the same data and models as the app; nothing is typed in by hand." />
      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_420px]">
        <Card title="Report settings" subtitle={<>Company <span className="num text-fg-2">{ticker}</span>{profile && <> · {profile.name}</>} · change it with the search bar</>}>
          <div className="divide-y divide-line text-[12.5px]">
            <div className="pb-3">
              <div className={label}>Comparable companies</div>
              <div className="flex flex-wrap items-center gap-1.5">
                {peerList.map((p) => (
                  <span key={p} className="num inline-flex items-center gap-1 rounded-[4px] border border-accent/40 bg-accent-soft px-1.5 py-px text-[11.5px] text-fg">
                    {p}<button aria-label={`Remove ${p}`} onClick={() => setPeers(peerList.filter((x) => x !== p))} className="text-muted hover:text-neg">×</button>
                  </span>
                ))}
                {peerList.length === 0 && <span className="text-[11.5px] text-muted">No peers: the comps section will be omitted.</span>}
                {peerList.length < 8 && <TickerPicker compact className="w-44" placeholder="Add peer" onSelect={(t) => t !== ticker && !peerList.includes(t) && setPeers([...peerList, t])} />}
              </div>
            </div>
            <div className="py-3">
              <div className={label}>DCF assumptions</div>
              {custom ? (
                <label className="flex cursor-pointer items-center gap-2 text-fg-2"><input type="checkbox" checked={useCustom} onChange={(e) => setUseCustom(e.target.checked)} /> Use the DCF model as last set on the DCF page this session (your edits included)</label>
              ) : <p className="text-[11.5px] text-muted">Default assumptions derived from {ticker}&apos;s history will be used. Edit them on the DCF page to export your own case.</p>}
            </div>
            <div className="py-3">
              <div className={label}>Portfolio section</div>
              <select aria-label="Portfolio" value={portfolioId} onChange={(e) => setPortfolioId(e.target.value === "" ? "" : Number(e.target.value))} className={clsx(fieldCls, "h-7")}>
                <option value="">None</option>
                {portfolios?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="space-y-2.5 pt-3">
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => go("pdf")} disabled={!!busy}><FileText size={14} /> {busy === "pdf" ? "Generating PDF…" : "Download PDF"}</Button>
                <Button variant="outline" onClick={() => go("xlsx")} disabled={!!busy}><FileSpreadsheet size={14} /> {busy === "xlsx" ? "Generating workbook…" : "Download Excel"}</Button>
              </div>
              {done && <p className="text-[12px] text-pos">{done}</p>}
              {err && <ErrorState message={err} />}
              {profile?.is_demo && <Notice tone="warn">{ticker} is a fictional demo company. Every page of the report is watermarked as demonstration data.</Notice>}
            </div>
          </div>
        </Card>
        <Card title="What's included" bodyClass="p-0">
          <ol className="divide-y divide-line text-[12.5px]">
            {CONTENTS.map(([t, d, f], i) => (
              <li key={t} className="flex items-start gap-3 px-3 py-2">
                <span className="num w-4 shrink-0 pt-px text-[11px] text-faint">{String(i + 1).padStart(2, "0")}</span>
                <span className="min-w-0 flex-1"><span className="font-medium text-fg">{t}</span><span className="block text-[11.5px] text-muted">{d}</span></span>
                {f !== "both" && <span className="shrink-0 text-[10.5px] uppercase tracking-[0.05em] text-faint">{f} only</span>}
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </>
  );
}
