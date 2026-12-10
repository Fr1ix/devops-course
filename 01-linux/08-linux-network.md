# 1.8. Сеть в Linux: интерфейсы, порты, DNS, nftables

**7 часов · инструменты, которыми вы будете пользоваться каждый день**

---

## 1. Зачем это

Сеть — самая частая причина «не работает»: сервис запущен, но недоступен; домен не резолвится; порт
открыт, а соединения висят; после включения firewall отвалился SSH. При этом на собеседовании junior
DevOps обязательно просят «продиагностировать, почему сайт не открывается» — и смотрят, идёте вы
по слоям или гадаете.

Здесь — **инструменты и локальная практика**. Теория (TCP handshake, HTTP, TLS, балансировка) будет
в М2; сейчас важно научиться смотреть: что на интерфейсе, что в маршрутах, кто слушает порт, что
происходит с DNS и что пропускает firewall.

---

## 2. Теоретический базис

### Интерфейсы и адреса

Сетевой интерфейс — точка подключения (`eth0`, `enp0s3`, `lo`, `docker0`). У каждого — MAC и, возможно,
один или несколько IP-адресов с маской.

- `lo` (`127.0.0.1/8`) — loopback: «сам с собой», работает всегда, даже без сети.
- Маска (`/24`) определяет, какие адреса считаются «локальной сетью» (доставляются напрямую через ARP),
  а какие — через шлюз.

**ARP** — как узнать MAC по IP в локальном сегменте. Таблица соседей: `ip neigh`.

### Маршрутизация

Ядро смотрит таблицу маршрутов: если адрес входит в подсеть интерфейса — отправляет напрямую,
иначе — на шлюз по умолчанию (`default via ...`).

`ip route get 8.8.8.8` покажет, **каким маршрутом** пойдёт пакет и с какого адреса-источника —
это первая команда при «куда вообще уходит трафик».

### Сокеты и состояния

| Состояние | Что значит |
|---|---|
| `LISTEN` | сервис ждёт подключений на порту |
| `ESTAB` | соединение установлено, идёт обмен |
| `TIME-WAIT` | сторона, закрывшая первой, держит сокет 2×MSL (норма!) |
| `CLOSE-WAIT` | удалённая сторона закрыла, локальная не закрыла **своё** приложение — признак утечки |
| `SYN-SENT` | мы отправили SYN, ответа нет (фильтр/недоступность) |

`ss` — современная замена `netstat` (тот устарел, но встречается в старых инструкциях).

### DNS: кто резолвит

В Ubuntu 24.04 по умолчанию `systemd-resolved`: локальный стаб-резолвер на `127.0.0.53`,
а `/etc/resolv.conf` — симлинк на его конфиг. Порядок поиска задаёт `/etc/nsswitch.conf`:
обычно `files` (`/etc/hosts`) → `dns`.

Проверять и управлять:

- `resolvectl status` — какие DNS у интерфейса, есть ли DNSSEC;
- `resolvectl query example.com` — резолв через resolved (с источником ответа);
- `resolvectl flush-caches` — сброс кэша (частая причина «поменял запись, а всё старое»);
- `dig` — прямой запрос к DNS-серверу в обход локальной логики (незаменим для диагностики).

**Важно:** правка `/etc/resolv.conf` руками бесполезна — его перезапишет `systemd-resolved`
(или `netplan`). Менять DNS нужно через `netplan`/`resolvectl`.

### Firewall: nftables

`nftables` — современный фреймворк фильтрации в ядре (замена `iptables`). Структура:

```
table inet filter          # таблица (по семейству адресов)
  chain input {            # цепочка (хук: input/forward/output)
    type filter hook input priority 0; policy drop;
    ct state established,related accept
    ...
  }
```

Ключевые идеи:

- **`policy drop`** — «запрещено всё, что не разрешено». Правильный подход.
- **`ct state established,related accept`** — обязательное правило: ответы на ваши исходящие соединения
  тоже входящие. Забыли — «сайт открывается, но страница пустая».
- **Хуки:** `input` (входящее к нам), `forward` (транзит), `output` (исходящее от нас).
- **Порядок:** правила проверяются сверху вниз, `accept`/`drop` завершают обработку.

`ufw` — надстройка над этим (см. 1.10): `ufw allow 22/tcp` создаёт правила в своих таблицах.
Не смешивайте: если включён `ufw`, руками в `nftables` лучше не лезть.

---

## 3. Команды и синтаксис

### Интерфейсы и маршруты

| Команда | Что показывает |
|---|---|
| `ip a` | интерфейсы, адреса, состояние |
| `ip -4 a show enp0s3` | только IPv4 на интерфейсе |
| `ip r` | таблица маршрутов, default gateway |
| `ip route get 8.8.8.8` | каким маршрутом пойдёт пакет |
| `ip neigh` | ARP-таблица (соседи) |
| `ip link set eth0 up/down` | включить/выключить интерфейс |
| `hostname -I` | все адреса хоста |

### Порты и соединения

| Команда | Что показывает |
|---|---|
| `ss -tulpn` | слушающие TCP/UDP порты с процессами (`-p` нужен root) |
| `ss -tanp` | все TCP-соединения |
| `ss -s` | сводка: сколько сокетов в каком состоянии |
| `ss -tn state established '( dport = :443 )'` | фильтр по состоянию и порту |
| `ss -tn state close-wait` | **утечки**: приложение не закрывает соединения |
| `nc -zv 127.0.0.1 8080` | проверка, открыт ли порт (TCP) |
| `nc -zvu host 53` | то же для UDP |

### DNS

| Команда | Что делает |
|---|---|
| `dig +short example.com` | только ответ |
| `dig example.com @1.1.1.1` | спросить конкретный сервер |
| `dig +trace example.com` | пройти по цепочке от корня |
| `dig -x 8.8.8.8` | обратный резолв (PTR) |
| `resolvectl status` / `query` / `flush-caches` | управление systemd-resolved |
| `getent hosts example.com` | резолв так, как его видит система (учитывая `/etc/hosts`) |

### Firewall

| Команда | Что делает |
|---|---|
| `sudo nft list ruleset` | все правила (то, что реально в ядре) |
| `sudo nft -c -f /etc/nftables.conf` | **проверить** конфиг без применения |
| `sudo nft -f /etc/nftables.conf` | применить |
| `sudo nft flush ruleset` | снять всё (аварийный откат) |
| `sudo nft add table inet filter` | добавить таблицу на лету |
| `sudo iptables -L -n -v` | старый интерфейс (если ещё используется) |
| `sudo conntrack -L \| head` | таблица соединений (нужен `conntrack-tools`) |

### Наблюдение за трафиком

| Команда | Что делает |
|---|---|
| `sudo tcpdump -i any -nn port 53` | DNS-запросы |
| `sudo tcpdump -i any -nn -c 20 host 1.1.1.1` | 20 пакетов до хоста |
| `sudo tcpdump -i any -nn 'tcp[tcpflags] & (tcp-syn\|tcp-rst) != 0'` | только SYN/RST (установка/отказ) |
| `curl -w "dns:%{time_namelookup} conn:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer} total:%{time_total}\n" -o /dev/null -s URL` | разложить запрос по таймингам |

---

## 4. Лабораторная работа

Снапшот `before-1.8` — обязательно: будем включать firewall.

### Шаг 1. Осмотреться

```bash
ip a
ip r
ip route get 8.8.8.8
ip neigh
ss -s
```

Найдите: адрес NAT-интерфейса, host-only адрес, шлюз по умолчанию и маршрут до интернета.

### Шаг 2. Порты: `LISTEN`, `ESTAB`, `TIME-WAIT`

```bash
# поднимаем тестовый сервер
cd ~/lab && nohup python3 -m http.server 8080 > /tmp/http.log 2>&1 &
sleep 1

ss -tulpn | grep 8080
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080

# смотрим установленное соединение
ss -tan | grep -E ':8080' | head
```

Теперь посмотрите на `TIME-WAIT`:

```bash
for i in $(seq 1 50); do curl -s -o /dev/null http://127.0.0.1:8080; done
ss -tan | awk '{print $1}' | sort | uniq -c | sort -rn
```

Увидите некоторое количество `TIME-WAIT` — это нормально: сторона, закрывшая соединение первой,
держит сокет до 60 секунд. **Это не утечка** и не «надо уменьшать».

Остановить сервер: `pkill -f "http.server 8080"`.

### Шаг 3. DNS

```bash
cat /etc/resolv.conf
resolvectl status | head -20
dig +short example.com
resolvectl query example.com
getent hosts example.com
```

Добавим локальное переопределение:

```bash
echo "127.0.0.1 myservice.local" | sudo tee -a /etc/hosts
getent hosts myservice.local
dig +short myservice.local        # dig в /etc/hosts не смотрит — в этом разница
```

**Разница, которую надо запомнить:** `getent`/`curl` учитывают `/etc/hosts` и nsswitch,
`dig` — нет, он идёт прямо в DNS.

### Шаг 4. Сломать DNS и починить

```bash
# запомним рабочее состояние
ip link show | grep -E '^[0-9]+:' | head -3
IFACE=$(ip route | awk '/default/{print $5; exit}'); echo "IFACE=$IFACE"

# ломаем: DNS указывает в никуда
sudo resolvectl dns "$IFACE" 192.0.2.1
sudo resolvectl flush-caches

getent hosts example.com          # долго и пусто
curl -s -o /dev/null -w "%{http_code}\n" http://1.1.1.1   # по IP работает!
resolvectl status | grep -A3 "DNS Servers"
```

**Разбор:** по IP работает, по имени — нет. Значит, проблема на уровне DNS, а не сети/маршрутов.
Это половина всех «интернет не работает».

Восстанавливаем:

```bash
sudo resolvectl revert "$IFACE"
sudo resolvectl flush-caches
getent hosts example.com
```

Если `revert` не помог (netplan задаёт DNS), примените `sudo netplan apply` (см. 1.10).

### Шаг 5. `nftables`: политика drop с «страховкой»

Сначала — **безопасный шаблон**. Обратите внимание на `systemd-run` в конце: он гарантированно
снимет правила через 5 минут, даже если вы потеряете доступ.

```bash
sudo tee /tmp/fw-test.nft > /dev/null <<'EOF'
table inet filter {
  chain input {
    type filter hook input priority 0; policy drop;
    ct state established,related accept
    iif "lo" accept
    ip protocol icmp accept
    tcp dport { 22, 8080 } accept
  }
  chain forward {
    type filter hook forward priority 0; policy accept;
  }
  chain output {
    type filter hook output priority 0; policy accept;
  }
}
EOF

sudo nft -c -f /tmp/fw-test.nft        # 1) проверка синтаксиса
sudo systemd-run --on-active=5min --unit=fw-rollback nft flush ruleset   # 2) страховка
sudo nft -f /tmp/fw-test.nft           # 3) применение
sudo nft list ruleset
```

Проверка:

```bash
# SSH должен работать (в новом терминале!)
ssh dev 'echo ssh ok'

# 8080 открыт
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080

# а 9090 — закрыт: соединение будет висеть до таймаута
timeout 3 nc -zv 127.0.0.1 9090; echo "exit=$?"
```

**Уберите правила** (не ждите 5 минут):

```bash
sudo systemctl stop fw-rollback.timer 2>/dev/null || true
sudo nft flush ruleset
sudo nft list ruleset      # пусто
```

`policy drop` без сохранения в `/etc/nftables.conf` не переживёт перезагрузку — это хорошо для лабы.

### Шаг 6. Увидеть DNS своими глазами в `tcpdump`

```bash
# в одном терминале
sudo tcpdump -i any -nn -c 10 port 53

# в другом
dig +short example.com
```

Вы увидите пару пакетов «запрос → ответ». Это самое наглядное доказательство, что «домен не резолвится»
и «пакеты не ходят» — разные проблемы.

### Шаг 7. Разложить запрос по таймингам

```bash
curl -s -o /dev/null -w "dns:%{time_namelookup} conn:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer} total:%{time_total}\n" https://example.com
```

Если `dns` большой — проблема в резолве. Если `conn` — в сети/фильтре. Если `ttfb` — в приложении.
Это шаблон ответа на «сайт медленно открывается» (подробнее в 1.9).

---

## 5. Частые ошибки новичков

1. **`policy drop` без правила для SSH.** Потеря доступа к серверу. Спасение — консоль VM; профилактика —
   `systemd-run --on-active=5min` и проверка `nft -c` перед применением.
2. **Забыть `ct state established,related accept`.** Работают только новые соединения, ответы режутся:
   «сайт открывается, но пусто» / «соединение устанавливается и висит».
3. **Править `/etc/resolv.conf` руками.** Его перезапишет `systemd-resolved`/`netplan`, и изменения
   «исчезнут сами». Только `netplan`/`resolvectl`.
4. **Считать `TIME-WAIT` проблемой.** Это нормальное состояние закрытия. Проблема — `CLOSE-WAIT`
   и растущее число сокетов у приложения.
5. **`ss` без `-p`.** Без root процессы не видны; вывод кажется бесполезным.
6. **Путать `LISTEN` и `ESTAB`.** «Порт открыт» ≠ «соединение работает».
7. **`iptables` и `nftables` одновременно.** На Ubuntu 24.04 `iptables` — это `nftables`-совместимый
   слой; правила могут дублироваться и путать картину. Смотреть `nft list ruleset`.
8. **`ufw` + ручные правила nftables.** `ufw` управляет своими таблицами; ручные правила конфликтуют
   или теряются после `ufw reload`.
9. **`dig` вместо `getent` при проверке «как видит система».** `dig` игнорирует `/etc/hosts`.
10. **Искать проблему в приложении, когда не работает DNS.** Всегда проверять по IP: если по IP работает —
    ищите в резолве, а не в коде.

---

## 6. Сломай и почини

### Поломка 1: файрвол «съел» ответы

1. Примените правила **без** `ct state established,related accept`:

```bash
sudo tee /tmp/fw-broken.nft > /dev/null <<'EOF'
table inet filter {
  chain input {
    type filter hook input priority 0; policy drop;
    iif "lo" accept
    tcp dport { 22, 8080 } accept;
  }
}
EOF
sudo systemd-run --on-active=3min --unit=fw-rollback2 nft flush ruleset
sudo nft -f /tmp/fw-broken.nft
```

2. Проверьте: `curl -s -m 5 http://127.0.0.1:8080` (локально через `lo` работает),
   а с хоста `curl -m 5 http://127.0.0.1:8080` — висит.

**Разбор:** входящий SYN прошёл (порт 8080 разрешён), но ответные пакеты (established) отброшены.
Классическая картина «порт открыт, но соединение не устанавливается».

3. Починить: `sudo nft flush ruleset` (или дождаться таймера).

### Поломка 2: «домен не открывается, а IP открывается»

См. шаг 4: сломали DNS через `resolvectl dns`. Диагностика по шагам:

1. `ip route get 1.1.1.1` — маршрут есть?
2. `curl http://1.1.1.1` — L3/L4 работают?
3. `getent hosts example.com` — резолв работает?
4. `resolvectl status` — какой DNS?
5. `dig @1.1.1.1 example.com` — внешний DNS отвечает?

**Вывод:** сначала разделяем «сеть» и «DNS», потом уже смотрим приложение. Это ровно тот алгоритм,
который на собеседовании называют «идти по слоям».

---

## 7. Контрольные вопросы

<details><summary>1. Чем `ss` лучше устаревшего `netstat`?</summary>

Работает через netlink напрямую с ядром, быстрее на большом числе сокетов, показывает больше деталей
(таймеры, память сокетов), умеет фильтры по состоянию и порту.
</details>

<details><summary>2. Что показывает `ss -tulpn` и почему без `sudo` не видно процессов?</summary>

Слушающие TCP/UDP сокеты с PID/именем процесса. Информация о чужих процессах доступна только root,
поэтому без `sudo` колонка процессов пустая.
</details>

<details><summary>3. Почему `TIME-WAIT` — норма, а `CLOSE-WAIT` — плохо?</summary>

`TIME-WAIT` — штатное ожидание после закрытия (2×MSL), защищает от старых пакетов. `CLOSE-WAIT`
означает, что удалённая сторона закрыла соединение, а локальное приложение не закрыло своё —
это утечка дескрипторов, обычно баг в коде.
</details>

<details><summary>4. Почему правка `/etc/resolv.conf` не работает?</summary>

В Ubuntu 24.04 это управляемый файл (`systemd-resolved`/`netplan` перезаписывают его).
Менять DNS нужно через `netplan` (постоянно) или `resolvectl dns` (временно).
</details>

<details><summary>5. Чем `dig` отличается от `getent hosts`?</summary>

`dig` делает прямой DNS-запрос и не смотрит `/etc/hosts`. `getent hosts` использует nsswitch —
тот же путь, что и приложения: сначала `/etc/hosts`, потом DNS.
</details>

<details><summary>6. Зачем правило `ct state established,related accept`?</summary>

Ответные пакеты на ваши исходящие соединения — тоже входящие. Без этого правила при `policy drop`
соединения устанавливаются, но данные ответа отбрасываются.
</details>

<details><summary>7. Что делает `policy drop` и почему это правильный подход?</summary>

Всё, что явно не разрешено, запрещается. Правильный, потому что новая служба не станет случайно
доступной наружу; но требует явно описать нужное (SSH, HTTP, ICMP).
</details>

<details><summary>8. Как безопасно применять правила firewall на удалённом сервере?</summary>

Проверить синтаксис (`nft -c -f`), поставить автоматический откат (`systemd-run --on-active=5min nft flush ruleset`),
иметь доступ через консоль/второй канал, применять и проверять новый сеанс SSH, и только потом
сохранять в конфиг.
</details>

<details><summary>9. Приложение слушает 8080, но снаружи недоступно. Что проверить?</summary>

1) `ss -tulpn` — слушает ли (и на каком адресе: `127.0.0.1` или `0.0.0.0`); 2) firewall (`nft list ruleset`);
3) проброс портов/маршрут до хоста; 4) security group, если облако.
</details>

<details><summary>10. Что даёт `curl -w` с таймингами?</summary>

Раскладывает запрос на этапы: DNS (`time_namelookup`), соединение (`time_connect`), TLS
(`time_appconnect`), первый байт (`time_starttransfer`), всего. Показывает, где именно задержка.
</details>

<details><summary>11. Почему `nc -zv` может «висеть» вместо быстрого отказа?</summary>

Если пакет **дропается** (firewall DROP), клиент ждёт таймаут. Если порт закрыт и отвечает RST —
отказ мгновенный. Разница важна: «висит» = фильтр, «refused» = сервиса нет.
</details>

<details><summary>12. Как посмотреть, какие DNS-серверы реально используются?</summary>

`resolvectl status` (по интерфейсам) и `cat /etc/resolv.conf` (стаб 127.0.0.53 при systemd-resolved).
Для проверки ответа — `dig @<servername>`.
</details>

---

## 8. Критерий готовности

- [ ] Показываю адреса, маршруты и ARP без подсказок (`ip a`, `ip r`, `ip neigh`).
- [ ] Объясняю, каким маршрутом пойдёт пакет (`ip route get`).
- [ ] Нахожу слушающие порты и процессы (`ss -tulpn`), объясняю LISTEN/ESTAB/TIME-WAIT/CLOSE-WAIT.
- [ ] Разложил запрос по таймингам через `curl -w` и понимаю, где искать задержку.
- [ ] Понимаю разницу `dig` и `getent`, проверяю `/etc/hosts` и резолв.
- [ ] Сломал DNS и починил, доказав, что «по IP работает, по имени — нет».
- [ ] Применил `nftables` с `policy drop` и страховкой, объяснил роль `ct state`.
- [ ] Восстановил доступ после экспериментов (flush ruleset), знаю про `systemd-run` откат.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [1.9. Диагностика: системный подход](09-diagnostics.md).
