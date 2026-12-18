import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import { duration, money, since, slaLabel, time } from "./format.js";

const NEXT = { new: ["contacted", "lost"], contacted: ["lost"], quoted: ["lost", "contacted"], lost: ["contacted"], won: [] };

function QuoteBuilder({ lead, onBooked }) {
  const [q, setQ] = useState({ origin: lead.origin, destination: lead.destination, depart_date: lead.depart_date || "", adults: lead.passengers || 1, cabin: lead.cabin || "ECONOMY" });
  const [results, setResults] = useState(null);
  const [picked, setPicked] = useState(null);
  const [pax, setPax] = useState([{ pax_type: "ADT", title: "", first_name: "", last_name: "", date_of_birth: "" }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [link, setLink] = useState(null);
  const [places, setPlaces] = useState([]);
  useEffect(() => { api("/locations/").then((d) => setPlaces(d.results)).catch(() => {}); }, []);

  const search = async (e) => {
    e.preventDefault();
    setBusy(true); setError(""); setPicked(null);
    try { setResults(await api("/flights/search/", { params: q })); }
    catch (err) { setError(err.details ? Object.values(err.details).flat().join(" ") : err.message); }
    finally { setBusy(false); }
  };

  const book = async () => {
    setBusy(true); setError("");
    try {
      const b = await api("/bookings/", { method: "POST", body: { offer_id: picked.offer_id, lead_id: lead.id, passengers: pax } });
      const l = await api(`/bookings/${b.reference}/payment-link/`, { method: "POST" });
      setLink({ ...l, reference: b.reference, total: b.total });
      onBooked();
    } catch (err) { setError(err.details ? JSON.stringify(err.details) : err.message); }
    finally { setBusy(false); }
  };

  if (link)
    return (
      <div className="card success">
        <h3>Payment link sent ✓</h3>
        <p>Booking <strong>{link.reference}</strong> · {money(link.total)} · held until {new Date(link.expires_at).toLocaleString()}</p>
        <div className="row"><input readOnly value={link.url} /><button onClick={() => navigator.clipboard.writeText(link.url)}>Copy</button></div>
        <p className="muted">Sent to the customer by email + SMS. The booking auto-tickets when the payment webhook arrives.</p>
      </div>
    );

  return (
    <div className="card">
      <h3>Build a quote</h3>
      <form className="quote-form" onSubmit={search}>
        <label className="place">From<input value={q.origin} onChange={(e) => setQ({ ...q, origin: e.target.value })} maxLength={100} placeholder="City or airport, e.g. New York" list="places" /></label>
        <label className="place">To<input value={q.destination} onChange={(e) => setQ({ ...q, destination: e.target.value })} maxLength={100} placeholder="City or airport, e.g. Port of Spain" list="places" /></label>
        <datalist id="places">{places.map((p) => <option key={p} value={p} />)}</datalist>
        <label className="wide">Depart<input type="date" value={q.depart_date} onChange={(e) => setQ({ ...q, depart_date: e.target.value })} /></label>
        <label>Adults<input type="number" min={1} max={9} value={q.adults} onChange={(e) => setQ({ ...q, adults: e.target.value })} /></label>
        <label className="wide">Cabin<select value={q.cabin} onChange={(e) => setQ({ ...q, cabin: e.target.value })}>
          {["ECONOMY", "PREMIUM_ECONOMY", "BUSINESS", "FIRST"].map((c) => <option key={c} value={c}>{c.replace("_", " ").toLowerCase()}</option>)}
        </select></label>
        <button className="primary" disabled={busy}>{busy ? "Searching…" : "Search fares"}</button>
      </form>
      {error && <p className="error">{error}</p>}
      {results && (
        <>
          <p className="muted">{results.count} fares · {results.source === "cache" ? "served from cache" : "live from suppliers"}</p>
          <table className="offers">
            <thead><tr><th>Airline</th><th>Depart</th><th>Duration</th><th>Stops</th><th>Net</th><th>Margin</th><th>Customer pays</th><th /></tr></thead>
            <tbody>
              {results.offers.slice(0, 10).map((o) => (
                <tr key={o.offer_id} className={picked?.offer_id === o.offer_id ? "picked" : ""}>
                  <td>{o.carrier_name}<div className="muted">{o.segments.map((s) => s.flight_number).join(" · ")}</div></td>
                  <td>{time(o.segments[0].depart_at)}</td>
                  <td>{duration(o.duration_minutes)}</td>
                  <td>{o.stops || "Nonstop"}</td>
                  <td>{money(Number(o.base_fare) + Number(o.taxes))}</td>
                  <td className="good">{money(Number(o.markup) + Number(o.service_fee))}</td>
                  <td><strong>{money(o.total)}</strong>{o.seats_left < 4 && <div className="bad small">{o.seats_left} seats left</div>}</td>
                  <td><button onClick={() => setPicked(o)}>Select</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {picked && (
        <div className="pax">
          <h4>Passengers (exactly as on passport)</h4>
          {pax.map((p, i) => (
            <div className="row" key={i}>
              <select value={p.pax_type} onChange={(e) => setPax(pax.map((x, j) => (j === i ? { ...x, pax_type: e.target.value } : x)))}>
                <option value="ADT">Adult</option><option value="CHD">Child</option><option value="INF">Infant</option>
              </select>
              {["first_name", "last_name"].map((f) => (
                <input key={f} placeholder={f.replace("_", " ")} value={p[f]} onChange={(e) => setPax(pax.map((x, j) => (j === i ? { ...x, [f]: e.target.value } : x)))} />
              ))}
              <input type="date" value={p.date_of_birth} onChange={(e) => setPax(pax.map((x, j) => (j === i ? { ...x, date_of_birth: e.target.value } : x)))} />
            </div>
          ))}
          <div className="row">
            <button onClick={() => setPax([...pax, { pax_type: "ADT", title: "", first_name: "", last_name: "", date_of_birth: "" }])}>+ Passenger</button>
            <button className="primary" disabled={busy} onClick={book}>Hold fare & send payment link · {money(picked.total)}</button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function Leads() {
  const [leads, setLeads] = useState([]);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [active, setActive] = useState(null);
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    const data = await api("/leads/", { params: { status: filter, q: search } });
    setLeads(data.results);
  }, [filter, search]);

  useEffect(() => { load(); const t = setInterval(load, 20000); return () => clearInterval(t); }, [load]);

  const open = async (id) => setActive(await api(`/leads/${id}/`));
  const move = async (status) => { setActive(await api(`/leads/${active.id}/transition/`, { method: "POST", body: { status } })); load(); };
  const addNote = async (kind) => { if (!note.trim()) return; setActive(await api(`/leads/${active.id}/note/`, { method: "POST", body: { message: note, kind } })); setNote(""); };

  return (
    <div className="split">
      <section className="list">
        <header className="row">
          <h2>Lead queue</h2>
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">All</option>{["new", "contacted", "quoted", "won", "lost"].map((s) => <option key={s}>{s}</option>)}
          </select>
        </header>
        <input placeholder="Search name, phone, email" value={search} onChange={(e) => setSearch(e.target.value)} />
        {leads.map((l) => {
          const sla = slaLabel(l);
          return (
            <button key={l.id} className={`lead ${active?.id === l.id ? "active" : ""}`} onClick={() => open(l.id)}>
              <div className="row between"><strong>{l.full_name}</strong><span className={`badge ${l.status}`}>{l.status}</span></div>
              <div className="row between muted"><span>{l.origin} → {l.destination} · {l.passengers} pax</span><span>{since(l.created_at)}</span></div>
              {sla && <span className={`badge ${sla.cls}`}>{sla.text}</span>}
            </button>
          );
        })}
      </section>
      <section className="detail">
        {!active ? <p className="muted center">Select a lead to start working it.</p> : (
          <>
            <div className="card">
              <div className="row between">
                <div>
                  <h2>{active.full_name}</h2>
                  <p><a href={`tel:${active.phone}`}>{active.phone}</a> · {active.email || "no email"}</p>
                  <p className="muted">Source: {active.source}{active.utm_campaign && ` / ${active.utm_campaign}`} · Landing: {active.landing_page || "—"}</p>
                </div>
                <div className="row">{NEXT[active.status].map((s) => <button key={s} onClick={() => move(s)}>Mark {s}</button>)}</div>
              </div>
              <div className="row">
                <input placeholder="Log a call outcome or note…" value={note} onChange={(e) => setNote(e.target.value)} />
                <button onClick={() => addNote("call")}>Log call</button>
                <button onClick={() => addNote("note")}>Add note</button>
              </div>
            </div>
            {["contacted", "quoted"].includes(active.status) && <QuoteBuilder key={active.id} lead={active} onBooked={() => { open(active.id); load(); }} />}
            {active.status === "new" && <p className="muted">Call the customer and mark them contacted to start quoting.</p>}
            <div className="card">
              <h3>Timeline</h3>
              <ul className="timeline">
                {active.activities.map((a) => <li key={a.id}><span className="badge">{a.kind}</span> {a.message} <span className="muted">— {a.actor || "system"}, {since(a.created_at)}</span></li>)}
              </ul>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
