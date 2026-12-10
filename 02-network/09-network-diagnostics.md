# 2.9. Диагностика сети: тайминги, tcpdump, MTU

**4 часа · урок, который превращает «медленно» в конкретную цифру**

---

## 1. Зачем это

«Сайт медленно открывается» — самая бесполезная формулировка инцидента. Медленным может быть:

- DNS-резолв (секунды на первый запрос);
- установка TCP-соединения (потери/далёкий сервер);
- TLS-handshake (RTT × 2);
- ответ приложения (`ttfb`);
- передача тела (плохой канал);
- клиент (браузер, расширения, CDN).

Пока вы не разложили запрос на этапы, любое «оптимизировали» — это лотерея. Этот урок — про то,
как за 2 минуты получить цифры и назвать виновника.

---

## 2. Теоретический базис

### Тайминги `curl`

`curl -w` отдаёт время по этапам (в секундах):

| Переменная | Что измеряет |
|---|---|
| `time_namelookup` | DNS-резолв |
| `time_connect` | TCP-handshake (включает DNS) |
| `time_appconnect` | TLS-handshake (включает connect) |
| `time_pretransfer` | всё до отправки запроса |
| `time_starttransfer` | до первого байта ответа (**TTFB**) |
| `time_total` | всё |

Важно: значения **накопительные**. Время TLS = `appconnect − connect`, время ответа сервера =
`starttransfer − pretransfer`.

### Холодный и тёплый запрос

Первый запрос: DNS + TCP + TLS. Второй на то же соединение (keep-alive): только TTFB.
Разница в разы — и именно поэтому «у меня быстро, у пользователя медленно»: у него холодный старт.

### Что смотреть на стороне TCP

`ss -ti` показывает для каждого соединения:

- `rtt` — оценка задержки;
- `retrans` — сколько сегментов пришлось передавать повторно (потери!);
- `cwnd` — окно перегрузки (маленькое = медленный разгон);
- `bytes_acked`, `snd_cwnd`.

Ретрансмиты — главный признак потерь: 1–2% потерь на длинном RTT уменьшают пропускную способность
в разы.

### `tcpdump`: что смотреть

| Задача | Фильтр |
|---|---|
| только установка/сброс | `'tcp[tcpflags] & (tcp-syn\|tcp-fin\|tcp-rst) != 0'` |
| конкретный хост/порт | `host 10.0.0.5 and port 443` |
| DNS | `port 53` |
| без SSH-шума | `not port 22` |
| только ошибки ICMP | `icmp` |

Полезные флаги: `-nn` (без резолва), `-tttt` (время), `-s 0` (полный пакет), `-A` (ASCII-тело),
`-w file.pcap` (сохранить), `-r file.pcap` (читать).

### MTU и «чёрная дыра»

**MTU** — максимальный кадр (обычно 1500). **MSS** = MTU − 40 ≈ 1460.

Клиент узнаёт MTU по PMTUD: отправляет пакеты с флагом DF (не фрагментировать) и ждёт ICMP
«fragmentation needed». Если ICMP заблокирован (частый случай в облаках/фаерволах), клиент **не узнаёт**
об ограничении и продолжает слать большие пакеты — они дропаются. Симптом:

- TCP-соединение устанавливается;
- `ping` (маленькие пакеты) работает;
- HTTPS/TLS «висит» на handshake или на передаче больших данных.

Лечение:

1. Найти реальный MTU: `ping -M do -s <size> host` (size = MTU − 28).
2. Уменьшить MTU на интерфейсе/туннеле (`ip link set dev X mtu 1400`, в облаке — настройка VPC).
3. **MSS clamping** на роутере/хосте: `iptables -t mangle -A FORWARD -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --clamp-mss-to-pmtu`.

### `mtr`: где теряются пакеты

`mtr -rw host` показывает потери и задержку по хопам. Важно: потери на промежуточном хопе
**не всегда** означают проблему — если дальше потерь нет, это ограничение rate-limit на самом
маршрутизаторе.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `curl -w "dns:%{time_namelookup} tcp:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer} total:%{time_total}\n" -o /dev/null -s URL` | тайминги |
| `curl -w "...%{http_code} %{remote_ip}\n"` | + код и IP |
| `curl --resolve host:443:IP URL` | исключить DNS из замера |
| `ss -ti` | rtt, retrans, cwnd по соединениям |
| `ss -s` | сводка сокетов |
| `sudo tcpdump -i any -nn -tttt -c 20 'tcp port 443'` | захват |
| `sudo tcpdump -i any -nn -w /tmp/cap.pcap 'tcp port 443'` | в файл |
| `sudo tcpdump -r /tmp/cap.pcap -nn \| head` | чтение |
| `ping -M do -s 1472 -c 1 host` | проверить MTU 1500 |
| `ping -M do -s 1400 -c 1 host` | проверить MTU 1428 |
| `ip link set dev enp0s8 mtu 1400` | изменить MTU |
| `sudo tc qdisc add dev enp0s8 root netem delay 300ms` | добавить задержку (для лабы) |
| `sudo tc qdisc del dev enp0s8 root` | убрать |
| `mtr -rw -c 10 host` | маршрут с потерями |
| `traceroute -n host` | маршрут (без mtr) |
| `nstat -az \| grep -i retrans` | счётчики ретрансмиссий ядра |
| `ethtool -S eth0 \| grep -i err` | ошибки интерфейса (если поддерживается) |

---

## 4. Лабораторная работа

### Шаг 1. Разложить запрос по этапам

```bash
URL=https://example.com
echo "== холодный"
curl -s -o /dev/null -w "dns:%{time_namelookup} tcp:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer} total:%{time_total}\n" "$URL"
echo "== тёплый (новый процесс, но DNS в кэше)"
curl -s -o /dev/null -w "dns:%{time_namelookup} tcp:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer} total:%{time_total}\n" "$URL"
echo "== два запроса на одном соединении"
curl -s -o /dev/null -o /dev/null -w "первый: %{time_total}\n" -w "второй: %{time_total}\n" "$URL" "$URL"
```

Ответьте: сколько занимает DNS, TCP, TLS, TTFB? Что изменилось во втором запросе и почему?

### Шаг 2. Убрать DNS из замера

```bash
IP=$(getent hosts example.com | awk '{print $1; exit}')
echo "IP=$IP"
curl -s -o /dev/null --resolve example.com:443:$IP \
  -w "dns:%{time_namelookup} tcp:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer}\n" https://example.com
```

С `--resolve` DNS-этап почти нулевой — вы видите «чистую сеть».

### Шаг 3. Добавить задержку и увидеть её

```bash
# запомним базовую линию
BASE=$(curl -s -o /dev/null -w "%{time_connect}" http://127.0.0.1:8080/ || echo 0)
echo "base=$BASE"

# добавим 300 мс задержки на host-only интерфейс
sudo tc qdisc add dev enp0s8 root netem delay 300ms
ping -c 3 192.168.56.1
curl -s -o /dev/null -w "tcp:%{time_connect} total:%{time_total}\n" http://192.168.56.10:8080/ || true
```

**Ожидаемо:** RTT вырос до ~300 мс, `time_connect` — кратно RTT (handshake — 1 RTT).

Уберите задержку:

```bash
sudo tc qdisc del dev enp0s8 root
ping -c 2 192.168.56.1
```

**Важно:** `tc` меняет состояние ядра до перезагрузки/удаления. Если забыли — сеть будет «тормозить»
без причины. Всегда сохраняйте команду отмены.

### Шаг 4. Найти MTU

```bash
ping -M do -s 1472 -c 1 192.168.56.1     # 1472 + 28 = 1500 → должно работать в LAN
ping -M do -s 1473 -c 1 192.168.56.1     # 1501 → "Message too long" или таймаут
```

Теперь сымитируем «узкое место» — уменьшим MTU на интерфейсе:

```bash
sudo ip link set dev enp0s8 mtu 1400
ping -M do -s 1400 -c 1 192.168.56.1     # 1428 > 1400 → не пройдёт
ping -M do -s 1372 -c 1 192.168.56.1     # 1400 → пройдёт
ip link show enp0s8 | head -1
```

Верните:

```bash
sudo ip link set dev enp0s8 mtu 1500
```

**Вывод:** «TCP установился, данные не идут» при живом ping — классическая MTU blackhole. Ищите
`ping -M do` и MSS clamping.

### Шаг 5. Посчитать ретрансмиты

```bash
# создаём нагрузку через локальный nginx
for i in $(seq 1 20); do curl -s -o /dev/null http://192.168.56.10:8080/ & done; wait
ss -ti | grep -A1 -E 'ESTAB' | head -20
```

Ищите `retrans` и `rtt`. Для сравнения — с задержкой 300 мс (`tc` из шага 3) посмотрите, как меняется
`rtt`.

### Шаг 6. Захватить и прочитать `tcpdump`

```bash
sudo tcpdump -i any -nn -tttt -c 20 -w /tmp/cap.pcap 'tcp port 8080' &
sleep 0.5
curl -s -o /dev/null http://192.168.56.10:8080/
sleep 0.5
sudo pkill tcpdump || true
sudo tcpdump -r /tmp/cap.pcap -nn | head -20
```

Найдите SYN, SYN-ACK, ACK, PSH (данные), FIN. Это ручная проверка того, что соединение устанавливается
и закрывается штатно.

Посчитайте SYN:

```bash
sudo tcpdump -r /tmp/cap.pcap -nn 'tcp[tcpflags] & tcp-syn != 0' | wc -l
```

### Шаг 7. Маршрут

```bash
mtr -rw -c 5 8.8.8.8 2>/dev/null | head -15 || traceroute -n 8.8.8.8
```

Обратите внимание: потери на промежуточном хопе при отсутствии потерь на последнем — норма
(rate limit на маршрутизаторе).

---

## 5. Частые ошибки новичков

1. **Замерять один раз.** Первый запрос холодный (DNS+TCP+TLS), второй — нет. Сравнивать несравнимое
   легко.
2. **Путать задержку и пропускную способность.** 300 мс RTT при большом канале даёт медленный
   «пинг-понг» на handshake, а не «маленькую скорость».
3. **Забыть про DNS.** «Сайт тормозит» при `ttfb` 40 мс — ищите резолв (и `ndots` в K8s).
4. **Смотреть только клиент.** Медленно может быть на сервере (в приложении), в БД, в апстриме.
   `curl` с сервера покажет разницу.
5. **Оставить `tc netem` включённым.** «Сеть сама тормозит» — проверяйте `tc qdisc show`.
6. **`tcpdump` без фильтра на нагруженном хосте.** Гигабайты pcap и замедление сервиса. Всегда
   `-c`, `-w` и узкий фильтр.
7. **Игнорировать ретрансмиты.** 1% потерь при RTT 100 мс режет скорость в разы.
8. **Считать `ping` доказательством «сеть в порядке».** ICMP может быть в приоритете/разрешён,
   а TCP — нет.
9. **Не смотреть `mtr` до конца.** Потери на промежуточном хопе — не диагноз.
10. **Увеличивать таймауты вместо разбора.** Таймаут — симптом, не причина.

---

## 6. Сломай и почини

### Поломка 1: «всё медленно», причина неизвестна

1. Добавьте задержку 500 мс **и** 1% потерь:

```bash
sudo tc qdisc add dev enp0s8 root netem delay 500ms loss 1%
```

2. Не подглядывая, определите по инструментам:

```bash
curl -s -o /dev/null -w "tcp:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer} total:%{time_total}\n" http://192.168.56.10:8080/
ping -c 3 192.168.56.1
ss -ti | grep -E 'rtt|retrans' | head
sudo tc qdisc show dev enp0s8
```

3. Уберите: `sudo tc qdisc del dev enp0s8 root`.

**Вывод:** задержка видна в `time_connect` (кратно RTT) и в `rtt`; потери — в `retrans`.
Формулировка диагноза: «RTT 500 мс на host-only, задержка искусственная (netem), снять qdisc».

### Поломка 2: MTU blackhole

См. шаг 4. Дополните: уменьшите MTU и попробуйте передать большой ответ через nginx:

```bash
sudo ip link set dev enp0s8 mtu 1200
curl -s -o /dev/null -w "%{http_code} total:%{time_total}\n" http://192.168.56.10:8080/ || echo "не прошло"
sudo ip link set dev enp0s8 mtu 1500
```

Если большой ответ не проходит, а маленький (`/health`) проходит — это ровно та картина, которую
ищут в проде.

---

## 7. Контрольные вопросы

<details><summary>1. Как разложить «медленно открывается» на этапы?</summary>

`curl -w` с `time_namelookup`, `time_connect`, `time_appconnect`, `time_starttransfer`, `time_total`.
Разница между этапами даёт DNS/TCP/TLS/сервер.
</details>

<details><summary>2. Почему второй запрос быстрее первого?</summary>

Первый включает DNS-резолв, TCP-handshake и TLS; второй переиспользует соединение (keep-alive)
и кэши. Сравнивать нужно одинаковые по «температуре» запросы.
</details>

<details><summary>3. Что такое TTFB и о чём он говорит?</summary>

Time To First Byte — время до первого байта ответа. Большой TTFB при быстром connect означает,
что тормозит сервер/приложение, а не сеть.
</details>

<details><summary>4. Как найти MTU и что делать, если он «не тот»?</summary>

`ping -M do -s <MTU-28>`: подбираем максимальный проходящий размер. Лечение: уменьшить MTU
на интерфейсе/туннеле или включить MSS clamping.
</details>

<details><summary>5. Почему MTU blackhole не всегда видна в ping?</summary>

ICMP-пакеты маленькие и проходят; большие TCP-сегменты с DF дропаются. Поэтому «ping идёт,
HTTPS висит».
</details>

<details><summary>6. Что означает `retrans` в `ss -ti`?</summary>

Число повторных передач сегментов. Рост указывает на потери в сети; при большом RTT потери сильно
снижают пропускную способность.
</details>

<details><summary>7. Зачем `ss -ti`, если есть `curl`?</summary>

`curl` даёт тайминги приложения, `ss -ti` — состояние TCP: RTT, окно, ретрансмиты, что объясняет
причину медленной передачи.
</details>

<details><summary>8. Как не убить сервер `tcpdump`-ом?</summary>

Ограничивать `-c`, писать в файл `-w`, использовать узкий фильтр (host/port), помнить про место
на диске и нагрузку.
</details>

<details><summary>9. Потери на промежуточном хопе в `mtr` — это проблема?</summary>

Не обязательно: маршрутизаторы часто rate-limit ICMP. Если на последнем хопе потерь нет — путь в норме.
</details>

<details><summary>10. Как отличить проблему сети от проблемы приложения?</summary>

Замерить с сервера (localhost) и снаружи; сравнить TTFB. Если локально быстро, а снаружи медленно —
сеть/TLS/LB. Если медленно и локально — приложение.
</details>

<details><summary>11. Что делает `tc qdisc netem delay` и для чего это в диагностике?</summary>

Добавляет искусственную задержку в ядре. Нужно для проверки, как система/клиенты ведут себя при
плохой сети, и для тренировки диагностики. Всегда сохраняйте команду отмены.
</details>

<details><summary>12. Как проверить, что проблема в DNS, а не в сети?</summary>

Сравнить `curl` по имени и по IP (`--resolve`): если по IP быстро — смотреть DNS (`dig`,
`time_namelookup`, `resolvectl`).
</details>

---

## 8. Критерий готовности

- [ ] Раскладываю запрос на 5 таймингов и называю виновника по цифрам.
- [ ] Объясняю, почему второй запрос быстрее, и умею замерять «одинаково».
- [ ] Добавил задержку через `tc` и увидел её в `time_connect`; убрал.
- [ ] Нашёл MTU через `ping -M do` и объяснил MTU blackhole.
- [ ] Записал и прочитал `tcpdump`, разобрал SYN/SYN-ACK/FIN.
- [ ] Смотрю `retrans`/`rtt` в `ss -ti` и понимаю, что это значит.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [2.10. Firewall, NAT, security groups](10-firewall-nat.md).
