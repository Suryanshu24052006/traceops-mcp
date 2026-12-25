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

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${API}${path}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

export const cell = { padding: "4px 10px", borderBottom: "1px solid #ddd", textAlign: "left" as const };
export const stateColor = (s: string | null) =>
  s === "DONE" ? "#137333" : s?.startsWith("HALTED") ? "#b06000" : s ? "#c5221f" : "#666";
