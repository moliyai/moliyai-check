run:
	.venv/bin/python manage.py runserver 127.0.0.1:8010

test:
	.venv/bin/python manage.py test apps

migrate:
	.venv/bin/python manage.py migrate

makemigrations:
	.venv/bin/python manage.py makemigrations accounts products rules checks audit

collectstatic:
	.venv/bin/python manage.py collectstatic --noinput

seed-demo:
	.venv/bin/python manage.py seed_demo

build-css:
	npx --yes tailwindcss@3.4.17 -i static/css/input.css -o static/css/tailwind.css --minify

worker:
	.venv/bin/python manage.py run_checks

# ── Docker ──────────────────────────────────────────────────────────────
DC = docker compose
PORT = 9020

.PHONY: docker-rebuild docker-up docker-down docker-logs docker-ps docker-shell dev dev-stop dev-logs

# Полная пересборка: CSS (если есть npx) → образ со статикой → миграции → перезапуск → проверка
# make docker-rebuild PULL=1 — заодно обновить базовый образ python:3.12-slim с Docker Hub
docker-rebuild:
	@if command -v npx >/dev/null 2>&1; then \
		echo "→ Сборка Tailwind CSS"; $(MAKE) --no-print-directory build-css; \
	else \
		echo "→ npx не найден: беру готовый static/css/tailwind.css"; \
	fi
	@echo "→ Сборка образа (внутри collectstatic)"
	$(DC) build $(if $(PULL),--pull,)
	@echo "→ Миграции"
	$(DC) run --rm --no-deps aos python manage.py migrate --noinput
	@echo "→ Перезапуск сервисов"
	$(DC) up -d --remove-orphans --force-recreate
	@echo "→ Проверка http://localhost:$(PORT)/login/"
	@for i in $$(seq 1 30); do \
		code=$$(curl -s -o /dev/null -w '%{http_code}' http://localhost:$(PORT)/login/); \
		if [ "$$code" = "200" ]; then echo "✓ Система работает: http://localhost:$(PORT)"; break; fi; \
		if [ $$i = 30 ]; then echo "✗ Нет ответа за 30 с (код $$code). Логи:"; $(DC) logs --tail=50 aos; exit 1; fi; \
		sleep 1; \
	done
	@$(DC) ps

docker-up:
	$(DC) up -d

docker-down:
	$(DC) down

docker-logs:
	$(DC) logs -f --tail=100

docker-ps:
	$(DC) ps

docker-shell:
	$(DC) exec aos python manage.py shell

# ── Локальный стенд со своей базой (start.sh) ───────────────────────────
dev:
	./start.sh

dev-stop:
	./start.sh stop

dev-logs:
	./start.sh logs
