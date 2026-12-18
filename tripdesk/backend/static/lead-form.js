// Lead capture with first-touch UTM attribution. No framework: keeps landing pages fast (Core Web Vitals).
(function () {
  const KEY = "wt_attribution";
  const params = new URLSearchParams(location.search);
  if (params.get("utm_source") && !sessionStorage.getItem(KEY)) {
    sessionStorage.setItem(KEY, JSON.stringify({
      utm_source: params.get("utm_source") || "",
      utm_medium: params.get("utm_medium") || "",
      utm_campaign: params.get("utm_campaign") || "",
    }));
  }
  const attribution = JSON.parse(sessionStorage.getItem(KEY) || "{}");

  document.querySelectorAll("[data-lead-form]").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const status = form.querySelector(".form-status");
      if (!form.reportValidity()) return;
      const data = Object.fromEntries(new FormData(form).entries());
      data.contact_consent = form.contact_consent.checked;
      data.passengers = Number(data.passengers || 1);
      Object.assign(data, attribution, { landing_page: location.pathname });
      const btn = form.querySelector("button");
      btn.disabled = true;
      status.textContent = "Sending…";
      try {
        const res = await fetch("/api/v1/public/leads/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        });
        const body = await res.json();
        if (res.ok) {
          status.textContent = `Thanks! Reference ${body.reference || ""}. A specialist will call you shortly.`;
          form.reset();
          window.dataLayer && window.dataLayer.push({ event: "generate_lead", lead_reference: body.reference });
        } else {
          const details = body.error && body.error.details;
          status.textContent = details ? Object.values(details).flat().join(" ") : "Please check the form and try again.";
        }
      } catch (err) {
        status.textContent = "Network error — please call us instead.";
      } finally {
        btn.disabled = false;
      }
    });
  });
})();
