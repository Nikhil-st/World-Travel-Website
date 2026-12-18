# TripDesk: travel booking website + agent platform

A full-stack Python project for a phone-first travel agency. Customers search destinations and book online. Agents in the US and India work leads, quote flights and send secure payment links. Staff manage every booking from one dashboard.

**Stack:** Python 3.12 · Django 5 · Django REST Framework · React 18 (Vite) · PostgreSQL · Redis · Docker · Nginx · GitHub Actions
**Quality:** 134 automated tests · ruff lint · `manage.py check --deploy` clean · OpenAPI docs · works fully offline (self-hosted fonts, no CDNs)

![Home page](docs/screenshots/01-home.png)

## Contents
- [Travel booking website](#travel-booking-website)
- [Agent platform](#agent-platform)
- [Run it](#run-it)
- [Project layout](#project-layout)
- [Engineering decisions](docs/ARCHITECTURE.md)

## Travel booking website

| | |
|---|---|
| ![Live search](docs/screenshots/02-live-search.png) | ![Booking form](docs/screenshots/04-booking-form.png) |
| ![Confirmation](docs/screenshots/05-confirmation.png) | ![All bookings](docs/screenshots/06-admin-bookings.png) |

**For customers**
- **Home page** with featured destinations, browse by trip type, and popular flight routes.
- **Search as you type:** an accessible dropdown (ARIA combobox, keyboard support) ranks results by relevance, so a name match comes before a description match. Typing "ke" puts Kerala first.
- **Search results** match every word across name, country, region, description and highlights. A place name means that place: "india beach" returns Goa and Kerala, not Bali (whose description mentions the "Indian Ocean"). Filters cover region, trip type and maximum price, with sorting and pagination.
- **Booking form** (name, email, destination, travel date, plus optional phone, travellers and requests). It shows a live price estimate, validates in plain language, accepts names in any language, blocks dates in the past or more than two years ahead, and includes a spam honeypot.
- **Confirmation page and HTML email** with the booking reference, summary and next steps.
- **Find my booking:** reference plus email opens the booking again, and the customer can request a cancellation online.

**For staff** (`/manage/bookings/`)
- Every booking in one place: search, status and date filters, live stats, an 8-week booking trend, top destinations and CSV export.
- A **booking detail page** that shows:
  - a status change form offering only the moves that are allowed (for example, a cancelled booking must be reopened before it can be confirmed);
  - an optional note to the customer and an "email the customer" switch;
  - the full history of who changed what, when and why;
  - internal notes that customers never see;
  - a log of every email sent, with a preview of exactly what the customer received.
- The same workflow powers the Django admin bulk actions, so history and emails are never skipped.
- **Destination management** in admin, with validated photo uploads (JPEG, PNG or WebP, at least 800×450, up to 5 MB, checked with Pillow and stored under random names). A destination without a photo shows an illustration.

**Security and reliability**
- Confirmation pages are tied to the booker's session, so guessing a `TB-XXXXXX` reference shows nothing.
- Booking and lookup forms are rate-limited per IP, using the real client IP behind Nginx.
- Post/Redirect/Get plus a 10-minute de-duplication: a refresh or double-click never creates two bookings.
- Price per person is snapshotted on each booking, so later edits to a destination don't change past bookings.
- If sending an email fails, the booking is still saved and the email log records the failure.
- CSV cells that start with `=`, `+`, `-` or `@` are escaped. The email preview is sandboxed. `next=` redirects are checked against our own host.
- Private pages are `noindex` and disallowed in robots.txt, and custom 404 and 500 pages are in place.

## Agent platform

![Staff booking detail](docs/screenshots/08-admin-booking-detail.png)

- **Lead capture** from SEO landing pages (`/flights/new-york-to-london/`). JSON-LD, canonical tags and a sitemap help search engines, and UTM attribution follows each lead through to revenue.
- **Lead routing:** each lead goes to the least-loaded agent, with a 15-minute response target, duplicate merging and SMS alerts.
- **React agent console:** lead queue, flight search across suppliers with the margin visible, passenger capture, and payment links. City names such as "Port of Spain" or "Thiruvananthapuram" are resolved to airport codes on the server.
- **Payments:** hosted checkout so card data never reaches our server, HMAC-signed webhooks with replay protection and idempotency, an amount cross-check, and a booking state machine with row locks and an audit trail.
- **Supplier adapters:** a deterministic mock GDS and an Amadeus adapter, queried in parallel with timeouts. A failing supplier is isolated and results are cached.
- **Analytics:** conversion funnel, first-response time, and revenue by channel and landing page.

## Run it

```bash
# 1. Backend: website, admin and API (http://localhost:8000)
cd backend
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # sample destinations, bookings, users
python manage.py runserver

# 2. Agent console, in a second terminal (http://localhost:5173/console/)
cd frontend && npm install && npm run dev

# Tests and lint
cd backend && pytest && ruff check .

# Production-like stack: Postgres, Redis, Gunicorn, Nginx
cp .env.example .env && docker compose up --build      # http://localhost
```

### Deploy to Render (one container)
`render.yaml` (repo root) is a Render Blueprint: a Docker web service built from `tripdesk/Dockerfile`
(React console + Django + Gunicorn, static files via WhiteNoise), a managed PostgreSQL database and a
Redis-compatible Key Value instance. The secret key and webhook secret are generated by Render; set
`DEMO_ADMIN_PASSWORD` / `DEMO_AGENT_PASSWORD` in the dashboard. Migrations run on every start and demo
data is seeded once into an empty database (`SEED_DEMO=1`).

**Demo logins:** admin `admin` / `WorldTravel@2026` · agents `priya`, `rahul`, `sarah` / `Agent@2026pass`

| URL | Page |
|---|---|
| `/` | Home page |
| `/destinations/` | Search destinations |
| `/book/` | Booking form |
| `/my-booking/` | Find my booking |
| `/manage/bookings/` | All bookings (staff; log in at `/admin/` first) |
| `/admin/` | Django admin: destinations, photos, bookings, email log, pricing rules |
| `/api/v1/docs/` | OpenAPI / Swagger |
| `/showcase/` | Interactive walkthrough of the agent flow |

Emails print to the terminal in development and are also listed on each booking's staff page.

## Project layout
```
backend/
  config/            settings (12-factor), URLs, security headers, error envelope
  apps/tours/        booking website: destinations, search, booking, self-service, staff workflow, emails
  apps/accounts/     custom user with roles (admin / agent / customer)
  apps/crm/          leads, routing, response targets, attribution, analytics
  apps/travel/       supplier adapters, pricing rules, flight search, city-to-airport resolver
  apps/bookings/     flight booking state machine, payment links, signed webhooks
  apps/catalog/      SEO flight pages, destination guides, sitemap
  templates/ static/ server-rendered pages, email templates, self-hosted fonts
  tests/             134 pytest tests
frontend/            React agent console
deploy/nginx.conf    reverse proxy, media, caching, rate limiting
docs/                ARCHITECTURE.md, screenshots
```
