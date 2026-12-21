/** Types and formatting for price and valuation alerts (evaluated server-side; see backend app/alerts.py). */
import type { Source } from "@/lib/api";

export type AlertUnit = "usd" | "pct" | "x";
export interface AlertKind { key: string; label: string; unit: AlertUnit; help: string; valuation: boolean }
export type AlertStatus = "watching" | "triggered" | "paused" | "unavailable";
export interface AlertRow {
  id: number; ticker: string; kind: string; threshold: number; model_id: number | null; note: string; active: boolean; armed: boolean;
  status: AlertStatus; value: number | null; reason: string | null; distance: number | null; description: string;
  price: number | null; dcf_value: number | null; dcf_basis: string | null; as_of: string | null; is_demo: boolean | null;
  created_at: string; last_triggered_at: string | null; source?: Source;
}
export interface AlertEvent { id: number; alert_id: number; ticker: string; message: string; value: number | null; data_as_of: string | null; is_demo: boolean; triggered_at: string }
export interface AlertsOut { alerts: AlertRow[]; events: AlertEvent[]; checked_at: string; kinds: AlertKind[] }

export const SEEN_KEY = "cl.alerts.seen";
/** Server timestamps are naive UTC (SQLite drops the zone); treat a missing zone as UTC. */
export const utc = (iso: string) => new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
export const unseen = (events: AlertEvent[], seen: string | null) => events.filter((e) => !seen || utc(e.triggered_at) > new Date(seen)).length;

export function fmtAlertValue(unit: AlertUnit, v: number | null | undefined, signed = false) {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  if (unit === "usd") return `$${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  if (unit === "x") return `${v.toFixed(1)}x`;
  return `${signed && v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`;
}

/** Fired after the user changes alerts so the header bell re-checks at once instead of waiting for its next poll. */
export const ALERTS_CHANGED = "cl:alerts-changed";
export const notifyAlertsChanged = () => window.dispatchEvent(new Event(ALERTS_CHANGED));
