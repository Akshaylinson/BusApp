# Data model

| Records | Purpose and scope |
|---|---|
| tenants, staff, sessions | Institutions and authenticated roles. Stored digests identify staff access and refresh tokens. Each trip references the originating session. |
| stops, stop_aliases, routes, route_segments, route_stops | The platform owns the public directory. A school owns its stops. Each published direction has ordered occurrences; a loop can visit the same physical stop twice. Each occurrence has its own identifier and cumulative distance. |
| vehicles, services, cancellations, school_holidays | Resources, weekday departure schedules and local-date exceptions. A vehicle reference can be rotated independently of the service. |
| trips, stop_visits, stop_events | Actual departure and latest ordered GPS checkpoint, observed arrivals/departures, logical approach events. A completed trip releases the current location. |
| students, guardians, school_assignments, tracking_grants | Tenant-scoped student references and consenting guardians. A grant ties a guardian assignment to an active school trip. The database holds digests of the single-use link and redeemed session. |
| passenger_accounts, devices, regular_journeys, journey_days, journeys | Anonymous account, owned installation, recurring preferences, per-service-date decision and one-time trip reminders. Live registration tokens use file-key encryption, with a separate digest for uniqueness. |
| wa_journeys, chat_sessions, chat_inbox, chat_replies, whatsapp_receipts | Temporary public alerts, channel-separated conversations, normalized inbound commands, replies and deduplication metadata. |
| outbox, institution_plans, reconciliations, audit_log | Recipient jobs and their status, per-institution plans, provider statements and administrator changes. Budget comparison uses statements fully contained in the plan period and amounts in paise. |

The ten sequential revisions under [backend/migrations/versions](../backend/migrations/versions) define constraints, indexes, grants and row-level policies. PostgreSQL is authoritative for reconnect and restore. Redis holds short-lived live snapshots, signals, limits, heartbeats and the task broker.
