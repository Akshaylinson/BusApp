# Test plan

| Command | Coverage |
|---|---|
| `make smoke` | Starts an independent Compose project with its own backend image tag, empty database and dynamic loopback port. Executes backend unit/integration tests, creates and cancels a departure, stops the elected dispatcher, verifies takeover, replays both sectors, restarts services, restores a dump and checks both receipts. After the commuter, guardian and operator scenarios, it stops the FCM worker while a synthetic trip enqueues an alert. It restores the services, verifies an expired alert stays unsent and checks the active checkpoint before cleanup. |
| `make test` | Integration tests against local API, database and Redis plus ETA, authorization, webhook and provider adapter tests. |
| `CHROME_BIN=/usr/bin/google-chrome npx playwright test` | Passenger search, language toggle, permanent link, staff sign-in, role-scoped forms, keyboard and narrow-screen interaction, school tools during a billing outage, and importing a GeoJSON route revision. Use Playwright's bundled Chromium by omitting CHROME_BIN. |
| `flutter analyze && flutter test && flutter build apk --debug` | Run in each mobile app with Android SDK and a compatible JDK. Driver login, passenger discovery and passenger persistence are covered by Flutter tests. |

The synthetic journeys test service-day skip/confirmation, late subscriptions including a WhatsApp boarding under 30 seconds from the stop and overlapping one-time/recurring eligibility. School cases verify separate school number routing, app pairing, FCM delivery, renewable sessions, sibling grouping, unknown senders, one-use links, wrong-trip denial, live revocation and holiday suppression. The operator scenario exercises public aliases, repeated stop occurrences, draft publication, substitution, QR rotation, budget reconciliation and suspension. Its concurrent search/status and GPS-to-WebSocket timings describe a short development workload.

## Device and deployment acceptance

Use consented test accounts and a separate staging environment. Run a recorded route while checking Android foreground service status and battery. For passenger push, test minimized, terminated, foreground, force-stopped, offline and permission-denied states on real Android and iOS. Check late notifications and deep links after the bus ends. Record device model, OS, timestamps for send/receipt/display and whether a duplicate appeared. Repeat school revocation, restore and provider failure drills in staging. Track unresolved requirements in [implementation status](IMPLEMENTATION_STATUS.md).

## Two-stage GPS and client tracking

`make smoke` runs `tests.scenario_gps` with synthetic packets and fake providers. It stops the GPS consumer, checks raw tracking and sampling, leaves messages with an abandoned consumer and restarts the service. It checks eventual ETA, delayed and offline snapshots over both transports and cleanup on cancellation.

Run `flutter analyze` and `flutter test` in both mobile apps. For field validation, configure `MAP_STYLE_URL`, follow a simulated trip and verify marker motion at different sampling intervals. Interrupt connectivity, restore it and switch tabs. Check that the marker disappears when offline, a delayed warning appears for stale fixes and leaving the view closes the socket.
