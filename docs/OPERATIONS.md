# Operations

## On-host checks

Run `docker compose ps` and `curl --fail http://127.0.0.1:8080/health/ready`. Readiness checks the database schema and Redis. Two dispatcher replicas use an eight-second Redis lease. Only the leader updates `health:dispatcher` after a successful pass. Monitor both per-instance heartbeats as well. See [school delivery and rollout](SCHOOL_DELIVERY.md) for migration precautions. Celery Beat schedules a maintenance-queue heartbeat every ten seconds; the scheduler health check expires if the worker stops receiving it. Each channel worker refreshes its own heartbeat in Redis and has a separate health check and can be restarted independently.

Run `docker compose --profile monitoring up -d monitoring` for internal Prometheus collection. Inspect the scrape directly with `docker compose exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/metrics').read().decode())"`. The server admits up to WEBSOCKET_CONNECTION_LIMIT concurrent tracking feeds across API processes sharing Redis (default 1,000) and bounds each send. Metrics include API count/latency by route template, active trip and WebSocket counts, age of the oldest GPS checkpoint and pending alert, and jobs by channel/status. A transient provider failure streak opens a cooldown for the affected school sender or shared provider channel. A growing pending age approaching the notification TTL calls for checking the dispatcher, channel worker, broker and provider response.

Use request IDs to correlate API errors. Current fleet GPS timestamps distinguish missing data from a delayed upload. If a phone is lost, an institution administrator can cancel the active trip using its trip ID. Restarting Redis causes clients to resubscribe and reload the PostgreSQL checkpoint. Workers recheck job state before sending. Repeating a provider request after a lost acknowledgement can still produce duplicate external delivery.

## Backup and restore

`make backup` creates a restricted PostgreSQL custom-format archive in `backups/`. Export `BACKUP_GPG_RECIPIENT` with an installed, trusted public-key fingerprint to encrypt the dump as it streams. Export `BACKUP_DIR` for a different destination. A failed dump or encryption removes the partial file. Keep the decryption key independently of the database host.

Restore into a **new empty database** in an isolated cluster with the PostGIS extension available and the runtime role provisioned. For a local exercise run the following from the repository root after choosing an unused database name.

```bash
docker compose exec -T postgres createdb -U postgres transit_drill
docker compose exec -T postgres pg_restore --exit-on-error -U postgres -d transit_drill < "$BACKUP_FILE"
# For an encrypted archive, use this restore command on the new empty database.
gpg --decrypt "$ENCRYPTED_BACKUP_FILE" | docker compose exec -T postgres pg_restore --exit-on-error -U postgres -d transit_drill
```

Run `make smoke` to exercise the restore drill and check both channel receipts using disposable fixtures. For deployment, schedule encrypted exports to independent storage and test recovery with the appropriate encryption keys. Record recovery time and the maximum acceptable data loss with the institution. Rolling a database back loses subsequent writes. Pause senders during disaster recovery and reconcile outstanding jobs with provider records before enabling live delivery.

The scheduler prunes expired one-time journeys after five days, expired tracking grants and conversation sessions, old chatbot replies and webhook receipts. Account deletion and guardian revocation disable future access immediately. Expired data in archives ages out on the independently configured backup retention schedule. The default Compose project shares a single host across all services.

## GPS processing and recovery

Upgrade the API and workers together. Back up the database and apply Alembic through `013_stop_references` before accepting uploads. Compose runs the migration and starts `gps-worker` with the backend image. Verify `docker compose ps gps-worker` and inspect `docker compose logs --tail=100 gps-worker`. API readiness alone does not verify ETA processing.

The API publishes raw updates to `trip:{trip_id}` and sets `vehicle:{vehicle_id}:location` to expire at the fix timestamp plus the offline age. The driver sees the sampling interval immediately. A pending match has unknown confidence. The worker publishes again after processing. Delivery waits for the current fix and rechecks eligibility and expiry.

Use `docker compose exec -T redis redis-cli XINFO GROUPS gps:processing` to check lag and pending counts for `gps-workers`. The stream is capped at 10,000 entries. Consumers reclaim idle work after five seconds. A tenant-scoped sweep also finds committed `gps_pending` rows older than five seconds if Redis lost the handoff or trimmed the entry. Processing removes rows on commit. Trip closure clears remaining work. During an outage, monitor database storage as pending rows can accumulate. Restore worker health before investigating individual alerts. Avoid deleting pending work manually.
