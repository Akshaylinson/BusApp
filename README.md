# Codeless Transit

Codeless Transit tracks school and private bus departures in Kerala. The local development build includes a fleet console, a bilingual passenger board, two Flutter projects and a shared transport API. A private passenger can save a regular journey or choose a one-time reminder. Each school chooses a [branded guardian app or dedicated WhatsApp number](docs/SCHOOL_DELIVERY.md). Read the migration notes before upgrading an existing school.

## Run locally

From the repository root, run:

```bash
docker compose up --build
```

Open the [passenger board](http://localhost:8080), [fleet console](http://localhost:8080/admin) or [interactive API](http://localhost:8080/docs). The [sample vehicle link](http://localhost:8080/b/KL-DEMO-01) resolves the trip currently assigned to that bus. An idle vehicle displays its actual status.

| Synthetic institution | Staff login | Driver login |
|---|---|---|
| Riverline Transit | admin1 | driver1 |
| Coastal Transit | admin2 | driver2 |
| Orchid Demo School | admin3 | driver3 |
| Hillview Demo School | admin4 | driver4 |

The platform administrator login is `platform`. All demo accounts use the password `local-transit`. Startup runs migrations and idempotently seeds these institutions. The database and broker stay on the Compose network. Only the gateway binds to the host loopback interface. Docker starts the server components. Mobile apps run separately.

For self-hosted road maps, follow the [Kerala map setup](docs/LOCAL_MAPS.md) before building the passenger and school apps.

## Exercise the transport flow

```bash
make replay                    # private bus and anonymous app reminder
docker compose run --rm simulator python -m app.scripts.replay --school
make test                      # API integration checks and unit tests
make smoke                     # isolated replays, restart/restore, school and operator scenarios
```

Replay signs in through the API, starts the actual daily departure, submits synthetic coordinates and checks the worker receipt before ending the trip. The private scenario also checks a live WebSocket update. See the fleet console's message activity after replay. Each scheduled departure can complete once per service date. Use `make smoke` for a repeatable run on independent data. `docker compose --profile demo up --build` includes the private replay automatically.

## Development

- [Implementation status and remaining acceptance gates](docs/IMPLEMENTATION_STATUS.md)
- [Mobile setup, local tests and operations](docs/LOCAL_DEVELOPMENT.md)
- [Architecture, data boundaries and API contracts](docs/ARCHITECTURE.md)
- [Master build specification](CODELESS_TRANSIT_BUILD_SPEC.md) and [original architecture notes](core_arch.md)

The local providers generate synthetic receipts. No provider credentials, payment account or live messaging service is needed. Live adapters have separate credential and deployment requirements. See [provider setup](docs/PROVIDER_SETUP.md), [operations](docs/OPERATIONS.md) and the [test plan](docs/TEST_PLAN.md).
