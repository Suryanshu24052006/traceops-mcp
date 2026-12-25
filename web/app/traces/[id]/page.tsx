import { Badge, ERROR_LABELS, get, NotFound, OUTCOMES, outcomeOf, usd, Waking, type Span, type Trace } from "../../lib";

export const dynamic = "force-dynamic";

const STATES = ["PLAN", "GUARD", "EXECUTE", "VALIDATE", "RECOVER"] as const;

export default async function TracePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const data = await get<{ trace: Trace; spans: Span[] }>(`/traces/${encodeURIComponent(id)}`);
  if (data === "missing") return <NotFound />;
  if (!data) return <Waking />;
  const { trace, spans } = data;

  const t0 = Math.min(...spans.map((s) => s.started_at));
  const t1 = Math.max(...spans.map((s) => s.started_at + s.latency_ms / 1000));
  const span = Math.max(1e-6, t1 - t0);
  const steps = spans.filter((s) => s.parent_span_id);
  const errs = steps.filter((s) => s.error_type);
  const used = trace.tokens_in + trace.tokens_out;
  const wall = trace.ended_at ? (trace.ended_at - trace.started_at) * 1000 : span * 1000;

  return (
    <>
      <a className="back" href="/">← All traces</a>
      <div className="detail-head">
        <Badge trace={trace} />
        <h1>{trace.goal}</h1>
      </div>
      <div className="trace-id">trace {trace.trace_id} · final state {trace.final_state}</div>
      {OUTCOMES[outcomeOf(trace)].note && (
        <div className={`callout ${OUTCOMES[outcomeOf(trace)].tone === "ok" ? "ok" : ""}`}>
          <span className="ico" aria-hidden>{OUTCOMES[outcomeOf(trace)].icon}</span>
          <div><b>{OUTCOMES[outcomeOf(trace)].tone === "guard" ? "Guardrail worked" : "Safe completion"}</b><p>{OUTCOMES[outcomeOf(trace)].note}</p></div>
        </div>
      )}

      <div className="grid kpis k4">
        <div className="card kpi"><div className="label">Wall time</div><div className="value">{wall.toFixed(1)}<small style={{ fontSize: 14, color: "var(--muted)" }}> ms</small></div><div className="sub">{steps.length} spans</div></div>
        <div className="card kpi"><div className="label">Tokens</div><div className="value">{used}</div><div className="sub">{trace.tokens_in} in · {trace.tokens_out} out · budget {trace.token_budget}</div></div>
        <div className="card kpi"><div className="label">Cost</div><div className="value">{usd(trace.cost_usd, 5)}</div><div className="sub">priced per model</div></div>
        <div className="card kpi"><div className="label">Guard events</div><div className="value" style={{ color: errs.length ? "var(--accent-2)" : "var(--ok)" }}>{errs.length}</div><div className="sub">{errs.length ? [...new Set(errs.map((e) => ERROR_LABELS[e.error_type!] ?? e.error_type))].join(", ") : "clean run"}</div></div>
      </div>

      <div className="card">
        <div className="section-title" style={{ marginTop: 0 }}><h2>State machine path</h2><span>PLAN → GUARD → EXECUTE → VALIDATE, with RECOVER on failure</span></div>
        <div className="flow">
          {steps.map((s) => (
            <span key={s.span_id} style={{ display: "contents" }}>
              <span className={`step ${s.error_type ? "err" : ""}`} title={s.error_type ?? ""}>{s.state ?? s.name}</span>
              <span className="arrow">→</span>
            </span>
          ))}
          <span className="step end">{trace.final_state}</span>
        </div>
      </div>

      <div className="card" style={{ marginTop: 14 }}>
        <div className="section-title" style={{ marginTop: 0 }}>
          <h2>Span waterfall</h2>
          <div className="legend">
            {STATES.map((s) => <span key={s}><i className={`wf-bar ${s}`} style={{ position: "static" }} />{s}</span>)}
            <span><i className="wf-bar err" style={{ position: "static" }} />error</span>
          </div>
        </div>
        <div className="wf">
          <div className="wf-head"><span>span</span><span>timeline</span><span style={{ textAlign: "right" }}>latency</span><span>error</span></div>
          {spans.map((s) => {
            const left = ((s.started_at - t0) / span) * 100;
            const width = Math.max(0.6, ((s.latency_ms / 1000) / span) * 100);
            const cls = s.error_type ? "err" : s.parent_span_id ? s.state ?? "" : "root";
            return (
              <div className="wf-row" key={s.span_id}>
                <div className={`wf-name ${s.parent_span_id ? "child" : ""}`}>
                  {s.name}
                  {typeof s.attrs?.tool === "string" && <span className="st">{s.attrs.tool as string}</span>}
                </div>
                <div className="wf-track">
                  <div className={`wf-bar ${cls}`} style={{ left: `${Math.min(left, 99.4)}%`, width: `${Math.min(width, 100 - left)}%` }} />
                </div>
                <div className="wf-lat">{s.latency_ms.toFixed(2)} ms</div>
                <div>{s.error_type ? <span className="badge bad">{s.error_type}</span> : <span style={{ color: "var(--faint)" }}>—</span>}</div>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}
