Codeless Transit — Complete System Architecture v1.1
Multi-tenant transportation SaaS | School buses + Private buses | Smartphone GPS | WhatsApp + FCM

Now that we have clarified the capabilities of Firebase Cloud Messaging, I believe we can finalize the fundamental architecture of Codeless Transit.

Your colleague's recommendation is broadly correct. FCM solves our biggest concern in the private bus sector: delivering large volumes of time-sensitive notifications without paying for every message.

We will use Firebase exclusively for notification delivery. Our backend, authentication, databases, GPS processing, passenger accounts, subscriptions, billing and business logic will remain completely independent.

There are a few technical details in your colleague's implementation that I would refine before using it in production, particularly batch processing, delivery reliability and persistent background workers.
1. Final product ecosystem
Codeless Transit
One transportation platform · Two business sectors

Transit School
Institutional transportation
School administration

Student–guardian mapping

Branded guardian app with FCM or a platform-managed WhatsApp number dedicated to the school

Private live tracking

School-funded subscription


Transit Public
Private bus transportation
Private bus operators

Temporary WhatsApp users

Regular passenger app

Free FCM notifications

Operator-funded subscription




Central backend1

Mobile codebases 2, with school variants built from the passenger app

WhatsApp numbers 1 public number plus one for each WhatsApp school

Web interfaces2

Additional GPS hardware0

Passenger subscription₹0



Each school selects one delivery method. The shared backend authorizes the guardian and checks active assignments for both methods. See [school delivery and rollout](docs/SCHOOL_DELIVERY.md).

KSRTC and government-operated public transportation are outside the current project scope. We are focusing exclusively on schools and private bus operators.
2. FCM capacity — is 600,000 messages per minute enough?
I checked the official Firebase documentation. Your colleague is correct about the default HTTP v1 downstream messaging quota of 600,000 quota tokens per minute and the absence of per-message charges. 
Firebase+2

FCM default quota6,00,000
Messages per minute
Equivalent average rate10,000/sec

Per-message fee₹0

Theoretical hourly quota3.6 crore



Quota capacity is not a guaranteed delivery throughput or latency SLA.
For Codeless Transit, this provides considerable room for growth.

Assume every regular private bus passenger receives one pickup and one destination notification daily.
Daily passengers	Notifications/day	If spread over 4 peak hours	Average quota utilization during those hours
10,000	20,000	83/min	0.014%
50,000	1,00,000	417/min	0.069%
1 lakh	2 lakh	833/min	0.139%
5 lakh	10 lakh	4,167/min	0.694%
10 lakh	20 lakh	8,333/min	1.389%
50 lakh	1 crore	41,667/min	6.944%
1 crore	2 crore	83,333/min	13.889%

Even at one crore daily passengers, our modeled average notification volume remains below the default quota. Actual peak traffic could be much higher than these averages.
Interactive FCM capacity calculator
Daily active private bus passengers
10,0001,00,00010,00,0001,00,00,000
Daily notifications per passenger

2



Combined daily peak operating window

240 min



Simulated peak traffic multiplier

5×




Total notifications/day2,00,000

Average messages/minute833

Simulated peak/minute4,167

FCM messaging fee₹0


Default quota utilization

0.69%



Modeled peak remains within the default quota.
Planning simulation using two or more device-targeted alerts and an adjustable burst multiplier. Not a benchmark or guaranteed capacity.
What if we exceed the 600,000 limit?
FCM can return HTTP 429 RESOURCE_EXHAUSTED when quota or serving capacity is exceeded.

Our backend must then:
- Respect the provider's Retry-After instruction.
- Apply exponential backoff with jitter.
- Retry only while the arrival notification is still relevant.
- Drop expired notifications.
- Request a higher project quota if sustained growth requires it.
Google provides a process for eligible projects to request additional quota. 
Firebase+2


Realistically, our own GPS infrastructure, map hosting, database, network connections and customer acquisition will become more significant scaling challenges long before we approach the default FCM limit.
3. Important corrections to your colleague's implementation
Your colleague has provided a good starting point. However, we should not copy the code directly into production without these improvements.
Colleague's proposal	Production clarification
FCM is free	Correct
600,000 messages/minute	Correct default project quota
High-priority Android notifications	Correct for genuinely time-sensitive, visible alerts
APNs priority 10	Correct for immediate visible iOS alerts
500 tokens per SDK batch	Correct maximum batch size
10,000 users require only 20 HTTP calls	Incorrect; 20 SDK batches do not mean only 20 network requests
Delivery in under two seconds	Not guaranteed
Works when application is closed	Generally supported, with operating system exceptions
FastAPI BackgroundTasks	Suitable for prototypes, not durable production dispatch
High notification channel importance	Recommended, but users can override it

The Firebase Admin SDK supports multicast groups of up to 500 registration tokens, but its send-each methods perform individual message sends. We should not assume that 10,000 recipients translate into only 20 lightweight HTTP requests. 
Firebase+2


High priority also does not guarantee immediate display. Android may deprioritize high-priority messages that do not produce visible notifications, and users can disable notifications or force-stop an application. 
Firebase+1


For our project, we will use a persistent notification worker with controlled concurrency rather than running every send operation directly inside FastAPI.

4. Complete system architecture
Proposed logical architecture. All core business services remain self-hosted; external providers are used for messaging delivery.
We should implement this as a modular monolith initially. There is no reason to introduce Kubernetes, Kafka or a large microservice infrastructure before we have paying customers and actual traffic.

The API server and background notification worker can run as separate processes or containers while sharing the same application codebase.
5. Multi-tenant architecture
Every institutional customer is represented by a tenant.
Tenant category	Example	Enabled modules
SCHOOL	A private school	Students, guardians, school transport, app or WhatsApp
PRIVATE_OPERATOR	St. Antony's Travels	Fleet, public routes, QR codes, passenger alerts

Tenant 001 — School A
School sector · 30 buses · 1,200 students

Tenant 002 — School B
School sector · 15 buses · 600 students

Tenant 003 — St. Antony's
Private operator · 5 buses · 12 scheduled services

Tenant 004 — Royal Travels
Private operator · 10 buses · 30 scheduled services


One shared PostgreSQL cluster

Example tenant configurations using fictional data.
Every tenant-specific entity must carry a tenant identifier. Backend authorization and PostgreSQL Row-Level Security should prevent cross-tenant access.

The public stop directory and public route search are exceptions: these can intentionally aggregate authorized private-operator information, but must never expose school bus data.
6. Complete application ecosystem
6.1 Codeless Transit Administration
A single Next.js web application containing three administration roles.
Codeless super-admin


Tenant onboarding

Subscription management

System monitoring

WhatsApp configuration

Public stop directory

Revenue and usage reports

Support management

Audit and security




School admin


Overview

Vehicles

Drivers

Routes & stops

Students

Guardians

Transport assignments

Live fleet

School calendar

WhatsApp usage

Billing & settings


Private operator


Overview

Vehicles

Drivers

Routes & stops

Service schedules

Active trips

Vehicle QR codes

Live fleet

Passenger statistics

Messaging usage

Billing & settings



The operator dashboard should display aggregate passenger statistics rather than unnecessarily exposing personal commuter travel histories.
6.2 Codeless Transit Driver
One Flutter driver app for Android and iOS serves both sectors. The iOS build still needs Xcode and device verification.
Core functionality

Driver authentication and vehicle assignment.

Scheduled service selection and trip start/end.

Android foreground GPS service and iOS automotive navigation settings. Active trips use adaptive sampling with a stationary heartbeat.

Offline buffering, GPS health and network recovery.

Automatic route progress updates.
Illustrative app interface.

The driver starts the assigned trip before moving and ends it after parking. The application should require no interaction while driving.

Recommended GPS transmission intervals are five seconds near relevant stops, ten seconds during normal movement and thirty seconds while stationary. GPS collection stops when the trip ends.

An authenticated driver session should be bound to a specific active trip so that another phone cannot simply submit arbitrary coordinates for that vehicle.
6.3 Codeless Transit Passenger
This is the public-facing Android and iOS application for private bus passengers.
Bus discovery
Find direct buses using pickup and destination.

Live bus tracking
Real-time GPS, route progress and ETA.

My regular journeys

Saved services, pickup and destination, selected weekdays, pause or edit reminders.


Arrival reminders

Free pickup and drop-off notifications using FCM, including when the app is backgrounded.



The application should support both temporary journeys and permanent recurring journeys. A permanent passenger can travel on another bus without modifying their regular settings.
6.4 Guardian access
The branded app uses one-time pairing and FCM. The dedicated WhatsApp number accepts commands for its own school only. Sibling choices are scoped to the active school.

Parents have access to:
- Their assigned school buses.
- Multiple children attending the selected school. Families use each school's own app or number.
- Five-minute arrival alerts.
- Private live tracking links.
- Malayalam and English interactions.
The school verifies guardian authorization. The system never assumes that a WhatsApp sender is entitled to view a child simply because the sender knows their name or school.
6.5 WhatsApp Public
We retain this number for temporary private bus passengers who don't want to install the mobile application.

Its primary functionality is one-time destination reminders. Temporary subscriptions expire after the trip, and associated temporary personal records are removed after five days under the retention policy.

Regular commuter notifications should be handled through the mobile application rather than WhatsApp.

7. Final smart QR workflow
Every private bus will receive a permanent QR code, linked to a unique public vehicle reference.
https://transit.codelessai.in/b/ST004


The printed QR does not need to change when the bus begins a new trip or changes its assigned route.
Smart QR landing page demonstration
[ ] Transit app already installed

AndroidiOS


Codeless Transit
Smart travel for everyone.
St. Antony's — ST004

Thrissur → Kunnamkulam
Illustrative active service
 Set destination reminder Install free Transit app
Simulation only. The prototype does not open real store listings or send messages.
We will implement verified Android App Links and iOS Universal Links, with a responsive web fallback.

Freshly installed applications may not automatically recover the original bus ID on every platform. The MVP can ask users to reopen the link or rescan the QR rather than introduce a paid deferred deep-linking service.
8. Shared GPS and route processing engine
This is the foundation of the entire product. Both sectors use exactly the same location processing and ETA infrastructure.
8.1 Transportation data hierarchy

This distinction matters because a private bus may complete eight or ten trips daily, while a school bus may perform only two. A vehicle can also be temporarily replaced without changing the scheduled service that passengers follow.
8.2 GPS ingestion
The driver's application sends coordinates through an authenticated HTTPS endpoint.
POST /api/v1/driver/trips/{trip_id}/location


{
  "latitude": 10.5276,
  "longitude": 76.2144,
  "speed_kmh": 32,
  "accuracy_m": 12,
  "heading": 75,
  "sequence": 1028,
  "recorded_at": "2026-12-09T07:25:00+05:30"
}


The backend validates the driver, trip, timestamp and GPS quality before accepting the update.

The API commits the raw checkpoint and a tenant-scoped recovery row, writes the expiring vehicle position to Redis, publishes to the trip channel and appends to gps:processing. The response recommends 5 seconds within 300 m of an upcoming stop. Elsewhere it recommends 10 seconds above 2 m/s and 30 seconds at lower speeds, including 2 m/s.

The GPS worker processes each trip in sequence, updates route progress and visits, creates eligible approach alerts and removes the recovery row. A second signal refreshes the ETA. Public tracking applies only to private operators. School views require authorization. Delayed snapshots flag the last known position as stale. Offline snapshots omit coordinates by returning null.

The passenger map interpolates between fixes at 100 ms intervals. The public trip socket provides updates while the view is open. One REST snapshot per interruption bridges reconnect attempts with exponential backoff capped at 30 seconds.

8.3 Fixed-route ETA calculation
We do not need AI, expensive real-time routing APIs or complex navigation algorithms.

Each route contains a stored road polyline and ordered stops. The backend projects the bus's current position onto the route and estimates remaining travel time using observed segment speeds and historical stop delays.
Schematic route illustration, not an actual geographical map.
The approximate calculation is:
\[
ETA = \sum \text{remaining segment travel times}
+\sum \text{expected stop delays}
\]

Once the bus approaches a stop within the configured threshold, the backend generates an event.
{
  "event_type": "STOP_APPROACHING",
  "trip_id": "TRIP_001",
  "service_id": "SERVICE_0700",
  "vehicle_id": "BUS_ST004",
  "route_stop_id": "ROUTE_STOP_05",
  "eta_seconds": 300,
  "event_timestamp": "2026-12-09T07:25:00+05:30"
}


This event is shared across all eligible passengers, rather than recalculating ETA for each passenger.

Repeated or looping routes should use the unique route-stop occurrence, not simply the general bus stop ID.
9. The central notification engine
This is where FCM becomes part of the architecture.
1. GPS update received
   
   Driver reports the latest bus location.
2. Stop event generated
   
   The ETA engine determines that the bus is approximately five minutes away.
3. Identify eligible recipients
   
   Match the trip, service, stop, weekday, notification preference and authorization.
4. Create persistent notification jobs
   
   Save unique notification records in the PostgreSQL outbox.
5. Background worker processes jobs
   
   Apply rate limits, expiration checks and message templates.
6. Select delivery channel
   WhatsApp
   Dedicated-number schools and temporary private WhatsApp passengers
   
   FCM
   Android and iOS passengers and paired school guardians
7. Update delivery status
   
   Record provider acceptance, failures, retries and invalid device tokens.

Unlike the previous WhatsApp-only proposal, the private bus sector can now support recurring alerts at zero FCM messaging cost.

We will use the same FCM integration for Android and iOS passenger applications, with Apple APNs configured through Firebase. This is simpler than maintaining separate Android FCM and direct iOS APNs adapters at launch.
10. Production FCM implementation
10.1 Firebase project configuration
Create a Firebase project specifically for Codeless Transit Passenger.

We should maintain separate development and production Firebase projects so that testing never accidentally sends notifications to real passengers.
Firebase product	Use
Cloud Messaging	Yes
Firebase Core	Required SDK initialization
Firebase Authentication	No
Firestore	No
Realtime Database	No
Firebase Storage	No
Firebase Hosting	No
Cloud Functions	No
Firebase Analytics	Not required

There is no need to move any part of our existing backend or database into Firebase.
10.2 Passenger application configuration
Flutter requires the following packages:
flutter pub add firebase_core
flutter pub add firebase_messaging
flutter pub add flutter_local_notifications
flutter pub add flutter_secure_storage
flutter pub add sqflite


Then configure the application with FlutterFire CLI:
dart pub global activate flutterfire_cli

flutterfire configure


For iOS, we also need to enable the appropriate push notification capabilities and configure an APNs authentication key in Firebase.

The official Flutter FCM setup documentation covers the platform-specific requirements. 
Firebase

10.3 Device registration
When a passenger installs the application:
1. Create an anonymous passenger account or installation identity.
2. Generate a secure backend credential for that installation.
3. Request permission to display notifications.
4. Obtain the FCM registration token.
5. Register that token with our FastAPI backend.
6. Synchronize the passenger's selected notification subscriptions.
Example endpoint:
POST /api/v1/passengers/devices


{
  "installation_id": "DEVICE_1024",
  "fcm_token": "<firebase-registration-token>",
  "platform": "android",
  "language": "ml",
  "app_version": "1.0.0"
}


The device ID must not act as the authentication credential by itself.

FCM tokens can change, so the Flutter application must listen for token refresh events and update the backend accordingly.
10.4 Backend FCM integration
Install the Firebase Admin SDK on our backend.
pip install firebase-admin


Initialize it using a securely mounted service account credential or an appropriate workload identity.
import firebase_adminfrom firebase_admin import credentialsfirebase_admin.initialize_app(    credentials.ApplicationDefault())



Credentials must never be committed to GitHub or bundled inside the passenger application.
Notification delivery adapter
The following is a more appropriate starting point for Codeless Transit than directly dispatching notifications inside a public FastAPI endpoint.
from datetime import datetime, timedelta, timezone            notification=messaging.Notification(                title=title,                body=body,            ),            data={                "event_id": event_id,                "trip_id": trip_id,                "alert_type": alert_type,                "stop_name": stop_name,                "expires_at": expires_at.isoformat(),            },            android=messaging.AndroidConfig(                priority="high",                ttl=timedelta(seconds=ttl_seconds),                notification=messaging.AndroidNotification(                    channel_id="bus_arrival_alerts",                    sound="default",                ),            ),            apns=messaging.APNSConfig(                headers={                    "apns-priority": "10",                    "apns-push-type": "alert",                    "apns-expiration": str(                        int(expires_at.timestamp())                    ),                },                payload=messaging.APNSPayload(                    aps=messaging.Aps(                        sound="default"                    )                ),            ),        )        response = messaging.send_each_for_multicast(            message        )        for token, result in zip(            batch, response.responses        ):            results.append({                "token": token,                "success": result.success,                "message_id": result.message_id,                "error": (                    str(result.exception)                    if result.exception                    else None                ),            })    return results



This is a reference implementation, not fully tested production code. The worker must additionally handle per-recipient retries, permanent token errors, remaining TTL recalculation, localization, concurrency limits and durable job state.

The 120-second Android TTL is a proposed policy to avoid delivering significantly delayed arrival alerts.
10.5 Why not FastAPI BackgroundTasks?
FastAPI background tasks are associated with the application process. If the server restarts or crashes during dispatch, queued work may be lost.

Instead, use:

PostgreSQL transactional outbox + Redis-backed Celery workers.

The persistent outbox is the source of truth. If Redis or the worker becomes unavailable, outstanding jobs can be recovered, provided they have not expired.

We also maintain independent queues for FCM and WhatsApp so that a messaging slowdown in one sector does not block the other.
10.6 Notification deduplication
Each notification should have a unique logical identifier.
trip_id
+ route_stop_id
+ recipient_id
+ alert_type


For example:
TRIP_001:STOP_05:PAX_1024:PICKUP


A PostgreSQL unique constraint prevents creating the same logical notification repeatedly.

We should aim for effectively-once display, but cannot guarantee exactly-once network delivery. A provider request may succeed even if the worker loses the response. The mobile app should also use event IDs and stable notification identifiers to suppress duplicates where possible.
10.7 Flutter notification handling
Create the Android arrival notification channel with high importance.
const AndroidNotificationChannel arrivalChannel =
    AndroidNotificationChannel(
  'bus_arrival_alerts',
  'Bus Arrival Alerts',
  description: 'Pickup and destination reminders',
  importance: Importance.max,
  playSound: true,
);


Handle the application lifecycle as follows:
Application state	Notification handling
Foreground	Flutter receives message and displays local notification
Background	Operating system displays FCM notification payload
Normally terminated	Operating system can display notification
User taps notification	Open the relevant bus tracking screen
Android force-stopped	User may need to reopen the app
Notifications disabled	Display permission warning inside the app
Phone offline	Message may expire before delivery

A background handler can process supported background messages, but it is not required to manually display every notification that the operating system already displays. Doing both could create duplicate alerts.

11. Passenger identity and account architecture
We should implement designated passenger identities without forcing traditional registration.

When someone installs Transit Passenger, the backend automatically creates an anonymous passenger ID.
Passenger ID: PAX_2026_0001024
Device ID: DEVICE_8972


This gives us the benefits of a user account without unnecessary registration friction.
Data	Local device	Backend
Anonymous passenger ID	✓	✓
Installation credentials	✓	Secure verification
Preferred name	Optional	Not required
Phone number	Not required	Not required
Email	Not required	Not required
Profile photo	No	No
Saved favorite buses	✓	Optional
Regular journeys	✓	✓
Notification weekdays	✓	✓
FCM token	✓	✓
Passenger GPS	No	No

The backend stores only the minimal travel preferences necessary to generate notifications.

If the passenger changes phones or uninstalls the application, their anonymous preferences may be lost. Optional account recovery or secure device migration can be introduced later.
12. Private passenger categories
Feature	WhatsApp temporary	App temporary	App permanent
Scan vehicle QR	✓	✓	✓
Set one-time destination	✓	✓	✓
WhatsApp reminder	✓		
Free FCM reminder		✓	✓
Live bus tracking		✓	✓
Find available buses		✓	✓
Recurring pickup alerts			✓
Recurring destination alerts			✓
Select weekdays			✓
Multiple saved journeys			✓
Edit or pause preferences			✓
Passenger subscription fee	Free	Free	Free

A permanent app passenger can create a temporary journey without affecting their saved recurring preferences.
Regular passenger notification example
Example recurring journey
St. Antony's — 7 AM service
Monday to Saturday


1. 07:10 AM — Pickup reminder
   
   Your bus will reach Muthuvara in approximately five minutes.
2. 07:15 AM — Expected pickup
   
   Passenger can confirm boarding or activate the destination reminder.
3. 07:35 AM — Destination reminder
   
   Your bus will reach Kecheri in approximately five minutes.
4. 07:40 AM — Expected drop-off
   
   Today's journey ends. Tomorrow's recurring preferences remain active.
Illustrative journey. Destination alerts can be automatic or require daily travel confirmation, according to passenger preferences.
If the bus does not operate, no notifications are generated. If a permanent passenger does not travel that day, they can pause reminders or use the optional travel-confirmation workflow.
13. Complete database architecture
We will use one PostgreSQL database cluster with PostGIS support.
Core transportation tables
Table	Responsibility
tenants	Schools and private bus companies
users	Staff and administrative accounts
tenant_memberships	Staff roles and access
drivers	Driver profiles
vehicles	Bus registration and configuration
driver_assignments	Driver-to-vehicle assignments
stops	Public or tenant-private stops
stop_aliases	Malayalam and English stop names
routes	Route definitions and geometry
route_stops	Ordered stop occurrences
services	Recurring departures and directions
service_calendars	Operating days and exceptions
trips	Actual active and completed journeys
trip_stop_events	Stop approach, arrival and departure
vehicle_qr_codes	Permanent smart-link references

School-specific tables
Table	Responsibility
students	Minimal student information
guardians	Guardian identity
student_guardians	Verified guardian authorization
student_transport_assignments	Assigned route, service and stop
school_calendars	Holidays and closures
guardian_preferences	Language and reminder preferences

Private bus passenger tables
Table	Responsibility
passenger_accounts	Anonymous or optional registered identity
passenger_devices	Installation IDs and FCM tokens
regular_journeys	Recurring bus service subscriptions
temporary_app_journeys	One-time app-based travel alerts
temporary_whatsapp_journeys	One-time WhatsApp destination alerts
daily_journey_states	Current-day reminder and travel status
passenger_preferences	Language and notification settings

Messaging and billing tables
Table	Responsibility
tenants.whatsapp_phone_number_id	Unique school number provisioned by the platform
guardian_devices	Scoped pairing, session and FCM delivery
whatsapp_contacts	Messaging identities
chat_sessions	Short-lived chatbot conversation state
consent_records	WhatsApp permissions and opt-outs
notification_outbox	Persistent notification jobs
notification_deliveries	Provider acceptance and error records
subscriptions	Institutional SaaS subscriptions
billing_usage	Tenant-level messaging consumption
audit_logs	Security and administrative activity

Redis storage
Redis should handle short-lived operational information rather than permanent passenger records.
vehicle:{vehicle_id}:location
trip:{trip_id}:state
trip:{trip_id}:stop_etas
service:{service_id}:active_trip
service:{service_id}:stop:{stop_id}:subscriptions
whatsapp:{channel_id}:{contact_id}:session


PostgreSQL remains the authoritative source for business records.
14. Public bus discovery engine
This functionality will be one of the most valuable features of the passenger application.

The passenger selects a pickup point and destination. The backend identifies all participating private buses that serve those two stops in the correct direction.
Private bus search prototype
Pickup pointThrissur
DestinationKecheri
 Find buses
Simulated direct buses · Thrissur → KecheriSt. Antony's
ST004 · Live service
4 min
To pickup


Royal Travels
RT012 · Live service
11 min
To pickup


Little Flower
LF021 · Live service
18 min
To pickup


Illustrative route search with fictional vehicles and ETAs. Not live transport data.
The backend query needs to check:
- Whether both stops exist in a route.
- Whether their order matches the direction of travel.
- Whether the relevant trip is active.
- Whether the bus has already passed the pickup stop.
- Whether the GPS position is sufficiently recent.
- The estimated arrival time at the pickup point.
Search results should be sorted by live ETA. Scheduled services without live GPS can be listed separately as scheduled, not live.

We will initially avoid multi-bus transfer planning.
15. API architecture
All applications communicate with the same versioned REST API.
Method	Endpoint	Function
POST	/api/v1/auth/login	Staff and driver authentication
POST	/api/v1/tenants	Tenant onboarding
GET	/api/v1/vehicles	Authorized fleet listing
POST	/api/v1/routes	Create route
POST	/api/v1/services	Create scheduled service
POST	/api/v1/trips/start	Start trip
POST	/api/v1/trips/{id}/location	GPS ingestion
POST	/api/v1/trips/{id}/end	End trip
GET	/api/v1/public/stops	Search public bus stops
GET	/api/v1/public/buses/search	Find matching buses
GET	/api/v1/public/trips/{id}/status	Public live trip status
POST	/api/v1/passengers/register	Anonymous account creation
POST	/api/v1/passengers/devices	Register FCM token
POST	/api/v1/passengers/journeys	Save regular or temporary journey
PATCH	/api/v1/passengers/journeys/{id}	Change preferences
DELETE	/api/v1/passengers/journeys/{id}	Remove subscription
GET/POST	/webhooks/whatsapp	Meta verification and incoming events
WebSocket	/ws/public/trips/{trip_id}	Private operator live location stream

Public endpoints must expose only private bus information. School tracking endpoints require separate guardian or school authorization.

Notification triggering should be internal to the transportation event engine, not an externally accessible endpoint accepting arbitrary recipient tokens.
16. Complete project folder structure
I recommend a monorepo with shared API contracts and reusable Flutter packages.
codeless-transit/
│
├── apps/
│   ├── admin-web/
│   │   ├── super-admin/
│   │   ├── school/
│   │   └── private-operator/
│   │
│   ├── driver-mobile/
│   │   ├── lib/
│   │   └── android/
│   │
│   ├── passenger-mobile/
│   │   ├── lib/
│   │   ├── android/
│   │   └── ios/
│   │
│   └── tracking-web/
│       ├── school/
│       ├── public/
│       └── smart-links/
│
├── backend/
│   ├── app/
│   │   ├── core/
│   │   │   ├── config/
│   │   │   ├── authentication/
│   │   │   ├── tenants/
│   │   │   └── permissions/
│   │   │
│   │   ├── transport/
│   │   │   ├── vehicles/
│   │   │   ├── drivers/
│   │   │   ├── stops/
│   │   │   ├── routes/
│   │   │   ├── services/
│   │   │   ├── trips/
│   │   │   ├── gps/
│   │   │   └── eta/
│   │   │
│   │   ├── sectors/
│   │   │   ├── school/
│   │   │   │   ├── students/
│   │   │   │   ├── guardians/
│   │   │   │   └── assignments/
│   │   │   │
│   │   │   └── private_bus/
│   │   │       ├── operators/
│   │   │       ├── passengers/
│   │   │       ├── discovery/
│   │   │       └── journeys/
│   │   │
│   │   ├── notifications/
│   │   │   ├── events.py
│   │   │   ├── matcher.py
│   │   │   ├── outbox.py
│   │   │   ├── worker.py
│   │   │   ├── templates.py
│   │   │   └── providers/
│   │   │       ├── base.py
│   │   │       ├── fcm.py
│   │   │       └── whatsapp.py
│   │   │
│   │   ├── whatsapp/
│   │   │   ├── webhook.py
│   │   │   ├── channel_router.py
│   │   │   ├── school_chatbot.py
│   │   │   └── public_chatbot.py
│   │   │
│   │   ├── realtime/
│   │   ├── billing/
│   │   ├── audit/
│   │   └── main.py
│   │
│   ├── migrations/
│   └── tests/
│
├── packages/
│   ├── flutter-api-client/
│   ├── flutter-transport-models/
│   ├── flutter-map-components/
│   └── translations/
│
├── infrastructure/
│   ├── docker-compose.yml
│   ├── caddy/
│   ├── postgres/
│   ├── redis/
│   ├── monitoring/
│   └── backups/
│
└── docs/
    ├── architecture/
    ├── api/
    └── security/


The driver application and passenger application can share models, maps, translation files and API utilities without being the same application.

17. Final technology stack
Considering your existing experience with FastAPI, Next.js, Flutter, Docker, PostgreSQL and Redis, we can develop this product without introducing a substantially unfamiliar technology ecosystem.
BackendPython · FastAPI · SQLAlchemy · Alembic



DatabasePostgreSQL · PostGIS



Cache and live stateRedis



Background workersCelery · Redis · PostgreSQL outbox



Web applicationsNext.js · TypeScript · Tailwind CSS



Driver application · Flutter with Android foreground service and iOS background location



Passenger applicationFlutter · Android and iOS



MapsMapLibre · OSM-derived map tiles



Live communicationWebSocket · Redis Pub/Sub



Mobile notificationsFirebase Cloud Messaging · APNs



WhatsApp messagingMeta Cloud API · Public number and dedicated school numbers



Mobile storageSQLite · Secure credential storage



AuthenticationCustom backend authentication · JWT



DeploymentDocker Compose · Linux · Caddy



MonitoringPrometheus · Grafana · Structured logs



LanguagesEnglish · Malayalam




We do not require dedicated GPUs, AI models, paid chatbot services, Firebase databases, Kubernetes or separate backend deployments for each customer.
18. Deployment and infrastructure scalability
Phase 1 — Single VPS
During development and the first pilot, we can deploy the entire infrastructure on one sufficiently sized Linux VPS.
Initial Docker deployment
Linux VPS
Suggested starting specification: 4 vCPU · 8 GB RAM


Caddy


FastAPI


PostgreSQL + PostGIS


Redis


Celery worker


Admin web


Tracking web


Monitoring





Independent encrypted backup storage


The backup storage must not exist only on the same VPS.
Phase 2 — Separate operational services
As schools and private operators increase, separate the API servers, database, Redis and notification workers.
Phase 3 — Horizontal scaling
When traffic requires it, introduce multiple API replicas, additional GPS processing workers, WebSocket gateways, partitioned telemetry storage and independently scalable notification workers.
Future horizontally scaled deployment using the same modular business architecture.
There is no need to build this distributed infrastructure immediately. Scaling should follow actual measurements.
19. GPS infrastructure capacity calculator
FCM capacity is unlikely to be our first bottleneck. GPS ingestion and live tracking connections are more relevant.
Total enrolled buses
GPS upload interval
5 sec10 sec15 sec30 sec

Daily operating hours per bus

6



Fleet simultaneously active at peak

70%



Simultaneous viewers per active bus

5




Daily GPS updates43,200

Peak GPS uploads/sec1

Peak live viewer connections35

Live viewer updates/sec7


Illustrative workload assuming one location fan-out per GPS update. Real traffic and capacity depend on adaptive sampling, usage patterns and load testing.
For example, 10,000 private buses each operating eight hours daily and reporting every ten seconds generate approximately 2.88 crore GPS updates daily.

That volume is manageable with an appropriately scaled architecture, but it is not a workload we should assume a single inexpensive VPS can handle without testing.
20. Estimated monthly infrastructure costs
These are engineering planning budgets, not verified hosting quotations or capacity benchmarks.
Stage	Enrolled buses	Estimated monthly infrastructure
Development	1–10	₹800–₹2,000
Initial pilot	10–50	₹1,500–₹4,000
Early commercial	50–250	₹3,000–₹10,000
Regional deployment	250–1,000	₹10,000–₹35,000
Larger deployment	1,000–5,000	₹30,000–₹1.5 lakh
Statewide deployment	5,000–20,000	₹1 lakh–₹5 lakh+

The estimates exclude WhatsApp message charges, staff, sales, customer support, app publishing, taxes and professional security reviews.

The actual monthly cost will depend particularly on:
- GPS update frequency and retained history.
- Simultaneous live tracking sessions.
- Map tile bandwidth and hosting.
- Database availability and backup requirements.
- Notification worker concurrency.
FCM remains a zero-per-message-cost component under its current pricing model.
21. Revenue and billing architecture
We have finalized that neither school parents nor private passengers pay individual subscription fees.

Our customers are the institutions.
Revenue category	Paying customer
School transport subscription	School
School WhatsApp consumption	School
Private bus tracking subscription	Bus operator
Temporary passenger WhatsApp consumption	Bus operator
Permanent passenger FCM alerts	Included
Passenger application	Free
Advertising	Outside current scope

Private sector cost advantage
10,000 regular passengers · Two daily alerts · 30 daysWhatsApp-only architecture
6 lakh billable messages at assumed ₹0.115/message
₹69,000



FCM architecture
6 lakh app notifications
₹0



Potential annual messaging expense avoided₹8.28 lakh
Assumes all WhatsApp alerts are billable at the modeled rate. Excludes temporary users, free messaging allowances, app maintenance and infrastructure costs.
We should finalize institutional subscription prices after the pilot, when we understand actual operating and customer support expenses.
22. Privacy, security and reliability
These requirements should be implemented during development rather than added after launch.
Area	Requirement
School bus privacy	Authorized guardians only
Private bus visibility	Public location during active service only
Driver privacy	GPS tracking only during authorized trips
Passenger privacy	Minimal anonymous identity
Tenant isolation	Server authorization and database-level protection
GPS integrity	Timestamp, accuracy and authenticated trip validation
Notification security	Server-controlled recipients and protected credentials
WhatsApp webhooks	Signature verification and deduplication
Temporary passenger retention	Five-day deletion policy
FCM token lifecycle	Refresh and remove invalid tokens
Expired alerts	Short TTL and worker expiry checks
Disaster recovery	Independent encrypted backups
Regulatory compliance	Review applicable MVD and data protection requirements

Smartphone tracking does not replace any legally mandated vehicle location tracking equipment.

Also, because this product does not record boarding or attendance, we cannot claim that a child is inside a school bus or that an adult passenger has boarded simply because the vehicle reached a stop.
23. Failure-handling architecture
Failure scenario	System behaviour
Driver loses internet	Buffer GPS locally; mark live location stale
GPS becomes inaccurate	Suspend unreliable ETA alerts
Driver forgets to start trip	Scheduled reminder and operator visibility
Bus is cancelled	No automatic arrival messages
Backend restarts	Recover persistent trip and notification state
Redis restarts	Reconstruct essential state from durable records
FCM returns 429	Rate-limit and retry eligible messages
FCM token becomes invalid	Disable token and wait for refresh
Notification becomes outdated	Drop rather than deliver late
WhatsApp API unavailable	Retry relevant messages and monitor failure
Passenger disables notifications	Show permission status in app
Passenger changes bus	Resolve new trip or saved service assignment

Monitoring targets
We should measure the following during our pilots:
- GPS update success rate.
- GPS freshness and location accuracy.
- ETA prediction error at each stop.
- Stop-event-to-provider-acceptance latency.
- Observed device notification delivery latency.
- Duplicate notification frequency.
- Missed or late alerts.
- Driver battery and mobile data consumption.
A notification accepted by FCM is not necessarily one displayed on the passenger's phone. Device tests and available delivery metrics are therefore essential.

24. Development roadmap
I would build the entire platform in nine phases, starting with the transportation engine that both sectors depend upon.
1. Phase 1 · Estimated 1 weekCore backend and multi-tenancy
   
   Authentication, PostgreSQL schema, school/operator roles, tenant isolation and Docker environment.
2. Phase 2 · Estimated 1–2 weeksTransport administration
   
   Vehicles, drivers, stops, route editor, service schedules and trip management.
3. Phase 3 · Estimated 1–2 weeksDriver application
   
   GPS collection, foreground service, trip activation, location ingestion and offline recovery.
4. Phase 4 · Estimated 1–2 weeksETA and event engine
   
   Route progress, stop matching, estimated arrival times, geofence detection and deduplication.
5. Phase 5 · Estimated 1–2 weeksFCM notification infrastructure
   
   Passenger installation registration, device tokens, durable outbox, Celery worker and high-priority alerts.
6. Phase 6 · Estimated 2–3 weeksPassenger application
   
   Bus discovery, live tracking, temporary journeys, regular subscriptions and bilingual UI.
7. Phase 7 · Estimated 1–2 weeksWhatsApp integrations
   
   Dedicated school numbers, branded app pairing, school guardian mapping, temporary destination reminders, templates and smart QR links.
8. Phase 8 · Estimated 1–2 weeksBilling, monitoring and security
   
   Institutional subscriptions, message accounting, data retention, monitoring and authorization tests.
9. Phase 9 · Estimated 2–4 weeksField pilot
   
   Actual school and private bus journeys, notification measurements, ETA calibration and customer feedback.

The full MVP and field pilot represent approximately 12–20 weeks of sequential work under these assumptions. Some phases can overlap, but template approvals, school onboarding, device testing and iOS publishing may extend the schedule.

Since your primary development environment is Ubuntu, we should prioritize Android initially. Flutter iOS builds will require access to macOS and Xcode or a suitable macOS build service.
25. Final project requirements checklist
Implementation tracker

0/36 complete


Shared transport engine
[ ] Multi-tenant backend
[ ] School and operator configurations
[ ] Vehicle and driver management
[ ] Public and private stop management
[ ] Route geometry and schedules
[ ] GPS ingestion and live cache
[ ] Trip lifecycle
[ ] ETA and stop events

School sector
[ ] Student and guardian management
[ ] Multiple children across schools
[ ] Private tracking links
[ ] School WhatsApp chatbot and school-branded FCM app
[ ] Automatic arrival notifications

Private bus sector
[ ] Operator dashboard
[ ] Permanent vehicle QR codes
[ ] Temporary WhatsApp journeys
[ ] Public bus search
[ ] Anonymous passenger accounts
[ ] Recurring journey subscriptions
[ ] One-time app journeys
[ ] Free passenger notifications

Mobile and web
[ ] Android and iOS driver app
[ ] Android passenger app
[ ] iOS passenger app
[ ] Shared administration portal
[ ] Live tracking website
[ ] Smart QR landing page
[ ] English and Malayalam

Infrastructure
[ ] FCM delivery adapter
[ ] WhatsApp delivery adapter
[ ] Persistent notification outbox
[ ] Retry and duplicate prevention
[ ] Security and tenant isolation
[ ] Data retention and cleanup
[ ] Institutional billing
[ ] Monitoring and backups

For verified coverage see [implementation status](docs/IMPLEMENTATION_STATUS.md).
26. Final architectural decisions
Codeless Transit
Architecture v1.1 — proposed development baseline

Business sectorsSchool + Private bus

BackendSingle FastAPI platform

DatabasePostgreSQL + PostGIS

Real-time state · Redis pub/sub and WebSocket feeds with a shared 1,000-connection admission budget

Notification dispatch · Two replicas using an eight-second Redis lease and durable PostgreSQL jobs

Driver application · Android and iOS

Passenger applicationAndroid + iOS

School notifications · Branded app with FCM or platform-managed dedicated WhatsApp number

Temporary private usersWhatsApp or app

Regular private usersFCM notifications

QR architectureSelf-hosted smart links

Passenger registrationLightweight anonymous account

Customer paymentsInstitutional B2B SaaS

Additional hardwareNot required

AI infrastructureNot required



Official FCM technical references
Resource	Documentation
Pricing	Firebase pricing
Message quotas	FCM throttling and quotas
Large-scale messaging	Sending FCM messages at scale
Android high priority	Message priority
Backend implementation	Firebase Admin SDK messaging
Flutter configuration	FCM Flutter setup
Background handling	Receive Flutter messages

Final assessment
We have now addressed the major architectural problems that emerged throughout our discussions:
- Hardware expenses have been eliminated from our own tracking service.
- School parents use the selected app or their school’s own dedicated WhatsApp conversation.
- Regular private bus passengers do not generate daily WhatsApp expenses.
- Temporary passengers can use the service without installing an application.
- The same driver application works for both sectors.
- One backend manages all institutions and passengers.
- Passenger accounts remain lightweight and privacy-conscious.
- Arrival events are calculated once per bus and stop.
- FCM provides sufficient messaging headroom for substantial future expansion.
The remaining uncertainties are not fundamental architectural blockers. They are primarily real-world driver GPS reliability, ETA accuracy, notification latency, WhatsApp costs and approvals, operator adoption and school authorization.

I would freeze this as Codeless Transit Architecture v1.1 and begin development with the shared transport engine, driver application and FCM notification prototype. Once those three components work reliably together, both the school and private bus products can be constructed on top of the same foundation.
