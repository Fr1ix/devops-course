# 7.5. Managed PostgreSQL

**7 часов · база, к которой нельзя подключиться с ноутбука — и это правильно**

---

## 1. Зачем это

Managed PostgreSQL — самый частый компромисс в облаке: базу не надо патчить, реплицировать и бэкапить руками, но вы теряете доступ на хост и часть контроля над параметрами. Для джуна это правильный выбор: управляемая база не даёт сломать то, что вы ещё не умеете чинить.

Главная ошибка новичка — открыть базу «чтобы подключиться из DBeaver». В проде база доступна только из подсети приложения, без публичного IP, по TLS с проверкой сертификата, а пароль лежит в секретах, не в истории shell.

---

## 2. Теоретический базис

### Кластер, хосты, базы

Кластер — managed-инстанс: мастер и, если нужно, реплики. У каждого хоста своя зона и подсеть, поэтому база переживает потерю зоны. Внутри кластера — базы и пользователи, снаружи — только строка подключения. На хост под `root` вы не заходите; взамен получаете обновления, репликацию, бэкапы и мониторинг.

### Сеть: только из подсети приложения

```text
подсеть приложения 10.10.1.0/24  ──►  SG базы: 5432 только с 10.10.1.0/24
подсеть БД 10.10.2.0/24          ──►  хосты PostgreSQL, без публичного IP
```

Хосты базы — в приватной подсети. Группа безопасности висит на кластере и пропускает 5432 только из CIDR подсети приложения. Публичный IP возможен, но это осознанное решение с белым списком, а не «так проще». Из ноутбука в базу не ходят: только с jump-хоста в подсети приложения или через VPN.

### TLS и сертификат

Yandex Cloud выдаёт свой CA. Клиент скачивает его и проверяет цепочку:

```bash
mkdir -p ~/.postgresql
curl -o ~/.postgresql/root.crt https://storage.yandexcloud.net/cloud-certs/CA.pem
psql "host=<host> port=6432 dbname=appdb user=app sslmode=verify-full"
```

`sslmode=require` шифрует, но не проверяет сертификат — MITM возможен. `verify-full` проверяет цепочку и имя хоста. Порт 6432 — пулер, 5432 — прямое подключение. Пароль в командной строке остаётся в `history` и `ps`: берите его из секрета или `~/.pgpass` с правами `600`.

### Пользователи и права

`yc managed-postgresql user create` создаёт пользователя, `--database name=appdb,owner=app` задаёт владельца. Права на таблицы выдаются обычным SQL: `GRANT SELECT ON ALL TABLES IN SCHEMA public TO reader`. Отдельный пользователь для приложения и для аналитики — норма; один суперпользователь на всё — нет.

### Бэкапы

Ежедневные автоматические бэкапы включены по умолчанию, срок хранения настраивается. WAL даёт point-in-time recovery: восстановление на минуту назад в пределах окна. Восстановление — всегда **в новый кластер** (`cluster restore`), старый не трогается. Проверять восстановление нужно до инцидента.

### Параметры и пулер

`max_connections` — не первая ручка: каждое соединение резервирует память, а лишние лечатся пулером. `work_mem` умножается на число соединений, `effective_cache_size` память не выделяет. Пулер Odyssey на 6432 держит соединения приложения: приложение открывает сотни, база видит десятки. `pool_mode=transaction` ломает prepared statements.

---

## 3. Команды и синтаксис

| Команда / флаг | Что делает | Зачем |
|---|---|---|
| `yc managed-postgresql cluster create --name <n>` | создать кластер | managed-база |
| `--network-name`, `--subnet-name`, `--host zone=...,subnet-name=...` | разместить хосты | приватная сеть и AZ |
| `--security-group-ids <sg>` | SG на кластер | доступ только из подсети приложения |
| `--user name=...,password=...` | пользователь и БД | первичная настройка |
| `--resource-preset s2.micro --disk-size 20` | класс и диск | цена |
| `yc managed-postgresql hosts list --cluster-name <c>` | хосты и роли | строка подключения |
| `yc managed-postgresql user create --cluster-name <c> --username <u> --password <p>` | новый пользователь | разделение доступа |
| `yc managed-postgresql database create --cluster-name <c> --database-name <d>` | новая база | несколько приложений |
| `yc managed-postgresql cluster update --name <c> --postgresql-config max_connections=200` | параметр | тюнинг |
| `yc managed-postgresql backup list --cluster-id <id>` | бэкапы | проверить, что есть |
| `yc managed-postgresql cluster restore --name <new> --backup-id <id>` | восстановление | проверка бэкапа |
| `psql "host=<h> port=6432 dbname=<d> user=<u> sslmode=verify-full"` | подключение | проверка доступа |

---

## 4. Лабораторная работа

> **Перед лабораторной.** Managed PostgreSQL платный по часам: класс, диск и бэкапы. Грант/free tier покроет несколько часов, но база — второй по стоимости ресурс модуля после K8s. Создали, проверили, удалили. Если облака нет: `terraform validate` и `terraform plan`, а `psql`-команды отработайте на локальном PostgreSQL в Docker.

### Шаг 1. Группа безопасности для базы

```bash
yc vpc security-group create --name db-sg --network-name cloud-net
yc vpc security-group update-rules db-sg --add-rule \
  "direction=ingress,port=5432,protocol=tcp,v4-cidrs=[10.10.1.0/24]"
```

**Проверка:** одно правило, источник — только подсеть приложения.

### Шаг 2. Кластер в приватной подсети

```bash
yc managed-postgresql cluster create --name pg-stand \
  --environment production --network-name cloud-net --subnet-name app-b \
  --host zone=ru-central1-b,subnet-name=app-b \
  --security-group-ids <db-sg> \
  --user name=app,password=<надёжный-пароль> \
  --database name=appdb,owner=app \
  --resource-preset s2.micro --disk-size 20 --disk-type network-ssd \
  --postgresql-version 16
```

**Проверка:** `yc managed-postgresql cluster list` — `RUNNING` (5–10 минут), публичного IP у хостов нет.

### Шаг 3. Строка подключения

```bash
yc managed-postgresql hosts list --cluster-name pg-stand
```

**Проверка:** есть FQDN вида `rc1b-...mdb.yandexcloud.net` и порты 5432 и 6432.

### Шаг 4. Подключение с TLS из подсети приложения

На `web-vm` (её подсеть разрешена в SG):

```bash
mkdir -p ~/.postgresql
curl -o ~/.postgresql/root.crt https://storage.yandexcloud.net/cloud-certs/CA.pem
psql "host=<fqdn> port=6432 dbname=appdb user=app sslmode=verify-full"
```

**Проверка:** `\conninfo` показывает SSL, `select version();` отвечает.

### Шаг 5. Снаружи не пускают

```bash
# с ноутбука, не из VPC:
psql "host=<fqdn> port=6432 dbname=appdb user=app sslmode=verify-full"
# timeout expired
```

**Проверка:** таймаут. Если соединилось — у базы публичный IP или SG шире нужного.

### Шаг 6. Пользователь и параметр

```bash
yc managed-postgresql user create --cluster-name pg-stand \
  --username reader --password <пароль>
yc managed-postgresql cluster update --name pg-stand \
  --postgresql-config max_connections=200
```

В `psql`: `CREATE TABLE t(id int); GRANT SELECT ON t TO reader;` — `reader` читает, но не пишет.

**Проверка:** `show max_connections;` возвращает 200.

### Шаг 7. Бэкап и уборка

```bash
yc managed-postgresql backup list --cluster-id <id>
yc managed-postgresql cluster delete --name pg-stand
```

**Проверка:** бэкап в списке есть; после удаления кластера список пуст. Восстановление в новый кластер (`cluster restore --backup-id <id>`) отработайте отдельно.

---

## 5. Частые ошибки новичков

1. **Публичный IP «чтобы подключиться из DBeaver».** База открыта интернету; правильный путь — jump-хост.
2. **SG не назначена кластеру.** Подключение висит, хотя хост резолвится.
3. **`sslmode=require` вместо `verify-full`.** Шифрование есть, проверки сертификата нет.
4. **Пароль в командной строке.** Остаётся в `history` и `ps`.
5. **`max_connections=1000`.** Память на соединение умножается; правильнее пулер.
6. **`pool_mode=transaction` и prepared statements.** Приложение падает на повторном запросе.
7. **Бэкапы есть, восстановление не проверено.** При инциденте выясняется, что процедура не отработана.
8. **Забыли `deletion_protection`.** Кластер удаляется одной командой вместе с бэкапами.
9. **Диск без автомасштабирования.** База упирается в размер, запись останавливается.
10. **Один суперпользователь на всё.** Приложение, аналитика и миграции с полными правами.

---

## 6. Сломай и почини

### Поломка 1: приложение не подключается к базе

```bash
yc vpc security-group update-rules db-sg --remove-rule \
  "direction=ingress,port=5432,protocol=tcp,v4-cidrs=[10.10.1.0/24]"
```

**Симптом:** `timeout expired`; из другой подсети — тоже.

**Разбор:** хост резолвится, пакеты не доходят: SG не пропускает 5432. `timeout` — фильтр, `refused` — процесс не слушает.

**Лечение:** вернуть правило с точным CIDR.

```bash
yc vpc security-group update-rules db-sg --add-rule \
  "direction=ingress,port=5432,protocol=tcp,v4-cidrs=[10.10.1.0/24]"
```

**Вывод:** «не подключается» — это SG, TLS или пароль, в таком порядке. Хост при этом здоров.

### Поломка 2: `too many clients already`

**Симптом:** под нагрузкой приложение получает `FATAL: sorry, too many clients already`.

**Разбор:** приложение открывает соединение на запрос и не закрывает, пулер не включён, либо `max_connections` мал для числа воркеров.

**Лечение:** пулер на 6432 и ограничение пула в приложении, затем параметр.

```bash
yc managed-postgresql cluster update --name pg-stand \
  --postgresql-config max_connections=200
```

**Вывод:** `max_connections` — не первая ручка. Сначала пул в приложении и пулер, потом параметр.

---

## 7. Контрольные вопросы

<details><summary>1. Что даёт managed PostgreSQL и чего не даёт?</summary>

Даёт обновления, репликацию, бэкапы, мониторинг. Не даёт доступа на хост под root и полного контроля над параметрами.
</details>

<details><summary>2. Почему база не должна иметь публичный IP?</summary>

Публичный IP открывает её интернету; доступ должен идти только из подсети приложения через SG и TLS.
</details>

<details><summary>3. Чем `sslmode=require` отличается от `verify-full`?</summary>

`require` только шифрует; `verify-full` проверяет цепочку и имя хоста, защищая от MITM.
</details>

<details><summary>4. Зачем порт 6432?</summary>

Это пулер Odyssey: переиспользует соединения приложения, снижая их число к базе.
</details>

<details><summary>5. Что такое PITR?</summary>

Восстановление на точку во времени по WAL в пределах окна хранения. Всегда в новый кластер.
</details>

<details><summary>6. Как проверить, что бэкап рабочий?</summary>

Восстановить его в новый кластер и сравнить данные; наличие в списке ничего не доказывает.
</details>

<details><summary>7. Как выдать доступ только приложению?</summary>

SG кластера с ingress 5432 из CIDR подсети приложения, приватные хосты, отдельный пользователь.
</details>

<details><summary>8. Почему `max_connections` нельзя поднимать бездумно?</summary>

Каждое соединение резервирует память; рост лимита при той же RAM ведёт к OOM.
</details>

<details><summary>9. Что будет с бэкапами при удалении кластера?</summary>

Они удаляются вместе с ним; если бэкап нужен надолго — сохраните до удаления.
</details>

<details><summary>10. Где хранить пароль базы?</summary>

В секрете (Lockbox) и подавать через переменную окружения; в git и истории shell его быть не должно.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил, что managed даёт и чего не даёт, и почему это выбор джуна.
- [ ] Создал SG с доступом 5432 только из подсети приложения.
- [ ] Создал кластер в приватной подсети без публичного IP.
- [ ] Подключился из подсети приложения с `sslmode=verify-full`.
- [ ] Показал, что снаружи база недоступна.
- [ ] Создал отдельного пользователя и выдал права через SQL.
- [ ] Изменил параметр и увидел его в `show`.
- [ ] Нашёл бэкапы и объяснил, как проверяется восстановление.
- [ ] Удалил кластер и проверил, что он исчез из списка.

### Погасить ресурсы

Платные: кластер (vCPU, RAM, диск, бэкапы). Удаление — `yc managed-postgresql cluster delete --name pg-stand`; бэкапы уходят вместе с кластером. Проверка: `yc managed-postgresql cluster list` пуст. Если база нужна для следующих уроков, запишите её стоимость в `costs.md`: она тарифицируется круглосуточно.

**Дальше:** [7.6. Object Storage, Container Registry и секреты](06-storage-registry.md).
