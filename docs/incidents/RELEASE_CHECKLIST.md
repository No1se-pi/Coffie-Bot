# Кандидат от 21 декабря 2026

**BLOCKED** для production до отдельного разрешения, проверенного свежего восстановления и приёмки. Код локальный, без публикации, тега и автоматического deployment. База версии 0029. Изменения приложения заканчиваются 04b0f00, тесты c2adef3, мониторинг f29a4b3, далее отчёты. Автоматический CI настроен на pull_request и push в deploy/coffeeanddot, но удалённого запуска этого кандидата нет.

- [x] Синтетическая схема с нуля, восстановленный учебный дамп и сравнение SHA, Alembic check. Есть предупреждение о цикле внешних ключей при autogenerate.
- [x] 353 pytest, 84 Vitest, 3 проверки system_health, Ruff, mypy app tests scripts, Prettier, ESLint, TypeScript, Vite, проверка обоих Compose и сборка двух образов по production Dockerfile. См. manifest.json.
- [x] npm audit, pip check и pip-audit после обновления. Первоначальный pip-audit зависел от кодировки Windows и далее показал 67 записей по 7 пакетам локального окружения. Обновлены зависимости, для HTTP-стека закреплены версии. Собственный пакет отсутствует в PyPI и анализатором зависимостей пропущен.
- [x] Смена локальных образов, контроль состояния, сверки, проверки фото и мобильного размера.
- [ ] Физические устройства, проверка спорных бизнес-правил и ограничения в CRITICAL_STABILIZATION.md.
- [ ] Разрешённый PR, успешный CI для точного Git SHA, подтверждение окна и разрешение выпуска. Проверить свободное место перед сборкой, на первичном срезе было около 4,8 ГБ.
- [ ] Проверка фактического бэкапа БД, media, конфигурации, предыдущих образов. Результат таймера success не подтверждает восстановление.

## Подготовка после разрешения

Bash в /opt/coffie-bot. В переменной RC должен быть полный согласованный SHA уже опубликованной deploy/coffeeanddot с отчётами. До выхода ветки на этот SHA инструкции остановятся. Защитить ветку от изменений на время окна. Проверить, что работаем с нужной организацией. Не выводить env в журнал.

```bash
set -eu
umask 077
cd /opt/coffie-bot
: "${RC:?set approved full release SHA}"
test "$(git branch --show-current)" = deploy/coffeeanddot
test -z "$(git status --porcelain)"
git fetch origin deploy/coffeeanddot
test "$(git rev-parse origin/deploy/coffeeanddot)" = "$RC"
old=$(git rev-parse HEAD)
git merge-base --is-ancestor "$old" "$RC"
test -z "$(git diff --name-only "$old" "$RC" -- backend/alembic/versions)"
dc() { docker compose --env-file .env -f compose.prod.yaml "$@"; }
dc config --quiet
dc ps
dc exec -T backend alembic current
df -h /opt /var/lib/docker
export SAFE=/root/coffee-rc-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -m 700 "$SAFE"
printf '%s\n' "$old" > "$SAFE/old.commit"
for service in backend frontend; do
  image=$(docker inspect -f '{{.Image}}' "$(dc ps -q "$service")")
  printf '%s\n' "$image" > "$SAFE/$service.image"
  docker tag "$image" "coffeeanddot-$service:rollback-$old"
done
for service in bot worker; do
  test "$(docker inspect -f '{{.Image}}' "$(dc ps -q "$service")")" = "$(cat "$SAFE/backend.image")"
done
COMPOSE_FILE=compose.prod.yaml ENV_FILE=.env sh scripts/backup.sh --output "$SAFE/backup"
tar -czf "$SAFE/private-config.tar.gz" .env configs compose.prod.yaml
for f in integrity profile_audit; do git show "$RC:scripts/$f.sql" > "$SAFE/$f.sql"; done
(cd "$SAFE" && sha256sum private-config.tar.gz backup/database.dump backup/media.tar.gz > SHA256SUMS && sha256sum -c SHA256SUMS)
tar -tzf "$SAFE/backup/media.tar.gz" >/dev/null
tar -tzf "$SAFE/private-config.tar.gz" >/dev/null
printf 'SAFE=%s\n' "$SAFE"
```

До выпуска перенести копию в закрытую среду восстановления по защищённому каналу с сохранением конфиденциальности. Проверить SHA заново. Не публиковать дамп и фотографии. В этой среде, где SAFE указывает на копию, без приложений и сетевого доступа контейнера выполнить следующее.

```bash
set -eu
(cd "$SAFE" && sha256sum -c SHA256SUMS)
probe=$(docker run --rm -d --network none -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17-alpine)
trap 'docker stop "$probe" >/dev/null' EXIT
for i in $(seq 1 60); do
  if docker exec "$probe" pg_isready -U postgres >/dev/null; then break; fi
  sleep 1
done
docker exec "$probe" createdb -U postgres verify
docker exec -i "$probe" pg_restore -U postgres -d verify --no-owner --no-acl --exit-on-error < "$SAFE/backup/database.dump"
for f in integrity profile_audit; do docker exec -i "$probe" psql -X -v ON_ERROR_STOP=1 -U postgres -d verify -Atq < "$SAFE/$f.sql"; done
```

Проверить также восстановление media и конфигурации в пустой закрытый каталог без запуска приложений. Остановиться при любом нарушении инвариантов. Не смешивать среду восстановления с сервером.

## Запуск в ранее открытой серверной сессии

```bash
snapshot() {
  for f in integrity profile_audit; do
    dc exec -T db sh -c 'exec psql -X -Atq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$SAFE/$f.sql" > "$SAFE/$1-$f.json"
    cat "$SAFE/$1-$f.json"
  done
}
snapshot before
```

Проверить результаты и отсутствие изменений согласованной ветки. При любом сомнении остановиться.

```bash
test "$(git ls-remote origin refs/heads/deploy/coffeeanddot | cut -f1)" = "$RC"
COMPOSE_FILE=compose.prod.yaml ENV_FILE=.env sh scripts/deploy.sh --branch deploy/coffeeanddot
test "$(git rev-parse HEAD)" = "$RC"
dc ps
for service in backend frontend bot worker; do
  docker inspect -f '{{.Name}} {{.Image}} {{.State.Health.Status}}' "$(dc ps -q "$service")"
done
dc exec -T backend alembic current
curl -fsSI --max-time 10 https://coffeeanddot.ru/
curl -fsS --max-time 10 https://coffeeanddot.ru/api/v1/health/ready
curl -fsS --max-time 10 https://coffeeanddot.ru/health
snapshot after
python3 scripts/system_health.py
```

Проверить SHA статических файлов, отсутствие старого HTML и блокировки blob внешним прокси, код диагностики, ошибки за окно, обработку очереди, активные сервисы и одобренные естественные действия гостей. Сравнить изменения до и после с журналом. Никаких проверочных начислений и повторных уведомлений. При проблемах см. [откат](ROLLBACK.md). Стабильный тег только после приёмки.
