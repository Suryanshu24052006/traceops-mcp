import { cell, get, stateColor, type Span, type Trace } from "../../lib";

export default async function TracePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { trace, spans } = await get<{ trace: Trace; spans: Span[] }>(`/traces/${encodeURIComponent(id)}`);
  const depth = (s: Span) => (s.parent_span_id ? 1 : 0);
  const maxLatency = Math.max(1, ...spans.map((s) => s.latency_ms));
  return (
    <>
      <p>
        {trace.goal} — <b style={{ color: stateColor(trace.final_state) }}>{trace.final_state}</b> ·{" "}
        {trace.tokens_in + trace.tokens_out}/{trace.token_budget} tokens · ${trace.cost_usd.toFixed(5)}
      </p>
      <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
        <thead>
          <tr>{["span", "state", "in/out", "latency", "cost $", "error"].map((h) => <th key={h} style={cell}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {spans.map((s) => (
            <tr key={s.span_id}>
              <td style={{ ...cell, paddingLeft: 10 + depth(s) * 18 }}>{s.name}</td>
              <td style={cell}>{s.state}</td>
              <td style={cell}>{s.tokens_in}/{s.tokens_out}</td>
              <td style={cell}>
                <span style={{ display: "inline-block", width: 80 * (s.latency_ms / maxLatency), height: 8, background: "#8ab4f8", marginRight: 6 }} />
                {s.latency_ms.toFixed(1)} ms
              </td>
              <td style={cell}>{s.cost_usd.toFixed(6)}</td>
              <td style={{ ...cell, color: s.error_type ? "#c5221f" : "#999" }}>{s.error_type ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
