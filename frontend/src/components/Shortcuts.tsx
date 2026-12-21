"use client";
/** Global keyboard shortcuts: g then a key to navigate, [ to collapse the sidebar, ? for this list. */
import { X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { GO, isTyping } from "@/lib/shortcuts";

const Key = ({ children }: { children: React.ReactNode }) => (
  <kbd className="num inline-grid h-[20px] min-w-[20px] place-items-center rounded-[4px] border border-line-strong bg-panel-2 px-1 text-[11px] text-fg">{children}</kbd>
);

export function Shortcuts({ help, setHelp, onToggleSidebar, onStartTour }: { help: boolean; setHelp: (v: boolean | ((h: boolean) => boolean)) => void; onToggleSidebar: () => void; onStartTour: () => void }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setHelp(false); setPending(false); return; }
      if (isTyping(e)) return;
      if (pending) {
        setPending(false);
        if (timer.current) clearTimeout(timer.current);
        const hit = GO.find((g) => g.key === e.key.toLowerCase());
        if (hit) { e.preventDefault(); setHelp(false); router.push(hit.href); }
        return;
      }
      if (e.key === "?") { e.preventDefault(); setHelp((h) => !h); }
      else if (e.key === "g") { setPending(true); timer.current = setTimeout(() => setPending(false), 1500); }
      else if (e.key === "[") { e.preventDefault(); onToggleSidebar(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pending, router, onToggleSidebar, setHelp]);

  return (
    <>
      {pending && (
        <div className="fade-in pointer-events-none fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-md border border-line-strong bg-panel px-3 py-1.5 text-[12px] shadow-pop">
          <Key>g</Key> <span className="text-muted">then a page key · <Key>?</Key> for the list</span>
        </div>
      )}
      {help && (
        <div className="fixed inset-0 z-50 grid place-items-center p-4" role="dialog" aria-modal="true" aria-label="Keyboard shortcuts">
          <div className="absolute inset-0 bg-black/40" onClick={() => setHelp(false)} />
          <div className="fade-in relative max-h-[85vh] w-[560px] max-w-full overflow-y-auto rounded-md border border-line-strong bg-panel shadow-pop">
            <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
              <h2 className="text-[13.5px] font-semibold">Keyboard shortcuts</h2>
              <button aria-label="Close" onClick={() => setHelp(false)} className="text-faint hover:text-fg"><X size={15} /></button>
            </div>
            <div className="grid gap-x-6 px-4 py-3 text-[12.5px] sm:grid-cols-2">
              <div className="space-y-1.5">
                <h3 className="text-[11px] font-semibold uppercase tracking-wide text-muted">General</h3>
                <Row k={<><Key>⌘</Key><Key>K</Key></>} label="Search companies" />
                <Row k={<Key>/</Key>} label="Search companies" />
                <Row k={<Key>[</Key>} label="Collapse or expand the sidebar" />
                <Row k={<Key>?</Key>} label="Show this list" />
                <Row k={<Key>Esc</Key>} label="Close menus and dialogs" />
                <div className="pt-2">
                  <button onClick={() => { setHelp(false); onStartTour(); }} className="text-[12.5px] font-medium text-accent hover:underline">Take the guided tour</button>
                </div>
              </div>
              <div className="space-y-1.5">
                <h3 className="text-[11px] font-semibold uppercase tracking-wide text-muted">Go to · press g, then</h3>
                {GO.map((g) => <Row key={g.key} k={<Key>{g.key}</Key>} label={g.label} />)}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function Row({ k, label }: { k: React.ReactNode; label: string }) {
  return <div className="flex items-center justify-between gap-3"><span className="text-fg-2">{label}</span><span className="flex gap-0.5">{k}</span></div>;
}
