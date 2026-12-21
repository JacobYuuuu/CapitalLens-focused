"use client";
import clsx from "clsx";
import {
  Activity, Bot, Building2, Calculator, CalendarClock, FileText, Filter, Table2, History, Landmark, Merge, ClipboardList, ChevronsLeft, ChevronsRight, FileDown, Layers, LayoutDashboard, LineChart, Menu, Moon, PieChart, Scale, Sigma, Sun, Wallet, X, Columns3, Bell, BookOpen, Keyboard } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useState, useSyncExternalStore } from "react";
import type { Quote, Snapshot } from "@/lib/api";
import { num, usd } from "@/lib/format";
import { useLocalStorage } from "@/lib/hooks";
import { CompanyLogo } from "./CompanyLogo";
import { AccountButton, PublicDemoNotice } from "@/components/AccountButton";
import { AlertBell } from "@/components/AlertBell";
import { Shortcuts } from "@/components/Shortcuts";
import { Tour } from "@/components/Tour";
import { keyFor } from "@/lib/shortcuts";
import { TickerPicker } from "./TickerPicker";
import { Delta } from "./ui";
import { useLiveApi, useWorkspace } from "./Workspace";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard, group: "Markets" },
  { href: "/screener", label: "Stock Screener", icon: Filter, group: "Markets" },
  { href: "/macro", label: "Macro Dashboard", icon: Landmark, group: "Markets" },
  { href: "/research", label: "Company Research", icon: LineChart, group: "Equity Research" },
  { href: "/dcf", label: "DCF Valuation", icon: Calculator, group: "Equity Research" },
  { href: "/comps", label: "Comparables", icon: Scale, group: "Equity Research" },
  { href: "/compare", label: "Company Comparison", icon: Columns3, group: "Equity Research" },
  { href: "/earnings", label: "Earnings Center", icon: CalendarClock, group: "Equity Research" },
  { href: "/thesis", label: "Thesis Builder", icon: FileText, group: "Equity Research" },
  { href: "/assistant", label: "AI Analyst", icon: Bot, group: "Equity Research" },
  { href: "/backtest", label: "Backtester", icon: History, group: "Quantitative Analytics" },
  { href: "/factors", label: "Factor Analysis", icon: Layers, group: "Quantitative Analytics" },
  { href: "/risk", label: "Monte Carlo", icon: Activity, group: "Quantitative Analytics" },
  { href: "/options", label: "Options", icon: Sigma, group: "Quantitative Analytics" },
  { href: "/model", label: "Three-Statement Model", icon: Table2, group: "Corporate Finance" },
  { href: "/lbo", label: "LBO Model", icon: Building2, group: "Corporate Finance" },
  { href: "/merger", label: "M&A Model", icon: Merge, group: "Corporate Finance" },
  { href: "/fpa", label: "FP&A Workspace", icon: ClipboardList, group: "Corporate Finance" },
  { href: "/portfolio", label: "Portfolio", icon: Wallet, group: "Portfolio Management" },
  { href: "/optimizer", label: "Optimizer", icon: PieChart, group: "Portfolio Management" },
  { href: "/alerts", label: "Alerts", icon: Bell, group: "Portfolio Management" },
  { href: "/reports", label: "Reports", icon: FileDown, group: "Reports" },
  { href: "/glossary", label: "Glossary", icon: BookOpen, group: "Reports" },
];
/** Pages that work on the active company; elsewhere, picking a company opens its research page. */
const COMPANY_PAGES = ["/research", "/dcf", "/comps", "/earnings", "/thesis", "/assistant", "/options", "/model", "/lbo", "/merger", "/reports"];

/**
 * Brand mark: a research lens with a rising price line inside it, on an emerald tile.
 * Fixed colours (not theme tokens) so it matches the favicon and the exported reports exactly.
 */
export const BRAND = { emerald: "#059669", ink: "#ffffff" };
export function LogoMark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" className="shrink-0">
      <rect width="24" height="24" rx="6" fill={BRAND.emerald} />
      <circle cx="10.6" cy="10.6" r="5.6" fill="none" stroke={BRAND.ink} strokeWidth="1.8" />
      <path d="M14.7 14.7 L18.6 18.6" stroke={BRAND.ink} strokeWidth="2.2" strokeLinecap="round" />
      <path d="M7.6 12.4 L9.6 10.3 L11.1 11.5 L13.5 8.7" fill="none" stroke={BRAND.ink} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** Wordmark: "Capital" in the sidebar ink, "Lens" in emerald, with a small-caps descriptor. */
export function Wordmark() {
  return (
    <div className="leading-none">
      <div className="text-[15px] font-semibold tracking-[-0.02em] text-white">Capital<span className="font-bold text-[#34d399]">Lens</span></div>
      <div className="mt-[5px] text-[9.5px] font-semibold uppercase tracking-[0.16em] text-nav-fg/60">Equity research</div>
    </div>
  );
}

const themeListeners = new Set<() => void>();
const subscribeTheme = (cb: () => void) => { themeListeners.add(cb); return () => { themeListeners.delete(cb); }; };

function ThemeToggle() {
  // The theme class is set on <html> by an inline script before hydration; read it as an external store.
  const dark = useSyncExternalStore(subscribeTheme, () => document.documentElement.classList.contains("dark"), () => false);
  const toggle = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("cl.theme", next ? "dark" : "light");
    themeListeners.forEach((l) => l());
  };
  return (
    <button onClick={toggle} aria-label={`Switch to ${dark ? "light" : "dark"} mode`} title={dark ? "Switch to light mode" : "Switch to dark mode"}
      className="grid h-8 w-8 place-items-center rounded-[5px] border border-line text-muted hover:border-line-strong hover:bg-panel-2 hover:text-fg">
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
    <span className="flex items-center gap-1.5 text-[12px] text-fg-2" title={title}>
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
      className={clsx("flex shrink-0 items-center gap-2 border-r border-line px-4 text-[12px]", it.index ? "cursor-default" : "hover:bg-panel-2")}>
      <span className={clsx(it.index ? "font-medium text-fg-2" : "num font-semibold text-fg")}>{it.label}</span>
      <span className="num text-fg-2">{it.price}</span>
      <Delta value={it.chg} digits={2} arrow={false} className="text-[11.5px]" />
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
      className="hidden h-8 items-center gap-2 rounded-[5px] border border-line bg-panel px-2 text-[12.5px] hover:border-line-strong md:flex">
      <CompanyLogo ticker={ticker} size={18} />
      <span className="num font-semibold text-fg">{ticker}</span>
      {q && q.ticker === ticker && <><span className="num text-fg-2">{usd(q.price)}</span><Delta value={q.change_pct} arrow={false} className="text-[11.5px]" /></>}
    </Link>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { ticker, setTicker, meta, metaError } = useWorkspace();
  const [collapsed, setCollapsed] = useLocalStorage("cl.sidebar", false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [help, setHelp] = useState(false);
  const [tourDone, setTourDone] = useLocalStorage("cl.tour.done", false);
  const [tourOpen, setTourOpen] = useState(false);
  // First visit: start the tour on the dashboard once the app has loaded (meta is client-only, so no SSR mismatch).
  const showTour = tourOpen || (!tourDone && !!meta && path === "/");
  const closeTour = useCallback(() => { setTourOpen(false); setTourDone(true); }, [setTourDone]);
  const toggleSidebar = useCallback(() => setCollapsed((c) => !c), [setCollapsed]);
  // Close the mobile drawer on navigation (state adjusted during render, not in an effect).
  const [lastPath, setLastPath] = useState(path);
  if (path !== lastPath) { setLastPath(path); setMobileOpen(false); }
  const groups = [...new Set(NAV.map((n) => n.group))];
  const openCompany = (t: string) => { setTicker(t); if (!COMPANY_PAGES.some((p) => path.startsWith(p))) router.push("/research"); };

  const sidebar = (mobile: boolean) => {
    const mini = collapsed && !mobile;
    return (
      <nav aria-label="Main" className="flex h-full flex-col border-r border-nav-border bg-nav text-nav-fg">
        <Link href="/" aria-label="CapitalLens home" className={clsx("flex h-14 shrink-0 items-center gap-2.5 border-b border-nav-border px-4", mini && "justify-center px-0")}>
          <LogoMark size={mini ? 26 : 28} />
          {!mini && <Wordmark />}
        </Link>
        <div data-tour={mobile ? undefined : "nav"} className="flex-1 space-y-4 no-scrollbar overflow-y-auto px-2.5 py-4">
          {groups.map((g, gi) => (
            <div key={g} className="space-y-0.5">
              {mini ? (gi > 0 && <div className="mx-2 mb-2 border-t border-nav-border" />) :
                <div className="px-2.5 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.14em] text-nav-fg/50">{g}</div>}
              {NAV.filter((n) => n.group === g).map(({ href, label, icon: Icon }) => {
                const active = href === "/" ? path === "/" : path.startsWith(href);
                return (
                  <Link key={href} href={href} title={keyFor(href) ? `${label} · press g then ${keyFor(href)}` : label} aria-label={mini ? label : undefined} aria-current={active ? "page" : undefined}
                    className={clsx("group relative flex h-9 items-center gap-3 rounded-md px-2.5 text-[13px] duration-150",
                      active ? "bg-white/[0.07] font-medium text-white" : "hover:bg-white/[0.04] hover:text-white", mini && "justify-center px-0")}>
                    <span className={clsx("absolute inset-y-2 -left-2.5 w-[3px] rounded-r-full bg-[#34d399] transition-opacity duration-150", active ? "opacity-100" : "opacity-0")} />
                    <Icon size={16} strokeWidth={1.75} className={clsx("shrink-0 transition-colors duration-150", active ? "text-[#34d399]" : "opacity-75 group-hover:opacity-100")} />
                    {!mini && <span className="truncate">{label}</span>}
                  </Link>
                );
              })}
            </div>
          ))}
        </div>
        {!mini && meta && (
          <div className="mx-3 mb-3 space-y-1.5 rounded-md border border-nav-border bg-white/[0.02] px-3 py-2.5 text-[11px] leading-snug">
            <div className="flex items-center justify-between gap-2"><span>Data</span>
              <span className={meta.live_data_enabled ? "text-accent-2" : "text-[#e3b25c]"}>{meta.live_prices_available ? "Live · EDGAR, Tiingo" : meta.live_data_enabled ? "Live · EDGAR" : `Demo · ${meta.demo_as_of}`}</span></div>
            <div className="flex items-center justify-between gap-2"><span>AI analyst</span>
              <span className="text-white/80">{meta.llm_configured ? "LLM" : "Rule-based"}</span></div>
            <div className="flex items-center justify-between gap-2"><span>Help</span>
              <span className="flex gap-2">
                <button onClick={() => setHelp(true)} className="inline-flex items-center gap-1 text-white/80 hover:text-white" title="Keyboard shortcuts (?)"><Keyboard size={12} /> Keys</button>
                <button onClick={() => setTourOpen(true)} className="text-white/80 hover:text-white">Tour</button>
              </span></div>
          </div>
        )}
        {!mobile && (
          <button onClick={() => setCollapsed((c) => !c)} className={clsx("flex h-10 shrink-0 items-center gap-2 border-t border-nav-border px-4 text-[12px] hover:bg-white/[0.03] hover:text-white", mini && "justify-center px-0")}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <ChevronsRight size={15} /> : <><ChevronsLeft size={15} /> Collapse</>}
          </button>
        )}
      </nav>
    );
  };

  return (
    <div className="flex min-h-screen">
      <aside className={clsx("sticky top-0 hidden h-screen shrink-0 transition-[width] duration-200 md:block", collapsed ? "w-[60px]" : "w-[224px]")}>{sidebar(false)}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setMobileOpen(false)} />
          <aside className="fade-in absolute inset-y-0 left-0 w-60">{sidebar(true)}</aside>
          <button className="absolute right-3 top-3 grid h-8 w-8 place-items-center rounded-[5px] bg-panel text-fg" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={16} /></button>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="sticky top-0 z-30">
          <header className="relative z-[1] flex h-14 items-center gap-2.5 border-b border-line bg-panel/95 px-3 backdrop-blur md:px-4">
            <button className="grid h-8 w-8 shrink-0 place-items-center rounded-[5px] text-fg-2 hover:bg-panel-2 md:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu size={17} /></button>
            <div data-tour="search" className="min-w-0 flex-1 md:max-w-md"><TickerPicker value={ticker} onSelect={openCompany} shortcut className="w-full" placeholder="Search companies, tickers" /></div>
            <ActiveCompany />
            <div className="ml-auto flex shrink-0 items-center gap-2">
              <span data-tour="data-status" className="flex items-center">
              {metaError ? <span className="flex items-center gap-1.5 text-[12px] text-neg" title={metaError}><span className="h-1.5 w-1.5 rounded-full bg-neg" />API offline</span> : meta?.live_prices_available ? <LiveStatus /> : meta && !meta.live_data_enabled && (
                <span className="flex items-center gap-1.5 text-[12px] text-warn-fg" title={`Fictional demonstration universe. Prices and filings are simulated, as of ${meta.demo_as_of}.`}>
                  <span className="h-1.5 w-1.5 rounded-full bg-warn" />Demo<span className="hidden sm:inline"> data</span><span className="hidden text-muted lg:inline">· as of {meta.demo_as_of}</span>
                </span>
              )}
              </span>
              <AlertBell />
              <AccountButton />
              <ThemeToggle />
            </div>
          </header>
          <PublicDemoNotice />
          <IndexTape />
        </div>
        <main key={path} className="fade-in mx-auto w-full max-w-[1680px] flex-1 px-3 py-3 md:px-4 md:py-4">{children}</main>
        <footer className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-t border-line px-4 py-2.5 text-[11px] text-faint">
          <span className="inline-flex items-center gap-1.5"><LogoMark size={12} /> CapitalLens · educational portfolio project · not investment advice</span>
          <span>Demo-universe companies are fictional · live mode: SEC EDGAR fundamentals, Tiingo prices</span>
        </footer>
      </div>
      <Shortcuts help={help} setHelp={setHelp} onToggleSidebar={toggleSidebar} onStartTour={() => setTourOpen(true)} />
      {showTour && <Tour onClose={closeTour} />}
    </div>
  );
}
