# 11.5. PostgreSQL: SQL, роли и соединения

**6 часов · читать план запроса, не выдавать лишних прав и понимать, куда деваются connections**

---

## 1. Зачем это

Приложение работает, пока база отвечает. Первые две недели на любой работе с PostgreSQL джун получает одно из трёх: «сайт тормозит, посмотри запросы», «кончились соединения, подними `max_connections`» и «дай этому сервису доступ к базе». Во всех трёх случаях неправильный ответ дорог: `max_connections=500` съедает память, `GRANT ALL` превращает отчётный скрипт в инструмент удаления данных, а индекс «на всякий случай» замедляет запись.

Здесь вы учитесь читать `EXPLAIN`, выдавать минимальные права и объяснять, почему пул соединений — обязательная часть схемы, а не оптимизация. На собеседовании: «чем LEFT JOIN отличается от INNER», «почему индекс не используется», «что такое PgBouncer и какой у него режим», «что будет при `UPDATE` без `WHERE`».

---

## 2. Теоретический базис

### SQL и EXPLAIN

`SELECT` с `WHERE`/`ORDER BY`/`LIMIT`, `JOIN` (INNER — только совпадения, LEFT — все строки левой таблицы), `GROUP BY` с агрегатами и `HAVING` (фильтр после группировки, в отличие от `WHERE`). `EXPLAIN` показывает план, `EXPLAIN (ANALYZE, BUFFERS)` — план с фактами.

| Узел | Смысл |
|---|---|
| `Seq Scan` | чтение всей таблицы; нормально для маленькой, плохо для большой |
| `Index Scan` / `Index Only Scan` | доступ по индексу; второй не читает таблицу |
| `cost=... rows=...` | оценка; расхождение с фактом — повод для `ANALYZE` |
| `actual time=... rows=... loops=...` | реальное время, строки, число повторов |

`Seq Scan` на ста строках — это быстро и правильно: план читают вместе с размером таблицы, а не по названию узла.

### Индексы и когда они вредят

B-tree — по умолчанию. Композитный индекс работает по префиксу: `(a, b)` помогает `WHERE a=?` и `WHERE a=? AND b=?`, но не `WHERE b=?`. Частичный (`WHERE status='new'`) меньше, `INCLUDE` покрывает запрос без чтения таблицы. Вред: каждый индекс замедляет `INSERT`/`UPDATE`/`DELETE`; по колонке с двумя значениями планировщик его проигнорирует; дубли — чистые накладные расходы.

### Роли и права

`CREATE ROLE app_ro LOGIN PASSWORD '...'`, `GRANT CONNECT ON DATABASE`, `GRANT USAGE ON SCHEMA`, `GRANT SELECT ON ALL TABLES`, `ALTER DEFAULT PRIVILEGES` для будущих таблиц. Запись — отдельная роль `app_rw`. `GRANT ALL` не выдавайте: `DELETE` и `TRUNCATE` приложению обычно не нужны.

### Соединения и пул

Каждое соединение — процесс с собственной памятью (`work_mem` и не только). `max_connections=100` при `work_mem=4MB` — до 400 МБ только под сортировки. Когда соединений больше лимита, клиент получает `FATAL: sorry, too many clients already`. Лечится не лимитом, а пулом: **PgBouncer** держит N соединений к базе и M клиентских. Режимы: `session`, `transaction` (максимум переиспользования), `statement`. В `transaction` нельзя полагаться на `SET`, advisory locks и сессионные prepared statements.

### Транзакции и блокировки

`BEGIN ... COMMIT/ROLLBACK`, уровни `READ COMMITTED` (по умолчанию) и `REPEATABLE READ`. `UPDATE` берёт блокировку строки до конца транзакции, `SELECT FOR UPDATE` — явно. Две транзакции, меняющие строки в разном порядке, дают `deadlock detected`: PostgreSQL убивает одну. Правила — короткие транзакции, единый порядок блокировок, `SKIP LOCKED` для очередей.

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `psql -h 127.0.0.1 -U app -d app` | подключение к базе |
| `EXPLAIN (ANALYZE, BUFFERS) SELECT ...` | план с фактами и буферами |
| `CREATE INDEX ON orders (customer_id, created_at)` | композитный индекс |
| `CREATE ROLE app_ro LOGIN PASSWORD 'fake'` | роль только для чтения |
| `GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_ro` | выдать чтение |
| `ALTER DEFAULT PRIVILEGES ... GRANT SELECT ON TABLES TO app_ro` | права на будущие таблицы |
| `SELECT * FROM pg_stat_activity WHERE state <> 'idle'` | кто сейчас работает |
| `SELECT * FROM orders WHERE id=1 FOR UPDATE` | блокировка строки |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/m11/05-pg && cd ~/lab/m11/05-pg
```

### Шаг 1. База с данными

```yaml
# compose.yaml
services:
  postgres:
    image: postgres:16
    environment: {POSTGRES_PASSWORD: fake, POSTGRES_DB: app}
    command: ["postgres", "-c", "max_connections=20", "-c", "log_min_duration_statement=200"]
    ports: ["5432:5432"]
    volumes: [pgdata:/var/lib/postgresql/data]
volumes: {pgdata: {}}
```

```bash
docker compose up -d
docker compose exec -T postgres psql -U postgres -d app -c "
CREATE TABLE customers (id serial PRIMARY KEY, name text NOT NULL);
CREATE TABLE orders (id serial PRIMARY KEY, customer_id int REFERENCES customers(id),
  total numeric(10,2), status text, created_at timestamptz DEFAULT now());
INSERT INTO customers (name) SELECT 'customer-' || i FROM generate_series(1,1000) i;
INSERT INTO orders (customer_id, total, status)
SELECT (random()*999+1)::int, (random()*500)::numeric(10,2),
  (ARRAY['new','paid','cancelled'])[1+(random()*2)::int] FROM generate_series(1,100000);"
```

**Проверка:** 1000 клиентов и 100 000 заказов. Дальше — `docker compose exec -T postgres psql -U postgres -d app`.

### Шаг 2. EXPLAIN и индексы

```bash
Q="EXPLAIN (ANALYZE, BUFFERS) SELECT c.name, count(*), sum(o.total) FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.created_at >= now() - interval '30 days' GROUP BY c.name ORDER BY 3 DESC LIMIT 10;"
psql -c "$Q"
psql -c "CREATE INDEX orders_customer_created ON orders (customer_id, created_at); ANALYZE orders;"
psql -c "$Q"
psql -c "CREATE INDEX orders_status ON orders (status);"
psql -c "EXPLAIN ANALYZE SELECT count(*) FROM orders WHERE status='paid';"
psql -c "DROP INDEX orders_status;"
```

**Проверка:** до индекса — `Seq Scan` по 100 000 строк, после — `Index Scan` и меньшее время; запрос по `status` план по-прежнему читает таблицу, хотя индекс есть. Запишите оба времени: это ваша первая измеримая оптимизация.

### Шаг 3. Роли и права

```bash
psql -c "CREATE ROLE app_ro LOGIN PASSWORD 'fake-ro';
GRANT CONNECT ON DATABASE app TO app_ro;
GRANT USAGE ON SCHEMA public TO app_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO app_ro;"
psql -c "CREATE ROLE app_rw LOGIN PASSWORD 'fake-rw'; GRANT app_ro TO app_rw;
GRANT INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO app_rw;"
PGPASSWORD=fake-ro psql -h 127.0.0.1 -U app_ro -d app -c "SELECT count(*) FROM orders;"
PGPASSWORD=fake-ro psql -h 127.0.0.1 -U app_ro -d app -c "DELETE FROM orders WHERE id=1;"
```

**Проверка:** чтение работает, `DELETE` возвращает `permission denied for table orders`. Роль `app_ro` не может писать — это разделение прав, а не «доверяем сервису».

### Шаг 4. «Кончились connections»

```bash
for i in $(seq 1 25); do
  PGPASSWORD=fake psql -h 127.0.0.1 -U postgres -d app -c "SELECT pg_sleep(30)" 2>&1 | tail -1 &
done; wait
psql -c "SELECT state, count(*) FROM pg_stat_activity GROUP BY state;"
psql -c "SELECT pid, usename, state, wait_event_type, left(query,40) FROM pg_stat_activity WHERE state <> 'idle' LIMIT 5;"
```

**Проверка:** часть сессий падает с `FATAL: sorry, too many clients already` (`max_connections=20`). В `pg_stat_activity` видно, кто занял соединения и в каком они состоянии.

### Шаг 5. PgBouncer в режиме transaction

```yaml
# добавляем в compose.yaml
  pgbouncer:
    image: edoburu/pgbouncer:latest
    environment:
      DB_USER: postgres
      DB_PASSWORD: fake
      DB_HOST: postgres
      DB_NAME: app
      POOL_MODE: transaction
      MAX_CLIENT_CONN: 200
      DEFAULT_POOL_SIZE: 5
    ports: ["6432:5432"]
    depends_on: [postgres]
```

```bash
docker compose up -d pgbouncer
for i in $(seq 1 100); do
  PGPASSWORD=fake psql -h 127.0.0.1 -p 6432 -U postgres -d app -c "SELECT 1" >/dev/null 2>&1 &
done; wait
psql -c "SELECT count(*) FROM pg_stat_activity WHERE application_name='pgbouncer';"
```

**Проверка:** 100 клиентов прошли через 5 соединений к базе, ошибок `too many clients` нет. Плата — ограничения режима: `SET` и `LISTEN` работают иначе, чем в `session`. Отдельно воспроизведите deadlock: две транзакции меняют `id=1` и `id=2` в разном порядке, одна получает `deadlock detected`; с `ORDER BY id` ошибки нет, а для очередей есть `FOR UPDATE SKIP LOCKED`.

---

## 5. Частые ошибки новичков

1. **`SELECT *` в приложении.** Тянет лишние колонки и ломается при изменении схемы.
2. **`UPDATE`/`DELETE` без `WHERE`.** Сначала `SELECT` с тем же условием, потом изменение.
3. **`EXPLAIN` без `ANALYZE`.** Оценки без фактов; решение принимается по названию узла.
4. **Индекс на каждую колонку.** Замедляет запись, раздувает базу, планировщик его игнорирует.
5. **`GRANT ALL` «чтобы работало».** Приложение получает право удалять данные.
6. **Забыли `ALTER DEFAULT PRIVILEGES`.** Новая таблица — и у роли чтения нет доступа.
7. **`max_connections=500` как лечение.** Память и борьба за блокировки растут, ошибка возвращается.
9. **Долгая транзакция в миграции.** Держит блокировки, мешает `vacuum`, роняет приложение по таймаутам.
10. **Разный порядок блокировок.** Даёт `deadlock detected` под нагрузкой, а не «иногда глючит».

---

## 6. Сломай и почини

### Поломка 1: «too many clients already»

**Симптом:** приложение периодически отдаёт `500`, в логах `FATAL: sorry, too many clients already`; `psql` тоже не подключается.

```bash
psql -c "SHOW max_connections;"
psql -c "SELECT count(*), state FROM pg_stat_activity GROUP BY state;"
psql -c "SELECT usename, client_addr, state, query_start FROM pg_stat_activity ORDER BY query_start LIMIT 5;"
```

**Разбор:** пула нет, каждый воркер открывает соединение и держит его. Часть — `idle in transaction`: транзакция открыта, запрос не идёт, блокировки держатся.

**Лечение:** PgBouncer в `transaction` перед базой плюс таймаут простоя:

```bash
psql -c "ALTER SYSTEM SET idle_in_transaction_session_timeout='30s'; SELECT pg_reload_conf();"
```

**Проверка:** 100 клиентов через `6432` работают, `pg_stat_activity` к базе показывает ≤ 5 соединений. В журнал — сколько соединений держало приложение до и после.

### Поломка 2: deadlock на двух `UPDATE`

**Симптом:** `ERROR: deadlock detected` в приложении; PostgreSQL убивает одну из транзакций.

```bash
psql -c "BEGIN; UPDATE orders SET status='paid' WHERE id=1; UPDATE orders SET status='paid' WHERE id=2; COMMIT;"
psql -c "BEGIN; UPDATE orders SET status='paid' WHERE id=2; UPDATE orders SET status='paid' WHERE id=1; COMMIT;"
```

**Разбор:** транзакции берут блокировки строк в разном порядке. PostgreSQL обнаруживает цикл и снимает одну транзакцию — это не баг, а защита.

**Лечение:** единый порядок блокировок (сортировать id), короткие транзакции, `SKIP LOCKED` для очередей.

```bash
psql -c "BEGIN; SELECT id FROM orders WHERE status='new' ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 10; COMMIT;"
```

**Проверка:** параллельные воркеры не конфликтуют, `deadlock` в логах нет, очередь не выдаёт одну строку дважды.

---

## 7. Контрольные вопросы

<details><summary>1. Чем INNER JOIN отличается от LEFT JOIN?</summary>

INNER возвращает только совпавшие строки, LEFT — все строки левой таблицы с NULL там, где совпадения нет.
</details>

<details><summary>2. Чем WHERE отличается от HAVING?</summary>

WHERE фильтрует строки до группировки, HAVING — результат агрегатов после `GROUP BY`.
</details>

<details><summary>3. Что показывает `EXPLAIN ANALYZE`?</summary>

Реальный план с временем, числом строк и буферами; `EXPLAIN` без `ANALYZE` — только оценку.
</details>

<details><summary>4. Почему планировщик не использует индекс?</summary>

Таблица мала, условие не селективно, индекс не покрывает запрос или устарела статистика.
</details>

<details><summary>5. Когда индекс вредит?</summary>

Когда запись частая, а выигрыш при чтении нулевой: каждый `INSERT` обслуживает индекс, место занято.
</details>

<details><summary>6. Зачем роль только на чтение?</summary>

Чтобы отчётный сервис не мог удалить данные: `GRANT SELECT` вместо `GRANT ALL`.
</details>

<details><summary>7. Почему кончились connections?</summary>

Каждое соединение — процесс с памятью, а пула нет: число воркеров умножается на соединения, плюс `idle in transaction`.
</details>

<details><summary>8. Что даёт PgBouncer в режиме transaction?</summary>

Клиент занимает соединение только на время транзакции, поэтому сотни клиентов проходят через единицы соединений.
</details>

<details><summary>9. Почему `max_connections=500` — плохое лечение?</summary>

Растут память и борьба за блокировки: проблема откладывается, а не решается. Ответ — пул.
</details>

<details><summary>10. Как избежать deadlock?</summary>

Брать блокировки в одном порядке, держать транзакции короткими, использовать `SKIP LOCKED` и повторять транзакцию при ошибке.
</details>

---

## 8. Критерий готовности

- [ ] Написал запрос с `JOIN`, `GROUP BY` и `HAVING` на своих данных.
- [ ] Прочитал `EXPLAIN (ANALYZE, BUFFERS)` до и после индекса, записал цифры.
- [ ] Показал индекс, который планировщик игнорирует, и объяснил почему.
- [ ] Создал `app_ro` и `app_rw`; `app_ro` не может писать.
- [ ] Воспроизвёл `too many clients already` на 25 сессиях.
- [ ] Поднял PgBouncer и провёл 100 клиентов через 5 соединений.
- [ ] Воспроизвёл `deadlock detected`, вылечил порядком блокировок.
- [ ] Нашёл в `pg_stat_activity` сессию `idle in transaction`.

**Дальше:** [11.6. PostgreSQL: эксплуатация](06-postgres-ops.md) — бэкапы, WAL, vacuum и метрики.
