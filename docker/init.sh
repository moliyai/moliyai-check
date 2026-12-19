#!/bin/sh
# Подготовка базы локального стенда (сервис init в docker-compose.dev.yml)
set -e

echo "→ Миграции"
python manage.py migrate --noinput

echo "→ Демо-организации и пользователи"
python manage.py seed_demo

# seed_rules_demo пересоздаёт организацию с нуля: только при первом запуске, чтобы не стереть ваши правки
if python manage.py shell -c "from apps.orgs.models import Organization as O; raise SystemExit(0 if O.objects.filter(code='rules-demo').exists() else 1)" 2>/dev/null; then
    echo "→ rules-demo уже есть, пропускаю"
else
    echo "→ Демо-организация rules-demo с историей проверок"
    python manage.py seed_rules_demo
fi

echo "✓ База готова"
