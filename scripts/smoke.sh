#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Use a unique Compose project so even completed daily departures can be tested
# repeatedly without touching the running developer project or its named volumes.
export COMPOSE_PROJECT_NAME="transit-smoke-$(date +%s)-$$"
export TRANSIT_BACKEND_IMAGE="${COMPOSE_PROJECT_NAME}-backend:local"
export GATEWAY_BIND=127.0.0.1
export GATEWAY_PORT=0
finish() {
    rc=$?
    if (( rc != 0 )); then docker compose logs --tail=35 api dispatcher dispatcher-2 worker gps-worker whatsapp-worker; fi
    docker compose down --volumes --remove-orphans --rmi local
    if docker image inspect "$TRANSIT_BACKEND_IMAGE" >/dev/null 2>&1; then docker image rm "$TRANSIT_BACKEND_IMAGE" >/dev/null; fi
}
trap finish EXIT
docker compose up -d --build --wait --wait-timeout 240
origin="http://$(docker compose port gateway 80)"
curl --fail --silent "$origin/health/ready"
if [[ -s tiles/kerala.pmtiles && -s tiles/assets/styles/light/style.json ]]; then
    for resource in styles/light/style.json fonts/Noto%20Sans%20Regular/0-255.pbf sprites/v4/light.json sprites/v4/light.png \
        kerala/14/11604/7618.mvt kerala/14/11660/7710.mvt kerala/14/11694/7803.mvt; do
        size=$(curl -fsS -o /dev/null -w "%{size_download}" "$origin/tiles/$resource")
        test "$size" -gt 0
    done
    echo "Verified local Kerala map assets and northern, central and southern tiles."
fi
docker compose exec -T api python -c 'import json; from app.main import app; print(json.dumps(app.openapi(),indent=2))' | diff -q packages/contracts/openapi.json -
docker compose run --rm --no-deps api pytest -q
docker compose run --rm --no-deps api python -m tests.scenario_schedule
# Stop the elected leader, require a fresh heartbeat from the other replica,
# then replay both channels while only the former standby is running.
heartbeat() { docker compose exec -T redis redis-cli --raw get health:dispatcher; }
leader="$(heartbeat)"
first="$(docker compose exec -T dispatcher python -c 'import socket;print(socket.gethostname())')"
second="$(docker compose exec -T dispatcher-2 python -c 'import socket;print(socket.gethostname())')"
if [[ "$leader" == "$first" ]]; then
    docker compose stop dispatcher
    standby="$second"
else
    test "$leader" = "$second"
    docker compose stop dispatcher-2
    standby="$first"
fi
for attempt in {1..20}; do
    if [[ "$(heartbeat)" == "$standby" ]]; then break; fi
    sleep 1
done
test "$(heartbeat)" = "$standby"
echo "Verified dispatcher takeover."
docker compose run --rm --no-deps simulator
docker compose run --rm --no-deps simulator python -m app.scripts.replay --school
docker compose restart redis worker api
docker compose up -d --wait --wait-timeout 150 --no-build
curl --fail --silent "$origin/health/ready"
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U postgres -d transit -c \
  "DO \$\$ BEGIN IF (SELECT count(*) FROM outbox WHERE status='fake_accepted') <> 2 THEN RAISE EXCEPTION 'Missing durable receipts'; END IF; END \$\$"
# Restore to a separate database inside this disposable cluster.
docker compose exec -T postgres createdb -U postgres transit_restore_check
docker compose exec -T postgres pg_dump -U postgres -d transit -Fc | \
  docker compose exec -T postgres pg_restore --exit-on-error -U postgres -d transit_restore_check
receipts="$(docker compose exec -T postgres psql -At -U postgres -d transit_restore_check -c "SELECT count(*) FROM outbox WHERE status='fake_accepted'")"
test "$receipts" = 2
echo "Verified both durable receipts after restart and restore."
docker compose run --rm --no-deps api python -m tests.scenario_journeys
docker compose run --rm --no-deps api python -m tests.scenario_operations
docker compose stop worker
docker compose run --rm --no-deps api python -m tests.scenario_recovery prepare
docker compose restart redis api dispatcher
docker compose up -d --wait --wait-timeout 150 --no-build
docker compose run --rm --no-deps api python -m tests.scenario_recovery verify
docker compose stop gps-worker
docker compose run --rm --no-deps api python -m tests.scenario_gps prepare
docker compose start gps-worker
docker compose run --rm --no-deps api python -m tests.scenario_gps verify
