# М11. Troubleshooting: 12 проблем DevSecOps и данных

Формат: **симптом → почему → что делать**. Все кейсы — из этого модуля, на VM, в локальном кластере и в PostgreSQL.

---

## 1. Trivy CRITICAL блокирует пайплайн

**Симптом:** шаг `scan` красный, `CRITICAL` в системном пакете, новой версии нет; обновление базового образа не помогает. Соблазн — поставить `--ignore-unfixed` и забыть.

**Почему:** находка настоящая, но `FixedVersion` пуст. Гейт работает правильно, а решения «что делать» в пайплайне нет.

**Что делать:**

```bash
trivy image --severity CRITICAL --format json app:1 \
  | jq -r '.[].Vulnerabilities[]? | "\(.VulnerabilityID) \(.PkgName) fixed=\(.FixedVersion)"'
```

Проверьте, что пакет вообще используется (`trivy image --list-all-pkgs`), и оформите исключение с обоснованием и сроком:

```yaml
# .trivyignore.yaml
vulnerabilities:
  - id: CVE-2024-0000
    statement: "уязвимый код в неиспользуемом модуле, тикет SEC-142"
    expired_at: 2026-03-01
```

```bash
trivy image --ignorefile .trivyignore.yaml --severity CRITICAL --exit-code 1 app:1; echo "код: $?"
```

**Проверка:** код `0` до `expired_at`; после даты гейт снова красный, и это ожидаемо. В журнале — владелец решения.

---

## 2. Vault sealed, приложение без секретов

**Симптом:** после перезапуска Vault `vault status` показывает `Sealed true`, ESO в `SecretSyncedError`, приложение не стартует: `permission denied`.

**Почему:** Vault не читает данные, пока операторы не соберут unseal-ключи. В dev-режиме ключей нет вовсе, а хранилище в памяти — перезапуск уничтожает секреты.

**Что делать:**

```bash
vault status
vault operator unseal <key1>
vault operator unseal <key2>
vault operator unseal <key3>
vault status | grep Sealed
```

Для dev-режима: заново записать секреты и пересоздать `ExternalSecret` (данные не восстановить). Для файлового бэкенда: ключи хранятся вне кластера, по одному на оператора.

**Проверка:** `Sealed false`, ESO снова `SecretSynced`. Профилактика — autorestart Vault под supervisor и алерт на `Sealed true`.

---

## 3. ESO не синхронизирует секрет

**Симптом:** `kubectl get externalsecret -n secure` показывает `SecretSyncedError`; под в `CreateContainerConfigError`.

**Почему:** политика выдана на `secret/db`, а KV v2 читает `secret/data/db`; `ClusterSecretStore` смотрит не на тот mount; токен истёк по TTL.

**Что делать:**

```bash
kubectl -n secure describe externalsecret app-db | tail -12
kubectl -n secure logs deploy/external-secrets --tail=20
vault token lookup
vault kv get secret/db
```

Починить политику и токен, затем форсировать синхронизацию:

```bash
vault policy write db-reader db-reader.hcl
kubectl -n secure annotate externalsecret app-db force-sync="$(date +%s)" --overwrite
```

**Проверка:** `SecretSynced`, `Secret` появился, под в `Running`.

---

## 4. Kyverno отклоняет под: какая политика

**Симптом:** `kubectl apply` возвращает `admission webhook "validate.kyverno.svc-fail" denied the request: <текст>`, но непонятно, чьё правило сработало.

**Почему:** в кластере несколько политик, и сообщение содержит только текст `validate.message`. Иногда политика сработала на `Pod`, созданный `Deployment`, а не на ваш манифест.

**Что делать:**

```bash
kubectl get clusterpolicy
kubectl -n secure get policyreport -o wide
kubectl get events -n secure --sort-by=.lastTimestamp | tail -5
kubectl get clusterpolicy -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.validationFailureAction}{"\n"}{end}'
```

Найдите политику по тексту `message`, проверьте её `match`/`exclude` и режим.

**Проверка:** после правки манифеста (`securityContext`, resources, тег) объект создаётся; `PolicyReport` по этому правилу пуст.

---

## 5. Под не стартует из-за PSS restricted

**Симптом:** `violates PodSecurity "restricted:latest": allowPrivilegeEscalation != false`; поды не создаются, деплой красный.

**Почему:** namespace помечен `pod-security.kubernetes.io/enforce=restricted`, а манифест не задаёт `securityContext`, `seccompProfile` и capabilities.

**Что делать:**

```bash
kubectl get ns secure -o jsonpath='{.metadata.labels}'
kubectl -n secure get events --sort-by=.lastTimestamp | tail -3
```

Добавить в values чарта:

```yaml
securityContext: {runAsNonRoot: true, runAsUser: 10001, seccompProfile: {type: RuntimeDefault}}
containerSecurityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
```

```bash
helm upgrade app ./chart -n secure -f values.yaml
```

**Проверка:** под `Running`, событий PodSecurity нет. Снимать метку namespace — не лечение: это отключает защиту для всех.

---

## 6. PostgreSQL: too many clients already

**Симптом:** приложение отдаёт `500`, в логах `FATAL: sorry, too many clients already`; `psql` тоже не подключается.

**Почему:** пула нет, каждый воркер держит соединение; часть соединений — `idle in transaction`.

**Что делать:**

```bash
psql -c "SHOW max_connections;"
psql -c "SELECT count(*), state FROM pg_stat_activity GROUP BY state;"
psql -c "SELECT pid, usename, state, query_start FROM pg_stat_activity ORDER BY query_start LIMIT 5;"
psql -c "ALTER SYSTEM SET idle_in_transaction_session_timeout='30s'; SELECT pg_reload_conf();"
```

Поставить PgBouncer в `transaction` перед базой (`MAX_CLIENT_CONN: 200`, `DEFAULT_POOL_SIZE: 5`) и перевести приложение на порт `6432`.

**Проверка:** 100 клиентов проходят через 5 соединений; `pg_stat_activity` к базе показывает ≤ 5.

---

## 7. Бэкап пустой: pg_dump без прав

**Симптом:** скрипт завершился успешно, файл 1,2 КБ, `pg_restore -l` показывает только заголовок.

**Почему:** `pg_dump` запускался не тем пользователем, с `--schema-only` или в пустую базу после `drop`; в скрипте нет `set -euo pipefail` и проверки размера.

**Что делать:**

```bash
docker compose exec -T postgres pg_dump -U postgres -d app -Fc -f /tmp/t.dump; echo "код: $?"
docker compose exec -T postgres pg_restore -l /tmp/t.dump | head -5
```

Добавить в скрипт проверки:

```bash
SIZE=$(stat -c%s "$DIR/app-$TS.dump.age")
[ "$SIZE" -gt 10240 ] || { echo "ALERT: дамп подозрительно мал"; exit 1; }
```

**Проверка:** на нормальном дампе скрипт проходит, на пустом — падает с сообщением, а не с «ok».

---

## 8. Restore: relation already exists

**Симптом:** `pg_restore: error: could not execute query: ERROR: relation "events" already exists`; часть таблиц не восстановлена, данные неполные.

**Почему:** восстановление идёт в базу, где объекты уже есть (предыдущий restore, миграции, «прод с остатками»). `pg_restore` без `--clean`/`--exit-on-error` продолжает после ошибок и возвращает успех.

**Что делать:**

```bash
docker compose exec -T postgres psql -U postgres -d app -c "DROP DATABASE IF EXISTS app_restore;"
docker compose exec -T postgres psql -U postgres -d app -c "CREATE DATABASE app_restore;"
docker compose exec -T postgres sh -c "pg_restore --exit-on-error -d app_restore /tmp/app.dump"; echo "код: $?"
```

**Проверка:** код `0`, число строк совпадает, в логе нет `already exists`. Restore всегда в новую базу.

---

## 9. cert-manager: Challenge pending

**Симптом:** `Certificate` `Ready=False`, `Order` в `pending`, `Challenge` — `pending`; в событиях «Waiting for HTTP-01 challenge propagation».

**Почему:** ACME не может пройти проверку: домен не резолвится в кластер, порт 80 закрыт security group или firewall, ingress отвечает не тем сервисом, DNS-01 ждёт TXT-запись.

**Что делать:**

```bash
kubectl -n secure describe certificate app-tls | tail -12
kubectl get order,challenge -A
dig +short app.example.com
curl -I http://app.example.com/.well-known/acme-challenge/test
```

Открыть 80 в security group, проверить `ingressClassName` и сервис, для wildcard — настроить DNS-01. После правок удалить challenge для повтора:

```bash
kubectl -n secure delete challenge --all
```

**Проверка:** `Challenge` `valid`, `Certificate` `Ready=True`. В лабе без публичного домена используйте локальный CA.

---

## 10. Сертификат истёк

**Симптом:** браузер и `curl` сообщают об истёкшем сертификате; `Secret` содержит старый `tls.crt`, `Certificate` давно `False`.

**Почему:** продление не удалось (issuer недоступен, DNS сломан, CA-секрет удалён), алертов не было, поэтому старый сертификат работал до конца срока.

**Что делать:**

```bash
kubectl -n secure get certificate app-tls -o jsonpath='{.status.conditions}'
kubectl -n secure get secret app-tls -o jsonpath='{.data.tls\.crt}' | base64 -d | openssl x509 -noout -enddate
kubectl -n cert-manager logs deploy/cert-manager --tail=30 | grep -i renew
```

Восстановить issuer и форсировать перевыпуск:

```bash
kubectl -n secure delete certificaterequest --all
kubectl -n secure get certificate app-tls -w
```

**Проверка:** новый `tls.crt` с будущей датой, `curl --cacert ca.crt` — `200`. Добавьте алерты на 21 и 7 дней.

---

## 11. gitleaks: ложное срабатывание

**Симптом:** `gitleaks` валит пайплайн на строке, которая не является секретом: тестовый ключ в документации, пример в `.env.example`, хеш.

**Почему:** gitleaks ищет по регуляркам и энтропии; примеры в документации и фикстуры тестов часто выглядят как настоящие ключи.

**Что делать:**

```bash
gitleaks detect --source . --log-opts=--all --verbose | head -30
```

Затем — правильное исключение, а не отключение сканера:

```toml
# .gitleaks.toml
[allowlist]
description = "тестовые фикстуры"
paths = ['''tests/fixtures/.*''', '''docs/.*''']
regexes = ['''AKIAIOSFODNN7EXAMPLE''']
```

```bash
gitleaks detect --source . --config .gitleaks.toml --log-opts=--all
```

**Проверка:** ложная находка исчезла, но настоящий секрет в другом файле по-прежнему ловится — проверьте, добавив фейковый ключ в новый файл.

---

## 12. cosign verify failed

**Симптом:** `Error: no signatures found` или `x509: certificate signed by unknown authority`; образ подписан, но проверка не проходит.

**Почему:** подпись привязана к digest, а тег указывает на другой (пересборка, перетегирование); проверка идёт ключом, а подпись ставилась keyless (или наоборот); для keyless не указаны identity/issuer.

**Что делать:**

```bash
docker inspect -f '{{index .RepoDigests 0}}' app:latest
cosign verify --key cosign.pub app@sha256:<digest>
cosign verify --certificate-identity-regexp 'https://github.com/org/repo/.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com app@sha256:<digest>
```

**Проверка:** `Verified OK` и в выводе — тот digest, который задеплоен. Подписывать и проверять только digest; тег для проверки не использовать.
