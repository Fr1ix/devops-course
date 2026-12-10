# М11. DevSecOps и данные

**45 часов · 8 уроков · артефакт `secure-delivery` · гейт: секреты вне Git, сканеры в пайплайне, политики в кластере, проверенный restore БД**

---

## Зачем этот модуль

До сих пор вы строили так, чтобы **работало**. Этот модуль — про то, чтобы работало **и не стало инцидентом**. Разница видна на первой же неделе в компании: джун, который закоммитил `.env` с паролем от тестовой базы, создаёт работу не себе, а всей команде — ротацию, аудит, объяснения с безопасностью. Джун, который добавил в пайплайн `gitleaks` и `trivy` с порогом, закрывает половину требований безопасности не героизмом, а конфигом.

Вторая половина модуля — про данные. Приложение можно передеплоить за минуту, база не прощает: `DELETE` без `WHERE`, исчерпанные соединения, бэкап, который «делается», но ни разу не восстанавливался. Вопрос «как проверить бэкап» на собеседовании отделяет того, кто читал про `pg_dump`, от того, кто однажды восстанавливал прод и знает, сколько это заняло.

Третья причина — **сертификаты и TLS**. Истёкший сертификат — самый частый «внезапный» инцидент в интернете, и лечится он не руками, а cert-manager и алертом за 21 день.

---

## Уроки

| Урок | Тема | Часы | Ключевое |
|---|---|---|---|
| 11.1 | Секреты: Vault, ESO, SOPS | 7 | почему не Git и не env, KV v2, политики, External Secrets Operator, SOPS+age, ротация, OIDC |
| 11.2 | Сканирование и SBOM | 7 | Trivy (образ, IaC, SBOM), grype, gitleaks, Dependabot/Renovate, cosign, SLSA |
| 11.3 | Политики в кластере: Kyverno | 5 | admission-контроль, запрет `:latest`, non-root, resources/limits, audit vs enforce |
| 11.4 | Безопасность Kubernetes | 5 | RBAC-минимум, Pod Security Standards, default-deny NetworkPolicy, secrets в etcd, аудит |
| 11.5 | PostgreSQL: SQL и доступ | 6 | SELECT/JOIN/GROUP BY, EXPLAIN, роли и права, пул соединений, индексы, транзакции |
| 11.6 | PostgreSQL: эксплуатация | 5 | pg_dump/pg_basebackup, WAL и PITR, репликация, vacuum, `pg_stat_*`, RPO/RTO |
| 11.7 | Бэкапы и восстановление | 5 | «бэкап без restore — не бэкап», 3-2-1, immutable, шифрование, измеренный RTO |
| 11.8 | cert-manager | 5 | Issuer/ClusterIssuer, Let's Encrypt, локальный CA, автопродление, алерты 21/7 |

**Итого: 45 часов.** 30% теории — 70% рук. Всё локально: Docker Compose на Ubuntu 24.04 в VirtualBox и кластер k3s/kind из М9. Облако не требуется, но в каждом уроке отмечено, что меняется в облаке (Lockbox, managed PostgreSQL, Object Lock).

---

## Как устроена практика

Все лабораторные идут в двух плоскостях, и это принципиально:

1. **Docker Compose на VM** — Vault, PostgreSQL, PgBouncer, сканеры, cosign. Здесь проверяются механизмы: `pg_dump`, `vault kv get`, `cosign verify`.
2. **namespace `secure` в локальном k3s/kind** — ESO, Kyverno, cert-manager, NetworkPolicy, PSS. Здесь проверяется то, чего в Compose нет: admission-контроль и контроллеры.

Правила, чтобы всё влезло в VM с 8 ГБ RAM:

- один урок — один снапшот VM до начала лабы;
- в кластере не больше двух «тяжёлых» контроллеров одновременно: Kyverno, cert-manager, ESO — по одному на урок, лишние выключаются (`helm uninstall` или масштабирование в 0);
- в манифестах всегда `requests: 50m/64Mi`, `limits: 200m/128Mi`, если политика не требует другого;
- тестовые образы — `busybox:1.36`, `curlimages/curl`, `postgres:16`, ничего на гигабайт;
- все секреты в лабах — **фейковые**. Никаких реальных токенов, паролей и ключей, даже «временных».

---

## Артефакт модуля: `secure-delivery`

Репозиторий, который продолжает `app-delivery` из М6 и `helm` из М9:

```text
secure-delivery/
  app/                          # приложение из М5-М6
  Dockerfile                    # non-root, без секретов в слоях
  .github/workflows/
    ci.yml                      # gitleaks -> build -> trivy (gate) -> sbom -> cosign sign -> push
    policy.yml                  # kyverno test + kubectl apply --dry-run
  deploy/
    values.yaml                 # образ по digest, resources, securityContext
    external-secret.yaml        # ExternalSecret вместо Secret в git
    networkpolicy.yaml          # default-deny + разрешения
  policies/
    disallow-latest.yaml
    require-nonroot.yaml
    require-resources.yaml
    verify-images.yaml
  db/
    roles.sql                   # роли app_ro / app_rw и гранты
    backup.sh                   # pg_dump + age + checksum + retention
    restore.sh                  # restore в чистую базу + проверки
  docs/
    threat-model.md             # активы, угрозы, меры
    backup-restore.md           # протокол проверки, RPO/RTO с цифрами
    hardening.md                # что закрыли и чем проверили
```

Требования полностью — в [project.md](project.md). Коротко: пайплайн падает на секрете и на `CRITICAL`, образ подписан и проверяется в admission, секреты приходят из Vault через ESO, в кластере действуют четыре политики, restore БД выполнен на чистом томе с замером RTO.

---

## Гейт модуля

Модуль закрыт, когда пройден [checklist.md](checklist.md). Коротко:

- [ ] Объясняю, почему секрет в Git — это навсегда, и почему `base64` в Secret не шифрование.
- [ ] Vault (или OpenBao) поднят, секрет лежит в KV v2, доступ выдан политикой с TTL, а не root-токеном.
- [ ] ESO синхронизирует секрет в namespace `secure`; после ротации потребитель получает новое значение (и я знаю, почему не сразу).
- [ ] SOPS+age: зашифрованный манифест лежит в Git, `git diff` не показывает plaintext.
- [ ] Trivy валит пайплайн на `CRITICAL`, `.trivyignore` с обоснованием и сроком, gitleaks в CI.
- [ ] SBOM сгенерирован, образ подписан по digest, `cosign verify` проходит, подмена образа — нет.
- [ ] Kyverno: `:latest`, root, отсутствие limits и неподписанный образ отклоняются в режиме `Enforce`.
- [ ] PSS `restricted` включён на `secure`, default-deny NetworkPolicy работает, RBAC не даёт лишнего.
- [ ] Postgres: роли `app_ro`/`app_rw` разделены, «кончились connections» воспроизведены и вылечены пулом.
- [ ] Бэкап восстановлен на чистом томе, `backup-restore.md` содержит протокол и измеренные RPO/RTO.
- [ ] cert-manager выпускает сертификат от локального CA, продление автоматическое, алерт на 21/7 дней.

---

## Что важно не пропустить

1. **11.1 (секреты)** — фундамент модуля: ESO без Vault не работает, а Kyverno `verifyImages` без cosign из 11.2 бессмысленен. Порядок уроков не переставляйте.
2. **11.5–11.7 (PostgreSQL)** — самый недооценённый блок. «Кончились connections» и «бэкап пустой» — это не теория, это первые две недели на любой работе с базой.
3. **11.7 (restore)** — единственный урок, где результат измеряется секундами и числом строк, а не зелёным статусом.
4. **11.8 (cert-manager)** — без алерта автопродление всё равно однажды сломается молча.

---

## Как проходить

- Один урок = один снапшот VM. Сломали кластер политикой — откат быстрее, чем `kubectl delete` всего.
- Каждый YAML проверяйте `kubectl apply --dry-run=server` до применения: ошибка в политике может закрыть вам вход в кластер.
- В `journal.md` после урока — 2–3 строки: что сломалось, почему, как починили. В этом модуле журнал ценнее конспекта.
- Генерировать политики и манифесты через LLM можно; применять в `Enforce` без `Audit`-прогона — нельзя.
- Все пароли, токены и ключи в лабах — выдуманные. Привычка «возьму настоящий, он всё равно тестовый» — это привычка, которая однажды попадёт в публичный репозиторий.

---

## Файлы модуля

- [11.1. Секреты: Vault, External Secrets и SOPS](01-secrets-vault.md)
- [11.2. Сканирование, SBOM и подпись образов](02-scanning-sbom.md)
- [11.3. Политики в кластере: Kyverno](03-policy-kyverno.md)
- [11.4. Безопасность Kubernetes](04-k8s-security.md)
- [11.5. PostgreSQL: SQL, роли и соединения](05-postgres-sql.md)
- [11.6. PostgreSQL: эксплуатация](06-postgres-ops.md)
- [11.7. Бэкапы и восстановление](07-backup-restore.md)
- [11.8. cert-manager и TLS в Kubernetes](08-cert-manager.md)
- [Вопросы модуля — 40 штук](questions.md)
- [Troubleshooting — 12 кейсов](troubleshooting.md)
- [Гейт модуля](checklist.md)
- [Проект `secure-delivery`](project.md)

---

## Дальше

М12. GitOps и SRE-практики: `secure-delivery` станет источником истины для Argo CD, политики и ExternalSecret поедут в Git, а протокол restore превратится в runbook на каждый алерт.
