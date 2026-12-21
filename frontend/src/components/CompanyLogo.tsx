"use client";
import clsx from "clsx";
import { useState } from "react";

/**
 * Company domains for logo lookup. Only verified, well-known issuers are listed: a wrong logo next to a
 * ticker is worse than none, so anything not here (including every fictional demo company and ETFs)
 * gets a neutral monogram instead.
 */
const DOMAINS: Record<string, string> = {
  AAPL: "apple.com", MSFT: "microsoft.com", NVDA: "nvidia.com", AMZN: "amazon.com", GOOGL: "google.com", GOOG: "google.com",
  META: "meta.com", AVGO: "broadcom.com", TSLA: "tesla.com", BRK_B: "berkshirehathaway.com", JPM: "jpmorganchase.com",
  V: "visa.com", MA: "mastercard.com", UNH: "unitedhealthgroup.com", JNJ: "jnj.com", LLY: "lilly.com", PFE: "pfizer.com",
  MRK: "merck.com", ABBV: "abbvie.com", XOM: "exxonmobil.com", CVX: "chevron.com", WMT: "walmart.com", COST: "costco.com",
  HD: "homedepot.com", PG: "pg.com", KO: "coca-colacompany.com", PEP: "pepsico.com", MCD: "mcdonalds.com", NKE: "nike.com",
  DIS: "thewaltdisneycompany.com", NFLX: "netflix.com", ADBE: "adobe.com", CRM: "salesforce.com", ORCL: "oracle.com",
  CSCO: "cisco.com", INTC: "intel.com", AMD: "amd.com", QCOM: "qualcomm.com", TXN: "ti.com", IBM: "ibm.com",
  CAT: "caterpillar.com", DE: "deere.com", BA: "boeing.com", GE: "ge.com", HON: "honeywell.com", UPS: "ups.com",
  BAC: "bankofamerica.com", WFC: "wellsfargo.com", GS: "goldmansachs.com", MS: "morganstanley.com", C: "citigroup.com",
  T: "att.com", VZ: "verizon.com", SBUX: "starbucks.com", UBER: "uber.com", PYPL: "paypal.com", SHOP: "shopify.com",
};

export function logoDomain(ticker: string) {
  return DOMAINS[ticker.toUpperCase().replace(/[.-]/g, "_")] ?? null;
}

/** Small square company mark: the issuer's site icon on a white tile, or a monogram when none is known. */
export function CompanyLogo({ ticker, size = 20, className }: { ticker: string; size?: number; className?: string }) {
  const domain = logoDomain(ticker);
  const [failed, setFailed] = useState<string | null>(null);
  const box = { width: size, height: size };
  if (domain && failed !== domain) {
    return (
      <span style={box} className={clsx("grid shrink-0 place-items-center overflow-hidden rounded-[4px] border border-line bg-white", className)}>
        {/* Plain <img>: tiny third-party icon, no need for Next's image optimiser. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={`https://www.google.com/s2/favicons?domain=${domain}&sz=64`} alt="" width={size - 6} height={size - 6}
          loading="lazy" referrerPolicy="no-referrer" onError={() => setFailed(domain)} className="block" />
      </span>
    );
  }
  return (
    <span style={{ ...box, fontSize: Math.max(8, Math.round(size * 0.4)) }} aria-hidden="true"
      className={clsx("grid shrink-0 place-items-center rounded-[4px] border border-line bg-panel-3 font-mono font-semibold leading-none tracking-tight text-muted", className)}>
      {ticker.replace(/[^A-Za-z]/g, "").slice(0, 2).toUpperCase()}
    </span>
  );
}
