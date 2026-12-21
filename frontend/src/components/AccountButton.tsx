"use client";
/**
 * Header control for servers with sessions (AUTH_ENABLED or PUBLIC_DEMO): who this workspace belongs to, linking to
 * the account page. In the public demo it also shows a thin notice under the header. Renders nothing in the default
 * single-user mode.
 */
import { UserRound } from "lucide-react";
import Link from "next/link";
import type { SessionInfo } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useWorkspace } from "./Workspace";

function useSessionInfo() {
  const { meta } = useWorkspace();
  return useApi<SessionInfo>(meta?.sessions_enabled ? "/session" : null).data;
}

export function AccountButton() {
  const info = useSessionInfo();
  if (!info?.sessions) return null;
  const u = info.user;
  const label = !u ? "Sign in" : u.guest ? (info.accounts ? "Guest · Sign in" : "Guest") : u.email ?? "Account";
  return (
    <Link href="/account" title={u?.email ?? "Workspace and account"}
      className="inline-flex h-8 max-w-[180px] items-center gap-1.5 rounded-[5px] border border-line px-2 text-[12px] text-fg-2 transition-colors hover:border-line-strong hover:text-fg">
      <UserRound size={14} className="shrink-0" />
      <span className="hidden truncate sm:inline">{label}</span>
    </Link>
  );
}

export function PublicDemoNotice() {
  const { meta } = useWorkspace();
  const info = useSessionInfo();
  if (!meta?.public_demo) return null;
  return (
    <div className="flex flex-wrap items-center justify-center gap-x-2 gap-y-0.5 border-b border-warn/25 bg-warn-bg px-3 py-1 text-center text-[11.5px] text-warn-fg">
      <span><span className="font-semibold">Public demo</span> · fictional companies and simulated prices · your changes are saved in a private workspace
        {info ? ` kept for ${info.guest_ttl_days} days` : ""}</span>
      <Link href="/account" className="font-medium underline-offset-2 hover:underline">Reset workspace</Link>
    </div>
  );
}
