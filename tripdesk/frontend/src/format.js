export const money = (v, cur = "USD") =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: cur }).format(Number(v || 0));

export const duration = (m) => `${Math.floor(m / 60)}h ${m % 60}m`;

export const time = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export function since(iso) {
  const mins = Math.round((Date.now() - new Date(iso)) / 60000);
  if (mins < 60) return `${mins}m ago`;
  if (mins < 1440) return `${Math.round(mins / 60)}h ago`;
  return `${Math.round(mins / 1440)}d ago`;
}

export function slaLabel(lead) {
  if (lead.status !== "new" || !lead.sla_due_at) return null;
  const mins = Math.round((new Date(lead.sla_due_at) - Date.now()) / 60000);
  return mins >= 0 ? { text: `${mins}m to SLA`, cls: "warn" } : { text: `SLA +${-mins}m`, cls: "bad" };
}
