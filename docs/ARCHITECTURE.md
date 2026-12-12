# Architecture

Caddy serves the passenger board and fleet console from a single origin. FastAPI handles the shared transport engine, two sector-specific sets of permissions, versioned HTTP APIs and WebSockets. The Flutter clients use the shared Dart HTTP client and the same API as the simulator.

## From a GPS fix to an alert

1. A driver signs in and starts a scheduled service. The transaction binds its service date, vehicle, driver, route version and staff session. Advisory locks and uniqueness constraints serialize competing starts.
2. The GPS endpoint locks the trip. It checks the device timestamp, order, accuracy and displacement. PostGIS matches candidate segments using distance, previous progress, elapsed time and optional heading. Along-route distance, smoothed speed and dwell assumptions determine ETAs. Replayed offline samples cannot create live alerts.
3. PostgreSQL writes the latest checkpoint, stop visits, unique approach event and eligible delivery jobs together. School recipients require a matching assignment and enabled guardian consent. Private recipients may have a one-time or recurring alert. Shared event, channel, recipient and purpose keys suppress overlap.
4. After commit, Redis publishes the sequence. WebSockets read authorized snapshots at connection, on a signal and on heartbeat. Ending a trip clears position, cancels remaining alerts and closes tracking. The school feed rechecks the guardian, assignment, session and active trip.
5. The dispatcher claims durable work using expiring leases. Separate Celery queues handle FCM, WhatsApp and maintenance. The dispatcher groups FCM work by event, purpose and language within each claim of up to 50 jobs. HTTP v1 sends use four concurrent tasks per batch, with an independent transaction and result for each installation. A worker checks current eligibility, freshness, expiry, progress and rate limits immediately before the provider call. Acceptance and provider delivery updates have separate fields. A worker can lose a response after a provider accepts a request. See the operational limits below.
6. Signed WhatsApp requests enter an idempotent inbox. The dispatcher processes commands in sender order within the receiving channel. The conversation state change and outbound reply are committed together. A separate worker delivers replies.

## Deployment boundaries

Development uses one Compose host with PostGIS, Redis, Caddy, API, two web servers, workers, dispatcher and scheduler. Migrations and seeding use the owner role. Application processes use a non-owner runtime role and set a tenant context per transaction for scoped reads and writes. Directory and credential lookup views have deliberately narrow projections. Anonymous discovery covers enabled private operators. The school exchange issues an HTTP-only cookie for a specific trip and guardian entitlement.

Route geometry and timetable are independent of a physical bus. Published versions remain available to existing trips. Reassigning a departure changes its future vehicle and driver. A permanent QR identifies a vehicle and resolves to its actual active trip. The service date follows the institution’s timezone at start and persists across midnight.

[Data model](DATA_MODEL.md) · [API contracts](API.md) · [Operations](OPERATIONS.md)
