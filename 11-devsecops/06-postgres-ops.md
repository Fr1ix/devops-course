# 11.6. PostgreSQL: эксплуатация

**5 часов · бэкап, который не проверяли, WAL, который не хранили, и таблица, которую не вакуумировали**

---

## 1. Зачем это

База — единственный компонент, который нельзя «передеплоить»: приложение упало — подняли новый под, база потеряла данные — потеряли данные. Поэтому эксплуатация PostgreSQL состоит из трёх привычек: бэкап с проверкой, регулярное обслуживание и метрики, по которым видно приближение проблемы.

Здесь вы делаете `pg_dump` и `pg_basebackup`, разбираете WAL и PITR, смотрите, что autovacuum делает (и чего не делает), и учитесь отвечать на вопросы «какой у нас RPO» и «сколько займёт восстановление».

---

## 2. Теоретический базис

### Два вида бэкапа

`pg_dump` копирует логическое содержимое (SQL/COPY): меньше по размеру, восстанавливается в любую версию, но PITR с ним невозможен. `pg_basebackup` копирует файлы кластера: полное восстановление и реплика, только та же мажорная версия, зато с WAL даёт PITR. `pg_dump -Fc` — сжатый формат для `pg_restore` с параллельностью (`-j`).

### WAL и PITR

WAL — журнал предзаписи: изменение сначала попадает туда, потом в файлы данных. При `archive_mode=on` и рабочем `archive_command` закрытые сегменты уезжают в архив, и восстановление становится «базовая копия + проигрывание WAL до нужного момента». Настраивается через `restore_command`, `recovery_target_time` и файл `recovery.signal`: можно откатить базу на минуту до ошибочного `DROP TABLE`. RPO при таком подходе — секунды, а не сутки.

Репликация (обзор): физическая streaming-реплика получает тот же WAL и остаётся точной копией; логическая передаёт изменения таблиц и допускает разные версии. Слоты (`pg_replication_slots`) не дают удалить нужный WAL, но если реплика отстала — WAL копится и занимает диск.

### Обслуживание: vacuum и autovacuum

`UPDATE`/`DELETE` не удаляют строки, а помечают их мёртвыми. `VACUUM` освобождает место для повторного использования, `VACUUM FULL` переписывает таблицу под блокировкой, `ANALYZE` обновляет статистику. Autovacuum делает это сам, но отстаёт при массовых изменениях, долгих транзакциях и маленьком `autovacuum_naptime`. Мёртвые строки видны в `pg_stat_user_tables.n_dead_tup`, а рост таблицы без роста данных — это bloat. Лечение: пороги для больших таблиц, отсутствие долгих транзакций, при необходимости `pg_repack`.

### Метрики, которые смотрят первыми

`pg_stat_activity` — активные сессии и ожидания (`idle in transaction`, `Lock`); `pg_stat_statements` — топ запросов по времени; `pg_stat_database` — кэш-хит `blks_hit/(blks_hit+blks_read)`, ниже 0.95 на OLTP уже тревожно; `pg_stat_user_tables` — мёртвые строки; `pg_stat_replication` — `replay_lag`; плюс свободное место под WAL.

### RPO и RTO

**RPO** — сколько данных допустимо потерять (частота бэкапа плюс архив WAL), **RTO** — за сколько обязаны восстановиться. Это проверяемые числа, а не пожелания: RTO — измеренное время restore, RPO — интервал, который вы реально можете проиграть из WAL.

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `pg_dump -Fc -d app -f app.dump` | логический бэкап в сжатом формате |
| `pg_restore -l app.dump` / `-d app_restore app.dump` | список объектов / восстановление |
| `pg_basebackup -D /backup/base -Ft -z -Xs -P` | физическая копия кластера |
| `SHOW archive_mode;` / `SELECT * FROM pg_stat_archiver;` | архив WAL и его состояние |
| `VACUUM (VERBOSE, ANALYZE) orders;` | обслуживание и статистика |
| `SELECT n_dead_tup, last_autovacuum FROM pg_stat_user_tables;` | мёртвые строки |
| `SELECT * FROM pg_stat_replication;` | отставание реплик |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/m11/06-ops && cd ~/lab/m11/06-ops
```

### Шаг 1. Кластер с архивом WAL

```yaml
# compose.yaml
services:
  postgres:
    image: postgres:16
    environment: {POSTGRES_PASSWORD: fake, POSTGRES_DB: app}
    command:
      - postgres
      - -c
      - wal_level=replica
      - -c
      - archive_mode=on
      - -c
      - archive_command=test ! -f /archive/%f && cp %p /archive/%f
      - -c
      - max_wal_senders=3
    ports: ["5432:5432"]
    volumes: [pgdata:/var/lib/postgresql/data, ./archive:/archive]
volumes: {pgdata: {}}
```

```bash
mkdir -p archive && chmod 777 archive && docker compose up -d
PSQL="docker compose exec -T postgres psql -U postgres -d app"
$PSQL -c "SHOW archive_mode; SHOW archive_command;"
$PSQL -c "CREATE TABLE events (id serial PRIMARY KEY, payload text, created_at timestamptz DEFAULT now());
INSERT INTO events (payload) SELECT 'e' || i FROM generate_series(1,50000) i;"
$PSQL -c "SELECT pg_switch_wal();"
ls archive | head -3
```

**Проверка:** `archive_mode` = `on`, в каталоге `archive` появился сегмент WAL. Это и есть «архив, из которого потом можно дотянуть базу до нужной секунды».

### Шаг 2. `pg_dump` и restore в другую базу

```bash
docker compose exec -T postgres sh -c "pg_dump -Fc -d app -f /tmp/app.dump && ls -lh /tmp/app.dump"
docker compose exec -T postgres sh -c "pg_restore -l /tmp/app.dump | head -12"
$PSQL -c "CREATE DATABASE app_restore;"
docker compose exec -T postgres sh -c "pg_restore -d app_restore /tmp/app.dump"
$PSQL -c "SELECT count(*) FROM app_restore.events;"   # или psql -d app_restore
PSQL2="docker compose exec -T postgres psql -U postgres -d app_restore"
$PSQL2 -c "SELECT count(*) FROM events;"
```

**Проверка:** число строк совпадает с исходным (50 000). Если `pg_restore` ругается на отсутствующие роли — это норма для дампа из другого кластера, лечится `pg_dumpall --roles-only`.

### Шаг 3. `pg_basebackup` и PITR

```bash
mkdir -p backup/base restore
docker compose exec -T postgres pg_basebackup -U postgres -D /backup/base -Ft -z -Xs -P
ls -lh backup/base
$PSQL -c "DROP TABLE events;"    # «авария», которую будем отменять

tar -xzf backup/base/base.tar.gz -C restore
cat > restore/postgresql.auto.conf <<EOF
restore_command = 'cp /archive/%f %p'
recovery_target_time = '$(date -d '-2 min' '+%Y-%m-%d %H:%M:%S+00')'
recovery_target_action = 'promote'
EOF
touch restore/recovery.signal && sudo chown -R 999:999 restore
docker run -d --name pg-pitr -e POSTGRES_PASSWORD=fake -p 5433:5432 \
  -v "$PWD/restore:/var/lib/postgresql/data" -v "$PWD/archive:/archive" postgres:16
sleep 10
PGPASSWORD=fake psql -h 127.0.0.1 -p 5433 -U postgres -d app -c "\dt"
```

**Проверка:** таблица `events` существует, потому что восстановление остановилось до `DROP`. Это PITR: база «отмотана» на две минуты назад.

### Шаг 4. Vacuum и bloat

```bash
$PSQL -c "UPDATE events SET payload = payload || 'x';"
$PSQL -c "SELECT relname, n_live_tup, n_dead_tup, last_autovacuum FROM pg_stat_user_tables WHERE relname='events';"
$PSQL -c "VACUUM (VERBOSE, ANALYZE) events;"
$PSQL -c "SELECT n_live_tup, n_dead_tup FROM pg_stat_user_tables WHERE relname='events';"
```

**Проверка:** до `VACUUM` мёртвых строк десятки тысяч, после — почти ноль. Размер файла на диске при этом не уменьшается: место переиспользуется, а не возвращается ОС.

### Шаг 5. Мониторинг и RPO/RTO

```bash
$PSQL -c "SELECT query, calls, round(total_exec_time::numeric,1) AS ms FROM pg_stat_statements ORDER BY ms DESC LIMIT 5;"
$PSQL -c "SELECT round(100.0*blks_hit/NULLIF(blks_hit+blks_read,0),2) AS cache_hit FROM pg_stat_database WHERE datname='app';"
$PSQL -c "SELECT * FROM pg_stat_archiver;"
time docker compose exec -T postgres sh -c "pg_restore -d app_restore /tmp/app.dump"
```

**Проверка:** топ запросов и кэш-хит заполнены; `pg_stat_archiver.failed_count` = 0. Время `pg_restore` — ваш первый замер RTO для логического бэкапа; запишите его вместе с датой и размером базы.

---

## 5. Частые ошибки новичков

1. **Бэкап без restore.** Файл есть, а восстанавливать не пробовали — в 11.7 это станет отдельным протоколом.
2. **`pg_dump` без `-Fc` и без проверки размера.** Пустой дамп выглядит как успешный скрипт.
3. **`archive_command` с ошибкой и `failed_count` в `pg_stat_archiver`.** WAL не копируется, PITR невозможен, а вы уверены в обратном.
4. **Хранить WAL на том же диске, что и данные.** При потере диска теряется всё сразу.
5. **`VACUUM FULL` в рабочие часы.** Блокирует таблицу; для больших таблиц — `pg_repack` или ночное окно.
6. **Долгая транзакция.** Мешает vacuum, держит блокировки, провоцирует bloat.
7. **`autovacuum` выключен «для производительности».** Через месяц база распухает и начинает тормозить.
8. **Считать RPO «примерно сутки».** RPO — частота бэкапа плюс архив WAL; если он не измерен, его нет.
---

## 6. Сломай и почини

### Поломка 1: бэкап «есть», а restore падает

**Симптом:** `pg_restore` завершается с `errors ignored on restore: 12`, таблицы частично есть, часть данных отсутствует; скрипт бэкапа при этом зелёный.

```bash
docker compose exec -T postgres sh -c "pg_restore -l /tmp/app.dump | head"
docker compose exec -T postgres sh -c "pg_restore -d app_restore /tmp/app.dump" 2>&1 | tail -20
$PSQL -c "SELECT count(*) FROM app_restore.events;"
```

**Разбор:** дамп снят с `--schema-only`, в приёмнике уже есть объекты (`relation already exists`) или нет ролей для грантов. `pg_restore` по умолчанию продолжает после ошибок и возвращает успех.

**Лечение:** восстанавливать в пустую базу и с `--exit-on-error`:

```bash
$PSQL -c "DROP DATABASE IF EXISTS app_restore; CREATE DATABASE app_restore;"
docker compose exec -T postgres sh -c "pg_restore --exit-on-error -d app_restore /tmp/app.dump"; echo "код: $?"
```

**Проверка:** код `0` и совпадение числа строк. В бэкап-скрипт добавьте проверку `pg_restore --exit-on-error` в тестовую базу — иначе инцидент обнаружится в момент аварии.

### Поломка 2: WAL не архивируется, PITR невозможен

**Симптом:** после настройки `archive_mode` в `archive` пусто, `pg_stat_archiver.failed_count` растёт; PITR не стартует: `could not find file`.

```bash
$PSQL -c "SELECT archived_count, failed_count, last_failed_wal FROM pg_stat_archiver;"
$PSQL -c "SHOW archive_command;"
docker compose logs postgres | grep -i archive | tail -3
ls -ld archive
```

**Разбор:** `archive_command` возвращает ненулевой код: нет прав на каталог, каталог не существует внутри контейнера или `%f`/`%p` перепутаны. PostgreSQL будет держать WAL, пока команда не сработает, и в итоге диск кончится.

**Лечение:** починить команду, проверить права и заставить сервер повторить:

```bash
chmod 777 archive
$PSQL -c "SELECT pg_switch_wal();"
sleep 5
$PSQL -c "SELECT archived_count, failed_count FROM pg_stat_archiver;"
ls archive | wc -l
```

**Проверка:** `failed_count` перестал расти, новые сегменты появляются. В проде `archive_command` должен ретраить и писать WAL в отдельное хранилище, а не в соседний каталог.

---

## 7. Контрольные вопросы

<details><summary>1. Чем `pg_dump` отличается от `pg_basebackup`?</summary>

`pg_dump` копирует логическое содержимое (SQL/COPY) и восстанавливается в любую версию; `pg_basebackup` копирует файлы кластера и нужен для PITR и реплики.
</details>

<details><summary>2. Что такое PITR?</summary>

Восстановление на момент времени: базовая копия плюс проигрывание WAL до `recovery_target_time` или LSN.
</details>

<details><summary>3. Зачем `archive_mode` и `archive_command`?</summary>

Чтобы закрытые сегменты WAL уезжали в архив. Без них PITR невозможен, а RPO измеряется сутками.
</details>

<details><summary>4. Что показывает `pg_stat_archiver.failed_count`?</summary>

Сколько раз архивирование WAL не удалось. Растущий счётчик означает, что PITR-цепочка рвётся.
</details>

<details><summary>5. Зачем `vacuum`?</summary>

Освободить место от мёртвых строк для повторного использования и обновить статистику (`ANALYZE`), чтобы планировщик строил адекватный план.
</details>

<details><summary>6. Что такое bloat?</summary>

Раздувание таблиц и индексов мёртвыми строками: файл растёт, полезных данных не прибавляется.
</details>

<details><summary>7. Чем `VACUUM FULL` опасен?</summary>

Переписывает таблицу под эксклюзивной блокировкой: на большой таблице это простой и удвоенное место на диске.
</details>

<details><summary>8. Какие метрики смотреть первыми?</summary>

`pg_stat_activity` (сессии и ожидания), `pg_stat_statements` (топ запросов), кэш-хит, мёртвые строки, отставание реплик и свободное место.
</details>

<details><summary>9. Как измерить RTO?</summary>

Взять бэкап, восстановить на чистом инстансе и замерить время до готовности приложения, а не только до `pg_restore`.
</details>

<details><summary>10. Почему реплика — не бэкап?</summary>

Реплика повторяет изменения: `DROP TABLE` уедет на неё через секунды. Бэкап — отдельная копия на момент времени.
</details>

---

## 8. Критерий готовности

- [ ] Кластер с `archive_mode=on`, в архиве есть WAL, `failed_count` = 0.
- [ ] `pg_dump -Fc` и `pg_restore` в отдельную базу с совпадением числа строк.
- [ ] `pg_basebackup` снят, PITR восстановил базу до `DROP TABLE`.
- [ ] Воспроизвёл рост `n_dead_tup` и вылечил `VACUUM (VERBOSE, ANALYZE)`.
- [ ] Снял кэш-хит и топ запросов через `pg_stat_statements`.
- [ ] Замерил время restore и записал его как первый RTO.
- [ ] Объяснил разницу RPO и RTO на своих цифрах и записал их в журнал.
- [ ] Объяснил, зачем смотреть `pg_stat_archiver` каждый день.

**Дальше:** [11.7. Бэкапы и восстановление](07-backup-restore.md) — протокол проверки, 3-2-1, immutable-копии.
