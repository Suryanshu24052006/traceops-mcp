export const API = process.env.TRACEOPS_API ?? "http://localhost:8000";

export type Trace = {
  trace_id: string; goal: string; started_at: number; ended_at: number | null; final_state: string | null;
  token_budget: number; tokens_in: number; tokens_out: number; cost_usd: number;
};
export type Span = {
  span_id: string; trace_id: string; parent_span_id: string | null; name: string; state: string | null;
  started_at: number; tokens_in: number; tokens_out: number; latency_ms: number; cost_usd: number;
  error_type: string | null; attrs: Record<string, unknown>;
};

/** Returns null instead of throwing, so a sleeping free-tier API renders a "waking up" note. */
export async function get<T>(path: string): Promise<T | null> {
  try {
    // Generous timeout: a spun-down API takes ~1 min to cold-start on the first request.
    const r = await fetch(`${API}${path}`, { cache: "no-store", signal: AbortSignal.timeout(70_000) });
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

export const Waking = () => (
  <p style={{ color: "#b06000" }}>Trace API unreachable or waking up from idle. Refresh in a minute.</p>
);

export const cell = { padding: "4px 10px", borderBottom: "1px solid #ddd", textAlign: "left" as const };
export const stateColor = (s: string | null) =>
  s === "DONE" ? "#137333" : s?.startsWith("HALTED") ? "#b06000" : s ? "#c5221f" : "#666";
