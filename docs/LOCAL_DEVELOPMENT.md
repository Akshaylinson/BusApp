# Local development

Docker Compose v2 is sufficient for the server stack. The local builds use pinned npm, uv and Flutter package lockfiles. Defaults work without copying .env.example. The repository includes demo database passwords and webhook test values intended only for this local environment.

## Server commands

```bash
make up
docker compose ps
docker compose logs -f api worker dispatcher
docker compose run --rm api pytest -q
make backup
docker compose down
```

The normal shutdown preserves pgdata and redisdata. Backups go to the ignored backups directory with restricted local permissions. The smoke script restores a dump into a second database inside its own disposable project and checks durable receipts. Production still requires encrypted independent backups and retention controls. This Compose deployment runs on one host.

The platform console onboards institutions and configures plans and shared stops. A school or operator can publish directional routes, register drivers and vehicles, schedule or cancel departures and export usage. The passenger board supports ordered stop selection, direction-specific results and active tracking. Open the mobile driver app or run the simulator to supply GPS. No profile fabricates moving vehicles automatically.

## Publish a route revision

Sign in as an institution administrator and open **Routes and operations → Create directional route**. Choose a published source route to copy its geometry and ordered stop occurrences, or start a new route. Import a verified GeoJSON LineString or paste longitude/latitude pairs. The preview shows the road geometry and the selected stops in travel order. Save the draft, then publish it. Existing departures retain their assigned route version. Select the new version when scheduling a new departure.

## Web apps

Use Node 22 and npm from the repository root.

```bash
npm ci
npm run typecheck
npm run build
npx playwright install chromium
npx playwright test
```

The browser smoke test expects the gateway running. Set CHROME_BIN to a system Chromium/Chrome executable to use an existing installation. Set TRANSIT_URL to test a different gateway.

## Flutter apps

Use Flutter 3.47.0 and Dart 3.13, or compatible versions with the checked-in lockfiles. Run these commands from either apps/driver-mobile or apps/passenger-mobile:

```bash
flutter pub get --enforce-lockfile
flutter analyze
flutter test
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8080/api/v1
flutter build apk --debug
```

The Android emulator reaches the host via 10.0.2.2. For a USB Android phone, use adb reverse tcp:8080 tcp:8080 and set API_BASE_URL to http://127.0.0.1:8080/api/v1. For a private LAN test, bind GATEWAY_BIND to the host's LAN address and use that address in the mobile URL. Debug Android manifests allow local HTTP. Keep the local demo accounts and data on a trusted network.

**Driver** — Sign in, select an assigned departure and start while parked. Android requests location permission and uses the geolocator foreground service with a persistent status notification. The app buffers original samples in SQLite, capped at one hour and 360 samples, and sends old samples through the history-only endpoint. Resume GPS explicitly after reopening the app. End the trip after parking.

**Passenger** — Search a stop pair or scan a vehicle QR. Save a regular journey with travel days and pickup/drop-off preferences, or subscribe to a single trip. Regular edits are queued in SQLite until the server acknowledges them. The app caches previously opened services and timetables and can show the ordered stops without map tiles. It requests camera permission for scanning. Tracking does not require passenger location.

For Android builds install SDK 37 and JDK 21 or newer. If Flutter selects an older Gradle JDK, use `GRADLE_OPTS="-Dorg.gradle.java.home=$JAVA_HOME" flutter build apk --debug` with JAVA_HOME pointing to the newer JDK. The debug artifacts for each app are under `build/app/outputs/flutter-apk/app-debug.apk`. Native iOS compilation and signing require macOS and Xcode. The iOS simulator uses the host loopback address for API_BASE_URL.

## Provider development

Use the built-in fake modes. Public vehicle links have a demo conversation control during an active trip. School flows use the signed webhook, app pairing and synthetic guardian records exercised by `make smoke`. Follow the [school setup guide](SCHOOL_DELIVERY.md) for the branded app build and dedicated number settings. An external provider account is unnecessary for local development. See [provider setup](PROVIDER_SETUP.md) for separate live adapter configuration and [operations](OPERATIONS.md) for monitoring and recovery.
