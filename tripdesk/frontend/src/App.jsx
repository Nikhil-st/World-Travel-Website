import { useEffect, useState } from "react";
import { api, isLoggedIn, login, logout } from "./api.js";
import Leads from "./Leads.jsx";
import Bookings from "./Bookings.jsx";
import Dashboard from "./Dashboard.jsx";

function Login({ onDone }) {
  const [form, setForm] = useState({ username: "", password: "" });
  const [error, setError] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await login(form.username, form.password);
      onDone();
    } catch (err) {
      setError(err.message);
    }
  };
  return (
    <form className="login card" onSubmit={submit}>
      <h1>TripDesk</h1>
      <p className="muted">World Travel · Agent console</p>
      <label>Username<input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} autoFocus /></label>
      <label>Password<input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></label>
      {error && <p className="error">{error}</p>}
      <button className="primary">Sign in</button>
    </form>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(isLoggedIn());
  const [me, setMe] = useState(null);
  const [tab, setTab] = useState("leads");

  useEffect(() => {
    if (authed) api("/me/").then(setMe).catch(() => setAuthed(false));
  }, [authed]);

  if (!authed) return <Login onDone={() => setAuthed(true)} />;

  const toggleQueue = async () => setMe(await api("/me/", { method: "PATCH", body: { accepting_leads: !me.accepting_leads } }));

  return (
    <div className="shell">
      <aside className="nav">
        <div className="logo">TripDesk</div>
        {[["leads", "Lead queue"], ["bookings", "Bookings"], ["dashboard", "Performance"]].map(([k, label]) => (
          <button key={k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>{label}</button>
        ))}
        <div className="spacer" />
        {me && (
          <div className="me">
            <strong>{me.first_name || me.username}</strong>
            <span className="muted">{me.role}</span>
            <button className={me.accepting_leads ? "pill on" : "pill"} onClick={toggleQueue}>
              {me.accepting_leads ? "● Taking leads" : "○ Paused"}
            </button>
            <button className="link" onClick={() => { logout(); setAuthed(false); }}>Sign out</button>
          </div>
        )}
      </aside>
      <main className="content">
        {tab === "leads" && <Leads />}
        {tab === "bookings" && <Bookings />}
        {tab === "dashboard" && <Dashboard />}
      </main>
    </div>
  );
}
