# Implementation status

Local development build, 19 December 2026. All acceptance exercises use synthetic institutions, accounts, routes and provider receipts. The running stack serves the [passenger board](http://localhost:8080/) and [fleet console](http://localhost:8080/admin). Android artifacts are generated locally for both apps.

| Area | Implemented and exercised | Remaining verification |
|---|---|---|
| Foundation and isolation | Clean Compose startup, migrations, idempotent seed, PostGIS, Redis, RLS with non-owner credentials, two private operators and two schools, scoped staff roles, platform onboarding and suspension. The smoke test checks the OpenAPI snapshot. | Hosted CI execution and deployment-specific infrastructure. |
| Transport and driver | Directional route drafts with verified GeoJSON import, geometry preview and revision history, ordered and repeated stop occurrences, service dates, assignment, substitution, permanent QR rotation, session-bound trip start/resume/end, checkpoint, adaptive GPS, buffered offline replay, route matching, ETA and live WebSockets. | Field calibration on detours, close parallel roads, noisy GPS, missed stops and overnight services. Battery and OS process-death behavior need physical devices. |
| Private passenger | Public search, stop aliases, smart links, QR scanning, configurable MapLibre maps, anonymous credentials, one-time and recurring alerts, weekday/pause/skip/confirmation, device ownership and account deletion. SQLite persists pending edits and cached itineraries. | Verified-domain, permission, QR camera and push lifecycle trials on signed devices. Offline cache and queue persistence have host tests. Full offline/reconnect journeys on a handset are pending. |
| School and WhatsApp | CSV preview/commit, dated assignments, guardian verification/consent, school holidays, grouped sibling alerts, dedicated school numbers, separate menus, app pairing and school FCM, separate conversations per receiving number, durable signed inbox, public destination consent and private one-use school tracking grants. | Approved live templates, consent procedures with the school, provider webhook delivery and local review of Malayalam wording. |
| Messaging and billing | Separate delivery queues, per-recipient outcomes, expiry, durable leases, rate limiting, Retry-After handling, encrypted live device tokens, fake receipts, WhatsApp status updates, plan and usage export, statement reconciliation, budget warning. | Live provider batching/rate behavior under sustained load and reconciliation against an actual invoice. A budget warning informs administrators; it does not stop safety-related alerts. |
| Operations | Readiness, internal Prometheus, correlated request logs, queue and GPS age, scheduler heartbeat, local dump/restore, optional GPG-encrypted export and synthetic load probe. | Off-host backup scheduling, production alerting, long-run capacity, ETA-error measurements against real stop arrivals and operational sign-off. |

## Live tracking update

The synthetic GPS drill pauses the processing worker and checks 30, 10 and 5 second recommendations, immediate raw WebSocket updates and vehicle key expiry settings. After restart it checks abandoned stream work, ETA recovery, stale warnings and null offline coordinates on REST and WebSocket. API acknowledgments now return a null `matched` and prior confirmed progress until the worker completes. See [operations](OPERATIONS.md) for revision 012.

Flutter tests exercise the tracker through SQLite, interpolation and retargeting, socket cancellation, a silent connection, capped retry delays and late fallback responses. MapLibre rendering with a configured `MAP_STYLE_URL`, battery use and sustained fleet load still need field verification.

## School transport update

Revision `013_stop_references` adds per-school references for stop imports. Tests cover preview, atomic rejection, repeat imports, coordinate validation and tenant isolation. A browser scenario checks file preview, preview invalidation, duplicate rows and cancellation of assignment removal. The guardian widget test distinguishes siblings at one stop. The authenticated trip list includes names. Link and socket projections include route coordinates without student names.

The [pickup and drop-off drafts](SCHOOL_WHATSAPP_TEMPLATES.md) use inbound for pickup and outbound for drop-off. Fake-provider tests cover the four language and direction combinations. School review, provider approval, live delivery and physical map rendering remain release checks.

## School delivery update

See [school delivery and rollout](SCHOOL_DELIVERY.md) before upgrading. An isolated upgrade from seeded revision 010 to 011 verified that existing schools default to app mode without a number. The migration retires active shared links. The synthetic exercise uses a verified guardian, isolated school numbers, a single-use pairing code, one registered device, fake FCM and authorized WebSockets. A channel switch rejects the previous app session. Live delivery, custom artwork, iOS compilation and physical-device behavior remain release checks.

The isolated stack stopped the elected dispatcher and processed fake FCM and WhatsApp alerts on the former standby. A Redis test covers admission, refusal, release and expired lease removal. The shared default of 1,000 connections has not been load-tested. A late QR rider selected a stop under 30 seconds away. The driver now uses platform-specific location settings, compact GPS packets and an active-trip battery warning. Power and bandwidth savings remain unmeasured.

## Local verification

| Check | Result |
|---|---|
| Backend | 34 tests passed against the running API, PostgreSQL/PostGIS and Redis. Coverage includes non-owner staff/session isolation and progress recovery on closely spaced parallel roads. |
| Web | Both production-mode web builds and TypeScript checks passed. All six Chromium scenarios passed, including a forced billing disconnect during school sign-in and an operator importing a route revision. The school and platform cases check access to delivery controls. |
| Mobile | Flutter analysis and tests passed for both apps. Four driver tests and nine passenger tests passed. The driver, private passenger and branded Hillview Android debug APKs compiled before the guardian display update. The branded package and display name were checked with aapt. |
| Recovery | The clean-stack drill restored the baseline receipts and exercised an FCM worker outage on an active trip. A separate GPG exercise encrypted a streamed dump, decrypted it and verified the PostgreSQL archive contained the outbox. |

## Acceptance evidence

- **A01–A05, A18, A25.** The isolated tests start from empty storage, run the real API and channel workers, reject unauthorized or duplicate GPS, advance the private WebSocket, generate one fake receipt per sector in the baseline and restore both receipts from a PostgreSQL dump. Recovery scenarios cover active-trip checkpoint reads and stale delivery suppression.
- **A06–A11.** The school replay checks sibling grouping, cross-school isolation and scoped app access, unknown sender privacy, single redemption, wrong-trip denial and revocation. Transport scenarios check cancellation, holiday suppression, idle and replacement vehicle links, QR rotation, public destination conversation and signed webhook deduplication.
- **A12–A17.** Tests cover anonymous installation ownership and deletion, public route direction, regular edit version conflicts, weekday preferences, skip/confirm, overlapping and late subscriptions and fake FCM content. Mocked HTTP errors exercise 429, 5xx, unregistered token classification and bounded retry expiry.
- **A19–A21.** Both Flutter projects have passed analysis and widget tests and produced debug Android APKs. The passenger cache test reopens SQLite and distinguishes a network failure from an authorization denial. Chromium tests cover bilingual navigation, narrow-screen school and platform forms, a billing outage during school sign-in, and previewing an operator route revision. A20 requires physical Android and iOS devices.
- **A22–A24.** The operator scenario checks statement idempotency and an over-budget plan. Tests age temporary records through the real retention job and check the regular preference survives. The loop fixture repeats a stop with distinct occurrences. The overnight fixture moves an active departure to the previous service date, then verifies that its original driver can find and resume that same trip after its timetable expires. A PostGIS fixture checks that a short detour cannot jump to the return leg of a parallel road. Long detours, missed-stop field behavior, maximum fan-out and full failover permutations remain partially covered.

## Synthetic load measurement

The development host had an Intel Core i5-1235U, 12 logical CPUs and 14 GiB RAM. One API process served six concurrent search/status readers alongside GPS, one WebSocket and three local FCM recipients. The probe ran against a disposable Compose project.

Two isolated smoke runs measured the two-stage GPS pipeline. Android debug builds ran concurrently during the second probe. The second run also included a change to late subscription handling while a match is pending. The small samples and differing workloads prevent attributing the timing difference to a single cause.

| Run | Operation | Samples | p50 | p95 | p99 |
|---|---|---:|---:|---:|---:|
| First | Search and status HTTP | 60 | 32.9 ms | 93.0 ms | 95.4 ms |
| First | GPS submission to WebSocket update | 6 | 32.8 ms | 111.2 ms | 111.2 ms |
| First | Stop event to fake worker acceptance | 3 | 297.2 ms | 297.5 ms | 297.5 ms |
| During builds | Search and status HTTP | 60 | 149.4 ms | 268.1 ms | 319.9 ms |
| During builds | GPS submission to WebSocket update | 6 | 167.5 ms | 457.1 ms | 457.1 ms |
| During builds | Stop event to fake worker acceptance | 3 | 2002.1 ms | 2002.4 ms | 2002.4 ms |

Both probes observed zero request failures. Peak PostgreSQL client connections were 14 and 15 respectively out of 100. Sustained saturation and production device delivery remain unmeasured.

## Operating assumptions and release gates

Service date follows the tenant timezone when the driver starts. Each scheduled departure runs once on that service date. Recovery of an abandoned phone is administrative cancellation; a replacement departure requires a valid schedule. Road geometry is imported from ordered coordinates. A direct search covers one service with a pickup before its destination. Day confirmation represents the passenger's choice. Production maps, store URLs, signing identities, provider numbers and credentials must come from the deployment owner.

No phone was attached for this build. iOS compilation and distribution require macOS, Xcode and signing. Remaining product work includes broader field calibration, full accessibility and Malayalam review and on-road validation of imported route geometry. The single-host benchmark cannot establish production capacity. [Test plan](TEST_PLAN.md) · [Provider setup](PROVIDER_SETUP.md) · [Operations](OPERATIONS.md)
