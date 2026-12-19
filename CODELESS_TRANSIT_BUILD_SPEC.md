# Codeless Transit — Master build specification and AI coding-agent prompt

**Baseline:** v1.1 | 2026-12-19 | Kerala-first | School transport and privately operated route buses only

## 0. Instructions to the implementation agent

Act as the lead full-stack engineer. Build the repository described here, not merely a design document or static mockup. Prioritize a runnable, tested vertical slice and then complete the remaining modules. Use existing repository conventions if a repository already exists; inspect it before editing and preserve working functionality. Do not silently omit requirements, invent credentials, mark stubs as implemented, or replace working services with hardcoded sample responses. Record assumptions, unresolved requirements and implementation status in `docs/IMPLEMENTATION_STATUS.md`. Use synthetic data only in development. Do not send real messages or collect real student/driver data during tests. No paid services, cloud provisioning, app-store publishing or live messaging without explicit authorization.

**Primary deliverable:** a monorepo with a functioning FastAPI backend, PostgreSQL/PostGIS migrations, Redis, durable notification worker, Next.js administration and tracking web interfaces, two Flutter apps, seed fixtures, automated tests, Docker Compose, and documentation. A clean checkout must start its complete local server environment with `docker compose up --build` (Docker Compose v2). Default mode must work without external credentials using deterministic fake delivery adapters and GPS simulation. Implement real FCM and WhatsApp adapters behind explicit configuration; no fake-success fallback in production.

Work in milestones; each milestone must compile, migrate and pass applicable tests. Prefer straightforward modular monolith patterns over distributed-system complexity. Pin compatible dependency and image versions; commit lockfiles. Verify installed SDK versions and current platform requirements before choosing package versions. Avoid speculative frameworks, premature microservices, AI models, GPUs, Kafka and Kubernetes. Do not run destructive database operations against existing data. Use English identifiers and bilingual user-facing strings. Finish with commands actually run, test results, blockers and a list of remaining tasks.

## 1. Product scope and non-negotiable decisions

| Area | Decision |
|---|---|
| Paying customers | Schools and private bus operators; institutional SaaS, not passenger subscriptions |
| Sectors | SCHOOL and PRIVATE_OPERATOR; no KSRTC/government bus integration |
| Core | One FastAPI codebase, one initial PostgreSQL/PostGIS cluster, Redis and shared worker |
| Tracking | Authorized driver's smartphone GPS during active trips only; no new dedicated tracking hardware |
| Schools | One channel per school, either a branded guardian app with FCM or a dedicated platform-managed WhatsApp number with private browser tracking |
| Private occasional rider | Smart vehicle QR → one-time WhatsApp destination reminder or passenger app |
| Private regular rider | Free Flutter Android/iOS app, anonymous passenger account, saved journeys and FCM |
| Driver | One Flutter Android and iOS app for both sectors with active-trip background location |
| Admin | One Next.js responsive portal with platform, school and operator roles |
| Tracking web | One Next.js responsive site for private bus public tracking, authorized school tracking and smart links |
| Messaging | One public WhatsApp number and one per WhatsApp school, with FCM for app users |
| Languages | English and Malayalam from first usable release; extensible localization |
| Exclusions | RFID, attendance, child GPS, passenger GPS, student safety certification, fare collection, ads, passenger payments, AI chatbot, transfer journey planning, government bus services |

The system reports the assigned vehicle's location, not proof that a child or passenger is on board. Never claim a student arrived safely. It complements, not replaces, legally mandated vehicle tracking equipment. Review school agreements, data protection duties, MVD rules and provider policies before live deployment.

## 2. Logical architecture

```mermaid
flowchart TB
  D[Flutter Driver Android/iOS] -->|Authenticated GPS HTTPS| API[FastAPI modular monolith]
  A[Next.js Admin] --> API
  P[Flutter Passenger Android/iOS] --> API
  W[Next.js Tracking and QR web] --> API
  M[Meta webhook: School and Public numbers] --> API
  API --> PG[(PostgreSQL + PostGIS)]
  API --> R[(Redis live state and pub/sub)]
  API --> E[Route progress and stop event engine]
  E --> PG
  PG --> O[Durable outbox dispatcher]
  O --> Q[Redis broker / Celery workers]
  Q --> F[FCM via APNs on iOS]
  Q --> S[WhatsApp School adapter]
  Q --> T[WhatsApp Public adapter]
  F --> P
  F --> B[Branded guardian app]
  B --> API
  S --> G[Authorized guardians]
  T --> H[Temporary passengers]
  R --> WS[Authenticated/public scoped WebSocket gateway]
  WS --> W
  WS --> P
```

API owns authorization, tenant boundaries and validation. Core transport generates domain events without knowing channel or passenger category. Sector handlers match recipients. Outbox + worker owns dispatch. Redis is a rebuildable cache, not authoritative business state. Provider calls never occur inside GPS request transactions. Separate FCM and WhatsApp queues prevent paid messaging delays from blocking app alerts.

## 3. Repository layout

```text
codeless-transit/
  README.md
  AGENTS.md
  .env.example
  .gitignore
  compose.yaml
  Makefile
  backend/
    Dockerfile
    pyproject.toml
    alembic.ini
    migrations/
    app/
      main.py
      core/                 # settings, DB, Redis, errors, auth, tenancy, RBAC, logging
      transport/            # vehicles, drivers, stops, routes, services, trips, gps, eta
      sectors/
        school/             # students, guardians, assignments, calendar
        private_bus/        # discovery, QR, passengers, journeys
      notifications/        # events, matching, outbox, dispatcher, tasks, templates
        providers/          # base, fake, fcm, whatsapp
      whatsapp/             # webhooks, signature validation, channel routing, chat state
      realtime/             # WebSocket, public/private projections
      billing/              # plans, subscriptions, usage ledger
      audit/
      workers/              # Celery, maintenance, reconciliation
      scripts/              # seed, GPS replay, demo scenarios
    tests/                  # unit, integration, contract, security, load smoke
  apps/
    admin-web/              # Next.js TypeScript; platform/school/operator dashboards
    tracking-web/           # Next.js TypeScript; smart links + public/private live views
    driver-mobile/          # Flutter; native Android location integration
    passenger-mobile/       # Flutter; Android/iOS, FCM, local DB
  packages/
    transit_models/         # shared Dart models
    transit_api/            # shared Dart API client
    transit_ui/             # shared Flutter theme/localization/widgets
    contracts/              # OpenAPI snapshot, events JSON schemas, generated clients
  infrastructure/
    caddy/Caddyfile
    monitoring/
    backup/
  docs/
    ARCHITECTURE.md
    IMPLEMENTATION_STATUS.md
    API.md
    DATA_MODEL.md
    SECURITY.md
    LOCAL_DEVELOPMENT.md
    PROVIDER_SETUP.md
    OPERATIONS.md
    TEST_PLAN.md
```

Use Python FastAPI/Pydantic, SQLAlchemy 2 async for API, Alembic, PostgreSQL/PostGIS, Redis, Celery, Next.js TypeScript, Tailwind CSS, Flutter/Dart, SQLite (local journeys/cache), secure storage (credentials), MapLibre with configurable compliant map tiles, Docker Compose and Caddy. Workers may use synchronous SQLAlchemy sessions where appropriate; do not share async sessions across processes. Generate clients from OpenAPI or validate manually maintained clients against it. Use a Flutter workspace or path dependencies with documented setup.

## 4. Docker and local runtime — mandatory

Provide `compose.yaml` with the following services. Names and ports below are defaults, configurable through environment variables. Internal services use Compose DNS names, not localhost.

| Service | Function | Startup / health |
|---|---|---|
| postgres | PostGIS-enabled PostgreSQL | persistent named volume, pg_isready |
| redis | cache, pub/sub and broker for MVP | redis-cli ping; persistence for broker if configured |
| migrate | one-shot Alembic upgrade head | runs after healthy DB, must succeed before API/worker |
| seed | explicit demo profile or idempotent dev bootstrap | creates synthetic tenants, routes, roles, credentials; never in production |
| api | FastAPI REST + WebSocket | /health/live and /health/ready |
| worker | Celery queues: events, fcm, whatsapp, maintenance | worker health check |
| dispatcher | poll durable outbox and enqueue recoverable jobs | heartbeat |
| scheduler | single Celery beat or equivalent periodic maintenance | heartbeat, no multiple leaders |
| admin-web | Next.js | HTTP health |
| tracking-web | Next.js | HTTP health |
| gateway | Caddy | routes to API and web apps, WebSocket upgrades |
| simulator | optional demo profile; scripted GPS replay | exits or loops explicitly |
| monitoring | optional profile: Prometheus/Grafana | secured, no public metrics |

Local defaults: gateway `http://localhost:8080`, admin `http://localhost:8080/admin`, tracking `http://localhost:8080`, API `http://localhost:8080/api/v1`, OpenAPI docs `/docs` in development only. Choose routing implementation (Next.js basePath or host routing) consistently; verify static assets, callbacks and WebSocket URLs. Use non-public database/broker ports by default. API and workers run non-root where feasible. Use named volumes; include restart policy for long-lived services, graceful shutdown, health-dependent startup and bounded resource settings suitable for a development laptop. Use Compose secrets/read-only mounted files for real credentials. `.env.example` must contain safe local values; default dev startup should not require manually obtaining keys. Production startup must refuse demo secrets, fake adapters or insecure flags.

Required commands (implement and document):

```bash
docker compose up --build                 # all local server-side components
docker compose --profile demo up --build   # optional synthetic scenario/replay
docker compose ps
docker compose logs -f api worker dispatcher
docker compose run --rm api pytest -q
docker compose down                       # preserve volumes
```

Add `make up`, `make test`, `make seed`, `make replay`, `make lint`, `make backup` wrappers if useful. Provide an explicit opt-in destructive reset command only for local development, with warning. Include a smoke-test script that boots the stack, checks readiness, seeds data, starts a trip, sends synthetic GPS, observes a fake alert and verifies API access.

**Mobile limitation:** Docker starts the complete server stack, not physical phones, iOS simulators or installed apps. Both Flutter apps must be real source projects. Provide `flutter pub get`, `flutter analyze`, `flutter test`, `flutter run --dart-define=API_BASE_URL=...` instructions for each. Android emulator typically uses `10.0.2.2:8080`; physical devices use the host LAN IP with appropriate dev-only networking. iOS build/signing requires macOS/Xcode; Linux Docker cannot build signed iOS apps. An optional Linux Android build container/profile may produce debug APKs; do not require it for normal Compose startup. Dev Flutter builds must support fake push mode without Firebase files; live builds must fail clearly if native provider configuration is missing. Never put service account secrets in Flutter assets.

## 5. Domain data model and invariants

Use UUID primary keys, UTC timestamps with timezone, display/schedule timezone `Asia/Kolkata` (IANA per tenant/service). Use date + departure/service identity for daily trip generation, including after-midnight service handling; define service-day semantics. Monetary amounts use integer minor units or fixed decimal, never float. Coordinates use WGS84 SRID 4326 (longitude, latitude in PostGIS constructors). Use foreign keys, scoped composite constraints, indexes, migrations and explicit deletion policies. All tenant-owned records carry tenant_id; ensure cross-table FKs cannot link unrelated tenants. Global public stops and passenger identities are intentionally cross-operator, but school records never enter public projections.

### 5.1 Core schema

| Table | Required fields / constraints |
|---|---|
| tenants | id, type SCHOOL/PRIVATE_OPERATOR, name, timezone, status, config, created_at |
| users | id, normalized login, password hash, status; no plaintext secrets |
| tenant_memberships | user_id, tenant_id, role; unique membership |
| drivers | tenant_id, user_id, display_name, status |
| vehicles | tenant_id, registration_number, display_name, public_ref (opaque unique for private QR), status |
| driver_assignments | tenant_id, driver_id, vehicle_id, valid_from/to |
| stops | id, visibility PUBLIC/PRIVATE, nullable tenant_id for public, names en/ml, location point, radius_m, status; private tenant mandatory |
| stop_aliases | stop_id, language, normalized alias; allow geographically ambiguous names with district/locality |
| routes | tenant_id, name, direction, version, geometry LineString, status; immutable published version |
| route_stops | tenant_id, route_id, stop_id, sequence, cumulative_distance_m, dwell_seconds; unique route+sequence; occurrence ID supports loops |
| services | tenant_id, route_id, preferred_vehicle_id, departure_local_time, timezone, status, schedule version |
| service_calendars | service_id, weekday mask, validity dates, exceptions/cancellations (or normalized exception table) |
| trips | tenant_id, service_id, route_version_id, service_date, departure_instance, vehicle_id, driver_id, state, started_at, ended_at, last_sequence; unique scheduled instance; at most one active trip per vehicle and driver |
| trip_stop_events | trip_id, route_stop_id, event_type, threshold_seconds, timestamp, eta_seconds; unique logical event |
| trip_checkpoints | trip_id, progress, last valid GPS timestamp/sequence, last stop occurrence; durable recovery |
| gps_history | optional partitioned/downsampled telemetry, configurable retention; no permanent raw stream by default |
| vehicle_qr_codes | vehicle_id, opaque public_ref, enabled, issued_at, revoked_at; private vehicles only |

### 5.2 School schema

`students` (tenant_id, school reference, display/first name, active); `guardians` (tenant-scoped contact reference, verified state); `student_guardians` (tenant_id, student_id, guardian_id, authorization state, verification/revocation dates); `student_transport_assignments` (tenant_id, student_id, service_id, route_stop_id, direction/purpose, validity interval); `school_calendars` (holiday/exception); `guardian_preferences` (language, alerts, pause, consent). A guardian may be authorized for multiple children at multiple schools using the same WhatsApp identity; enumerate only verified links, never all students with similar names. Allow multiple guardians, different morning/afternoon assignments and temporary replacements. CSV import with preview, validation, error rows and idempotent upsert by school reference. Do not collect unrelated student details.

### 5.3 Private passenger schema

`passenger_accounts` (anonymous ID, state, language, timestamps); `passenger_devices` (account_id, installation_id, credential hash/secure session, platform, FCM token encrypted or equivalently protected, token_updated_at, last_seen_at, permission status); `regular_journeys` (account_id, service_id, pickup occurrence, drop-off occurrence, weekdays, timezone, pickup/drop toggles, confirmation mode, pause/status, version); `temporary_app_journeys` (account_id, trip_id, destination occurrence, optional one-time pickup, expiry/status); `temporary_whatsapp_journeys` (channel-scoped contact_id, trip_id, destination occurrence, consent, status, expires_at, delete_at); `daily_journey_states` (journey_id, trip_id, travel confirmation/skip status, optional notification state); `passenger_preferences` (language, settings). Device credentials must authenticate changes, not just an installation UUID. Allow several saved services across operators; no mandatory phone/email/name/password or GPS permissions. Optional local preferred name; profile photos excluded. No automatic merge between app and WhatsApp identities.

### 5.4 Messaging, billing and security schema

`whatsapp_channels` (sector, Meta phone_number_id unique, configured provider credential reference); `whatsapp_contacts` (channel_id + provider sender ID unique, normalized phone only if available/necessary, language); `chat_sessions` (channel + sender, state, expiry); `consent_records` (subject/channel, scope, timestamp, version, revoked_at); `notification_outbox` (logical dedup key unique, event_id, channel, recipient reference, localized payload, status, expires_at, attempt_count, next_attempt_at, lease_until); `notification_deliveries` (outbox_id, device/contact, provider_message_id, status, error class, timestamps, unique delivery key); `institution_subscriptions` (tenant_id, plan, period, status); `billing_usage` (tenant_id, provider/channel, category, units, estimated/actual cost, currency, reconciliation reference); `audit_logs` (tenant/platform scope, actor, action, entity, timestamp, safe metadata); `webhook_receipts` (provider event ID or stable hash, processing status, dedup key).

Use indexes for active trips, service+stop+sequence, tenant scoped lookup, eligible subscriptions, outbox pending/lease/expiry, token lookup, cleanup expiry, spatial stop/route queries and aliases. Use PostgreSQL RLS for tenant-owned records with transaction-local context and a non-owner application role without BYPASSRLS; separate migration role. Global passenger self-access and public projections require explicit authorization policies. Do not give ordinary tenant admins platform-wide access. Test isolation at both API and DB levels.

## 6. State machines and lifecycle

Trip: SCHEDULED → ACTIVE → COMPLETED; SCHEDULED/ACTIVE → CANCELLED; ACTIVE → INTERRUPTED (explicit recovery or completion). GPS health is separate: LIVE, DELAYED, OFFLINE, UNKNOWN. Only one active trip per vehicle/driver; concurrent start requests must be safely rejected or return existing idempotent instance. Start requires assigned driver, correct service/version, validated device and explicit action while parked. End stops collection and invalidates public/private live access. Timeouts and admin override handle abandoned trips; no fabricated movement or arrival.

Temporary journey: PENDING_SELECTION → ACTIVE → FULFILLED / EXPIRED / CANCELLED. Bind to actual trip, not vehicle forever. End-of-trip expires subscriptions immediately. Delete temporary records after five days from completion/expiry, including unneeded contact/session data if no other lawful purpose. Retain only minimal billing/security records as required; document deletion of backups by retention cycle. Permanent app journey: ACTIVE / PAUSED / DELETED; edit versioned preferences; never overwrite saved journey on one-time search. Daily state: ELIGIBLE → CONFIRMED or SKIPPED; automatic drop-off default is an explicit preference (recommend confirmation by default; allow automatic if chosen). A pickup reminder does not prove boarding.

Notification: PENDING → LEASED → PROVIDER_ACCEPTED / RETRY_WAIT / PERMANENT_FAILURE / EXPIRED / CANCELLED. WhatsApp status webhook can add DELIVERED/READ/FAILED; FCM acceptance is not proof of device display. At-least-once worker execution, effectively-once logical alerts, not exactly-once provider delivery.

## 7. Shared GPS, route and ETA engine

Driver app sends HTTPS JSON with trip_id (URL), lat/lon, accuracy_m, speed_mps or explicitly named speed_kmh, heading_deg, recorded_at, monotonically increasing sequence, installation/session reference. Validate coordinate ranges, finite numbers, timestamp skew, authenticated assignment, active trip, accuracy and plausible motion. Reject stale/out-of-order updates for live state; offline replay may be accepted separately for history, never trigger old alerts. Use atomic per-trip ordering (transaction/Redis script or serialized processor); ensure race-safe event creation and recovery. Rate limit, size limit and validate replay batches. Never trust client-supplied tenant/vehicle IDs as authorization.

Adaptive defaults: moving 10s; within relevant stop approach 5s; stationary 30s; no tracking outside trip. Driver may use locally cached route/next-stop context to select interval, otherwise 10s. GPS freshness defaults: live <=30s, delayed 30–120s, offline >120s; suppress new ETA alerts beyond 30s or if accuracy/route match fails. Configurable pilot thresholds; show last update. Use native Android foreground service started while app visible, with persistent notification and explicit stop. Local SQLite buffer bounded by age/size; replay with original timestamps and sequence; resume safely only within platform restrictions and authorized trip. Reject mock/impossible GPS as a risk signal, not infallible detection.

Route editor: select/create stops, order them, define outbound/inbound routes separately, draw/import verified road polyline or record supervised route trace; no paid routing on every update. Version published routes; active trips keep their version. Validate stop order, distance, shape proximity, route length, duplicate occurrences, stop coordinates. Use PostGIS or efficient in-memory geometry projection constrained by prior progress, heading and plausible movement; handle parallel roads, loops, GPS noise, detours and backtracking. Avoid naïve nearest-stop or straight-line ETA. Cache precomputed cumulative distances and segment travel times. Estimate remaining travel time from smoothed observed speed, historical segment median and expected dwell; bootstrap with configurable conservative values and mark low confidence. No AI required. Recalculate upcoming relevant stop ETAs once per trip update, not per passenger; optimize by horizon and subscription index. Stop arrival: configurable 50–100m geofence plus route order/accuracy/dwell checks; distinguish passed vs confirmed near stop. Suppress uncertain/detour estimates and show stale/unknown state. Generate STOP_APPROACHING once when eligible ETA enters ~300s, including first valid ETA already below threshold only if still useful; configurable minimum remaining time (e.g. 30s); no alerts after passing. Generate TRIP_STARTED, LOCATION_UPDATED (ephemeral), STOP_ARRIVED, STOP_DEPARTED, TRIP_COMPLETED, TRIP_CANCELLED, GPS_DISCONNECTED as appropriate. Persist meaningful events and checkpoints; Redis live state TTL and rebuild logic; no full raw history unless enabled.

## 8. School workflows

Store the selected channel and unique platform-provisioned Meta number ID on the school tenant. The branded app uses a school-specific identity, private guardian pairing, assignment-scoped tracking and FCM. Keep private operator discovery out of school builds. Channel switches invalidate previous access and cancel pending school deliveries. See [rollout](docs/SCHOOL_DELIVERY.md).

1. Platform admin creates SCHOOL tenant and school admin account. School imports buses/drivers/students/guardians, defines morning and afternoon services, shared stops and assignments; verifies guardian relationships and consent via school-controlled invitation/verification. School holidays and cancellations suppress relevant journeys. No attendance/RFID.
2. Driver logs in, sees only assigned service and vehicle, starts trip while parked. Backend processes GPS and stop events. Guardian receives approximately five-minute pickup/drop-off alert for assigned child/bus, depending on active assignment and preference. Same guardian + trip + stop + purpose can be grouped for siblings; different trips/stops stay independent. Use first name/initials by preference; no sensitive unnecessary information on lock screen. Example: "School bus 04 for Anna, St Mary's School, is approaching Market Junction (~5 min)." Never claim child is on board.
3. School WhatsApp number: welcome, track school bus, choose child/service within that school, get status and secure live tracking link, language, pause/resume, help/opt out. Handle multiple children in same school/different buses and use separate conversations across schools. Use scoped IDs and pagination. Unknown sender receives neutral verification instructions, no child info. School contacts can be updated/revoked immediately.
4. Secure browser tracking: 90-minute single-use token exchanged for a renewable 90-minute scoped HttpOnly session; recheck guardian entitlement and active trip at request and WebSocket connection; avoid leaking tokens via logs/referrers, use no-store and no third-party analytics. Forwarding risk remains for bearer links; use additional guardian verification where necessary. Revoke on trip end/assignment change. Show bus and guardian's own assigned stop, not other children's names or stop assignments. Staff dashboard may show authorized route and fleet. No public school endpoints or QR discovery.

## 9. Private operator and passenger workflows

Operator creates PRIVATE_OPERATOR tenant, registers vehicles/drivers, selects shared public stops and directional routes, configures recurring services/departures, assigns vehicles, generates permanent QR stickers and monitors live fleet. Dashboard exposes aggregated usage, delivery costs and service performance, not unnecessary personal passenger histories. Support multiple departures per day, return direction, vehicle substitutions, skipped/cancelled services.

### 9.1 Smart QR — one permanent code per private bus

Encode `https://<tracking-domain>/b/<opaque-public-ref>`. Resolve to currently assigned vehicle/trip; QR is not proof of physical boarding. Use verified Android App Links (`/.well-known/assetlinks.json`) and iOS Universal Links (`/.well-known/apple-app-site-association`), configurable package IDs and signing fingerprints. Installed passenger app opens vehicle detail; browser fallback provides two choices: **Set destination reminder via WhatsApp** or **Install free Transit app** (Play Store/App Store based on platform; show both for unknown platform). Explicit open-app button for in-app browser failures. Do not rely on arbitrary JS app-installed detection. WhatsApp `wa.me` link prefills `BOARD <public_ref>`; user must send message before webhook identity is received. Fresh installation may require rescan/reopen; Android install referrer optional, no paid deferred linking or Firebase Dynamic Links. QR remains valid across trips and route changes, can be revoked/reissued. If bus inactive/offline, display truthful status; no alert without valid active trip.

### 9.2 Temporary WhatsApp passenger

Scan smart QR → choose WhatsApp → send BOARD → choose upcoming destination in actual trip direction (paginate lists; no stops already passed) → explicit confirmation/opt-in → one five-minute destination reminder → expire. No pickup reminder, permanent profile or recurring messages. No passenger name/photo required. Support cancel/help/language and invalid QR/no-trip/late-selection paths. Delete temporary personal data after five days; repeated QR registration should update/replace equivalent active subscription, not duplicate. If already within useful threshold at confirmation, send one immediate appropriately worded alert, not a false five-minute ETA. Avoid repeated welcome/confirmation messages where possible; record actual billable usage. Do not automatically migrate to app account.

### 9.3 Passenger Flutter app

Anonymous identity created on first use; secure credential issued by backend. No mandatory signup. Four sections: Find Bus, My Journeys, Track Journey, Settings. Local SQLite stores favorites, route cache and journey settings; synchronize minimal alert subscription to backend (authoritative for dispatch). Support offline edits with pending-sync indicator and version conflict handling; never claim alerts activated before server acknowledgment. App can function for search/tracking without notification permission. Manage/delete anonymous account and tokens; disclose reinstall/device change loses local identity unless later recovery feature is implemented.

Find Bus: choose pickup + destination using bilingual search and locality disambiguation; query public routes where pickup occurrence precedes destination occurrence, active trips not past pickup, valid live GPS; sort by ETA, show scheduled/untracked separately and honest no-results. No transfers initially. Select bus → live map, route progression, next stops, timestamp, ETA confidence. Foreground WebSocket only while viewing; disconnect on background; reconnect with snapshot and backoff; no persistent passenger GPS or polling. Can set one-time pickup or destination alerts from app; bind to specific trip; prevent overlapping duplicate alerts. Scanning QR inside app opens vehicle trip and destination selection.

Regular journey: select service (not just vehicle), direction, pickup/drop occurrence, days of week, reminder toggles, optional confirmation requirement, save; support multiple services/morning-evening across operators. Edit/pause/delete, skip today, confirm travelling, temporary alternative trips without changing permanent preferences. Only active running trip, selected weekday, correct service and stop generate alert. Optional destination automatic setting; default confirmation recommended to avoid alerts when absent. Confirming travel is not verified boarding. Notification tap opens matching trip/stop; expired trip displays ended status. All app alerts through FCM, never automatic WhatsApp fallback. Passenger account and features remain free; no ads or payment flow.

## 10. Notification system — FCM and WhatsApp

### 10.1 Common event processing

Persist stop event and outbox work atomically; use recipient matching by service/trip, route-stop occurrence, weekday in service timezone, purpose, assignment validity, consent and active device. Resolve eligible recipients once; group siblings where applicable. Unique logical key includes trip_id + route_stop_id + recipient identity + alert_type + threshold if multiple thresholds supported. Separate per-device delivery key for FCM. Use durable PostgreSQL outbox, dispatcher lease (`FOR UPDATE SKIP LOCKED` or equivalent), Celery Redis broker, periodic recovery of expired leases and unprocessed events. Acknowledge after durable state; idempotent workers; backoff/jitter and bounded retries. Recheck eligibility, expiry, trip/stop state before sending; cancellation/revocation supersedes queued jobs. No messages solely based on daily clock. Do not retry expired alerts or stale GPS events. Default event validity/TTL 120s or less than time remaining to stop; configure pilot. Use actual ETA in text, not constant five minutes after delay. Separate queues, concurrency and rate limits for FCM/WhatsApp; metrics queue age and provider errors. Accept that ambiguous network failure can cause duplicate provider deliveries; dedup client event IDs/stable Android notification tag where practical.

### 10.2 FCM implementation for private riders and paired guardians

Use Firebase Cloud Messaging via Admin SDK or HTTP v1; Android Google Play Services and iOS APNs through FCM. No Firebase Auth, Firestore, Realtime DB, Cloud Functions, Analytics or hosting. Separate dev/prod projects. Register Firebase apps, configure FlutterFire, Android package and signing config, iOS bundle ID, APNs key and capabilities. Store backend ADC/service account credentials securely, least privilege; native Firebase app config is not a server credential. Token refresh listener updates backend; revoke on delete, rotate credentials, remove invalid/unregistered tokens; do not treat all INVALID_ARGUMENT errors as bad token (validate payload). Restrict registration endpoints and ownership. Fake adapter logs synthetic delivery records in dev, never pretend to reach devices.

For visible time-sensitive pickup/drop-off messages, use `notification` title/body plus minimal string-valued `data` (`event_id`, `trip_id`, `route_stop_id`, `alert_type`, `expires_at`, deep_link), Android high priority, channel `bus_arrival_alerts`, sound default, TTL recomputed immediately before each send; iOS `apns-push-type: alert`, `apns-priority: 10`, APNs expiration, sound default. Localize server-side before grouping. Group identical payloads and valid tokens into SDK multicast batches up to 500; use bounded concurrent requests and per-token outcomes. A 500-token SDK call is not necessarily one network request. Default 600,000 downstream messages/minute per project is quota, not SLA; respect 429/Retry-After, 5xx retry and queue smoothing, never promise under-two-second delivery. FCM currently no per-message fee; monitor quota and provider changes. Start with conservative configurable rate (e.g. 100/s), load-test and tune. Do not consume quota with continuous GPS broadcasts.

Flutter: request Android 13+ POST_NOTIFICATIONS and iOS authorization; create high-importance channel before receiving notifications; user overrides honored. Foreground `onMessage` displays local notification exactly once; background/terminated OS displays visible notification payload; do not duplicate display via handler. Top-level `@pragma('vm:entry-point')` handler for supported data handling, initialize Firebase correctly. Handle `getInitialMessage`, `onMessageOpenedApp`, token refresh and deep links. Avoid silent data-only push as sole delivery. Force-stop, offline, permission denial, OEM battery controls and iOS behavior can prevent delivery; show permission/health guidance. No guaranteed five-minute notification. Test locked/minimized/terminated real phones, foreground duplicate suppression, expiry and tap navigation. Log provider acceptance separately from measured display/receipt.

### 10.3 WhatsApp Cloud API

Use a separate phone_number_id per WhatsApp school and one shared PRIVATE_BUS number. Shared webhook endpoint handles verification challenge and validates `X-Hub-Signature-256` against raw request body using configured app secret before processing; constant-time compare. Route by receiving metadata.phone_number_id allowlist, not sender number. Iterate all entries/changes/messages/statuses; dedup inbound message IDs and status events; quick acknowledgment after durable receipt, async processing. Conversation key = channel + provider sender identity; separate consent and sector state even when person is both parent and passenger. Use deterministic menus, no LLM. Interactive list limits/pagination and approved templates; free-text only within allowed service windows, outside use approved eligible templates; comply with provider opt-in, opt-out and current messaging policy. Configure template names/languages (en/ml), variables and approved buttons; do not hardcode provider pricing or assume approval. School alerts include school/student display name if permitted, bus/stop/ETA, private link; private temporary alerts contain bus/stop/ETA only. Track provider IDs and delivery/failure webhooks; no sensitive full transcript logging. Cost ledger by tenant, actual categories and effective rate; handle provider allowances, currency/tax separately. Use explicit fake mode for local development. Meta account onboarding, phone registration, template approval and pricing verification are external deployment prerequisites.

## 11. API contracts and authorization

Version all REST endpoints under `/api/v1`; generate OpenAPI and Dart/TypeScript models. Standard error envelope `{code, message, request_id, details}`; UTC ISO-8601 timestamps; cursor pagination for large collections; explicit units; stable enum values. Use HTTP 401/403/404/409/422/429 appropriately. Idempotency keys for trip start, import, subscription creation and retried mutations. Use short-lived access tokens, rotating refresh tokens, Argon2id password hashing for staff, secure anonymous installation credentials; rate limit authentication. Web admin uses secure HttpOnly cookies or appropriately protected tokens, CSRF defense where applicable. Never rely on front-end role hiding. Scope public projection independently from tenant CRUD. All APIs and WebSockets enforce permission on every relevant resource, including reconnect and revocation.

| Method | Endpoint (relative to /api/v1) | Access / behavior |
|---|---|---|
| POST | /auth/login, /auth/refresh, /auth/logout | Staff/driver, scoped token lifecycle |
| GET | /auth/me | Current identity and roles |
| GET/POST/PATCH | /platform/tenants[/{id}] | Platform admin; onboarding/suspend |
| GET/POST/PATCH/DELETE | /admin/{vehicles,drivers,stops,routes,services}[/{id}] | Tenant CRUD; archive referenced records |
| POST | /admin/routes/{id}/publish | Validate and version route |
| POST | /admin/services/{id}/exceptions | Cancel/change schedule |
| GET | /admin/fleet/live | Tenant fleet status |
| GET/POST/PATCH | /school/students, /school/guardians, /school/assignments | School role only; scoped IDs |
| POST | /school/students/import/preview, /school/students/import/commit | CSV validation/import |
| POST | /school/guardians/{id}/verify, /school/guardians/{id}/revoke | Verified guardian authorization |
| GET/POST | /school/calendar | School holiday exceptions |
| GET/POST | /operator/vehicles/{id}/qr | Private operator only; generate/revoke |
| GET | /operator/usage | Aggregates, not passenger histories |
| GET | /driver/assignments, /driver/services/today | Driver's authorized work |
| POST | /driver/trips/start | Create/activate actual trip idempotently |
| POST | /driver/trips/{id}/location | Validated live GPS |
| POST | /driver/trips/{id}/locations/batch | Bounded offline replay; not live old events |
| POST | /driver/trips/{id}/end | Complete trip, revoke live access |
| GET | /public/stops?q=&district= | Public stops/aliases only |
| GET | /public/buses/search?pickup_id=&destination_id= | Direct active/scheduled private trips |
| GET | /public/vehicles/{ref} | Safe public bus metadata and active trip |
| GET | /public/trips/{id}/status | Private operator active trip projection only |
| POST | /passengers/register | Anonymous credential issuance, rate limited |
| POST/PATCH/DELETE | /passengers/devices[/{id}] | Own tokens, preferences, permission status |
| GET/POST/PATCH/DELETE | /passengers/journeys[/{id}] | Own recurring/temporary subscriptions |
| POST | /passengers/journeys/{id}/skip-today | Pause current service date |
| POST | /passengers/journeys/{id}/confirm | Confirm travel for active trip |
| DELETE | /passengers/account | Revoke credentials/tokens and delete preferences |
| POST | /school/tracking/exchange | Validate temporary token, issue scoped session |
| GET | /school/tracking/trips/{id}/status | Guardian scoped view |
| GET | /admin/billing/usage, /admin/billing/subscription | Own tenant costs/plan |
| GET/POST | /webhooks/whatsapp (outside version prefix) | Provider verification/signed receipt |
| WS | /ws/public/trips/{id} | Active public private-bus projection |
| WS | /ws/school/trips/{id} | Verified scoped guardian/staff session |

Do not expose a client-callable endpoint to dispatch arbitrary FCM/WhatsApp messages. Demo controls must exist only in explicitly enabled local mode and be unavailable in production. Use integration tests for full paths; CRUD shorthand above represents separate typed routes. Include route/stop occurrence IDs, confidence/status and last_updated_at in live responses; WebSocket initial snapshot + versioned updates; resync after gaps. Backpressure slow clients, bounded connections, heartbeat and rate limits; unsubscribe on screen close. Never publish raw driver identity, phone number, GPS outside service, or school data on public channels.

## 12. User interfaces and localization

Build functioning responsive interfaces with loading, empty, error, offline, stale and permission-denied states. Use consistent design tokens, accessible contrast, scalable Malayalam fonts, large driver controls, keyboard navigation and screen-reader labels. No dead navigation or buttons. Use a simple professional brand placeholder, no fabricated customer logos. Admin portal roles: platform (tenants, plans, monitoring, messaging configuration, public stop moderation, audit), school (fleet, route/stop editor, schedules, students/guardian import and verification, assignments, calendar, usage), private operator (fleet, routes, public stop selection, departures, QR printing/download, usage, aggregates). All data from backend, no hardcoded production dashboard totals. Tracking web: smart link landing page; private bus route/stop list and map; authorized school view; stale and ended trip states. MapLibre style/tiles configurable, attribution visible; no assumption of free unlimited OSM public tile servers. Provide schematic route view when tiles unavailable. Flutter driver: login, assigned bus/service, readiness, start/end, ongoing tracking, offline status, support contact; no interaction required while driving. Flutter passenger: home/search, results, map and route list, QR scan, temporary reminder, regular journey editor (weekdays, pickup/drop, direction/service, alert toggles, confirmation), notification deep link, settings/language/permissions/delete. Translation keys shared or generated, static en/ml resources; no paid translation API. Native app name and bundle identifiers configurable. Use actual Malayalam localization review before commercial launch.

## 13. Billing, operational limits and privacy

Institutional plans support per-vehicle monthly base fee, included messaging allowance or usage-based WhatsApp credits, tenant-level billing period, usage ledger and manual reconciliation. Do not hardcode final pricing or integrate payment collection in MVP; provide admin-managed subscriptions and usage export. No passenger charges, no advertising. FCM delivery no per-message charge at present; WhatsApp variable pricing and service windows require current provider rates. Attribute private temporary alerts to operator of actual trip and school alerts to relevant school; handle shared sibling message grouping without double counting. Track accepted/delivered/billable status distinctly. Define configurable tenant budget alerts and explicit policy for overage; do not silently stop safety-related service or promise delivery guarantees. Provider quotas and rate limits configurable globally and per tenant; guard against abuse of anonymous registration/QR endpoints.

Collect driver location only during authorized trip; no passenger GPS; no student attendance or location records independent of bus. Provide notices, consent/opt-out, access/revocation, account deletion. Encrypt transport in production, protect secrets and tokens, limit sensitive log fields, sanitize error responses, restrict support access, audit sensitive changes. Retention defaults: temporary WhatsApp/app journey personal data five days after expiration; chat session short-lived (e.g. 24h); latest location expires on trip end; optional downsampled GPS history seven days if needed; notification metadata bounded by documented operational policy; financial records as legally required. Cleanup worker daily; remove unneeded orphan contacts; disable stale tokens; backup expiration and restore procedures. No indefinite logs of WhatsApp body/student records. Establish school privacy contracts, data processing responsibilities and applicable legal/vehicle tracking compliance before deployment. Treat anonymous passenger IDs, tokens and travel patterns as potentially personal data, not truly anonymized data.

## 14. Configuration and environment variables

Document all required and optional variables in `.env.example`; validate settings at startup. Suggested names (adapt consistently): `APP_ENV`, `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, `JWT_SIGNING_KEY_FILE`, `PUBLIC_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `MAP_STYLE_URL`, `DEMO_MODE`, `FCM_MODE=fake|live`, `GOOGLE_APPLICATION_CREDENTIALS`, `FCM_PROJECT_ID`, `FCM_RATE_LIMIT_PER_SEC`, `WHATSAPP_MODE=fake|live`, `META_GRAPH_API_VERSION`, `META_APP_SECRET_FILE`, `META_VERIFY_TOKEN_FILE`, `META_ACCESS_TOKEN_FILE`, `META_PUBLIC_PHONE_NUMBER_ID`, `META_PUBLIC_DISPLAY_NUMBER`, template IDs/names and language codes, `GPS_LIVE_MAX_AGE_SECONDS`, `GPS_OFFLINE_SECONDS`, `ARRIVAL_THRESHOLD_SECONDS`, `ALERT_TTL_SECONDS`, `TEMP_RETENTION_DAYS`, `GPS_RETENTION_DAYS`, `ANDROID_PACKAGE_ID`, `ANDROID_CERT_SHA256`, `IOS_TEAM_ID`, `IOS_BUNDLE_ID`, store URLs. Validate production required secrets and explicit provider mode. Demo configuration must not call Google/Meta or send to real numbers. Provide secret rotation and dev setup instructions. Do not put live keys in Compose, Git, build args or frontend environment.

## 15. Observability, resilience and scaling

Structured JSON logs with correlation IDs, no raw tokens/phone/student names. Health readiness checks DB/Redis and schema; provider failures degrade messaging status rather than crash API. Metrics: GPS ingestion count/error/latency, GPS age and accuracy, active trips, ETA error against observed stop arrivals, outbox age/size, worker attempts, provider accepted/failure/429, expired and duplicate-suppressed alerts, WebSocket connections/fan-out, API latency, DB connections, backup age. Distinguish provider acceptance from display; collect opt-in test-device delivery measurements. Monitor driver battery/data on actual devices. Use bounded retry, timeouts, backpressure, circuit breaker for prolonged provider failure; no outdated notification retries. Independent encrypted backups, tested restore, recovery of active trips/checkpoints and outbox after process/Redis restart; after stale recovery don't send old alerts. Initial single VPS is a single point of failure: document it; later split DB/cache/API/worker and add redundancy based on observed load. Do not assert capacity without benchmark.

Planning math: 10,000 daily riders × 2 alerts = 20,000 FCM deliveries/day; across 240 peak minutes ≈83/min versus default project quota 600,000/min (not SLA). 100,000 daily riders × 2 = 200,000/day. 1,000 vehicles × 6h × 3600 / 10s = 2,160,000 GPS updates/day; 70% active = 70 uploads/s. 10,000 vehicles × 8h at 10s = 28,800,000 updates/day. Store latest location in Redis and only needed snapshots/events in DB. One ETA per trip/stop, index subscriptions, no per-passenger continuous polling. Load-test synthetic GPS + public search + WebSockets + fake notification worker; report hardware, p50/p95/p99, errors and saturation, not a fabricated throughput result. Scale independently later. No real FCM mass load test without explicit approval.

## 16. Test plan and acceptance gates

Use pytest with real PostGIS/Redis integration containers (not SQLite substitute for spatial/RLS tests), unit tests for pure ETA, fake providers, Flutter unit/widget tests, Next.js typecheck/build and browser smoke tests. CI should build server images, validate Compose, run migrations from empty DB, run lint/type checks and tests, and Flutter analyze/test for both apps. Android build where SDK available; iOS compile/device test on macOS. Document skips honestly. Tests must include the following acceptance cases:

| ID | Acceptance test |
|---|---|
| A01 | Clean checkout single Compose command starts gateway, API, DB, Redis, migration, dispatcher, workers and both web apps; no external secrets. |
| A02 | Demo seed creates at least two schools and two private operators; cross-tenant access denied at API and DB. |
| A03 | Driver starts assigned trip; duplicate start idempotent; unauthorized driver/vehicle rejected. |
| A04 | GPS replay moves bus along route; Redis current position, ETA and WebSocket update; stale/out-of-order packets do not trigger alert. |
| A05 | One shared stop approach event triggers eligible recipients only; duplicate GPS/event/worker execution does not create duplicate logical jobs. |
| A06 | School guardian with children across schools and different buses can select each; unauthorized sender sees no child details; sibling same stop grouping. |
| A07 | School tracking token expires/revokes, wrong trip forbidden; public search and public WebSocket cannot expose school routes. |
| A08 | Holiday/cancelled/not-started/completed trip generates no arrival alert. |
| A09 | Permanent QR opens correct trip even on reverse route or replacement assignment; no active trip shows unavailable; browser fallback works. |
| A10 | WhatsApp public fake webhook selects upcoming destination; one reminder; expiry at trip end; deletion after five days. |
| A11 | Distinct receiving numbers route the same sender to separate school and public sessions; bad signature and unknown channel rejected; webhook replay dedup. |
| A12 | App anonymous registration/device token refresh; ownership protected; delete revokes alerts. |
| A13 | Public search matches both ordered stop occurrences, correct direction, not-passed pickup; stale vs live vs scheduled distinction. |
| A14 | Recurring journey supports multiple services/days, edit/pause/skip; no wrong day/return trip alerts; vehicle substitution works. |
| A15 | One-time app journey leaves recurring preferences unchanged; overlapping same alert deduplicated. |
| A16 | Travel-confirmation preference controls drop-off; no claim of verified boarding. |
| A17 | FCM fake payload validates priority, TTL, channel, APNs settings, locale, deep link; expired jobs dropped, invalid tokens removed appropriately, 429 retry/backoff. |
| A18 | Worker/Redis restart recovers durable outbox; no outdated messages; WhatsApp queue failures don't block FCM. |
| A19 | Both Flutter apps compile/analyze/test; driver foreground GPS and passenger UI use real API or explicitly named demo mode; no mandatory passenger signup. |
| A20 | Real Android and iOS field testing (external gate): locked, minimized, normally terminated, force-stop, offline, permission denial, OEM restrictions, tap navigation and no foreground duplicate. |
| A21 | Bilingual screens/templates, route aliases and stop disambiguation; errors and offline/stale states visible. |
| A22 | Billing ledger attributes correct tenant, reconciles delivery categories; no passenger payment UI. |
| A23 | Data cleanup removes expired temporary records but retains independent regular profile; backup and restore drill. |
| A24 | Route loops, detours, inaccurate GPS, missed stop, first ETA already under threshold, midnight/weekdays, multiple trips/day tested. |
| A25 | Docker restart preserves records; smoke test verifies complete vertical slice from GPS to fake notification and web/app status. |

Define done for each feature as functioning API/service, authorization, migration where needed, UI where needed, tests and documentation. External device/provider tests remain explicitly pending until real credentials/devices are supplied. Do not mark live integration verified merely because fake adapter tests pass.

## 17. Build order — deliver core ASAP

**Milestone 0: scaffold.** Repository tree, Compose, settings, health, migration, test framework, both Flutter project shells, Next.js shells, CI, README. Verify one-command startup first.

**Milestone 1: working transport vertical slice (highest priority).** Tenant roles, vehicles/drivers, ordered stops, routes/services, trip start/end, GPS validation, Redis latest location, basic route projection and ETA, durable event/outbox, fake provider, simulator, admin fleet page and tracking web. Seed synthetic directional route and demonstrate full path. No hardcoded UI status.

**Milestone 2: driver Flutter app.** Login, service selection, native foreground location, offline buffer, start/end, live status. Test actual Android device when available. Keep UI minimal.

**Milestone 3: private operator + passenger.** Public stops/search, scheduled services, QR smart links, anonymous account, FCM adapter/fake, saved journeys and subscriptions, Flutter map/tracking and bilingual UI. Test recurring, one-time and notification behavior.

**Milestone 4: school + WhatsApp.** Student/guardian/assignment import, private authorization/tracking links, number-scoped signed webhook, chatbot menus, school alerts and temporary private destination alerts, five-day cleanup.

**Milestone 5: hardening.** Usage ledger, admin workflows, cancellation/holiday handling, RLS and security tests, outbox recovery, monitoring, backups, load smoke, documentation, device/provider integration setup.

At each milestone update `docs/IMPLEMENTATION_STATUS.md` with implemented, tested, pending, blocked; run tests and record outputs. If time/context limited, deliver the working core and clear remaining checklist rather than generating a huge nonfunctional skeleton. All listed modules must exist as meaningful boundaries from scaffold; implement vertical slices with real behavior, not empty placeholder claims. Do not silently change the agreed sectors or notification channels.

## 18. External setup and go-live gates

Local stack must work without these; live deployment requires them: Meta business onboarding and a public number plus a dedicated number for each WhatsApp school, webhook public HTTPS and approved localized templates, verified current pricing/opt-in rules; Firebase project and app registrations/service credentials, APNs key, Android signing, Apple developer account/macOS/Xcode for iOS, app store review; production domain/TLS, verified link associations, compliant map tiles, legal/privacy review and school guardian verification; operator agreements, driver consent, device connectivity and permission testing; independent backup and restore, monitoring/incident plan. No deployment using demo credentials or fake provider mode.

## 19. Authoritative implementation references

- Firebase pricing: https://firebase.google.com/pricing
- FCM quotas: https://firebase.google.com/docs/cloud-messaging/throttling-and-quotas
- FCM scaling: https://firebase.google.com/docs/cloud-messaging/scale-fcm
- FCM errors: https://firebase.google.com/docs/cloud-messaging/error-codes
- FCM Android priority: https://firebase.google.com/docs/cloud-messaging/android-message-priority
- Firebase Admin SDK: https://firebase.google.com/docs/cloud-messaging/send/admin-sdk
- Flutter setup: https://firebase.google.com/docs/cloud-messaging/flutter/get-started
- Flutter message lifecycle: https://firebase.google.com/docs/cloud-messaging/flutter/receive-messages
- Android foreground services: https://developer.android.com/develop/background-work/services/fgs/service-types
- Android location permissions: https://developer.android.com/develop/sensors-and-location/location/permissions
- Android App Links: https://developer.android.com/training/app-links
- Apple Universal Links: https://developer.apple.com/documentation/xcode/supporting-associated-domains
- Meta WhatsApp platform: https://developers.facebook.com/docs/whatsapp/cloud-api/
- Meta pricing: https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing
- OSM public tile policy: https://operations.osmfoundation.org/policies/tiles/
- Compose: https://docs.docker.com/compose/

## 20. Final agent instruction

Read this entire document before modifying the repository. Start building immediately, first prove `docker compose up --build` and the transport vertical slice, then proceed milestone by milestone. Make sensible engineering defaults configurable; do not ask for Firebase/Meta credentials to build local foundation. Implement both Flutter applications and all sector boundaries. Maintain a single backend and shared transport engine. Report actual artifacts, commands, test results, incomplete functionality and external prerequisites. This is a development specification, not a claim that the product is already built or certified.
