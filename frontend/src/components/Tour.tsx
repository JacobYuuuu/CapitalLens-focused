"use client";
/** Guided tour of the dashboard: spotlights one element at a time. Starts on the first visit; "?" restarts it. */
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui";

interface Step { target?: string; title: string; body: string }
const STEPS: Step[] = [
  { title: "Welcome to CapitalLens", body: "An equity research and financial modelling workspace. This 60-second tour shows where things are. Every figure is labelled as demo, delayed or live data, with its source and date." },
  { target: "search", title: "Search any company", body: "Find a company by ticker or name (⌘K or /). It becomes the active company across research, DCF, comparables and the models." },
  { target: "nav", title: "Six workspaces", body: "Markets, equity research, quantitative analytics, corporate finance, portfolio management and reports. Press g then a letter to jump between pages; ? lists the keys." },
  { target: "data-status", title: "Know what data you see", body: "Demo mode uses fictional companies. With API keys set, fundamentals come from SEC EDGAR and prices from Tiingo, refreshed while the market is open." },
  { target: "customize", title: "Make the dashboard yours", body: "Show, hide, reorder and resize widgets. Watchlists are named lists you can switch between." },
  { target: "alerts", title: "Alerts", body: "Get told when a price, daily move, P/E or DCF upside reaches a level. Alerts are checked on the server each time quotes refresh." },
  { title: "A good place to start", body: "Open DCF valuation and change year-1 growth: every output recalculates and each row shows its formula. The glossary explains every measure. Press ? at any time for shortcuts or to replay this tour." },
];
const PAD = 6;

export function Tour({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const [i, setI] = useState(0);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const step = STEPS[i];
  const finish = onClose;

  useEffect(() => { router.push("/"); }, [router]);
  // Track the spotlighted element: it can move (scroll, resize) or appear late (just navigated to the dashboard).
  useEffect(() => {
    const measure = () => {
      const el = step.target ? document.querySelector(`[data-tour="${step.target}"]`) : null;
      const r = el?.getBoundingClientRect();
      const next = r && r.width > 0 && r.height > 0 ? r : null;  // hidden (e.g. sidebar on a phone): centre the card
      setRect((prev) => (prev && next && prev.x === next.x && prev.y === next.y && prev.width === next.width && prev.height === next.height ? prev : next));
    };
    const raf = requestAnimationFrame(measure);
    const poll = setInterval(measure, 250);
    window.addEventListener("scroll", measure, true);
    return () => { cancelAnimationFrame(raf); clearInterval(poll); window.removeEventListener("scroll", measure, true); };
  }, [step]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") finish();
      if (e.key === "ArrowRight") setI((x) => Math.min(x + 1, STEPS.length - 1));
      if (e.key === "ArrowLeft") setI((x) => Math.max(x - 1, 0));
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [finish]);

  // Place the card below the target if there is room, otherwise above; keep it on screen.
  const W = 320;
  const vw = typeof window !== "undefined" ? window.innerWidth : 1200;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const style: React.CSSProperties = rect
    ? { top: rect.bottom + 12 + 180 < vh ? rect.bottom + 12 : Math.max(12, rect.top - 12 - 180), left: Math.min(Math.max(12, rect.left), vw - W - 12), width: W }
    : { top: "50%", left: "50%", transform: "translate(-50%, -50%)", width: 380 };
  if (rect && rect.left + rect.width / 2 < 260 && rect.height > vh * 0.5) Object.assign(style, { top: Math.min(rect.top + 80, vh - 220), left: rect.right + 12 }); // tall sidebar: beside it

  return (
    <div className="fixed inset-0 z-[60]" role="dialog" aria-modal="true" aria-label={`Tour step ${i + 1} of ${STEPS.length}: ${step.title}`}>
      {rect ? (
        <div className="pointer-events-none fixed rounded-md ring-2 ring-accent transition-all duration-200"
          style={{ top: rect.top - PAD, left: rect.left - PAD, width: rect.width + PAD * 2, height: rect.height + PAD * 2, boxShadow: "0 0 0 9999px rgba(8, 12, 20, 0.55)" }} />
      ) : <div className="fixed inset-0 bg-[rgba(8,12,20,0.55)]" />}
      <div className="fade-in fixed rounded-md border border-line-strong bg-panel p-4 shadow-pop" style={style}>
        <div className="mb-1 text-[11px] text-muted">{i + 1} of {STEPS.length}</div>
        <h2 className="text-[14px] font-semibold">{step.title}</h2>
        <p className="mt-1.5 text-[12.5px] leading-relaxed text-fg-2">{step.body}</p>
        <div className="mt-3 flex items-center justify-between">
          <button onClick={finish} className="text-[12px] text-muted hover:text-fg">Skip tour</button>
          <div className="flex gap-1.5">
            {i > 0 && <Button size="sm" variant="ghost" onClick={() => setI(i - 1)}>Back</Button>}
            {i < STEPS.length - 1 ? <Button size="sm" onClick={() => setI(i + 1)} autoFocus>Next</Button> : <Button size="sm" onClick={finish} autoFocus>Done</Button>}
          </div>
        </div>
      </div>
    </div>
  );
}
