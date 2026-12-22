"use client";
/**
 * Account and workspace: sign in, create an account, change the password, delete the account, or reset a guest
 * workspace. What appears depends on how the server runs: no sign-in (the default, single-user), optional
 * accounts (AUTH_ENABLED), or the public demo (PUBLIC_DEMO, guest workspaces only).
 */
import { useState } from "react";
import { Badge, Button, Card, ErrorState, Loading, Notice, PageHeader } from "@/components/ui";
import { api, type SessionInfo } from "@/lib/api";
import { useApi } from "@/lib/hooks";

const inputCls = "h-[32px] w-full rounded-[4px] border border-line bg-panel-2 px-2.5 text-[13px] outline-none transition-colors focus:border-accent focus:ring-2 focus:ring-accent/20";

/** A new session or a deleted workspace changes everything the app has loaded, so start again from the dashboard.
 *  A full page load is deliberate: client navigation would keep cached data and localStorage-backed state. */
// eslint-disable-next-line @next/next/no-location-assign-relative-destination
const restart = () => { window.location.href = "/"; };

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="block space-y-1"><span className="text-[12px] font-medium text-fg-2">{label}</span>{children}</label>;
}

function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (f: () => Promise<unknown>, after: () => void) => {
    setBusy(true); setError(null);
    try { await f(); after(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return { busy, error, run };
}

function SignIn({ guest }: { guest: boolean }) {
  const [mode, setMode] = useState<"login" | "signup">(guest ? "signup" : "login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    run(() => api.post(`/auth/${mode}`, { email, password }), restart);
  };
  return (
    <Card title={mode === "signup" ? "Create an account" : "Sign in"}
      subtitle={mode === "signup" ? "Keeps this workspace and lets you open it from another browser" : "Opens your saved workspace in this browser"}
      actions={
        <div role="tablist" className="flex rounded-[5px] border border-line p-0.5 text-[12px]">
          {(["signup", "login"] as const).map((m) => (
            <button key={m} role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
              className={mode === m ? "rounded-[3px] bg-panel-2 px-2 py-0.5 font-medium text-fg" : "px-2 py-0.5 text-muted hover:text-fg"}>
              {m === "signup" ? "Create account" : "Sign in"}
            </button>
          ))}
        </div>}>
      <form onSubmit={submit} className="max-w-sm space-y-3">
        <Field label="Email"><input className={inputCls} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Password">
          <input className={inputCls} type="password" required minLength={10} maxLength={200}
            autoComplete={mode === "signup" ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        {mode === "signup" && <p className="text-[12px] text-muted">At least 10 characters. Everything you have saved as a guest moves into the account.</p>}
        {mode === "login" && guest && <p className="text-[12px] text-muted">Signing in switches this browser to the account&apos;s workspace. Work saved in this guest workspace is not merged.</p>}
        {error && <Notice tone="warn">{error}</Notice>}
        <Button type="submit" disabled={busy}>{busy ? "Working…" : mode === "signup" ? "Create account" : "Sign in"}</Button>
      </form>
    </Card>
  );
}

function ChangePassword() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [done, setDone] = useState(false);
  const { busy, error, run } = useAction();
  return (
    <Card title="Change password" subtitle="Signs out every other browser">
      <form className="max-w-sm space-y-3" onSubmit={(e) => { e.preventDefault(); setDone(false); run(() => api.post("/auth/password", { current_password: current, new_password: next }), () => { setDone(true); setCurrent(""); setNext(""); }); }}>
        <Field label="Current password"><input className={inputCls} type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
        <Field label="New password"><input className={inputCls} type="password" autoComplete="new-password" required minLength={10} maxLength={200} value={next} onChange={(e) => setNext(e.target.value)} /></Field>
        {error && <Notice tone="warn">{error}</Notice>}
        {done && <p role="status" className="text-[12.5px] text-accent">Password changed.</p>}
        <Button type="submit" variant="outline" disabled={busy}>Change password</Button>
      </form>
    </Card>
  );
}

function DeleteAccount() {
  const [password, setPassword] = useState("");
  const [open, setOpen] = useState(false);
  const { busy, error, run } = useAction();
  return (
    <Card title="Delete account" subtitle="Permanent: portfolios, theses, saved models, alerts, watchlists and uploaded FP&A files">
      {!open ? <Button variant="outline" onClick={() => setOpen(true)}>Delete account…</Button> : (
        <form className="max-w-sm space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => api.post("/auth/delete-account", { password }), restart); }}>
          <p className="text-[12.5px] text-fg-2">This deletes the account and everything saved in it. It cannot be undone.</p>
          <Field label="Confirm with your password"><input className={inputCls} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          {error && <Notice tone="warn">{error}</Notice>}
          <div className="flex gap-2">
            <Button type="submit" disabled={busy} className="!bg-neg hover:!bg-neg/90">Delete permanently</Button>
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          </div>
        </form>
      )}
    </Card>
  );
}

function ResetWorkspace({ ttl }: { ttl: number }) {
  const [confirm, setConfirm] = useState(false);
  const { busy, error, run } = useAction();
  return (
    <Card title="Reset workspace" subtitle="Back to the example portfolio and thesis">
      <p className="mb-3 max-w-prose text-[12.5px] text-fg-2">
        Deletes what you have saved in this guest workspace (portfolios, theses, saved models, alerts, watchlists, uploaded files) and restores the examples.
        A guest workspace not opened for {ttl} days is deleted automatically.
      </p>
      {error && <div className="mb-2"><Notice tone="warn">{error}</Notice></div>}
      {!confirm ? <Button variant="outline" onClick={() => setConfirm(true)}>Reset workspace…</Button> : (
        <div className="flex items-center gap-2">
          <Button disabled={busy} onClick={() => run(() => api.post("/session/reset", {}), restart)}>Yes, reset it</Button>
          <Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
        </div>
      )}
    </Card>
  );
}

export default function AccountPage() {
  const { data, error, reload } = useApi<SessionInfo>("/session");
  const signOut = useAction();
  const user = data?.user;
  return (
    <>
      <PageHeader title="Account" description="Where your portfolios, theses, saved models, alerts, watchlists and FP&A uploads are kept." />
      {error ? <ErrorState message={error} onRetry={reload} /> : !data ? <Loading rows={3} /> : !data.sessions ? (
        <Card title="Single-user mode">
          <p className="max-w-prose text-[12.5px] leading-relaxed text-fg-2">
            This server runs without sign-in: everything is saved in one shared workspace in its database, which suits a copy running on
            your own computer. To give each visitor a private workspace and optional accounts, start the backend with <code className="font-mono text-[12px]">AUTH_ENABLED=true</code>;
            for a public showcase, use <code className="font-mono text-[12px]">PUBLIC_DEMO=true</code>. The README explains both.
          </p>
        </Card>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          <Card title="This workspace" className="lg:col-span-2">
            <dl className="grid gap-x-6 gap-y-2 text-[12.5px] sm:grid-cols-[auto_1fr]">
              <dt className="text-muted">Status</dt>
              <dd className="flex flex-wrap items-center gap-2">
                {user?.guest ? <Badge tone="warn">Guest</Badge> : <Badge tone="accent">Signed in</Badge>}
                {user?.email && <span className="font-medium">{user.email}</span>}
                {data.public_demo && <Badge>Public demo</Badge>}
              </dd>
              <dt className="text-muted">Kept</dt>
              <dd className="text-fg-2">{user?.guest
                ? `In this browser only, for ${data.guest_ttl_days} days after your last visit.${data.accounts ? " Create an account to keep it and open it elsewhere." : ""}`
                : "In your account, until you delete it."}</dd>
              {data.public_demo && <>
                <dt className="text-muted">Data</dt>
                <dd className="text-fg-2">Fictional demonstration companies only, and the rule-based AI analyst. Nothing here uses live market data or a paid API.</dd>
              </>}
            </dl>
            {user && !user.guest && (
              <div className="mt-3">
                {signOut.error && <div className="mb-2"><Notice tone="warn">{signOut.error}</Notice></div>}
                <Button variant="outline" size="sm" disabled={signOut.busy} onClick={() => signOut.run(() => api.post("/auth/logout", {}), restart)}>Sign out</Button>
              </div>
            )}
          </Card>
          {data.accounts && user?.guest && <SignIn guest />}
          {data.accounts && !user && <SignIn guest={false} />}
          {user?.guest && <ResetWorkspace ttl={data.guest_ttl_days} />}
          {data.accounts && user && !user.guest && <><ChangePassword /><DeleteAccount /></>}
        </div>
      )}
    </>
  );
}
