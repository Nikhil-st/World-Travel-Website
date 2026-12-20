// Home page search card: accessible tabs, trip-type rules, two-step "send me options" lead forms.
// Requests go to the same public lead API as the route pages, so they land in the agents' CRM queue.
(function () {
  "use strict";
  const card = document.querySelector(".search-card");
  if (!card) return;

  const tabs = [...card.querySelectorAll('[role="tab"]')];
  const panels = tabs.map((t) => document.getElementById(t.getAttribute("aria-controls")));

  function select(name, focus) {
    tabs.forEach((t, i) => {
      const on = t.dataset.tab === name;
      t.setAttribute("aria-selected", on);
      t.tabIndex = on ? 0 : -1;
      panels[i].hidden = !on;
      if (on && focus) t.focus();
    });
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => select(t.dataset.tab));
    t.addEventListener("keydown", (e) => {
      const keys = { ArrowRight: 1, ArrowLeft: -1, Home: -i, End: tabs.length - 1 - i };
      if (!(e.key in keys)) return;
      e.preventDefault();
      select(tabs[(i + keys[e.key] + tabs.length) % tabs.length].dataset.tab, true);
    });
  });

  // ?tab=stays from the header/footer links; same-page links switch without reloading
  const wanted = new URLSearchParams(location.search).get("tab");
  if (wanted && tabs.some((t) => t.dataset.tab === wanted)) select(wanted);
  document.querySelectorAll("[data-tab-link]").forEach((a) => {
    a.addEventListener("click", (e) => {
      e.preventDefault();
      select(a.dataset.tabLink);
      history.replaceState(null, "", `/?tab=${a.dataset.tabLink}#search`);
      card.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
    });
  });

  // Dates: no past dates; return/check-out never before departure
  const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  card.querySelectorAll("[data-min-today]").forEach((i) => (i.min = today));
  card.querySelectorAll("form").forEach((form) => {
    const dep = form.elements.depart_date, ret = form.elements.return_date;
    if (dep && ret) dep.addEventListener("change", () => {
      ret.min = dep.value || today;
      if (ret.value && ret.value < dep.value) ret.value = "";
    });
  });

  // Flights: trip type and swap
  const fl = document.getElementById("panel-flights");
  const returnField = fl.querySelector("[data-return]");
  fl.querySelectorAll('input[name="trip"]').forEach((r) => r.addEventListener("change", () => {
    const oneWay = fl.elements.trip.value === "oneway";
    returnField.hidden = oneWay;
    if (oneWay) fl.elements.return_date.value = "";
  }));
  fl.querySelector("[data-swap]").addEventListener("click", () => {
    const a = fl.elements.origin, b = fl.elements.destination;
    [a.value, b.value] = [b.value, a.value];
  });

  const DESCRIBE = {
    flights: (f) => `Flight request · ${{ round: "round trip", oneway: "one way", multi: "multi-city" }[f.elements.trip.value]}`,
    stays: (f) => `Hotel request · ${f.elements.rooms.value} room(s)`,
    cruises: (f) => `Cruise request · ${f.elements.nights.value}`,
  };

  function validate(fields) {
    for (const el of fields) {
      if (!el.checkValidity()) { el.reportValidity(); return false; }
    }
    return true;
  }

  card.querySelectorAll("[data-hero-lead]").forEach((form) => {
    const kind = form.dataset.heroLead;
    const step1 = [...form.querySelectorAll(".fields:not(.f-contact) input, .fields:not(.f-contact) select")];
    const contact = form.querySelector("[data-contact]");
    const status = form.querySelector("[data-status]");
    const searchRow = form.querySelector(".fields:not(.f-contact)");

    form.querySelector("[data-next]").addEventListener("click", () => {
      if (kind === "flights" && form.elements.trip.value !== "oneway" && !form.elements.return_date.value) {
        form.elements.return_date.required = true;
      }
      const ok = validate(step1);
      form.elements.return_date && (form.elements.return_date.required = kind === "stays");
      if (!ok) return;
      searchRow.classList.add("collapsed");
      contact.hidden = false;
      status.textContent = "";
      form.elements.full_name.focus();
    });
    form.querySelector("[data-back]").addEventListener("click", () => {
      contact.hidden = true;
      searchRow.classList.remove("collapsed");
      step1[0].focus();
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (contact.hidden) { form.querySelector("[data-next]").click(); return; }
      if (!validate([...contact.querySelectorAll("input:not(.hp)")])) return;
      const f = form.elements;
      const payload = {
        full_name: f.full_name.value.trim(),
        phone: f.phone.value.trim(),
        email: f.email.value.trim(),
        origin: f.origin ? f.origin.value.trim() : "",
        destination: f.destination.value.trim(),
        depart_date: f.depart_date.value || null,
        return_date: f.return_date && f.return_date.value ? f.return_date.value : null,
        passengers: Number(f.passengers.value || 1),
        cabin: f.cabin ? f.cabin.value : "ECONOMY",
        notes: DESCRIBE[kind](form),
        contact_consent: f.contact_consent.checked,
        website: f.website.value,
        landing_page: location.pathname,
      };
      try { Object.assign(payload, JSON.parse(sessionStorage.getItem("wt_attribution") || "{}")); } catch (_) { /* ignore */ }
      const btn = contact.querySelector('button[type="submit"]');
      btn.disabled = true;
      status.className = "hero-status";
      status.textContent = "Sending your request…";
      try {
        const res = await fetch("/api/v1/public/leads/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const body = await res.json().catch(() => ({}));
        if (res.ok) {
          status.className = "hero-status ok";
          status.textContent = `Thank you! Your request ${body.reference || ""} is with our team. A travel specialist will call you shortly.`;
          form.reset();
          contact.hidden = true;
          searchRow.classList.remove("collapsed");
          window.dataLayer && window.dataLayer.push({ event: "generate_lead", lead_reference: body.reference, lead_type: kind });
        } else {
          const details = body.error && body.error.details;
          status.className = "hero-status err";
          status.textContent = details ? Object.values(details).flat().join(" ") : "Please check the details and try again.";
        }
      } catch (_) {
        status.className = "hero-status err";
        status.textContent = "We couldn't send that just now. Please call us instead.";
      } finally {
        btn.disabled = false;
      }
    });
  });
})();
