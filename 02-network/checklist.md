# Гейт М2 — чек-лист

Модуль закрыт, когда каждый пункт проверен **командой**, а не «помню, что делал».

---

## 1. Уроки и конспекты

- [ ] Все 10 уроков пройдены, лабы сделаны.
- [ ] В `notes/02-network/` есть конспекты: `01-request-path.md`, `02-subnets.md`, `03-dns.md`,
      `04-http-codes.md`, `05-tls.md`, `06-firewall-audit.md`.
- [ ] Вопросы модуля — 32 из 40 минимум.

---

## 2. Модели и адресация

```bash
ipcalc 10.0.7.200/28
ip route get 8.8.8.8
ip neigh
```

- [ ] Считаю CIDR вручную (`/24`…`/32`) и проверяю `ipcalc`-ом.
- [ ] Объясняю, когда пакет идёт напрямую, а когда через шлюз.
- [ ] Различаю SNAT и DNAT и знаю, где это встретится.
- [ ] Понимаю, что `169.254.x.x` — признак отсутствия DHCP.

---

## 3. TCP

```bash
ss -tan | awk '{print $1}' | sort | uniq -c | sort -rn
ss -ti | head -5
```

- [ ] Рисую handshake и закрытие по памяти.
- [ ] Объясняю `TIME-WAIT` и `CLOSE-WAIT`, воспроизводил оба.
- [ ] Различаю refused / timeout / reset по симптому.
- [ ] Понимаю backlog и почему он влияет на «потерянные» соединения.
- [ ] Знаю про MSS и MTU blackhole.

---

## 4. DNS

```bash
dig +short example.com
dig +trace example.com | head -20
getent hosts example.com
resolvectl status | head
```

- [ ] Читаю `dig` по секциям, понимаю `status` и `aa`.
- [ ] Знаю 8+ типов записей и зачем каждое.
- [ ] Объясняю TTL и как планировать миграцию (снизить заранее).
- [ ] Поднимал `dnsmasq` и видел внутреннюю зону.
- [ ] Понимаю `ndots` в K8s и почему FQDN пишут с точкой.

---

## 5. HTTP

```bash
curl -s -D - -o /dev/null https://example.com | head -15
curl -s -o /dev/null -w "%{http_code} %{time_total}\n" https://example.com
```

- [ ] Объясняю 10+ кодов и кто их возвращает.
- [ ] Воспроизвёл 301/307 и потерю тела POST.
- [ ] Понимаю `ETag`/`304` и зачем это.
- [ ] Увидел keep-alive и HTTP/2 (`ALPN h2`).
- [ ] Собрал таблицу «код → что проверять» в конспекте.

---

## 6. TLS

```bash
openssl s_client -connect example.com:443 -servername example.com < /dev/null 2>/dev/null | head -20
openssl x509 -in ~/lab/tls/mysite.crt -noout -subject -issues -ext subjectAltName 2>/dev/null || true
openssl verify ~/lab/tls/mysite.crt
```

- [ ] Объясняю handshake TLS 1.3 и роль ECDHE.
- [ ] Читаю сертификат: SAN, срок, issuer, цепочка.
- [ ] Выпустил сертификат `mkcert`, `openssl verify` проходит.
- [ ] Показал, что сертификат без SAN не принимается.
- [ ] Понимаю, почему `-k` только для тестов.

---

## 7. Nginx

```bash
sudo nginx -t
sudo nginx -T | head -20
sudo tail -5 /var/log/nginx/error.log
```

- [ ] Работает reverse proxy на два бэкенда, префикс отрезается как задумано.
- [ ] Передаются `Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto`.
- [ ] Свой `log_format` с `urt` и `xff` — в логах видно.
- [ ] Воспроизвёл 502 и нашёл строку в `error.log`.
- [ ] Воспроизвёл 504 и нашёл строку в `error.log`.
- [ ] TLS-терминация на 8443 и редирект 301.
- [ ] `client_max_body_size` проверен (413).

---

## 8. Балансировка

```bash
for i in $(seq 1 6); do curl -s http://127.0.0.1:8090/ | head -1; done
```

- [ ] Объясняю L4 vs L7 и ограничения каждого.
- [ ] Проверил round robin, веса, `least_conn`, `ip_hash`.
- [ ] Убил бэкенд и увидел исключение по `max_fails`.
- [ ] Показал «полуживой» бэкенд (500) и починил через `proxy_next_upstream`.
- [ ] Понимаю connection draining и связь с 502 при деплое.

---

## 9. Диагностика

```bash
curl -s -o /dev/null -w "dns:%{time_namelookup} tcp:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer}\n" https://example.com
ping -M do -s 1472 -c 1 192.168.56.1
sudo tc qdisc show dev enp0s8
```

- [ ] Раскладываю запрос на 5 таймингов и называю виновника.
- [ ] Добавлял задержку `tc netem` и **убрал** её.
- [ ] Нашёл MTU через `ping -M do` и объяснил blackhole.
- [ ] Записал и разобрал `tcpdump` (SYN/SYN-ACK/FIN).
- [ ] Смотрю `rtt`/`retrans` в `ss -ti`.

---

## 10. Firewall и NAT

```bash
sudo ufw status verbose
sudo nft list ruleset | head -20
sudo conntrack -L 2>/dev/null | head -5
```

- [ ] Объясняю путь пакета и где фильтруется.
- [ ] Различаю stateful/stateless; понимаю NACL.
- [ ] Провёл аудит открытых портов и расхождений с политикой.
- [ ] Сделал DNAT (9090 → 8080) и проверил.
- [ ] Воспроизвёл «слушает 127.0.0.1» и объяснил, что firewall не поможет.
- [ ] Включил `ufw` без потери SSH (и со страховочным таймером).

---

## 11. Проект модуля

```bash
cd ~/devops-journey/projects/edge-proxy
docker compose ps
curl -k -s https://localhost/api1/x
```

- [ ] `docker compose up -d` поднимает стенд, healthy.
- [ ] Маршрутизация `/api1/`, `/api2/` работает.
- [ ] Редирект 301 на HTTPS.
- [ ] Сертификат mkcert, SAN корректный.
- [ ] `X-Forwarded-*` доходят до бэкенда, логи с `urt`/`xff`.
- [ ] 502 и 504 воспроизводятся и объяснены.
- [ ] `docs/diagnostics.md` — три разбора с реальными строками.
- [ ] Секретов в Git нет; `certs/README.md` описывает генерацию.

---

## 12. Журнал ошибок

- [ ] В `notes/journal/` ≥ 6 записей за модуль.
- [ ] В каждой — «как не повторить».

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. Модели и адресация | ☐ | |
| 3. TCP | ☐ | |
| 4. DNS | ☐ | |
| 5. HTTP | ☐ | |
| 6. TLS | ☐ | |
| 7. Nginx | ☐ | |
| 8. Балансировка | ☐ | |
| 9. Диагностика | ☐ | |
| 10. Firewall и NAT | ☐ | |
| 11. Проект `edge-proxy` | ☐ | |
| 12. Журнал ошибок | ☐ | |

Все 12 — гейт М2 сдан. Отметить в трекере и переходить к М3.
