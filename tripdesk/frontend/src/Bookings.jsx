import { useEffect, useState } from "react";
import { api } from "./api.js";
import { money, since } from "./format.js";

export default function Bookings() {
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(null);
  const load = () => api("/bookings/").then((d) => setRows(d.results));
  useEffect(() => { load(); }, []);

  const cancel = async (ref) => { await api(`/bookings/${ref}/cancel/`, { method: "POST", body: { reason: "Customer request" } }); load(); setOpen(null); };

  return (
    <div>
      <h2>Bookings</h2>
      <table className="offers">
        <thead><tr><th>Reference</th><th>Status</th><th>Route</th><th>Total</th><th>Margin</th><th>PNR</th><th>Created</th></tr></thead>
        <tbody>
          {rows.map((b) => {
            const segs = b.offer_snapshot.segments;
            return (
              <tr key={b.reference} onClick={() => setOpen(open?.reference === b.reference ? null : b)} className="clickable">
                <td><strong>{b.reference}</strong></td>
                <td><span className={`badge ${b.status}`}>{b.status.replace("_", " ")}</span></td>
                <td>{segs[0].origin} → {segs[segs.length - 1].destination}</td>
                <td>{money(b.total, b.currency)}</td>
                <td className="good">{money(Number(b.markup) + Number(b.service_fee))}</td>
                <td>{b.pnr || "—"}</td>
                <td>{since(b.created_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {open && (
        <div className="card">
          <h3>{open.reference} — audit trail</h3>
          <ul className="timeline">
            {open.events.map((e, i) => <li key={i}><span className="badge">{e.from_status} → {e.to_status}</span> {e.actor || "system"} · {new Date(e.created_at).toLocaleString()}</li>)}
          </ul>
          <ul>{open.passengers.map((p, i) => <li key={i}>{p.first_name} {p.last_name} ({p.pax_type}) {p.ticket_number && `· e-ticket ${p.ticket_number}`}</li>)}</ul>
          {["draft", "payment_pending"].includes(open.status) && <button onClick={() => cancel(open.reference)}>Cancel booking</button>}
        </div>
      )}
    </div>
  );
}
