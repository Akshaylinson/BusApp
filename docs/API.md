# API and clients

The [OpenAPI contract](../packages/contracts/openapi.json) describes the HTTP routes, methods and payloads. Local interactive documentation is available from the [running API](http://localhost:8080/docs). Versioned endpoints start with `/api/v1`.

| Caller | Normal flow |
|---|---|
| Driver | POST /auth/login, GET /driver/services/today, POST /driver/trips/start, then location or locations/batch on that trip. GET the trip's session before resuming GPS. POST end after parking. |
| Staff | Successful sign-in includes the institution name and sector alongside the role and token pair. Send the bearer access token. POST /auth/refresh with the current refresh token to rotate both credentials. Platform, school and operator operations enforce role and institution. |
| Public passenger | GET /public/stops and /public/buses/search. A public vehicle reference resolves to its current trip. GET /public/trips/{id}/status for an initial or recovery snapshot. |
| Anonymous account | POST /passengers/register on first use of a personal feature. Attach that credential to devices, temporary journeys and regular-journeys. PATCH a recurring journey with its current version. A 409 requires reloading the server version. |
| Guardian | Open the school tracking link supplied to the authorized WhatsApp conversation. The page exchanges the fragment token once and uses the scoped session cookie for HTTP and WebSocket access. |
| WhatsApp | GET /webhooks/whatsapp verifies the challenge. POST verifies the HMAC over the exact request bytes, identifies the receiving number and durably deduplicates receipt IDs and status events. |

WebSocket paths are `/ws/public/trips/{trip_id}` and `/ws/school/trips/{trip_id}`. Each sends a full snapshot with a monotonically advancing GPS version. Heartbeats can repeat a version. Reconnect to receive a fresh snapshot. Error responses include a correlation ID. The clients close the public feed when tracking ends or the app backgrounds.
