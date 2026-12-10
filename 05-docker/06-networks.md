# 5.6. Сети: bridge, host, none и DNS

**5 часов · почему контейнеры не видят друг друга и как это чинится одной сетью**

---

## 1. Зачем это

Самый частый вопрос после первого compose-файла: «приложение не подключается к базе». Внутри контейнера `localhost` — это сам контейнер, а не хост и не соседний контейнер. Пока вы не поняли, как Docker строит сеть, каждая связка «app + db» превращается в перебор `127.0.0.1`, имени сервиса и IP из `docker inspect`.

Docker даёт каждому контейнеру свой сетевой namespace: свои интерфейсы, маршруты и `iptables`. Соединяет их bridge (виртуальный коммутатор) и veth-пары, а публикация порта — это DNAT-правило на хосте. Понимание этих трёх вещей снимает 90% проблем, а в М9 то же повторится в Kubernetes: Pod, Service и kube-dns устроены похоже.

На собеседовании спрашивают: «чем bridge отличается от host», «как контейнеры находят друг друга по имени», «где находится DNS 127.0.0.11», «что делает `-p 8080:80` на уровне ядра».

---

## 2. Теоретический базис

### Сетевой namespace и veth

У каждого контейнера — свой net-namespace: собственный loopback, свои интерфейсы, свои маршруты и свои правила iptables. Наружу он соединён парой veth: один конец внутри namespace (`eth0`), второй — на хосте, подключённый к bridge `docker0`.

```bash
ip -br link | grep -E "docker0|veth"
docker run --rm alpine ip -br a
```

Итог: контейнер видит только `lo` и `eth0`, а хост видит `docker0` и десяток `veth*`.

### Драйверы сети

| Драйвер | Что даёт | Когда использовать |
|---|---|---|
| `bridge` (по умолчанию) | изолированная сеть через `docker0`, NAT наружу | обычные приложения |
| пользовательская bridge | то же + встроенный DNS по именам и изоляция групп | **почти всегда** |
| `host` | контейнер в сетевом namespace хоста | производительность, но порты конфликтуют |
| `none` | только loopback, сети нет | офлайн-задачи, проверка изоляции |

Разница между default bridge и пользовательской bridge принципиальна: в default **нет DNS по именам**. Контейнеры там видят друг друга только по IP, который меняется при пересоздании. В пользовательской сети работает встроенный DNS, и имя контейнера (или сервиса в Compose) резолвится.

### DNS внутри Docker

Docker поднимает встроенный DNS-сервер на `127.0.0.11` внутри каждого пользовательского network namespace и прописывает его в `/etc/resolv.conf`. Дальше:

- запрос `redis` → `127.0.0.11` → Docker ищет контейнер с этим именем в общей сети и отдаёт его IP;
- запрос `example.com` → `127.0.0.11` → форвардится на DNS хоста (из `/etc/resolv.conf` хоста);
- если контейнеры в **разных** сетях, имя не резолвится: `Name or service not known`.

`--network-alias` добавляет дополнительное имя, `--hostname` задаёт hostname, но не имя в DNS.

### Публикация портов

`-p 8080:80` создаёт DNAT-правило в таблице `nat` хоста: пакет на `0.0.0.0:8080` переписывается на IP контейнера и порт 80. Дополнительно dockerd поднимает `docker-proxy` для случаев, когда DNAT не срабатывает (loopback, некоторые режимы).

```bash
sudo iptables -t nat -L DOCKER -n --line-numbers | head
```

Варианты записи:

| Запись | Что публикуется |
|---|---|
| `-p 8080:80` | все интерфейсы хоста, порт 8080 |
| `-p 127.0.0.1:8080:80` | только loopback — снаружи VM недоступно |
| `-p 8080:80/udp` | UDP вместо TCP |
| `EXPOSE 80` | ничего: только метаданные |

Публикация на `0.0.0.0` открывает порт всей сети VM: на сервере это приглашение сканерам, поэтому базу наружу не публикуют.

### Изоляция и связность

Сеть — это группа. Контейнеры видят друг друга, только если состоят хотя бы в одной общей сети. Один контейнер может быть в нескольких сетях (`docker network connect`), тогда он — маршрутизатор между ними.

`--network host` убирает namespace: контейнер слушает порты хоста напрямую. Удобно для отладки, опасно в проде (конфликты портов, отсутствие изоляции) и не работает в Docker Desktop на macOS/Windows так, как ожидается.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker network create appnet` | создаёт bridge, подсеть, шлюз и включает встроенный DNS |
| `docker network ls` | список сетей: bridge, host, none и созданные |
| `docker network inspect appnet` | подсеть, шлюз, подключённые контейнеры и их IP |
| `docker run --network appnet --name db image` | запускает контейнер в сети с DNS-именем `db` |
| `docker run -p 127.0.0.1:8080:80 image` | DNAT только на loopback хоста |
| `docker network connect appnet c1` | добавляет интерфейс в существующий контейнер без перезапуска |
| `docker exec c1 getent hosts db` | проверяет DNS так, как это делает приложение |
| `docker exec c1 cat /etc/resolv.conf` | видно `nameserver 127.0.0.11` |
| `docker exec c1 ss -tulpn` | какие порты слушает контейнер |
| `sudo iptables -t nat -L DOCKER -n` | реальные правила публикации портов |
| `docker network prune` | удаляет сети без контейнеров |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/net && cd ~/lab/net
```

### Шаг 1. Две сети и DNS по имени

```bash
docker network create appnet
docker run -d --name redis --network appnet redis:7
docker run -d --name client --network appnet alpine sleep 3600
docker exec client getent hosts redis
docker exec client cat /etc/resolv.conf
```

**Проверка:** `getent` возвращает IP контейнера `redis`, в `resolv.conf` — `nameserver 127.0.0.11`.

### Шаг 2. Связность только внутри сети

```bash
docker run -d --name outsider alpine sleep 3600
docker exec outsider getent hosts redis; echo "код: $?"
docker network connect appnet outsider
docker exec outsider getent hosts redis
```

**Проверка:** до подключения — `not found` и код 2, после — IP резолвится. Изоляция и есть группа.

### Шаг 3. Реальное соединение

```bash
docker exec client sh -c 'printf "PING\r\n" | nc -w2 redis 6379' 2>/dev/null || \
  docker exec client sh -c 'apk add --no-cache redis >/dev/null && redis-cli -h redis ping'
```

**Проверка:** ответ `PONG` — приложение видит базу по имени, а не по IP.

### Шаг 4. Публикация порта и проверка с хоста

```bash
docker run -d --name web --network appnet -p 127.0.0.1:8080:80 nginx:1.27-alpine
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/
sudo iptables -t nat -L DOCKER -n | grep 8080
docker exec web ip -br a
```

**Проверка:** `200` через проброс `127.0.0.1:8080`, в `iptables` есть DNAT на `172.x.x.x:80`, а внутри контейнера адрес другой.

### Шаг 5. host и none

```bash
docker run -d --name hostnet --network host nginx:1.27-alpine
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:80/
docker run --rm --network none alpine ip -br a
```

**Проверка:** `host` отдаёт `200` на 80 без `-p` (контейнер слушает порт хоста), `none` показывает только `lo`; интернета внутри нет.

### Шаг 6. Уборка

```bash
docker rm -f redis client outsider web hostnet
docker network rm appnet
docker network ls
```

**Проверка:** сеть удалена; если контейнер остался подключён, `rm` вернёт ошибку — сначала отключите его.

---

## 5. Частые ошибки новичков

1. **`localhost` вместо имени сервиса.** В контейнере `localhost` — он сам; база на хосте или в соседнем контейнере так не находится.
2. **IP из `docker inspect` в конфиге.** IP меняется при пересоздании; имя в пользовательской сети — стабильно.
3. **Контейнеры в default bridge.** DNS по именам там не работает, приходится использовать IP или legacy `--link`.
4. **`--link`.** Устаревший механизм с односторонней связью; используйте пользовательскую сеть.
5. **`EXPOSE` вместо `-p`.** Порт не публикуется, снаружи ничего не отвечает.
6. **`-p 8080:80` на всех интерфейсах «чтобы точно работало».** База и админки становятся доступны всей сети; публикуйте `127.0.0.1:8080:80`.
7. **Публикация БД наружу.** PostgreSQL/Redis не нужны снаружи: приложение ходит по внутренней сети.
8. **Пересечение подсетей.** `172.17.0.0/16` может совпасть с сетью VPN или VM — маршруты ломаются; задавайте подсеть явно.

---

## 6. Сломай и почини

### Поломка 1: `Name or service not known`

```bash
docker network create net-a && docker network create net-b
docker run -d --name db --network net-a redis:7
docker run -d --name app --network net-b alpine sleep 3600
docker exec app getent hosts db
```

**Симптом:** `getent: not found` / приложение пишет `could not translate host name "db"`.

**Разбор:** DNS видит только общую сеть. `db` в `net-a`, `app` в `net-b` — пересечения нет, поэтому имя не резолвится, хотя оба контейнера запущены и живы.

**Лечение:** положить оба в одну сеть (`docker network connect net-a app` или пересоздать `app` с `--network net-a`). Проверка: `docker exec app getent hosts db` отдаёт IP, а `ping -c1 db` проходит.

### Поломка 2: `address already in use`

```bash
sudo apt install -y nginx && sudo systemctl start nginx
docker run -d --name web2 -p 80:80 nginx:1.27-alpine
```

**Симптом:** `docker: Error response from daemon: failed to bind host port ... address already in use`.

**Разбор:** порт 80 уже занят nginx хоста. Docker получает `EADDRINUSE` и контейнер даже не создаётся.

**Лечение:** публиковать на другой порт (`-p 8080:80`), остановить хостовый nginx или использовать `--network host` только если это осознанно. Диагностика: `sudo ss -tulpn | grep :80`.

**Проверка:** `docker run -d -p 8080:80 nginx:1.27-alpine` и `curl 127.0.0.1:8080` — `200`.

---

## 7. Контрольные вопросы

<details><summary>1. Зачем контейнеру свой сетевой namespace?</summary>

Чтобы у него были свои интерфейсы, маршруты и правила iptables. Изоляция достигается ядром, а связь с хостом идёт через veth-пару и bridge.
</details>

<details><summary>2. Чем пользовательская bridge лучше default?</summary>

В ней работает встроенный DNS по именам контейнеров и есть изоляция групп. В default bridge DNS нет, и остаётся только IP, который меняется.
</details>

<details><summary>3. Что такое `127.0.0.11`?</summary>

Встроенный DNS-сервер Docker внутри network namespace. Он резолвит имена контейнеров и форвардит внешние запросы на DNS хоста.
</details>

<details><summary>4. Что делает `-p 8080:80` на уровне ядра?</summary>

Создаёт DNAT-правило: пакеты на порт 8080 хоста переписываются на IP контейнера и порт 80. Плюс dockerd поднимает `docker-proxy` для части случаев.
</details>

<details><summary>5. Чем `EXPOSE` отличается от `-p`?</summary>

`EXPOSE` только документирует порт в метаданных образа. Публикует порт `-p` (или `ports:` в Compose); без него снаружи ничего не отвечает.
</details>

<details><summary>6. Почему `localhost` внутри контейнера — не хост?</summary>

У контейнера свой loopback. Хост доступен по `host.docker.internal` (Docker Desktop) или по IP шлюза `docker0`, а соседний контейнер — по имени в общей сети.
</details>

<details><summary>7. Когда нужен `--network host`?</summary>

Когда важна максимальная производительность сети или приложение ожидает порты хоста. Минусы: нет изоляции и конфликты портов.
</details>

<details><summary>8. Как один контейнер оказался в двух сетях и зачем?</summary>

Через `docker network connect`. Так он видит контейнеры обеих сетей и может работать шлюзом между ними — например, прокси наружу.
</details>

<details><summary>9. Почему IP контейнера нельзя зашивать в конфиг?</summary>

Адрес выдаётся при создании и меняется после пересоздания: приложение перестанет подключаться. Нужно имя в пользовательской сети или Compose-сервис.
</details>

<details><summary>10. Почему базу не публикуют наружу?</summary>

Внутренней сети достаточно для приложения, а публикация открывает порт сканерам и создаёт риск слабого пароля. Публикуют только входную точку.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил путь пакета от хоста до контейнера: DNAT → veth → `eth0`.
- [ ] Показал в `ip -br link`, что veth принадлежат контейнерам.
- [ ] Создал пользовательскую сеть и проверил DNS по имени через `getent hosts`.
- [ ] Показал, что контейнер вне сети имя не резолвит, и починил через `network connect`.
- [ ] Опубликовал порт на `127.0.0.1` и увидел правило в `iptables -t nat`.
- [ ] Сравнил `bridge`, `host` и `none` на живых контейнерах.
- [ ] Воспроизвёл `address already in use` и объяснил причину.
- [ ] Сформулировал, что публиковать наружу, а что оставить внутри.

**Дальше:** [5.7. Docker Compose: стек из четырёх сервисов](07-compose.md).
