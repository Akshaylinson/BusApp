.PHONY: up test smoke seed replay lint backup
up:
	docker compose up --build -d --wait
test:
	docker compose run --rm api pytest -q
smoke:
	./scripts/smoke.sh
seed:
	docker compose run --rm seed
replay:
	docker compose run --rm simulator
lint:
	cd backend && uv run --frozen ruff check .
	npm run typecheck
	cd apps/driver-mobile && flutter analyze
	cd apps/passenger-mobile && flutter analyze
backup:
	./infrastructure/backup/backup.sh
