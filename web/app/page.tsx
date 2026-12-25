import { cell, get, stateColor, Waking, type Trace } from "./lib";

export const dynamic = "force-dynamic";

export default async function Home() {
  const traces = await get<Trace[]>("/traces?limit=100");
  if (!traces) return <Waking />;
  return (
    <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
      <thead>
        <tr>{["trace", "goal", "state", "tokens in/out", "budget", "cost $"].map((h) => <th key={h} style={cell}>{h}</th>)}</tr>
      </thead>
      <tbody>
        {traces.map((t) => (
          <tr key={t.trace_id}>
            <td style={cell}><a href={`/traces/${t.trace_id}`}>{t.trace_id.slice(0, 8)}</a></td>
            <td style={cell}>{t.goal.slice(0, 60)}</td>
            <td style={{ ...cell, color: stateColor(t.final_state) }}>{t.final_state ?? "running"}</td>
            <td style={cell}>{t.tokens_in}/{t.tokens_out}</td>
            <td style={cell}>{t.token_budget}</td>
            <td style={cell}>{t.cost_usd.toFixed(5)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
