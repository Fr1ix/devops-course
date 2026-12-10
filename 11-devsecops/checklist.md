# Гейт М11 — чек-лист

Модуль закрыт, когда каждый пункт проверен командой. «Помню, что настроил» — не аргумент: в безопасности и данных ошибка в конспекте стоит дешевле, чем ошибка в конфиге.

---

## 1. Уроки и конспекты

- [ ] Все 8 уроков пройдены, лабораторные сделаны.
- [ ] В `notes/11-devsecops/` есть конспект по каждому уроку.
- [ ] Вопросы модуля — 32 из 40 минимум ([questions.md](questions.md)).
- [ ] Журнал ошибок: ≥ 6 записей, в каждой — «как не повторить».

---

## 2. Секреты вне Git

```bash
git grep -nE "(password|token|secret_key)\s*=" $(git rev-list --all) | head
gitleaks detect --source . --log-opts=--all --no-banner; echo "код: $?"
kubectl -n secure get secret app-db -o jsonpath='{.data.password}' | base64 -d; echo
```

- [ ] В истории Git нет секретов (gitleaks возвращает 0).
- [ ] Секрет в кластере создан ESO, а не `kubectl create secret` руками.
- [ ] Объясняю, почему base64 — не шифрование.

---

## 3. Vault и ESO

```bash
vault status | grep -E "Sealed|Storage"
vault kv get -field=password secret/db
kubectl -n secure get externalsecret app-db
kubectl -n secure exec deploy/app -- printenv DB_PASS
```

- [ ] Vault поднят, секрет в KV v2, доступ выдан политикой с TTL.
- [ ] `ExternalSecret` в статусе `SecretSynced`.
- [ ] После ротации секрет в поде обновился (рестарт или reloader).
- [ ] Root-токен не используется приложением.

---

## 4. SOPS и шифрование в Git

```bash
sops -d db-secret.enc.yaml | head -3
git log --oneline -- db-secret.enc.yaml | head -3
git show HEAD:db-secret.enc.yaml | grep -c ENC
```

- [ ] Зашифрованный манифест лежит в Git, `git show` не содержит plaintext.
- [ ] `.sops.yaml` с публичным ключом в репозитории, приватный ключ — вне.
- [ ] Расшифровка выполняется на деплое, а не хранится на диске.

---

## 5. Сканирование и SBOM

```bash
trivy image --severity HIGH,CRITICAL --exit-code 1 app:local; echo "trivy: $?"
trivy config . --severity HIGH; echo "iac: $?"
syft app:local -o cyclonedx-json > sbom.json && jq '.components|length' sbom.json
```

- [ ] Trivy валит пайплайн на `CRITICAL` с исправлением.
- [ ] `.trivyignore.yaml` содержит `statement` и `expired_at`.
- [ ] SBOM сохранён артефактом CI и открывается `jq`.
- [ ] gitleaks запускается с `--log-opts=--all`.

---

## 6. Подпись и supply chain

```bash
cosign verify --key cosign.pub "$(docker inspect -f '{{index .RepoDigests 0}}' app:local)"
cosign tree "$(docker inspect -f '{{index .RepoDigests 0}}' app:local)" 2>/dev/null | head
```

- [ ] Образ подписан по digest, `cosign verify` проходит.
- [ ] После пересборки подпись не проходит — проверено.
- [ ] Объясняю разницу keyless и пары ключей.
- [ ] Знаю, что проверять в admission (digest, identity, SBOM).

---

## 7. Kyverno

```bash
kubectl get clusterpolicy
kubectl get clusterpolicy -o jsonpath='{range .items[*]}{.metadata.name} {.spec.validationFailureAction}{"\n"}{end}'
kubectl -n secure run bad --image=nginx:latest; echo "код: $?"
kyverno test .; echo "тест: $?"
```

- [ ] `:latest`, root и отсутствие limits отклоняются в `Enforce`.
- [ ] Подписанный образ проходит `verifyImages`, неподписанный — нет.
- [ ] `kube-system` и `kyverno` исключены из политик.
- [ ] Политики протестированы `kyverno apply`/`kyverno test` в CI.

---

## 8. Hardening Kubernetes

```bash
kubectl auth can-i list pods -n secure --as=system:serviceaccount:secure:deployer
kubectl auth can-i get secrets -n secure --as=system:serviceaccount:secure:deployer
kubectl get ns secure -o jsonpath='{.metadata.labels}'
kubectl -n secure get networkpolicy
k3s secrets-encrypt status
```

- [ ] RBAC-минимум: SA не читает секреты и не создаёт поды.
- [ ] PSS `restricted` включён, поды проходят его с `securityContext`.
- [ ] default-deny NetworkPolicy работает, DNS разрешён, доступ к базе точечный.
- [ ] `automountServiceAccountToken: false` там, где токен не нужен.
- [ ] kube-bench прогнан, 2–3 применимых FAIL в `hardening.md`.

---

## 9. PostgreSQL: доступ и пул

```bash
psql -c "SELECT rolname FROM pg_roles WHERE rolname LIKE 'app%';"
PGPASSWORD=fake-ro psql -h 127.0.0.1 -U app_ro -d app -c "DELETE FROM orders WHERE id=1"
psql -h 127.0.0.1 -p 6432 -U postgres -d app -c "SELECT 1"
psql -c "SELECT count(*) FROM pg_stat_activity WHERE application_name='pgbouncer';"
```

- [ ] `app_ro` не может писать, `app_rw` может только нужное.
- [ ] `ALTER DEFAULT PRIVILEGES` настроен.
- [ ] PgBouncer в `transaction` держит соединения к базе в пределах `DEFAULT_POOL_SIZE`.
- [ ] Воспроизвёл `too many clients already` и объяснил лечение.

---

## 10. PostgreSQL: эксплуатация

```bash
docker compose exec -T postgres psql -U postgres -d app -c "SHOW archive_mode;"
docker compose exec -T postgres psql -U postgres -d app -c "SELECT archived_count, failed_count FROM pg_stat_archiver;"
ls archive | head -3
docker compose exec -T postgres psql -U postgres -d app -c "SELECT n_dead_tup FROM pg_stat_user_tables WHERE relname='events';"
```

- [ ] `archive_mode=on`, `failed_count` = 0, сегменты WAL копятся.
- [ ] PITR восстановил базу до `DROP TABLE`.
- [ ] `VACUUM (VERBOSE, ANALYZE)` уменьшил `n_dead_tup`.
- [ ] Снял кэш-хит и топ запросов через `pg_stat_statements`.

---

## 11. Бэкап и restore

```bash
sha256sum -c /backup/*.sha256
pg_restore -l /backup/app-latest.dump | head -5
grep -E "RPO|RTO" docs/backup-restore.md
chattr +i /backup/immutable.age && rm -f /backup/immutable.age; echo "код: $?"
```

- [ ] Бэкап восстановлен на чистом томе, число строк сверено.
- [ ] RTO измерен секундомером и записан в протокол.
- [ ] Копия зашифрована, ключ — вне каталога с копиями.
- [ ] Неизменяемая копия проверена (`chattr +i` / Object Lock).
- [ ] Есть проверка возраста бэкапа и алерт на 26 часов.

---

## 12. cert-manager и проект

```bash
kubectl get certificate,clusterissuer -A
kubectl -n secure get secret app-tls -o jsonpath='{.data.tls\.crt}' | base64 -d | openssl x509 -noout -subject -dates
curl -s --cacert ca.crt -o /dev/null -w "%{http_code}\n" https://app.secure.local/
ls docs/ README.md
```

- [ ] Сертификат выпущен, `Ready`, `curl --cacert` возвращает `200` без `-k`.
- [ ] Продление проверено на коротком сертификате.
- [ ] Алерты 21/7 дней и на `Ready=False` настроены.
- [ ] `secure-delivery` собран по [project.md](project.md): сканеры, ESO, политики, `backup-restore.md`.

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. Секреты вне Git | ☐ | |
| 3. Vault и ESO | ☐ | |
| 4. SOPS | ☐ | |
| 5. Сканирование и SBOM | ☐ | |
| 6. Подпись и supply chain | ☐ | |
| 7. Kyverno | ☐ | |
| 8. Hardening Kubernetes | ☐ | |
| 9. PostgreSQL: доступ и пул | ☐ | |
| 10. PostgreSQL: эксплуатация | ☐ | |
| 11. Бэкап и restore | ☐ | |
| 12. cert-manager и проект | ☐ | |

Все 12 — гейт М11 сдан. Дальше М12: GitOps и SRE-практики, где `secure-delivery` станет источником истины для Argo CD, а протокол restore превратится в runbook.
