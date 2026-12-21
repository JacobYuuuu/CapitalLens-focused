"use client";
/** Header bell: checks alerts on the live-quote schedule (5 minutes when prices are not live) and shows how many
 *  have fired since the user last opened it. Checking happens on the server; nothing is emailed. */
import { Bell } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useWorkspace } from "@/components/Workspace";
import { ALERTS_CHANGED, type AlertsOut, SEEN_KEY, unseen, utc } from "@/lib/alerts";
import { useApi, useLocalStorage } from "@/lib/hooks";

const FALLBACK_MS = 5 * 60_000;

export function AlertBell() {
  const { refreshMs } = useWorkspace();
  const { data, reload } = useApi<AlertsOut>("/alerts", { refreshMs: refreshMs ?? FALLBACK_MS });
  useEffect(() => { window.addEventListener(ALERTS_CHANGED, reload); return () => window.removeEventListener(ALERTS_CHANGED, reload); }, [reload]);
  const [seen, setSeen] = useLocalStorage<string | null>(SEEN_KEY, null);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const count = data ? unseen(data.events, seen) : 0;
  const active = data?.alerts.filter((a) => a.active).length ?? 0;

  useEffect(() => {
    if (!open) return;
    const click = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", click);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", click); document.removeEventListener("keydown", key); };
  }, [open]);

  const toggle = () => { setOpen((o) => !o); if (!open) setSeen(new Date().toISOString()); };

  return (
    <div className="relative" ref={box} data-tour="alerts">
      <button onClick={toggle} aria-expanded={open} aria-label={count ? `Alerts, ${count} new` : "Alerts"} title="Alerts"
        className="relative grid h-8 w-8 place-items-center rounded-[5px] border border-line text-muted transition-colors hover:border-line-strong hover:bg-panel-2 hover:text-fg">
        <Bell size={15} />
        {count > 0 && <span className="num absolute -right-1 -top-1 grid h-[16px] min-w-[16px] place-items-center rounded-full bg-accent px-1 text-[10px] font-semibold text-accent-fg">{count > 9 ? "9+" : count}</span>}
      </button>
      {open && (
        <div role="dialog" aria-label="Recent alerts" className="absolute right-0 top-full z-40 mt-1.5 w-[340px] max-w-[calc(100vw-24px)] rounded-md border border-line-strong bg-panel shadow-pop">
          <div className="flex items-center justify-between border-b border-line px-3 py-2 text-[12.5px]">
            <span className="font-medium">Alerts</span>
            <span className="text-muted">{active} active{data && <> · checked {utc(data.checked_at).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })}</>}</span>
          </div>
          <div className="max-h-[320px] overflow-y-auto">
            {!data ? <p className="px-3 py-3 text-[12px] text-muted">Checking…</p>
              : data.events.length === 0 ? <p className="px-3 py-3 text-[12px] text-muted">{active ? "No alerts have fired yet." : "No alerts set. Create one to be told when a price or valuation level is reached."}</p>
              : data.events.slice(0, 8).map((e) => (
                <div key={e.id} className="border-b border-line px-3 py-2 last:border-0">
                  <div className="text-[12.5px] leading-snug">{e.message}</div>
                  <div className="mt-0.5 text-[11px] text-muted">
                    {utc(e.triggered_at).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}
                    {e.data_as_of && <> · data as of {e.data_as_of.slice(0, 16).replace("T", " ")}</>}
                    {e.is_demo && <span className="text-warn-fg"> · demo data</span>}
                  </div>
                </div>
              ))}
          </div>
          <Link href="/alerts" onClick={() => setOpen(false)} className="block border-t border-line px-3 py-2 text-center text-[12.5px] font-medium text-accent hover:bg-panel-2">Manage alerts</Link>
        </div>
      )}
    </div>
  );
}
