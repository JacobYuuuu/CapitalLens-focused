"use client";
/** Financial glossary: definitions and the exact formulas CapitalLens uses, linked to the pages that show them. */
import clsx from "clsx";
import { Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { PageHeader } from "@/components/ui";
import { CATEGORIES, type Category, TERMS } from "@/lib/glossary";

const norm = (s: string) => s.toLowerCase().normalize("NFKD").replace(/[^\w\s/&-]/g, "");

export default function GlossaryPage() {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState<Category | "All">("All");
  const [hash, setHash] = useState<string | null>(null);
  // Highlight a term linked to with #id (e.g. from another page).
  useEffect(() => {
    const read = () => setHash(window.location.hash.slice(1) || null);
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  useEffect(() => { if (hash) document.getElementById(hash)?.scrollIntoView({ block: "center" }); }, [hash]);

  const shown = useMemo(() => {
    const n = norm(q.trim());
    return TERMS.filter((t) => (cat === "All" || t.category === cat) &&
      (!n || norm(`${t.term} ${t.abbr ?? ""} ${t.definition} ${t.formula ?? ""}`).includes(n)));
  }, [q, cat]);
  const groups = CATEGORIES.filter((c) => shown.some((t) => t.category === c));

  return (
    <>
      <PageHeader title="Glossary" meta={<span className="text-[12px] text-muted">{TERMS.length} terms</span>}
        description="Definitions of the measures used across CapitalLens. Each formula is the one the app itself uses, so it matches the numbers on screen." />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="relative">
          <Search size={14} className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-faint" />
          <input aria-label="Search the glossary" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search terms, e.g. WACC, drawdown"
            className="h-[30px] w-[260px] rounded-[5px] border border-line bg-panel pl-7 pr-2 text-[12.5px] outline-none transition-colors focus:border-accent focus:ring-2 focus:ring-accent/20" />
        </label>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Category">
          {(["All", ...CATEGORIES] as const).map((c) => (
            <button key={c} onClick={() => setCat(c)} aria-pressed={cat === c}
              className={clsx("h-[26px] rounded-[4px] border px-2 text-[12px] transition-colors", cat === c ? "border-accent/40 bg-accent-soft text-fg" : "border-line text-fg-2 hover:border-line-strong hover:text-fg")}>{c}</button>
          ))}
        </div>
      </div>
      {shown.length === 0 ? <p className="text-[12.5px] text-muted">No terms match &ldquo;{q}&rdquo;.</p> : (
        <div className="space-y-4">
          {groups.map((g) => (
            <section key={g}>
              <h2 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted">{g}</h2>
              <dl className="divide-y divide-line rounded-md border border-line bg-panel">
                {shown.filter((t) => t.category === g).map((t) => (
                  <div key={t.id} id={t.id} className={clsx("grid gap-x-6 gap-y-1 px-3.5 py-2.5 lg:grid-cols-[220px_minmax(0,1fr)]", hash === t.id && "bg-accent-soft")}>
                    <dt className="text-[13px] font-semibold">
                      <a href={`#${t.id}`} className="hover:text-accent">{t.term}</a>{t.abbr && <span className="num ml-1.5 font-normal text-muted">{t.abbr}</span>}
                    </dt>
                    <dd className="space-y-1 text-[12.5px] leading-relaxed text-fg-2">
                      <p>{t.definition}</p>
                      {t.formula && <p className="num rounded-[4px] bg-panel-2 px-2 py-1 text-[12px] text-fg">{t.formula}</p>}
                      {t.note && <p className="text-[12px] text-muted">{t.note}</p>}
                      {t.pages && <p className="text-[11.5px] text-muted">Used in {t.pages.map((p, i) => <span key={p.href}>{i > 0 && ", "}<Link href={p.href} className="text-fg-2 underline decoration-line-strong underline-offset-2 hover:text-accent">{p.label}</Link></span>)}</p>}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      )}
    </>
  );
}
