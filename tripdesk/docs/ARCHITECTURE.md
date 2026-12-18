# Architecture & design decisions

## System overview
```
 Customer ──► Nginx ──► Django (Gunicorn) ──► PostgreSQL
   │   (TLS, gzip,       │  ├─ catalog   SSR SEO pages, JSON-LD, sitemap
   │    rate limit)      │  ├─ travel    search ─┬─► MockGDS adapter
   │                     │  │                    └─► Amadeus adapter (OAuth2, timeouts)
   │                     │  ├─ crm       leads, assignment, SLA, analytics ──► SMS / email
   │                     │  └─ bookings  FSM, payment links, webhooks, ticketing
   │                     └──► Redis (search cache, offer cache, throttling, token cache)
 Agent ──► React console (static, /console/) ──► REST API (JWT)
 Gateway (Stripe/Razorpay) ──► signed webhook ──► bookings
```

## The revenue flow
1. **Discover.** A customer lands on `/flights/new-york-to-london/` from Google. The page is server-rendered and cached, so it loads fast and Core Web Vitals stay healthy. It carries a TravelAgency, BreadcrumbList, FAQPage and AggregateOffer schema.
2. **Lead.** The callback form posts to `/api/v1/public/leads/`. The endpoint is rate-limited per IP, has a honeypot field, and requires explicit contact consent (TCPA). The phone number is normalised to E.164, and a repeat submission within 24h is merged into the open lead.
3. **Route.** The least-loaded available agent gets the lead and a 15-minute SLA clock starts. The customer and the agent both receive an SMS.
4. **Quote.** The agent searches all suppliers in parallel. Each result shows net fare, margin and customer price. The agent picks a fare and captures passengers exactly as on the passport.
5. **Hold & pay.** The booking stores an immutable snapshot of the offer. A signed, expiring payment link goes to the customer by email and SMS. The customer pays on the gateway's hosted page.
6. **Confirm.** The webhook arrives. The server verifies the signature and timestamp, records the event ID (exactly-once), and checks that the amount paid matches the quote. The booking then moves PAID → TICKETED, the lead becomes WON, and the confirmation is sent.
7. **Measure.** The analytics endpoint joins leads to ticketed revenue by source and landing page. The SEO team sees which pages make money, not just which pages get clicks.

## Booking website (apps/tours)
```
 Browser ──► home / search / destination ──► BookingForm ──► services.create_booking ──► TravelBooking
                 ▲ live suggestions                              │  (de-dup, snapshot price,
                 └── GET /api/v1/destinations/ (ranked)          │   history row, email + log, lead)
 Customer ──► /my-booking/ (ref + email, rate-limited) ──► confirmation ──► cancel request
 Staff ──► /manage/bookings/ ──► detail ──► services.change_status ──► history + HTML email + email log
```
- **One service owns status changes.** `change_status()` locks the row, checks the move against `ALLOWED_STATUS_CHANGES`, writes a `BookingStatusChange`, and emails the customer for the changes that matter to them. The staff page, the customer's cancellation request and the Django admin bulk actions all call it, so no route can skip the history or the email.
- **Server-rendered pages** for everything public. They load fast, can be indexed, and work without JavaScript. JS adds the live estimate, a double-click guard and search suggestions.
- **Search ranking.** Every word must match somewhere. A word that names a place filters on country or region only. Results are ordered by a `Case/When` rank: name starts with the text, then name contains it, then country or region, then description.
- **Post/Redirect/Get** after booking, plus a 10-minute de-duplication window.
- **Snapshots:** destination name and price per person are copied onto the booking.
- **Privacy:** the confirmation page needs the booker's session (or staff). Find-my-booking needs reference *and* email, returns the same message whichever one is wrong, and is rate-limited per IP. The IP comes from `X-Forwarded-For` only behind a configured number of trusted proxies.
- **Emails** are rendered from a table-based HTML template (it works in Gmail and Outlook) plus a plain-text part. Each one is stored in `EmailLog`, including failures, and staff can preview it in a sandboxed frame (`Content-Security-Policy: sandbox`).
- **Uploads** are opened with Pillow to verify they really are JPEG, PNG or WebP, checked for size and dimensions, and stored under a random name. Nginx serves `/media/` with `nosniff`.
- **Offline-safe:** fonts are self-hosted (SIL OFL) and there are no CDN dependencies, so the site works without internet.

## Key decisions
| Decision | Why |
|---|---|
| **Django + DRF** | Batteries included: admin for the operations and SEO teams, ORM, auth, migrations. Fast to ship for a small team |
| **SSR for public pages, React only for the console** | Public pages need SEO and speed, while the console needs rich interactivity. Each tool is used where it fits |
| **Adapter pattern for suppliers** | Adding Duffel, Sabre or a consolidator is one class. A failing supplier is isolated and never breaks search |
| **Explicit booking FSM + `select_for_update`** | Money and tickets cannot reach an impossible state, even when a webhook and an agent act at the same moment |
| **Offer snapshot on booking** | The customer pays exactly the price they were shown, which also protects the company in disputes |
| **Decimal for all money** | No floating-point rounding errors on fares, fees or margins |
| **Hosted checkout** | Card data never reaches our servers, which keeps PCI scope to the minimum (SAQ-A) |
| **HMAC webhooks + timestamp + event-ID ledger** | Blocks forged and replayed webhooks, and makes gateway retries harmless |
| **Configurable pricing rules in admin** | The business changes margins without a deploy |
| **Consistent error envelope** | `{"error": {"code", "message", "details"}}` keeps frontend error handling predictable |

## Security checklist (OWASP-aligned)
- JWT auth with short-lived access tokens and refresh rotation. Role-based permissions, and agents see only their own leads and bookings (object-level scoping)
- Input validation in serializers: IATA codes, dates, passenger counts, passport-safe names, phone numbers
- Throttling: global, a separate search budget, a per-IP lead-form limit, and an Nginx `limit_req` on top
- CSRF on server-rendered forms, `X-Frame-Options: DENY`, nosniff, Referrer-Policy, Permissions-Policy, plus HSTS and secure cookies when `DEBUG=0`
- XSS-safe JSON-LD (`</` escaped), Django auto-escaping, noindex on payment pages, `/pay/` disallowed in robots.txt
- Secrets only from environment variables, a non-root Docker user, and `manage.py check --deploy` in CI

## Scaling roadmap
1. **Celery + Redis workers** for SMS, email, ticketing and supplier calls, with retries and dead-letter handling. The service functions are already written so they can be wrapped as tasks.
2. **Read replicas and indexes.** Lead indexes on `(assigned_to, status)` and `(source, created_at)` already exist. Next: partition `LeadActivity` by month.
3. **Real-time console** with Django Channels (WebSockets) to push new leads instead of polling every 20s.
4. **Observability:** Sentry, structured JSON logs, Prometheus metrics (search latency per supplier, lead SLA breaches).
5. **More suppliers:** Duffel (NDC), hotels via Hotelbeds, car hire. All use the same adapter interface.
6. **Customer portal:** self-service changes, cancellations and refunds on top of the same booking FSM.
7. **Integrations:** CRM sync (HubSpot or Zoho), call tracking (Twilio Voice, click-to-call), and server-side GA4 events for offline conversions.
