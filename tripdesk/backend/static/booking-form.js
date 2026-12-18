// Live price estimate + double-submit guard for the booking form. Works without JS too.
(function () {
  document.querySelectorAll("[data-booking-form]").forEach((form) => {
    const dest = form.querySelector("select[name=destination]");
    const pax = form.querySelector("input[name=travellers]");
    const out = form.querySelector("[data-est]");
    const note = form.querySelector("[data-est-note]");
    const money = (n, cur) => new Intl.NumberFormat("en-US", { style: "currency", currency: cur || "USD", maximumFractionDigits: 0 }).format(n);

    function update() {
      const opt = dest && dest.selectedOptions[0];
      const price = opt && Number(opt.dataset.price);
      const n = Math.min(Math.max(parseInt(pax.value, 10) || 1, 1), 20);
      if (!price) { out.textContent = "—"; note.textContent = "Choose a destination to see the estimate"; return; }
      out.textContent = money(price * n, opt.dataset.currency);
      note.textContent = `${n} traveller${n > 1 ? "s" : ""} × ${money(price, opt.dataset.currency)} · ${opt.dataset.days} days`;
    }
    dest && dest.addEventListener("change", update);
    pax && pax.addEventListener("input", update);
    update();

    form.addEventListener("submit", () => {
      const btn = form.querySelector("[data-submit]");
      // let the browser send the form first, then lock the button so a double-click can't send it twice
      setTimeout(() => { btn.disabled = true; btn.textContent = "Sending…"; }, 0);
    });
  });
})();
