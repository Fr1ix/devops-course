# 11.7. Бэкапы и восстановление

**5 часов · бэкап без restore — не бэкап, а надежда**

---

## 1. Зачем это

Источник вдохновения — авария, после которой выяснилось, что дамп снимался без прав, шифровался ключом, которого нет, или восстанавливался в базу с уже существующими таблицами.

Здесь вы строите бэкап-цепочку целиком: снятие, шифрование, контрольная сумма, хранение по правилу 3-2-1, неизменяемая копия и — главное — протокол восстановления с измеренным RTO. На собеседовании: «как проверить бэкап», «что такое immutable backup», «зачем 3-2-1», «как понять, что RTO соблюдается».

---

## 2. Теоретический базис

### Виды копий и стратегии

Полная копия — вся база целиком: просто, но долго и дорого при частом запуске. Инкрементальная — изменения с прошлой копии: быстрее, но восстановление идёт цепочкой. Снимок диска (LVM/ZFS/облачный snapshot) — мгновенно, но привязан к платформе. Логическая (`pg_dump`) — гибко, но восстанавливается медленнее.

Стратегия отвечает на два вопроса: **как часто** (RPO) и **как быстро восстановимся** (RTO). Полный дамп раз в сутки плюс WAL-архив — RPO минуты, RTO десятки минут. Снимок раз в неделю — RPO неделя, и «потом догоним» не поможет.

### Правило 3-2-1 и неизменяемость

3-2-1: **три** копии, на **двух** разных носителях, **одна** вне основной площадки — чтобы пережить и диск, и пожар, и шифровальщика. **Immutable backup** — копия, которую нельзя изменить или удалить до истечения срока: S3 Object Lock в режиме compliance, WORM, `chattr +i` в лабе. Неизменяемость настраивается на стороне хранилища, а не обещанием «мы не удалим».

### Шифрование и ключи

Бэкап шифруется на клиенте (`age`, `gpg`) до отправки в хранилище, и ключ шифрования хранится отдельно от ключа доступа к хранилищу. Ключ лежит в секрет-хранилище (11.1), а не рядом с копиями: иначе защита обнуляется, а потеря ключа равна потере данных, поэтому ключ — такой же объект резервирования.

### Как проверять бэкап

Проверка — это восстановление, а не «файл существует»: сверить размер и `sha256sum`, убедиться, что `pg_restore -l` показывает объекты, развернуть копию в отдельную базу или контейнер, сверить `count(*)` и поднять сервис до ответа `200`. Время от начала restore до прикладного ответа — это RTO.

### RPO, RTO и протокол

**RPO** — сколько данных допустимо потерять; задаётся частотой бэкапа и архивом WAL. **RTO** — сколько времени допустимо восстанавливаться; проверяется секундомером. Протокол восстановления — документ, по которому восстановит человек, не писавший скрипт: где копии и ключи, какие команды, как проверить успех, кому звонить. Мониторинг — возраст последней копии, размер и результат тестового restore: иначе тихая поломка cron видна только в день аварии.

Мониторинг бэкапов — возраст последней копии, её размер и результат тестового restore; алерт «бэкапу больше 26 часов» ловит тихую поломку cron.

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `pg_dump -Fc -d app -f /backup/app.dump` | сжатый логический бэкап |
| `age -r <публичный ключ> -o app.dump.age app.dump` | шифрует копию для получателя |
| `sha256sum app.dump.age > app.dump.age.sha256` | контрольная сумма |
| `pg_restore -l app.dump` / `-d app_restore app.dump` | проверка дампа / восстановление |
| `chattr +i file` / `chattr -i file` | неизменяемость и её снятие (ext4) |
| `aws s3api put-object-retention --retention ...` | Object Lock в S3-совместимом хранилище |
| `find /backup -name '*.age' -mtime +14 -delete` | ротация старых копий |
| `restic backup` / `rclone copy /backup remote:backup` | дедуплицированные копии и выгрузка вне площадки |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/m11/07-backup && cd ~/lab/m11/07-backup
```

### Шаг 1. Стенд и данные

```yaml
# compose.yaml
services:
  postgres:
    image: postgres:16
    environment: {POSTGRES_PASSWORD: fake, POSTGRES_DB: app}
    ports: ["5432:5432"]
    volumes: [pgdata:/var/lib/postgresql/data]
volumes: {pgdata: {}}
```

```bash
docker compose up -d
docker compose exec -T postgres psql -U postgres -d app -c "
CREATE TABLE events (id serial PRIMARY KEY, payload text, created_at timestamptz DEFAULT now());
INSERT INTO events (payload) SELECT 'e' || i FROM generate_series(1,20000) i;"
mkdir -p backup restore
```

**Проверка:** 20 000 строк. Это ваша «прод-база», которую дальше будете терять.

### Шаг 2. Бэкап-скрипт с шифрованием и ротацией

```bash
age-keygen -o backup/age.key 2>/dev/null; PUB=$(grep -o 'age1[0-9a-z]*' backup/age.key)
cat > backup.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
TS=$(date +%F-%H%M); DIR="/backup"; PUB="$1"
docker compose exec -T postgres pg_dump -Fc -d app -f /tmp/app.dump
docker compose cp postgres:/tmp/app.dump "$DIR/app-$TS.dump"
age -r "$PUB" -o "$DIR/app-$TS.dump.age" "$DIR/app-$TS.dump"
sha256sum "$DIR/app-$TS.dump.age" > "$DIR/app-$TS.dump.age.sha256"
rm -f "$DIR/app-$TS.dump"
find "$DIR" -name 'app-*.age' -mtime +14 -delete
echo "ok $TS $(stat -c%s "$DIR/app-$TS.dump.age") bytes"
EOF
chmod +x backup.sh && mkdir -p /backup && ./backup.sh "$PUB"
ls -lh /backup; sha256sum -c /backup/*.sha256
```

**Проверка:** в `/backup` лежит зашифрованный дамп и его сумма, `sha256sum -c` — `OK`, сработали `set -euo pipefail` и ротация.

### Шаг 3. Имитация аварии

```bash
docker compose exec -T postgres psql -U postgres -d app -c "DROP TABLE events;"
docker compose exec -T postgres psql -U postgres -d app -c "\dt"
```

**Проверка:** таблицы нет. Дальше — только бэкап, никаких `undo`.

### Шаг 4. Restore на чистый том с замером RTO

```bash
START=$(date +%s)
age -d -i backup/age.key -o app.dump "$(ls /backup/app-*.age | head -1)"
docker compose cp app.dump postgres:/tmp/app.dump
docker compose exec -T postgres psql -U postgres -d app -c "DROP DATABASE IF EXISTS app_restore;"
docker compose exec -T postgres psql -U postgres -d app -c "CREATE DATABASE app_restore;"
docker compose exec -T postgres sh -c "pg_restore --exit-on-error -d app_restore /tmp/app.dump"
docker compose exec -T postgres psql -U postgres -d app_restore -c "SELECT count(*) FROM events;"
echo "RTO: $(( $(date +%s) - START )) секунд"
```

**Проверка:** 20 000 строк, код `0`, RTO записан. Ключ при расшифровке берётся с хоста, а не из контейнера — и он не лежит рядом с копиями.

### Шаг 5. Неизменяемая копия и протокол

```bash
cp /backup/app-*.age /backup/immutable-age-copy.age
sudo chattr +i /backup/immutable-age-copy.age
rm -f /backup/immutable-age-copy.age; echo "код: $?"     # удалить нельзя
sudo chattr -i /backup/immutable-age-copy.age

LAST=$(find /backup -name 'app-*.age' -printf '%T@\n' | sort -n | tail -1)
AGE_H=$(( ( $(date +%s) - ${LAST%.*} ) / 3600 ))
[ "$AGE_H" -le 26 ] && echo "ok: ${AGE_H}h" || echo "ALERT: ${AGE_H}h"
```

**Проверка:** `rm` вернул ошибку `Operation not permitted` — неизменяемость работает; проверка возраста печатает `ok`. В проде то же делает Object Lock и алерт «бэкапу больше 26 часов». Протокол (`docs/backup-restore.md`) соберите отдельным шагом: где копии и ключи, команды restore, как проверить успех, RPO/RTO с цифрами и когда проводится учебное восстановление.

---

## 5. Частые ошибки новичков

1. **Бэкап без restore.** Проверка «файл есть» не проверяет ничего; нужен восстановленный стенд.
2. **Ключ шифрования рядом с копией.** Взлом хранилища = расшифровка; ключ — в Vault.
3. **Restore поверх прод-базы.** Откат «на месте» теряет всё, что появилось после копии.
4. **`pg_dump` без `-Fc` и без `--exit-on-error` при restore.** Скрипт зелёный, дамп битый.
5. **Одна копия на том же диске.** Потеря диска уносит и данные, и бэкап.
6. **Нет ротации.** Диск кончается, бэкапы тихо перестают сниматься.
7. **Нет алерта на возраст копии.** Поломка cron обнаруживается в день аварии.
8. **RTO не измерен.** «Восстановимся за час» — предположение, а не план.
9. **Неизменяемость «на словах».** Без Object Lock и `chattr +i` копию можно удалить случайно.

---

## 6. Сломай и почини

### Поломка 1: бэкап «успешен», но пуст

**Симптом:** скрипт печатает `ok`, файл весит 1,2 КБ, `pg_restore -l` показывает только заголовок, ошибок в логе нет.

```bash
ls -lh /backup
pg_restore -l /backup/app-*.dump | head -5
docker compose exec -T postgres pg_dump -U postgres -d app -Fc -f /tmp/t.dump; echo "код: $?"
```

**Разбор:** `pg_dump` запускался не тем пользователем, с `--schema-only` или в пустую базу после `drop`. Ошибка не прервала скрипт, потому что `set -euo pipefail` отсутствовал, а размер никто не проверял.

**Лечение:** проверять размер и наличие объектов, а не код возврата:

```bash
SIZE=$(stat -c%s "$DIR/app-$TS.dump.age")
[ "$SIZE" -gt 10240 ] || { echo "ALERT: дамп подозрительно мал"; exit 1; }
pg_restore -l "$DIR/app-$TS.dump" | grep -q "TABLE DATA" || { echo "ALERT: нет данных"; exit 1; }
```

**Проверка:** на маленьком дампе скрипт падает с понятным сообщением, на нормальном — проходит. Алерт из шага 5 тоже ловит пустой файл по размеру.

### Поломка 2: restore падает с «relation already exists»

**Симптом:** `pg_restore: error: could not execute query: ERROR: relation "events" already exists`, часть таблиц не восстановлена, данные неполные.

```bash
docker compose exec -T postgres psql -U postgres -d app_restore -c "\dt"
docker compose exec -T postgres sh -c "pg_restore -d app_restore /tmp/app.dump" 2>&1 | head -5
```

**Разбор:** восстановление идёт в базу, где объекты уже есть: предыдущий restore, миграции или «прод с остатками». Без `--clean`/`--exit-on-error` `pg_restore` идёт дальше и возвращает успех.

**Лечение:** всегда восстанавливать в пустую базу и с `--exit-on-error`:

```bash
docker compose exec -T postgres psql -U postgres -d app -c "DROP DATABASE IF EXISTS app_restore;"
docker compose exec -T postgres psql -U postgres -d app -c "CREATE DATABASE app_restore;"
docker compose exec -T postgres sh -c "pg_restore --exit-on-error -d app_restore /tmp/app.dump"; echo "код: $?"
docker compose exec -T postgres psql -U postgres -d app_restore -c "SELECT count(*) FROM events;"
```

**Проверка:** код `0`, число строк совпадает, в логе нет `already exists`. В протоколе зафиксируйте: restore всегда в новую базу, прод не трогаем.

---

## 7. Контрольные вопросы

<details><summary>1. Почему бэкап без restore — не бэкап?</summary>

Потому что проверено только создание файла, а не восстановление. Ошибки прав, ключей и формата обнаруживаются только на restore.
</details>

<details><summary>2. Что означает правило 3-2-1?</summary>

Три копии, два разных носителя, одна копия вне основной площадки — чтобы пережить потерю диска, площадки и аккаунта.
</details>

<details><summary>3. Что такое immutable backup?</summary>

Копия, которую нельзя изменить или удалить до истечения срока: Object Lock, WORM, `chattr +i`. Защита от ransomware и случайного удаления.
</details>

<details><summary>4. Где должен лежать ключ шифрования бэкапа?</summary>

В секрет-хранилище, отдельно от копий. Ключ рядом с бэкапом обнуляет шифрование; потеря ключа равна потере данных.
</details>

<details><summary>5. Чем RPO отличается от RTO?</summary>

RPO — сколько данных допустимо потерять (частота копий и WAL), RTO — сколько времени допустимо восстанавливаться.
</details>

<details><summary>6. Как измерить RTO?</summary>

Секундомером от начала restore до успешного прикладного запроса к восстановленному стенду.
</details>

<details><summary>7. Зачем проверять размер и контрольную сумму?</summary>

Обрезанная или пустая копия выглядит как успешная; сумма и размер ловят это до аварии.
</details>

<details><summary>8. Почему нельзя восстанавливать поверх прода?</summary>

Это уничтожит данные, появившиеся после снятия копии. Restore — в новую базу.
</details>

<details><summary>9. Что мониторить у бэкапов?</summary>

Возраст последней копии, размер, результат тестового restore, место в хранилище и срок жизни immutable-копий.
</details>

<details><summary>10. Что должно быть в протоколе восстановления?</summary>

Где копии и ключи, команды restore, как проверить успех, RPO/RTO с цифрами, кто отвечает и когда проводится учебное восстановление.
</details>

---

## 8. Критерий готовности

- [ ] Объясняю, почему «файл есть» не является проверкой бэкапа.
- [ ] Бэкап-скрипт шифрует копию, считает сумму, ротирует старые файлы и падает при ошибке.
- [ ] Восстановил базу на чистый том после `DROP TABLE`, сверил число строк.
- [ ] Измерил RTO секундомером и записал цифру.
- [ ] Сделал неизменяемую копию и показал, что её нельзя удалить.
- [ ] Настроил проверку возраста бэкапа и увидел её срабатывание.
- [ ] Ключ шифрования лежит отдельно от копий.
- [ ] Написал `backup-restore.md` с протоколом и RPO/RTO и проверил его на себе через неделю.

**Дальше:** [11.8. cert-manager](08-cert-manager.md) — сертификаты, которые продлеваются сами и алертят заранее.
