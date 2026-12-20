Transit is Built Right Now
The Big Picture — What's Running
When you do docker compose up, these processes start:

postgres        → your permanent database (PostgreSQL + PostGIS)
redis           → your live state and message broker
migrate         → runs DB migrations once, then exits
seed            → creates demo schools/operators/drivers, then exits
api             → FastAPI backend (your brain)
gps-worker      → dedicated worker that processes GPS from Redis Stream
worker          → Celery worker for FCM notifications
whatsapp-worker → Celery worker for WhatsApp messages
dispatcher      → claims and dispatches notification jobs (runs 2 copies)
dispatcher-2    → second dispatcher replica (leader election via Redis lock)
scheduler       → Celery beat, runs cleanup every 24h
admin-web       → Next.js fleet console (localhost:8080/admin)
tracking-web    → Next.js passenger board (localhost:8080)
gateway         → Caddy reverse proxy (the only thing on port 8080)

Copy

Insert at cursor
Everything talks through Caddy. The Flutter apps and WhatsApp connect to the same localhost:8080 (or your production domain).

The Two Types of Customers You Serve
Tenant type 1 — SCHOOL (e.g. Orchid Demo School)

Has students, guardians, buses, routes, a school calendar

Guardians get notifications via either a branded FCM app OR a dedicated WhatsApp number

School pays you a subscription

Tenant type 2 — PRIVATE_OPERATOR (e.g. Riverline Transit)

Has buses, routes, public stops, scheduled services

Passengers are anonymous — they find buses, scan QR codes, set reminders

Operator pays you a subscription; passengers pay nothing

Both types share the exact same backend, database, driver app, and GPS engine. The sector field on the tenant record controls which features are available.

Complete Scenario: A School Onboards
Here's exactly what happens step by step when a new school joins.

Step 1 — Platform admin creates the tenant
You (the platform admin) log in with the platform account and call:

POST /api/v1/platform/tenants
{ "name": "St. Mary's School", "sector": "SCHOOL", "login": "admin5", "password": "..." }

Copy

Insert at cursor
This runs in billing/platform.py. It creates a row in the tenants table and a staff row with role admin. The tenant starts as enabled=false — you flip it to true when they're ready.

Step 2 — School admin logs in and sets up their fleet
The school admin logs into the fleet console at localhost:8080/admin using admin5. Every API call they make goes through core/auth.py which:

Validates their Bearer token against the sessions table

Calls set_config('transit.tenant', ...) on the PostgreSQL connection — this activates Row-Level Security so they can only see their own data

The admin then creates:

Vehicles via POST /api/v1/admin/vehicles → transport/operations.py

Drivers (staff with role=driver) via the same module

Stops (shared public stops or their own private stops) via transport/catalog.py

A route with a polyline and ordered stops via transport/catalog.py

Services (recurring scheduled departures) via transport/operations.py

Step 3 — School admin adds students and guardians
Via sectors/school/enrollment.py:

Upload students via CSV or one by one

Add guardians with their WhatsApp number or app contact

Create assignments: "Student Arjun → Guardian +91XXXXXXXXXX → Morning service → Stop: Muthuvara"

The assignment is the key record. It says: this guardian should be notified when this bus approaches this specific stop on this service.

Step 4 — Driver starts the morning trip
The driver opens the Flutter driver app (apps/driver-mobile), signs in, sees their assigned services for today. They tap "Start while parked."

This calls POST /api/v1/driver/trips/start in transport/driver.py. The backend:

Checks the service is eligible today (right weekday, not cancelled, not a holiday)

Uses a PostgreSQL advisory lock to prevent two phones starting the same trip

Creates a row in the trips table

Returns a trip_id

The driver app stores this trip_id in secure storage and starts the Tracker in tracker.dart.

Step 5 — GPS flows from the driver's phone to the backend
Every 5–10 seconds, Tracker sends:

POST /api/v1/driver/trips/{trip_id}/location
{ latitude, longitude, accuracy_m, speed_mps, heading_deg, sequence, recorded_at }

Copy

Insert at cursor
In transport/driver.py, the backend:

Rate-limits to 90 GPS pings per minute per session

Validates: timestamp is fresh, sequence is increasing, movement is physically plausible

Checks if the bus is within 300m of an upcoming stop (to decide the return interval)

Writes the raw coordinate to the trips table (lat/lng/sequence/recorded_at)

Inserts a row into gps_pending table

Returns interval_seconds (5 if near a stop, 10 normal, 30 stationary)

Then transport/gps.py runs a Lua script in Redis that:

Updates trip:{trip_id} hash with the latest snapshot

Updates vehicle:{vehicle_id}:location key with TTL (expires after offline_age seconds)

Publishes to the trip:{trip_id} Redis Pub/Sub channel (this is what the WebSocket feeds)

Appends to the gps:processing Redis Stream

Step 6 — The GPS worker processes the raw fix
The gps-worker container runs app/workers/gps.py (a separate process). It reads from the gps:processing Redis Stream using a consumer group. For each GPS packet it:

Runs transport/progress.py → PostGIS query that projects the GPS point onto the route polyline and finds the bus's distance along the route (progress_m)

Runs progress.visits() → detects when the bus is within 70m of a stop and records a stop_visit

Runs notifications/matching.py → if the bus is approaching a stop within the configured threshold (default 300 seconds), creates a stop_event and inserts notification jobs into the outbox table

Updates the trips table with progress_m, speed_mps, matched=true

This is the decoupled architecture — the HTTP request returns instantly, the heavy PostGIS work happens asynchronously.

Step 7 — Guardians receive their notification
The dispatcher process (in workers/dispatcher.py) runs in a tight loop every second. It:

Acquires a Redis leader lock (only one of the two dispatcher replicas does work at a time)

Claims up to 50 pending outbox jobs using FOR UPDATE SKIP LOCKED

Groups FCM jobs by event+purpose+language and sends them to the deliver_fcm_batch Celery task

Sends WhatsApp jobs to the deliver Celery task on the whatsapp queue

The deliver task in workers/tasks.py does a final eligibility check right before sending:

Is the trip still active?

Is the GPS still fresh (LIVE)?

Has the bus not already passed the stop?

Is the guardian still verified and consented?

Is the notification not expired?

If all checks pass, it calls the FCM or WhatsApp provider. In development this is fake mode — it records the delivery without actually sending. In production you set FCM_MODE=live and WHATSAPP_MODE=live with real credentials.

Step 8 — Guardian tracks the bus live
If the guardian uses the WhatsApp chatbot, they text their school's dedicated number. The webhook in whatsapp/webhook.py receives it, routes it to whatsapp/conversation.py which:

Shows them a numbered list of their children's active buses

When they pick one, generates a time-limited tracking token (90 minutes)

Sends back a private link: https://yourdomain.com/school#TOKEN

That link opens the tracking web app which uses the token to open a school-specific WebSocket. The WebSocket in sectors/school/tracking.py validates the token against tracking_grants and streams live position.

If the guardian uses the branded FCM app, they get a push notification and can tap it to open the tracking screen directly.

How the Private Bus Side Works
A passenger opens the passenger app (apps/passenger-mobile). They:

Search for buses: pick Thrissur → Kecheri. The app calls GET /api/v1/public/buses/search in sectors/private_bus/discovery.py. This queries across all private operator tenants, finds services where both stops exist in the right order, and returns live ETAs if the bus is active.

Or scan a QR code on the bus. The QR contains a URL like https://yourdomain.com/b/KL-DEMO-01. The tracking web resolves this to the active trip via GET /api/v1/public/vehicles/{ref}.

Once they have a trip_id, the passenger app opens a WebSocket to /ws/public/trips/{trip_id} in realtime/feed.py. This pushes a full snapshot every time the Redis Pub/Sub channel fires (i.e. every GPS ping).

To set a reminder, they call POST /api/v1/passengers/journeys in sectors/private_bus/passengers.py. This creates a journey record linking their anonymous account to a specific stop on the active trip. The dispatcher will then deliver an FCM notification when the bus approaches.

The File Map — What Does What
File	What it does
backend/app/main.py	Wires all routers together, health checks, deep link endpoints
core/auth.py	Login, token refresh, session validation, rate limiting
core/db.py	DB engine, Redis client, tenant scope setter
transport/driver.py	Driver login, trip start/end, GPS ingestion endpoint
transport/gps.py	Redis publish + Redis Stream append after GPS commit
transport/progress.py	PostGIS segment matching, stop visit detection
transport/eta.py	ETA formula, freshness classification, sampling interval
transport/operations.py	Admin: vehicles, drivers, services, cancellations
transport/catalog.py	Admin: stops, routes, route geometry
notifications/matching.py	Creates stop_events and outbox jobs when bus approaches
workers/gps.py	Redis Stream consumer — runs progress + matching async
workers/dispatcher.py	Claims outbox jobs, sends to Celery queues
workers/tasks.py	Celery tasks: deliver FCM, deliver WhatsApp, cleanup
sectors/school/enrollment.py	Students, guardians, assignments, school calendar
sectors/school/tracking.py	School WebSocket with token-based guardian auth
sectors/private_bus/discovery.py	Public stop search, bus search, trip status
sectors/private_bus/passengers.py	Anonymous accounts, devices, journey subscriptions
sectors/private_bus/regular.py	Recurring journey preferences
whatsapp/webhook.py	Meta webhook verification and message routing
whatsapp/conversation.py	Full chatbot logic for both school and public numbers
billing/platform.py	Tenant onboarding, subscription plans, reconciliation
realtime/feed.py	Public WebSocket for passenger live tracking
apps/driver-mobile/lib/tracker.dart	GPS collection, adaptive sampling, offline buffer, upload
apps/driver-mobile/lib/main.dart	Driver app UI: login, service list, trip start/end
apps/passenger-mobile/lib/main.dart	Passenger app: search, journeys, tracking, settings
apps/passenger-mobile/lib/live_map.dart	MapLibre map widget with bus marker
apps/passenger-mobile/lib/trip_feed.dart	WebSocket client with reconnection logic