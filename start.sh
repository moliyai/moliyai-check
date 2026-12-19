#!/usr/bin/env bash
# Локальный стенд одной командой: база, миграции, демо-данные, портал, воркер.
#
#   ./start.sh          собрать и запустить (повторный запуск — пересборка с сохранением базы)
#   ./start.sh stop     остановить, данные остаются
#   ./start.sh logs     логи всех сервисов
#   ./start.sh status   что запущено
#   ./start.sh reset    удалить базу и файлы стенда и поднять заново с демо-данными
#
# Порты: APP_PORT (портал, по умолчанию 9030), DB_PUBLIC_PORT (PostgreSQL на 127.0.0.1, по умолчанию 5442).
set -euo pipefail
cd "$(dirname "$0")"

COMPOSE=(docker compose -f docker-compose.dev.yml)
APP_PORT="${APP_PORT:-9030}"

random() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }

# Значение переменной из .env (пусто, если нет)
env_value() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- || true; }

prepare_env() {
    if [ ! -f .env ]; then
        cp .env.example .env
        echo "→ Создан .env из .env.example"
    fi
    if [ -z "$(env_value DEMO_PASSWORD)" ]; then
        sed -i.bak '/^DEMO_PASSWORD=/d' .env && rm -f .env.bak
        echo "DEMO_PASSWORD=$(random 16)" >> .env
        echo "→ В .env сгенерирован DEMO_PASSWORD (пароль демо-пользователей)"
    fi
    if [ "$(env_value SECRET_KEY)" = "change-me" ] || [ -z "$(env_value SECRET_KEY)" ]; then
        sed -i.bak '/^SECRET_KEY=/d' .env && rm -f .env.bak
        echo "SECRET_KEY=$(random 50)" >> .env
        echo "→ В .env сгенерирован SECRET_KEY"
    fi
}

wait_ready() {
    echo "→ Жду портал на http://localhost:$APP_PORT"
    for _ in $(seq 1 60); do
        if [ "$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$APP_PORT/login/")" = "200" ]; then
            cat <<EOF

✓ Система работает: http://localhost:$APP_PORT
  Пользователи (пароль — DEMO_PASSWORD в .env):
    demo_su — платформа (все организации)
    Demo Bank: demo_admin, demo_operator, demo_operator2, demo_auditor
    Demo BNPL: demo_bnpl_admin, demo_bnpl_operator
    Ipak Yo'li Bank (демо, история проверок): rules_admin, rules_operator
  База: postgresql://aos:aos@127.0.0.1:${DB_PUBLIC_PORT:-5442}/aos
  Логи: ./start.sh logs   Остановить: ./start.sh stop
EOF
            return 0
        fi
        sleep 1
    done
    echo "✗ Портал не ответил за 60 с. Последние логи:"
    "${COMPOSE[@]}" logs --tail=40 init aos
    exit 1
}

up() {
    command -v docker >/dev/null || { echo "✗ Не найден docker. Установите Docker Desktop."; exit 1; }
    docker info >/dev/null 2>&1 || { echo "✗ Docker не запущен. Откройте Docker Desktop и повторите."; exit 1; }
    prepare_env
    echo "→ Сборка и запуск: база → миграции и демо-данные → портал и воркер"
    # Портал и воркер стартуют только после успешного init; если он упал — показываем почему
    if ! "${COMPOSE[@]}" up -d --build --remove-orphans; then
        echo "✗ Запуск не удался. Логи подготовки базы:"
        "${COMPOSE[@]}" logs --tail=40 init
        exit 1
    fi
    "${COMPOSE[@]}" logs --no-log-prefix init | grep -E "^(→|✓)" || true
    wait_ready
}

case "${1:-up}" in
    up|start) up ;;
    stop) "${COMPOSE[@]}" stop ;;
    logs) "${COMPOSE[@]}" logs -f --tail=100 ;;
    status|ps) "${COMPOSE[@]}" ps ;;
    reset)
        read -r -p "Удалить базу и загруженные файлы стенда aos-dev и создать заново? [y/N] " answer
        [ "$answer" = "y" ] || [ "$answer" = "Y" ] || { echo "Отменено"; exit 0; }
        "${COMPOSE[@]}" down -v --remove-orphans
        up
        ;;
    *) sed -n '2,10p' "$0"; exit 1 ;;
esac
