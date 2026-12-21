"use client";
import clsx from "clsx";
import { BarChart3, BookOpen, CheckCircle2, FileText, GitCompare, Scale, Send, ShieldAlert, Sigma, TrendingUp, X } from "lucide-react";
import { useState } from "react";
import { Markdown } from "@/components/Markdown";
import { TickerPicker } from "@/components/TickerPicker";
import { Button, Card, ErrorState, fieldCls, Loading, Notice, PageHeader } from "@/components/ui";
import { useWorkspace } from "@/components/Workspace";
import { api } from "@/lib/api";

interface Answer {
  task: string; mode: "llm" | "rule_based"; model: string | null; notice: string | null; content: string; llm_configured: boolean; disclaimer: string;
  grounding: { numbers_checked: number; unverified: string[]; method: string };
  sources: { id: string; label: string; provider: string; kind: string; retrieved_at: string | null; url: string | null; period: string }[];
}
const TASKS: { id: string; label: string; desc: string; icon: typeof FileText }[] = [
  { id: "report", label: "Equity research report", desc: "Structured, sourced multi-section report", icon: BookOpen },
  { id: "summary", label: "Summarize statements", desc: "Income, balance sheet and cash flow highlights", icon: FileText },
  { id: "ratios", label: "Explain ratios", desc: "What each ratio measures and says here", icon: Sigma },
  { id: "trends", label: "Historical trends", desc: "Growth, margin and return trajectories", icon: TrendingUp },
  { id: "valuation", label: "Explain valuation", desc: "DCF and comps outputs and their assumptions", icon: Scale },
  { id: "risks", label: "Business risks", desc: "Leverage, margin, cash flow and valuation screens", icon: ShieldAlert },
  { id: "compare", label: "Compare companies", desc: "Side-by-side with peers or chosen tickers", icon: GitCompare },
];

export default function AssistantPage() {
  const { ticker, meta } = useWorkspace();
  const [others, setOthers] = useState<string[]>([]);
  const [question, setQuestion] = useState("");
  const [useLlm, setUseLlm] = useState(true);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [hi, setHi] = useState<string | null>(null);

  const ask = async (task: string) => {
    setBusy(task); setErr(null); setHi(null);
    try {
      setAnswer(await api.post<Answer>("/assistant", { task, tickers: [ticker, ...others], question: task === "question" ? question : null, use_llm: meta?.llm_configured ? useLlm : false }));
    } catch (e) { setErr((e as Error).message); }
    finally { setBusy(null); }
  };
  const cite = (id: string) => { setHi(id); document.getElementById(`src-${id}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" }); };
  const taskLabel = (id: string) => TASKS.find((t) => t.id === id)?.label ?? "Question";

  return (
    <>
      <PageHeader title="AI research analyst"
        meta={<span className="text-[11.5px] text-muted">{meta?.llm_configured ? `LLM: ${meta.llm_model}` : "Rule-based analyst (no LLM key configured)"}</span>}
        description="Answers use only data retrieved for the selected companies. Figures carry [S#] source references, facts are separated from assumptions, and a grounding check flags any number that cannot be traced." />
      <div className="grid gap-3 lg:grid-cols-[280px_minmax(0,1fr)] 2xl:grid-cols-[280px_minmax(0,1fr)_320px]">
        {/* Left rail: context and tasks */}
        <div className="space-y-3">
          <Card title="Context" subtitle="Companies whose data is retrieved">
            <div className="space-y-2.5 text-[12px]">
              <div className="flex items-center justify-between"><span className="text-muted">Primary</span><span className="num font-semibold text-fg">{ticker}</span></div>
              <div>
                <div className="mb-1 flex items-center justify-between"><span className="text-muted">Compare with</span>{others.length === 0 && <span className="text-faint">default peers</span>}</div>
                {others.length > 0 && (
                  <div className="mb-1.5 flex flex-wrap gap-1">
                    {others.map((o) => (
                      <span key={o} className="num inline-flex items-center gap-1 rounded-[4px] border border-accent/40 bg-accent-soft px-1.5 py-px text-[11.5px] text-fg">
                        {o}<button aria-label={`Remove ${o}`} onClick={() => setOthers(others.filter((x) => x !== o))} className="text-muted hover:text-neg"><X size={11} /></button>
                      </span>
                    ))}
                  </div>
                )}
                {others.length < 3 && <TickerPicker compact className="w-full" placeholder="Add comparison ticker" onSelect={(t) => t !== ticker && !others.includes(t) && setOthers([...others, t])} />}
              </div>
              {meta?.llm_configured && (
                <label className="flex cursor-pointer items-center gap-2 border-t border-line pt-2.5 text-fg-2"><input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} /> Use LLM ({meta.llm_model})</label>
              )}
            </div>
          </Card>
          <Card title="Research tasks" bodyClass="p-1.5">
            <div className="space-y-px">
              {TASKS.map((t) => {
                const Icon = t.icon;
                const active = answer?.task === t.id;
                return (
                  <button key={t.id} disabled={!!busy} onClick={() => ask(t.id)}
                    className={clsx("group flex w-full items-start gap-2.5 rounded-[5px] px-2 py-1.5 text-left transition-colors disabled:opacity-50",
                      active ? "bg-panel-3" : "hover:bg-panel-2")}>
                    <Icon size={14} className={clsx("mt-0.5 shrink-0", active ? "text-accent-2" : "text-muted group-hover:text-accent")} />
                    <span className="min-w-0"><span className="block text-[12.5px] font-medium text-fg">{t.label}</span><span className="block text-[11px] leading-snug text-muted">{t.desc}</span></span>
                  </button>
                );
              })}
            </div>
            <div className="mt-1.5 border-t border-line p-1.5 pt-2.5">
              <textarea aria-label="Ask a question" value={question} onChange={(e) => setQuestion(e.target.value)} rows={3} placeholder={`Ask about ${ticker}: "Is the margin expansion sustainable?"`}
                onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && question.trim() && !busy) ask("question"); }}
                className={clsx(fieldCls, "w-full resize-none py-1.5 leading-snug")} />
              <Button size="sm" className="mt-1.5 w-full" disabled={!question.trim() || !!busy} onClick={() => ask("question")}><Send size={12} /> Ask <kbd className="ml-1 font-mono text-[10.5px] opacity-60">⌘↵</kbd></Button>
            </div>
          </Card>
        </div>

        {/* Centre: the analysis document */}
        <div className="min-w-0 space-y-3">
          {err && <ErrorState message={err} />}
          {busy ? <Card title={taskLabel(busy)}><Loading rows={12} label="Retrieving data and writing analysis…" /></Card> : !answer ? (
            <Card>
              <div className="flex flex-col items-center gap-3 py-16 text-center">
                <BarChart3 size={26} className="text-faint" />
                <div className="text-[13px] text-fg-2">Choose a research task to analyse <b className="num text-fg">{ticker}</b>.</div>
                <Button size="sm" onClick={() => ask("report")}><BookOpen size={13} /> Generate equity research report</Button>
                {!meta?.llm_configured && <p className="max-w-md text-[11.5px] text-muted">No LLM key is configured, so a deterministic analyst writes every sentence from templates and computed signals and cannot invent figures. Set <code className="font-mono">ANTHROPIC_API_KEY</code> on the backend for LLM answers grounded in the same data.</p>}
              </div>
            </Card>
          ) : (
            <Card title={<span className="flex items-center gap-2">{taskLabel(answer.task)} <span className="num font-normal text-muted">· {ticker}{others.length ? ` vs ${others.join(", ")}` : ""}</span></span>}
              subtitle={<span className="flex items-center gap-2"><span className={answer.mode === "llm" ? "text-accent" : "text-fg-2"}>{answer.mode === "llm" ? `LLM · ${answer.model}` : "Rule-based analyst"}</span><span className="text-faint">·</span><span className="truncate">{answer.disclaimer}</span></span>}>
              {answer.notice && <div className="mb-3"><Notice tone="warn">{answer.notice}</Notice></div>}
              <article className="mx-auto max-w-[860px] px-1 py-1"><Markdown text={answer.content} onCite={cite} /></article>
            </Card>
          )}
        </div>

        {/* Right rail: grounding and sources */}
        {answer && !busy && (
          <div className="space-y-3 lg:col-start-2 2xl:col-start-auto">
            <Card title="Grounding check" subtitle={answer.grounding.method}>
              {answer.grounding.unverified.length === 0 ? (
                <div className="flex items-center gap-2 text-[12.5px] text-pos"><CheckCircle2 size={15} /> All {answer.grounding.numbers_checked} numbers traced to retrieved data.</div>
              ) : (
                <div className="text-[12.5px]">
                  <div className="flex items-center gap-2 text-warn-fg"><ShieldAlert size={15} /> {answer.grounding.unverified.length} of {answer.grounding.numbers_checked} numbers not matched directly.</div>
                  <p className="mt-1 text-[11.5px] text-muted">These may be derived calculations (for example a ratio of two sourced values) or errors. Verify before use:</p>
                  <div className="mt-1.5 flex flex-wrap gap-1">{answer.grounding.unverified.map((u) => <span key={u} className="num rounded-[3px] border border-warn/30 px-1 text-[11px] text-warn-fg">{u}</span>)}</div>
                </div>
              )}
            </Card>
            <Card title="Sources" subtitle="Click a citation in the text to highlight it" bodyClass="p-1.5">
              <ul className="space-y-px">
                {answer.sources.map((s) => (
                  <li key={s.id} id={`src-${s.id}`} className={clsx("rounded-[4px] px-2 py-1.5 text-[11.5px] leading-snug transition-colors", hi === s.id ? "bg-accent-soft" : "hover:bg-panel-2")}>
                    <div className="flex gap-2">
                      <span className="num shrink-0 font-semibold text-accent">S{s.id.replace(/^S/, "")}</span>
                      <div className="min-w-0">
                        <div className="text-fg">{s.label}</div>
                        <div className="text-muted">{s.provider} · {s.kind} · {s.period}{s.retrieved_at ? ` · retrieved ${s.retrieved_at.slice(0, 10)}` : ""}</div>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        )}
      </div>
    </>
  );
}
