# М11. Проект модуля: `secure-delivery`

**Артефакт: пайплайн со сканерами и гейтом, секреты через Vault/ESO, политики Kyverno, проверенный restore БД с RPO/RTO**

---

## Что сдаётся

Репозиторий `secure-delivery`, продолжающий `app-delivery` из М6 и чарт из М9:

```text
secure-delivery/
  app/                          # приложение из М5-М6
  Dockerfile                    # non-root, без секретов в слоях
  .github/workflows/
    ci.yml                      # gitleaks -> build -> trivy -> sbom -> cosign sign -> push
    policy.yml                  # kyverno test + kubectl apply --dry-run=server
  deploy/
    values.yaml                 # образ по digest, securityContext, resources
    external-secret.yaml        # ExternalSecret вместо Secret в Git
    networkpolicy.yaml          # default-deny + разрешения
  policies/
    disallow-latest.yaml
    require-nonroot.yaml
    require-resources.yaml
    verify-images.yaml
  db/
    roles.sql                   # app_ro / app_rw и гранты
    backup.sh                   # pg_dump + age + sha256 + ротация
    restore.sh                  # restore в чистую базу + сверка
  docs/
    threat-model.md             # активы, угрозы, меры
    backup-restore.md           # протокол, RPO/RTO с цифрами
    hardening.md                # что закрыли и чем проверили
  README.md
```

Приложение — из М5: HTTP-сервис, PostgreSQL, эндпоинты `/health`, `/ready`, `/events`. Ничего нового писать не нужно: новый здесь только способ доставки.

---

## 1. Пайплайн: сканеры и гейт

`ci.yml` — обязательные шаги в этом порядке:

| # | Шаг | Условие провала |
|---|---|---|
| 1 | `gitleaks detect --log-opts=--all` | найден секрет в истории |
| 2 | `docker build` с тегом по commit SHA | ошибка сборки |
| 3 | `trivy image --severity HIGH,CRITICAL --exit-code 1` | `CRITICAL` с исправлением |
| 4 | `trivy config .` | HIGH-замечание к Dockerfile/манифестам |
| 5 | `syft ... -o cyclonedx-json` + upload-artifact | SBOM не создан |
| 6 | `cosign sign` по digest | подпись не поставлена |
| 7 | `docker push` по digest | пуш не прошёл |
| 8 | `kyverno test .` | политика не прошла тесты |

Требования:

- [ ] `permissions: contents: read, packages: write, id-token: write` (для keyless) — не `write-all`.
- [ ] Тег `sha-<7>`, деплой только по digest; `latest` не используется.
- [ ] `.trivyignore.yaml` — только с `id`, `statement`, `expired_at`, и не более двух исключений.
- [ ] SBOM и digest сохранены артефактами, digest указан в README.
- [ ] Пайплайн падает на тестовом коммите с фейковым секретом — проверено.

---

## 2. Секреты: Vault + ESO

- [ ] Vault (или OpenBao) поднят на VM в Docker, KV v2, отдельный mount `secret`.
- [ ] Пароль БД записан в Vault, в Git и манифестах его нет.
- [ ] `ClusterSecretStore` + `ExternalSecret` в namespace `secure`, `refreshInterval: 1m`.
- [ ] Аутентификация — kubernetes-auth (ServiceAccount `app`), а не root-токен.
- [ ] Политика выдаёт только `read` на `secret/data/db` и `secret/metadata/db`.
- [ ] Ротация проверена: значение изменилось, под перезапущен, приложение работает.
- [ ] SOPS+age: один зашифрованный манифест в Git, приватный ключ вне репозитория.

В README — раздел «где лежат секреты и почему их нет в Git», с командами проверки.

---

## 3. Политики Kyverno

Минимум четыре политики, все в `Enforce` после прогона в `Audit`:

| Политика | Правило |
|---|---|
| `disallow-latest` | образ без тега или с `:latest` отклоняется |
| `require-nonroot` | `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `drop: [ALL]` |
| `require-resources` | `requests` и `limits` для cpu и memory |
| `verify-images` | подпись cosign по digest из вашего registry |

- [ ] `kube-system` и `kyverno` исключены из всех политик.
- [ ] `kyverno test` в CI покрывает по одному «плохому» и «хорошему» манифесту на политику.
- [ ] В `docs/hardening.md` — что было в `Audit`, что починили, когда включили `Enforce`.

---

## 4. Кластер: сеть и права

- [ ] Namespace `secure` с PSS `restricted` (`enforce`), поды проходят.
- [ ] default-deny NetworkPolicy: DNS разрешён, ingress — только от ingress-контроллера, БД — только от приложения.
- [ ] ServiceAccount приложения не имеет `get secrets` и `create pods`.
- [ ] `automountServiceAccountToken: false` у подов, которым API не нужен.
- [ ] `k3s secrets-encrypt status` (или `EncryptionConfiguration`) — шифрование включено.
- [ ] kube-bench прогнан, 2–3 применимых FAIL закрыты или обоснованы.

---

## 5. База: роли, пул, обслуживание

- [ ] `app_ro` (только чтение) и `app_rw` (чтение + запись) созданы в `db/roles.sql`, гранты минимальны.
- [ ] `ALTER DEFAULT PRIVILEGES` покрывает будущие таблицы.
- [ ] PgBouncer в `transaction` перед базой, приложение ходит на `6432`.
- [ ] `archive_mode=on`, `archive_command` работает, `pg_stat_archiver.failed_count` = 0.
- [ ] Параметры `idle_in_transaction_session_timeout` и разумный `max_connections` заданы.
- [ ] В README — раздел «почему пул, а не `max_connections=500`», с цифрами до/после.

---

## 6. `backup-restore.md`: протокол и цифры

Обязательный документ, без него проект не принимается. Содержание:

1. **Что бэкапим:** база, роли, конфиги, секреты (где лежат, как восстанавливаются).
2. **Чем:** `pg_dump -Fc` + `age` + `sha256`, расписание (cron/systemd timer).
3. **Где:** три копии, два носителя, одна вне VM; неизменяемая копия (Object Lock или `chattr +i`).
4. **Ключи:** где хранится приватный ключ age, кто имеет доступ, как ротируется.
5. **RPO:** обоснованное число (например, 24 часа для дампа + WAL — минуты) и чем достигается.
6. **RTO:** измеренное число с датой и размером базы (например, «4 мин 20 с на 20 000 строк»).
7. **Протокол восстановления:** пошагово, команды копируются, проверка успеха после каждого шага.
8. **Проверка:** когда последний раз делали restore, кто делал, что нашли.
9. **Кому звонить:** владелец, эскалация.

Требования:

- [ ] Restore выполнен на чистом томе, а не поверх рабочей базы.
- [ ] Число строк сверено с исходным, приложение на восстановленной базе отвечает `200`.
- [ ] RTO измерен секундомером, а не оценён.
- [ ] Есть проверка возраста бэкапа (алерт при > 26 часов) и она проверена.

---

## 7. cert-manager и TLS

- [ ] cert-manager установлен, сертификат для `app.secure.local` выпущен от локального CA.
- [ ] `curl --cacert ca.crt` возвращает `200` без `-k`.
- [ ] Продление проверено на коротком сертификате (`duration: 2h`).
- [ ] Алерт на 21 и 7 дней до истечения и на `Certificate` в `False`.
- [ ] Приватный ключ CA не в Git.

---

## 8. Критерии приёмки

```bash
# 1. секреты
gitleaks detect --source . --log-opts=--all; echo "gitleaks: $?"
kubectl -n secure get externalsecret app-db -o jsonpath='{.status.conditions[0].type}'; echo

# 2. образ и подпись
trivy image --severity CRITICAL --exit-code 1 app:local; echo "trivy: $?"
cosign verify --key cosign.pub "$(docker inspect -f '{{index .RepoDigests 0}}' app:local)"

# 3. политики
kubectl -n secure run bad --image=nginx:latest; echo "policy: $?"
kubectl -n secure run bad2 --image=busybox:1.36 --overrides '{"spec":{"containers":[{"name":"c","image":"busybox:1.36"}]}}'; echo "policy: $?"

# 4. база
PGPASSWORD=fake-ro psql -h 127.0.0.1 -U app_ro -d app -c "DELETE FROM events WHERE id=1"; echo "ro: $?"
psql -h 127.0.0.1 -p 6432 -U postgres -d app -c "SELECT count(*) FROM pg_stat_activity;"

# 5. бэкап
bash db/backup.sh "$PUB" && bash db/restore.sh
grep -E "RPO|RTO" docs/backup-restore.md

# 6. TLS
curl -s --cacert ca.crt -o /dev/null -w "%{http_code}\n" https://app.secure.local/
```

- [ ] Пайплайн зелёный, но падает при добавлении фейкового секрета и при `CRITICAL`.
- [ ] `gitleaks` не находит секретов в истории.
- [ ] `ExternalSecret` в `SecretSynced`, в Git секрета нет.
- [ ] Все четыре политики в `Enforce`, «плохие» поды отклоняются.
- [ ] `app_ro` не может писать в базу, пул держит соединения.
- [ ] Бэкап восстановлен, RTO записан, протокол проверен коллегой (или собой через неделю).
- [ ] TLS работает с вашим CA, продление автоматическое.
- [ ] README объясняет архитектуру и ограничения; `docs/` заполнен.

---

## 9. Как это звучит на собеседовании

**Вопрос:** «Расскажи про свой security-проект».

**Плохо:** «Настроил Trivy, Vault и Kyverno по курсу».

**Хорошо:** «Пайплайн на GitHub Actions: gitleaks по всей истории, сборка по commit SHA, Trivy с `exit-code 1` на HIGH/CRITICAL, SBOM в CycloneDX артефактом и подпись cosign по digest. Одно исключение в `.trivyignore.yaml` — с тикетом и датой истечения, потому что фикса в базовом образе нет. Секреты в Vault, в кластер приходят через ESO с kubernetes-auth и TTL; после ротации под перезапускается по хешу секрета в аннотации. В кластере четыре политики Kyverno: `:latest`, root, отсутствие limits и подпись; включал через Audit, потом Enforce. База: роли `app_ro`/`app_rw`, PgBouncer в transaction — было 80 соединений и `too many clients`, стало 5. Бэкап: `pg_dump` + age + sha256, восстановление на чистом томе заняло 4 минуты 20 секунд на 20 тысячах строк, протокол в `backup-restore.md`, алерт на возраст копии 26 часов».

Такой ответ закрывает сразу сканирование, секреты, K8s и работу с данными — четыре темы, которые спрашивают отдельно.
