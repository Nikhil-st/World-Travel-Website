import { useEffect, useState } from "react";
import { api } from "./api.js";
import { money } from "./format.js";

function Stat({ label, value, hint }) {
  return <div className="stat card"><span className="muted">{label}</span><strong>{value}</strong>{hint && <span className="muted small">{hint}</span>}</div>;
}

export default function Dashboard() {
  const [d, setD] = useState(null);
  const [days, setDays] = useState(30);
  useEffect(() => { api("/analytics/summary/", { params: { days } }).then(setD); }, [days]);
  if (!d) return <p className="muted">Loading…</p>;
  const f = d.funnel;
  const steps = [["Leads", f.total], ["Contacted", f.contacted], ["Quoted", f.quoted], ["Booked", f.won]];
  const maxLeads = Math.max(...d.by_source.map((s) => s.leads), 1);

  return (
    <div>
      <header className="row between">
        <h2>Performance</h2>
        <select value={days} onChange={(e) => setDays(e.target.value)}>{[7, 30, 90].map((n) => <option key={n} value={n}>Last {n} days</option>)}</select>
      </header>
      <div className="stats">
        <Stat label="Lead → booking" value={`${d.conversion_rate}%`} />
        <Stat label="Avg first response" value={d.avg_first_response_minutes ? `${d.avg_first_response_minutes} min` : "—"} hint="target ≤ 15 min" />
        <Stat label="SLA breaches" value={f.sla_breaches} />
        <Stat label="Ticketed revenue" value={money(d.revenue)} hint={`margin ${money(d.gross_margin)}`} />
      </div>
      <div className="grid2">
        <div className="card">
          <h3>Funnel</h3>
          {steps.map(([label, n]) => (
            <div key={label} className="bar-row"><span>{label}</span><div className="bar"><div style={{ width: `${(100 * n) / Math.max(f.total, 1)}%` }} /></div><strong>{n}</strong></div>
          ))}
        </div>
        <div className="card">
          <h3>Channel → bookings (for SEO & marketing)</h3>
          {d.by_source.map((s) => (
            <div key={s.source} className="bar-row"><span>{s.source}</span><div className="bar"><div style={{ width: `${(100 * s.leads) / maxLeads}%` }} /></div><strong>{s.leads}</strong><span className="muted small">{s.conversion}% conv</span></div>
          ))}
        </div>
        <div className="card">
          <h3>Top landing pages</h3>
          <table><tbody>{d.top_landing_pages.map((p) => <tr key={p.landing_page}><td>{p.landing_page}</td><td>{p.leads} leads</td><td>{p.won} won</td></tr>)}</tbody></table>
        </div>
        <div className="card">
          <h3>Agent leaderboard</h3>
          <table><tbody>{d.agents.map((a) => <tr key={a.assigned_to__username}><td>{a.assigned_to__username}</td><td>{a.leads} leads</td><td>{a.won} booked</td></tr>)}</tbody></table>
        </div>
      </div>
    </div>
  );
}
