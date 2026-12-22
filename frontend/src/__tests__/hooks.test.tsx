import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { sharedGet, useApi, useLivePost, useLocalStorage } from "@/lib/hooks";

afterEach(() => { cleanup(); localStorage.clear(); vi.useRealTimers(); });

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

describe("useLocalStorage", () => {
  function Reader({ id }: { id: string }) {
    const [v] = useLocalStorage("cl.test", "NVTK");
    return <span data-testid={id}>{v}</span>;
  }
  function Writer() {
    const [, set] = useLocalStorage("cl.test", "NVTK");
    return <button onClick={() => set("HLXS")}>set</button>;
  }
  it("persists and keeps every subscriber in sync", () => {
    render(<><Reader id="a" /><Reader id="b" /><Writer /></>);
    expect(screen.getByTestId("a").textContent).toBe("NVTK");
    act(() => screen.getByText("set").click());
    expect(screen.getByTestId("a").textContent).toBe("HLXS");
    expect(screen.getByTestId("b").textContent).toBe("HLXS");
    expect(localStorage.getItem("cl.test")).toBe('"HLXS"');
  });
});

describe("useApi", () => {
  beforeEach(() => { vi.stubGlobal("fetch", vi.fn()); });
  it("shares a GET between components and refetches after any write", async () => {
    vi.mocked(fetch).mockImplementation(async () => jsonResponse({ v: 1 }));
    function Two() {
      const a = useApi<{ v: number }>("/shared"), b = useApi<{ v: number }>("/shared");
      return <span data-testid="s">{a.data && b.data ? "both" : "waiting"}</span>;
    }
    render(<Two />);
    expect((await screen.findByText("both")).textContent).toBe("both");
    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(1);
    await sharedGet("/shared");
    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(1);     // within two seconds the result is shared
    await api.post("/anything", {});                       // any write clears it
    await sharedGet("/shared");
    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(3);
  });
  function Probe({ path }: { path: string }) {
    const { data, error, loading } = useApi<{ v: number }>(path);
    return <span data-testid="o">{loading ? "loading" : error ? `error:${error}` : `v=${data?.v}`}</span>;
  }
  it("derives loading state and surfaces API error details", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse({ v: 1 }));
    const { rerender } = render(<Probe path="/a" />);
    expect(screen.getByTestId("o").textContent).toBe("loading");
    expect((await screen.findByText("v=1")).textContent).toBe("v=1");
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse({ detail: "Ticker 'ZZZZ' not found" }, 404));
    rerender(<Probe path="/b" />);
    expect(screen.getByTestId("o").textContent).toBe("loading");
    expect(await screen.findByText(/error:Ticker 'ZZZZ' not found/)).toBeTruthy();
  });

  function Poller() {
    const { data, error, loading } = useApi<{ v: number }>("/q", { refreshMs: 40 });
    return <span data-testid="p">{loading ? "loading" : error ? `error:${error}` : `v=${data?.v}`}</span>;
  }
  it("refreshes in place on an interval and keeps the last data when a refresh fails", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse({ v: 1 }))
      .mockResolvedValueOnce(jsonResponse({ v: 2 }))
      .mockResolvedValue(jsonResponse({ detail: "rate limited" }, 503));
    render(<Poller />);
    expect(await screen.findByText("v=1")).toBeTruthy();
    expect(await screen.findByText("v=2")).toBeTruthy();         // never back to "loading"
    await act(() => new Promise((r) => setTimeout(r, 120)));       // later refreshes fail
    expect(screen.getByTestId("p").textContent).toBe("v=2");
    expect(vi.mocked(fetch).mock.calls.length).toBeGreaterThanOrEqual(3);
  });
});

describe("useLivePost (live recalculation)", () => {
  function Probe({ body }: { body: unknown }) {
    const { data, loading } = useLivePost<{ echo: number }>("/dcf", body, 200);
    return <span data-testid="o">{loading ? "loading" : `echo=${data?.echo}`}</span>;
  }
  it("debounces rapid edits into a single request with the latest assumptions", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => jsonResponse({ echo: JSON.parse(String(init?.body)).g }));
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<Probe body={{ g: 1 }} />);
    rerender(<Probe body={{ g: 2 }} />);
    rerender(<Probe body={{ g: 3 }} />);
    expect(screen.getByTestId("o").textContent).toBe("loading");
    await act(async () => { await vi.advanceTimersByTimeAsync(250); });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("o").textContent).toBe("echo=3");
  });
});
