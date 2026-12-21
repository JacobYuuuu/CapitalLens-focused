"use client";
import clsx from "clsx";
import {
  Activity, Bot, Calculator, ChevronsLeft, ChevronsRight, FileDown, LayoutDashboard, LineChart, Menu, Moon, Scale, Sun, Wallet, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
import type { Quote, Snapshot } from "@/lib/api";
import { num, usd } from "@/lib/format";
import { useLocalStorage } from "@/lib/hooks";
import { TickerPicker } from "./TickerPicker";
import { Delta } from "./ui";
import { useLiveApi, useWorkspace } from "./Workspace";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard, group: "Markets" },
  { href: "/research", label: "Company Research", icon: LineChart, group: "Research" },
  { href: "/dcf", label: "DCF Valuation", icon: Calculator, group: "Research" },
  { href: "/comps", label: "Comparables", icon: Scale, group: "Research" },
  { href: "/assistant", label: "AI Analyst", icon: Bot, group: "Research" },
  { href: "/portfolio", label: "Portfolio", icon: Wallet, group: "Portfolio" },
  { href: "/risk", label: "Monte Carlo", icon: Activity, group: "Portfolio" },
  { href: "/reports", label: "Reports", icon: FileDown, group: "Output" },
];
/** Pages that work on the active company; elsewhere, picking a company opens its research page. */
const COMPANY_PAGES = ["/research", "/dcf", "/comps", "/assistant", "/reports"];

/** Original brand mark: a lens ring with a rising price line. */
export function LogoMark({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" className="shrink-0">
      <rect x="0.5" y="0.5" width="23" height="23" rx="5" fill="var(--accent)" fillOpacity="0.14" stroke="var(--accent)" strokeOpacity="0.45" />
      <circle cx="12" cy="12" r="6.6" fill="none" stroke="var(--accent)" strokeWidth="1.6" />
      <path d="M6.6 14.6 L10 11.4 L12.4 13.2 L17.4 8.2" fill="none" stroke="var(--accent-2)" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

const themeListeners = new Set<() => void>();
const subscribeTheme = (cb: () => void) => { themeListeners.add(cb); return () => { themeListeners.delete(cb); }; };

function ThemeToggle() {
  // The theme class is set on <html> by an inline script before hydration; read it as an external store.
  const dark = useSyncExternalStore(subscribeTheme, () => document.documentElement.classList.contains("dark"), () => true);
  const toggle = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("cl.theme", next ? "dark" : "light");
    themeListeners.forEach((l) => l());
  };
  return (
    <button onClick={toggle} aria-label={`Switch to ${dark ? "light" : "dark"} mode`} title="Toggle light / dark mode"
      className="grid h-7 w-7 place-items-center rounded-[5px] text-muted transition-colors hover:bg-panel-2 hover:text-fg">
      {dark ? <Sun size={15} /> : <Moon size={15} />}
    </button>
  );
}

const etTime = (iso: string) => new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });

/** Header indicator for live mode: market session and when quotes were last refreshed. */
function LiveStatus() {
  const { meta, refreshMs } = useWorkspace();
  const idx = useLiveApi<Quote[]>("/market/indices").data;
  if (!meta) return null;
  const first = idx?.[0];
  const updated = first?.source.retrieved_at;
  const open = meta.market.open;
  const title = open
    ? `US market open. Quotes refresh every ${meta.quote_refresh_seconds}s (Tiingo IEX last sale); fundamentals from SEC EDGAR.`
    : `US market closed. Showing the last available prices. ${meta.market.session}.`;
  return (
    <span className="flex items-center gap-1.5 text-[11px] text-fg-2" title={title}>
      <span className={clsx("h-1.5 w-1.5 rounded-full", open ? "live-dot bg-accent" : "bg-faint")} />
      <span className={open ? "text-accent-2" : ""}>Live</span>
      <span className="hidden text-muted sm:inline">· {open ? "market open" : "market closed"}</span>
      {open && refreshMs && updated ? <span className="num hidden text-muted lg:inline">· {etTime(updated)} ET</span>
        : first ? <span className="hidden text-muted lg:inline">· last {first.as_of}</span> : null}
    </span>
  );
}

/** Scrolling strip of index levels followed by the coverage universe. Pauses on hover. */
function IndexTape() {
  const { setTicker } = useWorkspace();
  const router = useRouter();
  const idx = useLiveApi<Quote[]>("/market/indices").data;
  const stocks = useLiveApi<Snapshot[]>("/market/overview").data;
  if (!idx) return <div className="h-8 border-b border-line bg-panel" />;
  const items = [
    ...idx.map((q) => ({ key: q.ticker, label: q.name ?? q.ticker, price: num(q.price, 2), chg: q.change_pct, index: true })),
    ...(stocks ?? []).map((s) => ({ key: s.ticker, label: s.ticker, price: usd(s.price), chg: s.change_pct, index: false })),
  ];
  const strip = (dup: boolean) => items.map((it) => (
    <button key={`${it.key}${dup ? "-d" : ""}`} tabIndex={dup ? -1 : 0} aria-hidden={dup || undefined}
      onClick={() => { if (!it.index) { setTicker(it.key); router.push("/research"); } }}
      title={it.index ? undefined : `Open ${it.key} research`}
      className={clsx("flex shrink-0 items-center gap-2 border-r border-line px-3.5 text-[11.5px] transition-colors", it.index ? "cursor-default" : "hover:bg-panel-2")}>
      <span className={clsx(it.index ? "font-medium text-fg-2" : "num font-semibold text-fg")}>{it.label}</span>
      <span className="num text-fg-2">{it.price}</span>
      <Delta value={it.chg} digits={2} arrow={false} className="text-[11px]" />
    </button>
  ));
  return (
    <div className="tape flex h-8 items-stretch overflow-hidden border-b border-line bg-panel" aria-label="Market ticker">
      <div className="tape-track flex w-max shrink-0 items-stretch">
        <div className="flex shrink-0 items-stretch">{strip(false)}</div>
        <div className="flex shrink-0 items-stretch">{strip(true)}</div>
      </div>
    </div>
  );
}

function ActiveCompany() {
  const { ticker } = useWorkspace();
  const q = useLiveApi<Quote>(`/quote/${ticker}`).data;
  return (
    <Link href="/research" title="Open the active company's research"
      className="hidden items-center gap-2 rounded-[5px] border border-line px-2 py-1 text-[12px] transition-colors hover:border-line-strong md:flex">
      <span className="text-[10px] font-medium uppercase tracking-[0.06em] text-faint">Active</span>
      <span className="num font-semibold text-fg">{ticker}</span>
      {q && q.ticker === ticker && <><span className="num text-fg-2">{usd(q.price)}</span><Delta value={q.change_pct} arrow={false} className="text-[11px]" /></>}
    </Link>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { ticker, setTicker, meta, metaError } = useWorkspace();
  const [collapsed, setCollapsed] = useLocalStorage("cl.sidebar", false);
  const [mobileOpen, setMobileOpen] = useState(false);
  // Close the mobile drawer on navigation (state adjusted during render, not in an effect).
  const [lastPath, setLastPath] = useState(path);
  if (path !== lastPath) { setLastPath(path); setMobileOpen(false); }
  const groups = [...new Set(NAV.map((n) => n.group))];
  const openCompany = (t: string) => { setTicker(t); if (!COMPANY_PAGES.some((p) => path.startsWith(p))) router.push("/research"); };

  const sidebar = (mobile: boolean) => {
    const mini = collapsed && !mobile;
    return (
      <nav aria-label="Main" className="flex h-full flex-col border-r border-nav-border bg-nav text-nav-fg">
        <Link href="/" className={clsx("flex h-12 shrink-0 items-center gap-2.5 border-b border-nav-border px-4", mini && "justify-center px-0")}>
          <LogoMark />
          {!mini && (
            <div className="leading-none">
              <div className="text-[13.5px] font-semibold tracking-tight text-white">Capital<span className="text-accent-2">Lens</span></div>
              <div className="mt-1 text-[9.5px] font-medium uppercase tracking-[0.12em] text-nav-fg/60">Research terminal</div>
            </div>
          )}
        </Link>
        <div className="flex-1 space-y-3 overflow-y-auto px-2 py-3">
          {groups.map((g, gi) => (
            <div key={g}>
              {mini ? (gi > 0 && <div className="mx-2 mb-2 border-t border-nav-border" />) :
                <div className="px-2.5 pb-1 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-nav-fg/45">{g}</div>}
              {NAV.filter((n) => n.group === g).map(({ href, label, icon: Icon }) => {
                const active = href === "/" ? path === "/" : path.startsWith(href);
                return (
                  <Link key={href} href={href} title={mini ? label : undefined} aria-label={mini ? label : undefined} aria-current={active ? "page" : undefined}
                    className={clsx("relative flex h-8 items-center gap-2.5 rounded-[5px] px-2.5 text-[12.5px] transition-colors",
                      active ? "bg-nav-2 font-medium text-white" : "hover:bg-nav-2/70 hover:text-white", mini && "justify-center px-0")}>
                    {active && <span className="absolute inset-y-1.5 left-0 w-[2px] rounded-full bg-accent" />}
                    <Icon size={15} strokeWidth={1.75} className={active ? "text-accent-2" : "opacity-80"} />
                    {!mini && <span>{label}</span>}
                  </Link>
                );
              })}
            </div>
          ))}
        </div>
        {!mini && meta && (
          <div className="mx-3 mb-3 space-y-1 rounded-[5px] border border-nav-border px-2.5 py-2 text-[10.5px] leading-snug">
            <div className="flex items-center justify-between gap-2"><span>Data</span>
              <span className={meta.live_data_enabled ? "text-accent-2" : "text-[#e3b25c]"}>{meta.live_prices_available ? "Live · EDGAR, Tiingo" : meta.live_data_enabled ? "Live · EDGAR" : `Demo · ${meta.demo_as_of}`}</span></div>
            <div className="flex items-center justify-between gap-2"><span>AI analyst</span>
              <span className="text-white/80">{meta.llm_configured ? "LLM" : "Rule-based"}</span></div>
          </div>
        )}
        {!mobile && (
          <button onClick={() => setCollapsed((c) => !c)} className={clsx("flex h-9 shrink-0 items-center gap-2 border-t border-nav-border px-4 text-[11.5px] transition-colors hover:text-white", mini && "justify-center px-0")}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <ChevronsRight size={15} /> : <><ChevronsLeft size={15} /> Collapse</>}
          </button>
        )}
      </nav>
    );
  };

  return (
    <div className="flex min-h-screen">
      <aside className={clsx("sticky top-0 hidden h-screen shrink-0 transition-[width] duration-200 md:block", collapsed ? "w-14" : "w-[212px]")}>{sidebar(false)}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setMobileOpen(false)} />
          <aside className="fade-in absolute inset-y-0 left-0 w-60">{sidebar(true)}</aside>
          <button className="absolute right-3 top-3 grid h-8 w-8 place-items-center rounded-[5px] bg-panel text-fg" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={16} /></button>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="sticky top-0 z-30">
          <header className="flex h-12 items-center gap-2.5 border-b border-line bg-bg/95 px-3 backdrop-blur md:px-4">
            <button className="grid h-8 w-8 shrink-0 place-items-center rounded-[5px] text-fg-2 hover:bg-panel-2 md:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu size={17} /></button>
            <TickerPicker value={ticker} onSelect={openCompany} shortcut className="min-w-0 flex-1 md:max-w-md" placeholder="Search companies, tickers" />
            <ActiveCompany />
            <div className="ml-auto flex shrink-0 items-center gap-2">
              {metaError ? <span className="flex items-center gap-1.5 text-[11px] text-neg" title={metaError}><span className="h-1.5 w-1.5 rounded-full bg-neg" />API offline</span> : meta?.live_prices_available ? <LiveStatus /> : meta && !meta.live_data_enabled && (
                <span className="flex items-center gap-1.5 text-[11px] text-warn-fg" title={`Fictional demonstration universe. Prices and filings are simulated, as of ${meta.demo_as_of}.`}>
                  <span className="h-1.5 w-1.5 rounded-full bg-warn" />Demo<span className="hidden sm:inline"> data</span><span className="hidden text-muted lg:inline">· as of {meta.demo_as_of}</span>
                </span>
              )}
              <ThemeToggle />
            </div>
          </header>
          <IndexTape />
        </div>
        <main key={path} className="fade-in mx-auto w-full max-w-[1680px] flex-1 px-3 py-3 md:px-4 md:py-4">{children}</main>
        <footer className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-t border-line px-4 py-2.5 text-[10.5px] text-faint">
          <span>CapitalLens · educational portfolio project · not investment advice</span>
          <span>Demo-universe companies are fictional · live mode: SEC EDGAR fundamentals, Tiingo prices</span>
        </footer>
      </div>
    </div>
  );
}
