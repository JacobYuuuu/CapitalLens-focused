import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

afterEach(() => { vi.unstubAllGlobals(); });

describe("session handling", () => {
  it("creates one guest session for concurrent first requests, then retries each once", async () => {
    let session = false;
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      calls.push(url);
      if (url === "/api/session") { await new Promise((r) => setTimeout(r, 5)); session = true; return json(200, { sessions: true }); }
      return session ? json(200, { url }) : json(401, { detail: "session_required" });
    }));
    const [a, b] = await Promise.all([api.get<{ url: string }>("/portfolios"), api.get<{ url: string }>("/theses")]);
    expect(a.url).toBe("/api/portfolios");
    expect(b.url).toBe("/api/theses");
    expect(calls.filter((c) => c === "/api/session")).toHaveLength(1);
  });

  it("does not retry other 401s", async () => {
    const f = vi.fn(async () => json(401, { detail: "Email or password is incorrect." }));
    vi.stubGlobal("fetch", f);
    await expect(api.post("/auth/login", {})).rejects.toThrow("Email or password is incorrect.");
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("gives up after one retry when no session can be made", async () => {
    const f = vi.fn(async (url: string) => url === "/api/session" ? json(429, { detail: "Too many" }) : json(401, { detail: "session_required" }));
    vi.stubGlobal("fetch", f);
    await expect(api.get("/alerts")).rejects.toThrow("session_required");
    expect(f).toHaveBeenCalledTimes(2);
  });
});
