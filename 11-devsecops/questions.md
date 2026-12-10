# М11. Вопросы модуля — 40 вопросов с ответами

**Как проверять:** ответить вслух, потом открыть спойлер. Меньше 32 из 40 — модуль не закрыт.

---

## Секреты (11.1)

1. Почему секрет в Git считается скомпрометированным навсегда?
2. Чем base64 в `Secret` отличается от шифрования?
3. Почему переменная окружения — плохое место для секрета?
4. Зачем Vault запечатан и что происходит при unseal?
5. Почему политика на `secret/db` не даёт доступа в KV v2?
6. Что делает External Secrets Operator и чего он не делает?

## Сканирование и SBOM (11.2)

7. Чем скан отличается от гейта в пайплайне?
8. Что такое CVE и fixed version?
9. Зачем нужен SBOM, если есть сканер?
10. Почему подпись ставится на digest, а не на тег?
11. Чем keyless-режим cosign отличается от пары ключей?
12. Как обращаться с находкой, у которой нет исправления?

## Политики в кластере (11.3)

13. Что такое admission-контроль?
14. Чем Kyverno отличается от OPA Gatekeeper?
15. Что делает `validationFailureAction`?
16. Почему сначала включают Audit?
17. Почему `failurePolicy: Fail` может уронить кластер?

## Безопасность Kubernetes (11.4)

18. Чем Role отличается от ClusterRole?
19. Почему право `create pods` опасно?
20. Что такое Pod Security Standards и какие у него режимы?
21. Зачем default-deny NetworkPolicy и что нельзя забыть?
22. Зашифрованы ли секреты в etcd?
23. Как узнать, кто удалил deployment?

## PostgreSQL: SQL и доступ (11.5)

24. Чем INNER JOIN отличается от LEFT JOIN?
25. Чем `WHERE` отличается от `HAVING`?
26. Что показывает `EXPLAIN ANALYZE`?
27. Когда индекс вредит?
28. Почему кончились соединения и как это лечится?
29. Как избежать deadlock?

## PostgreSQL: эксплуатация (11.6)

30. Чем `pg_dump` отличается от `pg_basebackup`?
31. Что такое PITR и что для него нужно?
32. Зачем `vacuum` и что такое bloat?
33. Какие метрики PostgreSQL смотрят первыми?
34. Чем RPO отличается от RTO?

## Бэкапы и восстановление (11.7)

35. Почему бэкап без restore — не бэкап?
36. Что означает правило 3-2-1?
37. Что такое immutable backup?
38. Как измерить RTO?

## cert-manager (11.8)

39. Из каких объектов состоит выпуск сертификата в cert-manager?
40. Чем HTTP-01 отличается от DNS-01 и почему для лабы нужен локальный CA?

---

## Ответы

<details><summary>1. Секрет в Git</summary>

История неизменяема и реплицируется: клоны, форки, кэши CI и бэкапы. Чистка через `git filter-repo` не отменяет того, что значение уже видели, поэтому порядок — сначала ротация, потом чистка.
</details>

<details><summary>2. base64 и шифрование</summary>

Base64 — обратимое кодирование без ключа. Любой с `get secrets` или доступом к etcd читает значение одной командой; защита только в RBAC и encryption at rest.
</details>

<details><summary>3. Секрет в env</summary>

`env` виден в `docker inspect`, `kubectl describe`, `/proc/1/environ`, дампах и логах. После ротации он остаётся в контейнере до перезапуска, поэтому файл или короткоживущий токен лучше.
</details>

<details><summary>4. Seal и unseal</summary>

Данные на диске зашифрованы master-ключом, а он — unseal-ключами по схеме Шамира. После старта Vault не читает данные, пока операторы не соберут нужное число ключей: копия диска без них бесполезна.
</details>

<details><summary>5. Политика и KV v2</summary>

В KV v2 данные лежат на `secret/data/db`, метаданные — на `secret/metadata/db`. `secret/db` — путь CLI, а не API, поэтому политика должна разрешать `data` и `metadata` отдельно.
</details>

<details><summary>6. ESO</summary>

Синхронизирует `Secret` из внешнего хранилища по `refreshInterval` и владеет им (`creationPolicy: Owner`). Не перезапускает поды и не меняет уже прочитанные переменные окружения.
</details>

<details><summary>7. Скан и гейт</summary>

Скан печатает отчёт; гейт возвращает ненулевой код и останавливает пайплайн (`--severity` + `--exit-code 1`). Без кода возврата находки ни на что не влияют.
</details>

<details><summary>8. CVE и fixed version</summary>

CVE — идентификатор конкретной уязвимости. Fixed version — версия пакета, где она закрыта; если её нет, решение принимает человек, а не сканер.
</details>

<details><summary>9. Зачем SBOM</summary>

Он описывает состав артефакта и живёт дольше образа: позволяет сканировать без registry и отвечать «что было внутри» спустя месяцы. Сканер отвечает на другой вопрос — «что из этого уязвимо сейчас».
</details>

<details><summary>10. Подпись на digest</summary>

Тег — изменяемый указатель, его можно перевесить на другой образ. Digest — хеш содержимого, поэтому подпись на нём подтверждает именно те байты, которые вы собрали.
</details>

<details><summary>11. Keyless и ключи</summary>

Keyless не хранит ключ: cosign получает короткоживущий сертификат от Fulcio по OIDC CI и пишет подпись в Rekor. Проверять нужно identity и issuer, иначе пройдёт подпись любого пользователя Fulcio.
</details>

<details><summary>12. Находка без исправления</summary>

Проверить достижимость, зафиксировать исключение с обоснованием, владельцем и `expired_at` в `.trivyignore.yaml`, завести задачу. `--ignore-unfixed` на весь пайплайн — не решение.
</details>

<details><summary>13. Admission-контроль</summary>

Проверка объекта API-сервером до записи в etcd: mutating-вебхуки меняют объект, validating — разрешают или отклоняют с причиной.
</details>

<details><summary>14. Kyverno и Gatekeeper</summary>

Kyverno описывает политики на YAML, Gatekeeper — на Rego через ConstraintTemplate. Kyverno проще для джуна, Gatekeeper гибче и чаще встречается в зрелых платформах.
</details>

<details><summary>15. validationFailureAction</summary>

`Audit` только пишет нарушение в `PolicyReport`, объект создаётся; `Enforce` возвращает отказ, и объект не создаётся.
</details>

<details><summary>16. Сначала Audit</summary>

Потому что `Enforce` сразу останавливает деплой и может задеть системные компоненты. `Audit` показывает реальную картину и список того, что чинить.
</details>

<details><summary>17. failurePolicy: Fail</summary>

Если webhook недоступен, API-сервер отклоняет все объекты, включая те, которыми чинят кластер. Нужны реплики, `exclude` для `kube-system` и понимание, какие правила критичны.
</details>

<details><summary>18. Role и ClusterRole</summary>

Role действует в namespace, ClusterRole — на кластерные ресурсы и на все namespace при `ClusterRoleBinding`.
</details>

<details><summary>19. create pods</summary>

Под запускает ваш код с доступом к томам, сети и ServiceAccount; из него легко получить права namespace, поэтому это право приравнивают к root в namespace.
</details>

<details><summary>20. Pod Security Standards</summary>

Встроенные профили `privileged`, `baseline`, `restricted`, включаемые метками на namespace. Режимы: `enforce` (отклонять), `audit` (писать в журнал), `warn` (предупреждать в `kubectl`).
</details>

<details><summary>21. default-deny</summary>

По умолчанию сеть плоская, и любой под видит любой. `default-deny` меняет модель на «запрещено всё, разрешено перечисленное»; не забыть DNS (UDP/TCP 53 в `kube-system`) и ingress-контроллер.
</details>

<details><summary>22. Секреты в etcd</summary>

Только при включённом encryption at rest (`EncryptionConfiguration`, в k3s — `secrets-encrypt`). Иначе это base64, а защита — RBAC и шифрование диска.
</details>

<details><summary>23. Кто удалил</summary>

По audit-журналу: `verb: delete`, `objectRef`, `user.username`. Без включённого аудита ответа нет — журнал за прошлое не появляется.
</details>

<details><summary>24. JOIN</summary>

INNER возвращает только совпавшие строки, LEFT — все строки левой таблицы с NULL там, где совпадения нет.
</details>

<details><summary>25. WHERE и HAVING</summary>

`WHERE` фильтрует строки до группировки, `HAVING` — результат агрегатов после `GROUP BY`.
</details>

<details><summary>26. EXPLAIN ANALYZE</summary>

Реальный план с временем, числом строк и буферами; `EXPLAIN` без `ANALYZE` показывает только оценку.
</details>

<details><summary>27. Вред индекса</summary>

Когда запись частая, а выигрыш при чтении нулевой: каждый `INSERT`/`UPDATE` обслуживает индекс, место занято, планировщик может его игнорировать.
</details>

<details><summary>28. Соединения</summary>

Каждое соединение — процесс с памятью, а пула нет, поэтому число воркеров умножается на соединения. Лечится PgBouncer в режиме `transaction` и таймаутом `idle in transaction`, а не ростом `max_connections`.
</details>

<details><summary>29. Deadlock</summary>

Брать блокировки в одном порядке, держать транзакции короткими, использовать `SKIP LOCKED` для очередей и повторять транзакцию при ошибке.
</details>

<details><summary>30. pg_dump и pg_basebackup</summary>

`pg_dump` копирует логическое содержимое и восстанавливается в любую версию; `pg_basebackup` копирует файлы кластера и нужен для PITR и реплики.
</details>

<details><summary>31. PITR</summary>

Восстановление на момент времени: базовая копия плюс проигрывание WAL до `recovery_target_time` или LSN. Нужны `archive_mode`, рабочий `archive_command` и `recovery.signal`.
</details>

<details><summary>32. vacuum и bloat</summary>

`VACUUM` освобождает место от мёртвых строк и обновляет статистику (`ANALYZE`). Bloat — раздувание таблиц и индексов мёртвыми строками, когда файл растёт без роста данных.
</details>

<details><summary>33. Метрики</summary>

`pg_stat_activity`, `pg_stat_statements`, кэш-хит `pg_stat_database`, мёртвые строки `pg_stat_user_tables`, отставание реплик, свободное место.
</details>

<details><summary>34. RPO и RTO</summary>

RPO — сколько данных допустимо потерять (частота копий и WAL), RTO — сколько времени допустимо восстанавливаться. Оба измеряются, а не декларируются.
</details>

<details><summary>35. Бэкап и restore</summary>

Проверено только создание файла, а не восстановление. Ошибки прав, ключей и формата обнаруживаются только на restore, и лучше — до аварии.
</details>

<details><summary>36. 3-2-1</summary>

Три копии, два разных носителя, одна копия вне основной площадки — чтобы пережить потерю диска, площадки и аккаунта.
</details>

<details><summary>37. Immutable backup</summary>

Копия, которую нельзя изменить или удалить до истечения срока: S3 Object Lock, WORM, `chattr +i`. Защита от ransomware и случайного удаления.
</details>

<details><summary>38. RTO</summary>

Секундомером от начала restore до успешного прикладного запроса к восстановленному стенду, а не до окончания `pg_restore`.
</details>

<details><summary>39. Объекты cert-manager</summary>

`Certificate` → `CertificateRequest` → (`Order` → `Challenge` для ACME) → `Secret` типа `kubernetes.io/tls`. Диагностика идёт по этой цепочке.
</details>

<details><summary>40. HTTP-01 и DNS-01</summary>

HTTP-01 требует файл на 80 вашего домена; DNS-01 — TXT-запись `_acme-challenge`, работает для wildcard и при закрытом 80. Для `app.local` ACME невозможен, поэтому в лабе локальный CA.
</details>
