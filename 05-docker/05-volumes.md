# 5.5. Данные: volumes, bind mounts и права

**5 часов · где живут данные и почему `docker rm` их не убивает (или убивает)**

---

## 1. Зачем это

Контейнер одноразовый: удалили — записываемый слой исчез. Значит всё, что должно пережить пересоздание — база, загруженные файлы, сертификаты, — лежит вне контейнера. В Docker для этого два инструмента: **volume** (хранилище под управлением Docker) и **bind mount** (каталог хоста внутри контейнера).

Выбор — не вкусовщина. Volume переносим, его можно бэкапить и монтировать в другой контейнер; bind mount удобен в разработке, но привязывает контейнер к правам хоста. На правах ломается большинство первых попыток: приложение работает от UID 10001, каталог принадлежит root — и падает с `permission denied`.

На собеседовании спрашивают: «где хранить данные БД», «чем volume отличается от bind mount», «почему файлы принадлежат root». И проверяют, умеете ли вы забэкапить том, не роняя прод.

---

## 2. Теоретический базис

### Три способа хранить данные

| | volume | bind mount | tmpfs |
|---|---|---|---|
| где физически | `/var/lib/docker/volumes/<имя>/_data` | любой путь хоста | RAM |
| управляет | Docker | вы | ядро |
| переживает `docker rm` | да (пока не `-v`) | да, это файлы хоста | нет |
| права | как в образе при создании | ровно как на хосте | — |
| применение | БД, состояние сервисов | конфиги, код в dev | кэш, сокеты, `/tmp` |

`-v имя:/путь` — volume, `-v /путь/хоста:/путь` — bind, `--tmpfs /путь` — tmpfs. Явная форма `--mount type=volume,src=имя,dst=/путь` падает с понятной ошибкой, если источника нет; `-v` молча создаёт каталог.

### Что происходит при монтировании

Docker монтирует источник поверх пути в контейнере. Две детали:

1. **Bind mount скрывает содержимое образа** по этому пути: смонтировали пустой каталог в `/app` — приложение исчезло.
2. **Новый именованный том заполняется содержимым образа**, включая владельца. Поэтому том для `/var/lib/postgresql/data` сразу принадлежит `postgres`, и БД стартует.

Анонимный том (`VOLUME` в Dockerfile или `-v /data` без имени) получает случайное имя и остаётся после `docker rm`, если не указать `-v`. Так копятся гигабайты «сирот».

### Права и UID

В контейнере нет «пользователя хоста» — есть числовой UID. Если процесс работает от 10001, а каталог принадлежит root (0), запись запрещена, как бы это ни выглядело в `ls`.

| Ситуация | Владелец файлов | Итог |
|---|---|---|
| named volume, путь есть в образе | как в образе (`postgres`) | работает |
| named volume, пути в образе нет | root:root | `permission denied` |
| bind mount на существующий каталог | владелец хоста | зависит от хоста |
| bind mount на новый путь | Docker создаёт от root | `permission denied` |

По возрастанию правильности: `chown` под нужный UID, `--user $(id -u):$(id -g)`, `chown` в Dockerfile, инициализация тома отдельным контейнером. `chmod 777` — не лечение: открывает данные всем и прячет причину.

### `--read-only` и tmpfs

`--read-only` монтирует корневую ФС только для чтения. Приложение, которое пишет в `/tmp`, `/run` или кэш, падает. Правильный набор:

```bash
docker run --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --tmpfs /run:rw,noexec,nosuid,size=16m nginx:1.27-alpine
```

`noexec` и `nosuid` на tmpfs — не паранойя: если приложение пишет в `/tmp`, исполнять файлы оттуда нельзя. Данные монтируются отдельным томом и остаются на запись.

### Бэкап и восстановление

```bash
docker run --rm -v appdata:/data:ro -v "$PWD":/backup alpine \
  tar czf /backup/appdata-$(date +%F).tar.gz -C /data .
```

Для БД `tar` по работающей базе даёт несогласованный слепок: нужен `pg_dump` или остановка.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker run -v appdata:/data image` | создаёт volume, если нет, и монтирует в `/data` с владельцем из образа |
| `docker run -v /srv/app:/app:ro image` | bind mount каталога хоста, только чтение |
| `docker run --tmpfs /tmp:size=64m image` | tmpfs в RAM, исчезает вместе с контейнером |
| `docker run --read-only image` | корневая ФС read-only; запись только в смонтированные пути |
| `docker volume inspect appdata` | `Mountpoint` — физический путь на хосте |
| `docker volume rm appdata` | удаляет том; занятый контейнером — ошибка |
| `docker volume prune` | удаляет **все** неиспользуемые тома |
| `docker rm -v name` | удаляет контейнер вместе с анонимными томами |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/volumes && cd ~/lab/volumes
```

### Шаг 1. Записываемый слой теряет данные

```bash
docker run -d --name pg-bad -e POSTGRES_PASSWORD=secret postgres:16
sleep 6
docker exec pg-bad psql -U postgres -c "create table t(x int); insert into t values (1);"
docker rm -f pg-bad
docker run -d --name pg-bad2 -e POSTGRES_PASSWORD=secret postgres:16
sleep 6
docker exec pg-bad2 psql -U postgres -c "select * from t;" 2>&1 | head -2
```

**Проверка:** `relation "t" does not exist` — данные остались в удалённом слое.

### Шаг 2. Именованный том сохраняет данные

```bash
docker rm -f pg-bad2 && docker volume create pgdata
docker run -d --name pg -e POSTGRES_PASSWORD=secret -v pgdata:/var/lib/postgresql/data postgres:16
sleep 8
docker exec pg psql -U postgres -c "create table t(x int); insert into t values (1);"
docker rm -f pg
docker run -d --name pg2 -e POSTGRES_PASSWORD=secret -v pgdata:/var/lib/postgresql/data postgres:16
sleep 8
docker exec pg2 psql -U postgres -c "select * from t;"
```

**Проверка:** после пересоздания контейнера `select` возвращает строку.

### Шаг 3. Где это лежит и кто владелец

```bash
MP=$(docker volume inspect -f '{{.Mountpoint}}' pgdata); echo "$MP"
sudo ls -ln "$MP" | head -5
```

**Проверка:** путь `/var/lib/docker/volumes/pgdata/_data`, владелец — числовой UID пользователя `postgres`, а не root.

### Шаг 4. Bind mount перекрывает образ

```bash
mkdir -p html
docker run -d --name web -p 8080:80 -v "$PWD/html:/usr/share/nginx/html:ro" nginx:1.27-alpine
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/
echo "hello from host" | sudo tee html/index.html > /dev/null
curl -s http://127.0.0.1:8080/
```

**Проверка:** сначала `403` (в `html` нет `index.html`, содержимое образа скрыто), после создания файла — `hello from host`.

### Шаг 5. `--read-only` + tmpfs

```bash
docker run -d --name ro --read-only -p 8081:80 nginx:1.27-alpine
sleep 2 && docker logs ro | tail -3
docker rm -f ro
docker run -d --name ro2 --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --tmpfs /var/cache/nginx:rw,noexec,nosuid,size=64m \
  --tmpfs /var/run:rw,noexec,nosuid,size=16m -p 8081:80 nginx:1.27-alpine
sleep 2 && curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8081/
```

**Проверка:** первый контейнер падает и пишет ошибку про запись; второй отдаёт `200`.

### Шаг 6. Бэкап тома и уборка

```bash
docker run --rm -v pgdata:/data:ro -v "$PWD":/backup alpine \
  tar czf /backup/pgdata.tar.gz -C /data .
ls -lh pgdata.tar.gz
docker volume create pgdata-restore
docker run --rm -v pgdata-restore:/data -v "$PWD":/backup alpine \
  tar xzf /backup/pgdata.tar.gz -C /data
docker run --rm -v pgdata-restore:/data alpine ls /data | head -3
docker rm -f pg2 web ro2
docker volume rm pgdata-restore
```

**Проверка:** архив создан и восстановлен в отдельный том; `pgdata` остался, `pgdata-restore` удалён. `docker volume prune` не запускать — снесёт `pgdata`.

---

## 5. Частые ошибки новичков

1. **Данные в записываемом слое.** `docker rm` — база пустая; на проде это потеря данных.
2. **`-v /data` без имени.** Анонимный том с случайным именем остаётся после `docker rm`; диск забивается «сиротами».
3. **Опечатка в пути bind mount.** Docker молча создаст каталог от root на хосте, и приложение пишет «в никуда».
4. **`chmod 777` вместо разбора UID.** Открывает данные всем и прячет причину; через месяц никто не помнит, зачем.
5. **Ожидание, что bind mount «дополнит» образ.** Он его перекрывает: пустой каталог = пустой `/app`.
6. **`docker compose down -v` для «перезапуска».** Флаг `-v` удаляет тома вместе с базой.
7. **`--read-only` без tmpfs.** Приложение падает на записи в `/tmp`, а в логе почти ничего нет.
8. **`docker volume prune` в cron.** Удаляет все неиспользуемые тома, включая ожидающие восстановления.
9. **Бэкап `tar` по работающей БД.** Слепок несогласован; битая база выяснится при восстановлении.
10. **Проверка прав через `ls`.** Имена внутри и снаружи не совпадают, важны числа — `ls -ln`.

---

## 6. Сломай и почини

### Поломка 1: `permission denied` на томе

```bash
docker volume create badvol
docker run --rm -v badvol:/data -u 10001:10001 alpine sh -c 'echo x > /data/x'
```

**Симптом:** `can't create /data/x: Permission denied`.

**Разбор:** `/data` есть в образе `alpine` и принадлежит root, поэтому новый том создан с владельцем root. Процесс работает от 10001 и писать не может.

**Лечение:** выровнять владельца — инициализировать том контейнером от root (`docker run --rm -v badvol:/data alpine chown 10001:10001 /data`), либо запускать с `--user`, совпадающим с владельцем, либо создавать каталог от нужного UID в Dockerfile.
**Проверка:** `docker run --rm -v badvol:/data -u 10001:10001 alpine ls -ln /data` показывает `10001`.

### Поломка 2: приложение «пропало» после монтирования

```bash
mkdir -p empty
docker run -d --name hide -p 8082:80 -v "$PWD/empty:/usr/share/nginx/html" nginx:1.27-alpine
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8082/
```

**Симптом:** `403 Forbidden`, хотя тот же образ без монтирования отдаёт приветствие.

**Разбор:** bind mount перекрыл `/usr/share/nginx/html`. В `empty` нет `index.html`, поэтому nginx запрещает листинг.

**Лечение:** монтировать только нужное (`conf.d`, отдельный файл), либо скопировать файлы в каталог хоста, либо использовать volume с инициализацией из образа.

**Проверка:** `docker exec hide ls /usr/share/nginx/html` пуст; после копирования `index.html` в `empty` — `200`.

---

## 7. Контрольные вопросы

<details><summary>1. Чем volume отличается от bind mount?</summary>

Volume создаёт и хранит Docker в `/var/lib/docker/volumes`, он переносим. Bind mount — каталог хоста, привязанный к его структуре и правам.
</details>

<details><summary>2. Почему данные в записываемом слое — плохая идея?</summary>

Слой удаляется вместе с контейнером. Пересоздание контейнера при обновлении образа означает потерю всех данных.
</details>

<details><summary>3. Каким владельцем создаётся новый том?</summary>

Как в образе по этому пути. Если путь есть и принадлежит `postgres`, том получит `postgres`; если пути нет — root, и non-root приложение получит отказ.
</details>

<details><summary>4. Почему bind mount ломает приложение?</summary>

Он перекрывает содержимое образа по этому пути. Пустой каталог хоста означает пустой каталог в контейнере, даже если в образе были файлы.
</details>

<details><summary>5. Что делает `docker rm -v`?</summary>

Удаляет контейнер вместе с анонимными томами. Именованные остаются — их удаляют явно через `docker volume rm`.
</details>

<details><summary>6. Зачем `--read-only` и что с tmpfs?</summary>

Корневая ФС только для чтения, приложение не подменит свои бинарники. Всё, что нужно писать, монтируется tmpfs, иначе приложение упадёт.
</details>

<details><summary>7. Почему `chmod 777` не решение?</summary>

Открывает данные любому процессу и скрывает несовпадение UID. Правильно — выровнять владельца или запускать от нужного UID.
</details>

<details><summary>8. Чем опасен `docker volume prune`?</summary>

Удаляет все тома, не смонтированные в запущенные контейнеры. Данные остановленной базы исчезнут без подтверждения.
</details>

<details><summary>9. Как забэкапить том?</summary>

Смонтировать том и каталог для архива в контейнер и сделать `tar czf`. Для БД — `pg_dump` или остановка, иначе слепок несогласован.
</details>

<details><summary>10. Почему `ls` врёт про владельца?</summary>

Внутри и снаружи разные `/etc/passwd`: UID 999 может не иметь имени на хосте. Смотреть `ls -ln`.
</details>

---

## 8. Критерий готовности

- [ ] Показал потерю данных в записываемом слое и сохранение в томе.
- [ ] Нашёл `Mountpoint` тома и объяснил, где физически лежат файлы.
- [ ] Воспроизвёл `permission denied` на томе и починил через `chown`/`--user`.
- [ ] Показал, что bind mount перекрывает содержимое образа.
- [ ] Запустил nginx с `--read-only` и tmpfs, получил `200`.
- [ ] Сделал бэкап тома и восстановил его в другой том.
- [ ] Объяснил разницу `docker rm` и `docker rm -v`.
- [ ] Записал случай с правами и как его избежать в Dockerfile.

**Дальше:** [5.6. Сети: bridge, host, none и DNS](06-networks.md).
