# Откат приложения без потери новых операций

**PENDING_DEPLOYMENT**. Команды для ответственного за выпуск после отдельного разрешения. Исходная схема 0029, в RC нет новых миграций. Если схема или ветка изменились после проверки, остановиться и заново оценить совместимость. Не использовать down -v, downgrade, восстановление поверх работающей БД, удаление томов или reset --hard.

В лаборатории пересобраны образы из git archive 8806676, они не идентичны исходным бинарным образам production. На одной базе qa сменили RC → 8806676 → RC, не меняя том. Оба раза GET /health и /api/v1/health/ready успешны, главная страница 200 с no-cache. SHA-256 журнала до и после обоих переходов `c3bfb26f883febeb0ecf8e9ec69bbc54fa7778bc25a10bd00c3a7014fb5087a7`, 6 решений, 71 балл. Проверен возврат API и UI. Bot, worker, реальные ключи и внешние отправки не запускались.

## Если выявлено нарушение

Прекратить выпуск при расхождении сумм, повторной проводке, неверном получателе, недоступном входе или росте 5xx. При подозрении на некорректную запись сначала остановить писателей, сохранить доступные обезличенные доказательства. Использовать каталог, созданный в RELEASE_CHECKLIST. В Bash подставить его абсолютный путь в переменную SAFE.

```bash
set -eu
cd /opt/coffie-bot
: "${SAFE:?set SAFE to the verified pre-release directory}"
old=$(cat "$SAFE/old.commit")
dc() { docker compose --env-file .env -f compose.prod.yaml "$@"; }
export BACKEND_IMAGE="coffeeanddot-backend:rollback-$old"
export FRONTEND_IMAGE="coffeeanddot-frontend:rollback-$old"
test "$(docker image inspect -f '{{.Id}}' "$BACKEND_IMAGE")" = "$(cat "$SAFE/backend.image")"
test "$(docker image inspect -f '{{.Id}}' "$FRONTEND_IMAGE")" = "$(cat "$SAFE/frontend.image")"
dc stop frontend bot worker backend
dc up -d --no-build --no-deps --force-recreate --wait backend
dc exec -T backend alembic current
dc up -d --no-build --no-deps --force-recreate --wait bot worker frontend
dc ps
curl -fsS --max-time 10 https://coffeeanddot.ru/api/v1/health/ready
curl -fsS --max-time 10 https://coffeeanddot.ru/health
for f in integrity profile_audit; do
  dc exec -T db sh -c 'exec psql -X -Atq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$SAFE/$f.sql" > "$SAFE/rollback-$f.json"
  cat "$SAFE/rollback-$f.json"
done
```

Сверить IDs четырёх контейнеров с сохранёнными образами, сравнить дельты финансов с легитимными действиями после обновления. Проверить новые ошибки и очередь без ручной переотправки. При проблеме БД оставить писателей остановленными до отдельного решения. Если релиз не успел обновить код, файлы сверки всё равно доступны из SAFE.

После возврата работающие образы могут отличаться от checkout. Зафиксировать это в журнале, не запускать автоматическую пересборку до исправления и сверки. Компенсация ошибочной операции требует отдельного решения по конкретному случаю. Реальные действия гостей после выпуска сохраняются.
