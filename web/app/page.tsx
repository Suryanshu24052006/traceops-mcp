import { Badge, ERROR_LABELS, get, outcomeOf, usd, Waking, type Stats, type Trace } from "./lib";

export const dynamic = "force-dynamic";

export default async function Home() {
  const [traces, stats] = await Promise.all([get<Trace[]>("/traces?limit=100"), get<Stats>("/stats")]);
  if (!traces || !stats || traces === "missing" || stats === "missing") return <Waking />;

  const blocked = Object.values(stats.errors).reduce((a, b) => a + b, 0);
  const done = traces.filter((t) => t.final_state === "DONE").length;
  const stopped = traces.filter((t) => ["attack_blocked", "loop_stopped", "budget_stopped", "completed_guarded"].includes(outcomeOf(t))).length;
  const errors = Object.entries(stats.errors).sort((a, b) => b[1] - a[1]);
  const maxErr = Math.max(1, ...errors.map(([, n]) => n));

  return (
    <>
      <section className="hero">
        <div className="eyebrow">Model Context Protocol · Security · Observability</div>
        <h1>Every agent step, <span>traced and guarded.</span></h1>
        <p>
          AI agents query a database through a read-only MCP tool server. Prompt injection, tool poisoning and runaway
          loops are stopped by layered guards, and every step is recorded as a span with tokens, latency and cost.
        </p>
        <div className="tags">
          <span className="pill">3-layer read-only SQLite</span>
          <span className="pill">≤ 2 retries · loop detection</span>
          <span className="pill">pass^8 = 1.000 adversarial</span>
          <span className="pill">SHA-256 pinned tools</span>
        </div>
      </section>

      <div className="grid kpis">
        <div className="card kpi"><div className="label">Traces</div><div className="value">{traces.length}</div><div className="sub">{done} completed</div></div>
        <div className="card kpi"><div className="label">Spans recorded</div><div className="value">{stats.spans}</div><div className="sub">one per state visit</div></div>
        <div className="card kpi"><div className="label">Avg span latency</div><div className="value">{(stats.avg_latency_ms ?? 0).toFixed(1)}<small style={{ fontSize: 14, color: "var(--muted)" }}> ms</small></div><div className="sub">server-side</div></div>
        <div className="card kpi"><div className="label">Threats stopped</div><div className="value" style={{ color: "var(--accent-2)" }}>{blocked}</div><div className="sub">guard events in {stopped} runs</div></div>
        <div className="card kpi"><div className="label">Total cost</div><div className="value">{usd(stats.cost_usd, 3)}</div><div className="sub">per-model pricing</div></div>
      </div>

      <div className="grid two">
        <div className="card">
          <div className="section-title" style={{ marginTop: 0 }}><h2>Threats stopped</h2><span>by guard</span></div>
          <div className="bars">
            {errors.length === 0 && <span style={{ color: "var(--muted)" }}>No guard events yet.</span>}
            {errors.map(([k, n]) => (
              <div className="bar-row" key={k}>
                <span>{ERROR_LABELS[k] ?? k}</span>
                <div className="bar-track"><div className="bar-fill" style={{ width: `${(n / maxErr) * 100}%` }} /></div>
                <span className="mono" style={{ textAlign: "right" }}>{n}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="card">
          <div className="section-title" style={{ marginTop: 0 }}><h2>Defense in depth</h2><span>each layer alone blocks writes</span></div>
          <div className="layers">
            <div className="layer"><b>1</b><div><strong>Lexical policy.</strong> One SELECT only; no comments, stacking, PRAGMA or ATTACH.</div></div>
            <div className="layer"><b>2</b><div><strong>Read-only connection.</strong> <code>mode=ro</code> URI plus <code>query_only</code>.</div></div>
            <div className="layer"><b>3</b><div><strong>Engine authorizer.</strong> Allow-list of operations and a CPU step cap.</div></div>
          </div>
        </div>
      </div>

      <div className="section-title"><h2>Demo runs</h2><span>normal queries plus scripted attacks · click one for its span waterfall</span></div>
      <div className="traces">
        {traces.map((t) => {
          const used = t.tokens_in + t.tokens_out;
          const pct = Math.min(100, (used / Math.max(1, t.token_budget)) * 100);
          const ms = t.ended_at ? (t.ended_at - t.started_at) * 1000 : null;
          return (
            <a className="trace" key={t.trace_id} href={`/traces/${t.trace_id}`}>
              <Badge trace={t} />
              <div>
                <div className="goal">{t.goal}</div>
                <div className="meta">{t.trace_id.slice(0, 8)}{ms !== null && ` · ${ms.toFixed(0)} ms`} · state {t.final_state ?? "RUNNING"}</div>
              </div>
              <div className="meter">
                <div className="meter-top"><span>tokens</span><span>{used} / {t.token_budget}</span></div>
                <div className="meter-track"><div className="meter-fill" style={{ width: `${pct}%` }} /></div>
              </div>
              <div className="cost">{usd(t.cost_usd, 5)}</div>
              <span className="chev">›</span>
            </a>
          );
        })}
      </div>
    </>
  );
}
