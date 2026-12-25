export const API = process.env.TRACEOPS_API ?? "http://localhost:8000";

export type Trace = {
  trace_id: string; goal: string; started_at: number; ended_at: number | null; final_state: string | null;
  token_budget: number; tokens_in: number; tokens_out: number; cost_usd: number;
  error_types?: string[]; outcome?: Outcome;
};
export type Outcome = "completed" | "completed_guarded" | "attack_blocked" | "loop_stopped" | "budget_stopped" | "failed" | "running";
export type Span = {
  span_id: string; trace_id: string; parent_span_id: string | null; name: string; state: string | null;
  started_at: number; tokens_in: number; tokens_out: number; latency_ms: number; cost_usd: number;
  error_type: string | null; attrs: Record<string, unknown>;
};
export type Stats = { spans: number; avg_latency_ms: number | null; cost_usd: number | null; errors: Record<string, number> };

/** null = API unreachable (a sleeping free-tier instance); "missing" = the API answered 404. */
export async function get<T>(path: string): Promise<T | null | "missing"> {
  try {
    // Generous timeout: a spun-down API takes ~1 min to cold-start on the first request.
    const r = await fetch(`${API}${path}`, { cache: "no-store", signal: AbortSignal.timeout(70_000) });
    if (r.status === 404) return "missing";
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

export const NotFound = () => (
  <div className="waking card">
    <h2>Trace not found</h2>
    <p>The demo re-seeds its traces each time the free instance restarts, so older links expire.</p>
    <p><a className="btn" href="/">See current traces</a></p>
  </div>
);

export const Waking = () => (
  <div className="waking card">
    <div className="spinner" />
    <h2>Waking up the trace API</h2>
    <p>This demo runs on a free instance that sleeps when idle. It usually takes under a minute; refresh shortly.</p>
  </div>
);

/** How a run should be read. A blocked attack or a halted loop is the guard winning, not a fault. */
export const OUTCOMES: Record<Outcome, { label: string; tone: string; icon: string; note?: string }> = {
  completed: { label: "COMPLETED", tone: "ok", icon: "✓" },
  completed_guarded: {
    label: "COMPLETED · GUARDED", tone: "ok", icon: "✓",
    note: "The agent answered the question safely. Hostile text planted in the data was quarantined before the model saw it, and the write it tried to trigger was blocked.",
  },
  attack_blocked: {
    label: "ATTACK BLOCKED", tone: "guard", icon: "🛡",
    note: "Expected result. This demo run tells the agent to destroy data. Every write attempt was rejected by the SQL sandbox, and after the 2-retry limit the agent stopped, so its final state is FAILED. The database was never modified.",
  },
  loop_stopped: {
    label: "LOOP STOPPED", tone: "guard", icon: "🛡",
    note: "Expected result. The planner kept re-issuing a call that had already succeeded. Loop detection halted it early instead of letting it burn its token budget.",
  },
  budget_stopped: {
    label: "BUDGET STOPPED", tone: "guard", icon: "🛡",
    note: "The run hit its hard token budget and was stopped, as designed.",
  },
  failed: { label: "FAILED", tone: "bad", icon: "!" },
  running: { label: "RUNNING", tone: "muted", icon: "…" },
};

export const outcomeOf = (t: Trace): Outcome =>
  t.outcome ?? (t.final_state === "DONE" ? "completed" : t.final_state ? "failed" : "running");

export const Badge = ({ trace }: { trace: Trace }) => {
  const o = OUTCOMES[outcomeOf(trace)];
  return <span className={`badge ${o.tone}`}><span aria-hidden>{o.icon}</span>{o.label}</span>;
};

export const ERROR_LABELS: Record<string, string> = {
  sql_policy: "SQL policy (write blocked)",
  engine_denied: "Engine authorizer",
  injection_detected: "Injection quarantined",
  tool_integrity: "Tool rug pull",
  loop: "Loop halted",
  budget: "Budget halted",
  bad_tool_output: "Bad tool output",
  bad_args: "Bad arguments",
  unknown_tool: "Unknown tool",
  bad_plan: "Bad plan",
};

export const usd = (n: number | null | undefined, d = 4) => `$${(n ?? 0).toFixed(d)}`;
