# М2. Troubleshooting: 12 сетевых проблем, которые встретятся в лабах

Формат: **симптом → почему → что делать**. Сначала попробуйте диагностировать сами.

---

## 1. `curl: (6) Could not resolve host`

**Симптом:** `curl`/`ssh`/`apt` не находят имя, по IP всё работает.

**Почему:** сломан резолв: нет DNS-сервера, неверный `resolv.conf`/`netplan`, `/etc/hosts` не тот,
сломан `systemd-resolved`, или домен не существует.

**Что делать:**

```bash
getent hosts example.com          # как видит система
dig +short example.com            # что говорит DNS
dig +short example.com @1.1.1.1   # внешний DNS отвечает?
cat /etc/resolv.conf
resolvectl status | head -20
resolvectl flush-caches
```

Если `dig @1.1.1.1` работает, а `getent` — нет: проблема в локальном резолвере. `sudo resolvectl revert <iface>`
или `sudo netplan apply` возвращают настройки из конфига.

---

## 2. `curl: (7) Failed to connect to ... port 8080: Connection refused`

**Симптом:** отказ мгновенный.

**Почему:** никто не слушает порт: сервис не запущен, слушает другой порт, слушает только `127.0.0.1`,
или адрес неверный.

**Что делать:**

```bash
sudo ss -tulpn | grep 8080
systemctl status <unit> --no-pager
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/
```

Если локально работает, а снаружи — нет: смотрите bind-адрес (`127.0.0.1` vs `0.0.0.0`), проброс портов,
firewall (см. 2.10).

---

## 3. `curl` висит и падает по таймауту

**Симптом:** нет ни отказа, ни ответа; `--max-time` спасает.

**Почему:** пакеты дропаются: firewall (DROP), нет маршрута, недоступный хост, MTU-проблема на больших
пакетах.

**Что делать:**

```bash
timeout 5 nc -zv host 443; echo "exit=$?"     # refused или timeout?
ip route get <IP>
sudo tcpdump -i any -nn -c 10 'host <IP> and tcp port 443'   # SYN уходит? приходит ответ?
ping -M do -s 1472 -c 1 <IP>                   # MTU?
```

Нет ответа на SYN — искать фильтр/маршрут. Ответ есть, а данные не идут — MTU/потери.

---

## 4. Nginx отдаёт 502, в `error.log` — `host not found in upstream`

**Симптом:** конфиг не стартует или 502 после `reload`.

**Почему:** в `proxy_pass`/`upstream` указано **имя**, которое Nginx не может резолвить (в Compose —
сервис ещё не поднялся, или имя с опечаткой). Nginx резолвит имя один раз при старте.

**Что делать:**

```bash
sudo nginx -t
sudo tail -20 /var/log/nginx/error.log
docker compose ps            # если Compose
getent hosts backend1        # резолвится ли имя из контейнера nginx
```

Варианты:

- поднять бэкенд до nginx (`depends_on` + healthcheck);
- использовать IP;
- для динамического резолва — `resolver 127.0.0.11 valid=10s;` и `set $upstream backend1:8081;`
  с `proxy_pass http://$upstream;` (резолв на каждый запрос).

---

## 5. 504 Gateway Timeout

**Симптом:** ответ приходит ровно через N секунд, код 504.

**Почему:** бэкенд не ответил за `proxy_read_timeout` (или `send`/`connect`).

**Что делать:**

```bash
sudo tail -5 /var/log/nginx/error.log       # upstream timed out
curl -w "ttfb:%{time_starttransfer} total:%{time_total}\n" http://127.0.0.1:8081/   # напрямую
```

Замерьте напрямую: если бэкенд отвечает 5 с, а таймаут 2 с — причина в бэкенде. Увеличивать таймаут —
временная мера, а не лечение.

---

## 6. `413 Request Entity Too Large`

**Симптом:** загрузка файла падает, в браузере — 413.

**Почему:** тело больше `client_max_body_size` (по умолчанию 1 МБ).

**Что делать:**

```bash
sudo nginx -T | grep client_max_body_size
```

Увеличить до нужного размера в `http`/`server`/`location`; для больших файлов — отдавать напрямую
в object storage, а не через приложение.

---

## 7. `SSL certificate problem: unable to get local issuer certificate`

**Симптом:** `curl` отказывается, браузер ругается на цепочку.

**Почему:** сервер не отдал intermediate, или CA самоподписанный и не в trust store, или цепочка собрана
неверно.

**Что делать:**

```bash
openssl s_client -connect host:443 -servername host -showcerts < /dev/null 2>/dev/null | grep -E '^ *[0-9]+ s:|i:'
openssl verify -CAfile /path/ca.pem /path/cert.pem
```

Для локального CA: `mkcert -install` (доверие). Для прода: собрать fullchain (leaf + intermediate).

---

## 8. `no alternative certificate subject name matches target host name`

**Симптом:** клиент видит IP/имя, которого нет в SAN.

**Почему:** сертификат выдан на другой домен; или подключились по IP, а сертификат на имя; или
wildcard не покрывает этот уровень (`*.example.com` ≠ `a.b.example.com`).

**Что делать:**

```bash
openssl x509 -in cert.crt -noout -ext subjectAltName
curl -v https://host 2>&1 | grep -i 'subject'
```

Перевыпустить с нужными SAN (`mkcert host IP "*.host"`) или подключаться по имени из SAN
(`curl --resolve host:443:IP`).

---

## 9. `ERR_TOO_MANY_REDIRECTS` (редирект по кругу)

**Симптом:** браузер/curl уходит в бесконечный 301.

**Почему:** типичный случай — приложение за прокси тоже решает «перекинуть на HTTPS», но не знает,
что клиент уже на HTTPS: нет `X-Forwarded-Proto`, и приложение видит `http`.

**Что делать:**

```bash
curl -sIL http://localhost/ | grep -E '^HTTP|^Location'
curl -k -s https://localhost/ -o /dev/null -w "%{http_code} %{redirect_url}\n"
```

Лечение: передавать `proxy_set_header X-Forwarded-Proto $scheme;` и настроить приложение доверять
прокси (`trust proxy`, `USE_X_FORWARDED_PROTO` и т.п.). Редирект должен генерировать **один** уровень.

---

## 10. `bind() to 0.0.0.0:80 failed (98: Address already in use)`

**Симптом:** `nginx -t` проходит, `reload` падает; или `systemctl status nginx` — failed.

**Почему:** порт занят (другой процесс или второй `server` с тем же `listen` и `default_server`).

**Что делать:**

```bash
sudo ss -tulpn | grep ':80 '
sudo nginx -T | grep -n 'listen 80'
```

Убрать дублирующий `server`/`default_server`, остановить занявший порт процесс. В лабах часто мешает
`default` из `sites-enabled` — `sudo rm /etc/nginx/sites-enabled/default`.

---

## 11. `duplicate default server for 0.0.0.0:80`

**Симптом:** Nginx не стартует после добавления конфига.

**Почему:** два блока с `listen 80 default_server` (например, ваш и пакетный `default`).

**Что делать:** оставить один `default_server` (или убрать флаг у своего). Проверка:
`sudo nginx -T | grep -n 'default_server'`.

---

## 12. TLS handshake failure: `wrong version number` / `unsupported protocol`

**Симптом:** `curl: (35) ... wrong version number` или `no protocols available`.

**Почему:** клиент говорит по TLS на порт, где работает HTTP (перепутали 80/443), или сервер требует
версию, которую клиент не поддерживает.

**Что делать:**

```bash
curl -v https://host:8443/ 2>&1 | head -20
openssl s_client -connect host:8443 -servername host < /dev/null 2>/dev/null | head -15
```

Проверить `listen ... ssl;` в конфиге и `ssl_protocols`. `wrong version number` почти всегда значит
«на этом порту не HTTPS».

---

## Если ничего не помогло

1. Откатитесь на снапшот и повторите шаг, где всё работало (в 90% случаев ошибка в пропущенном шаге).
2. Запишите кейс в журнал: что проверяли по слоям, где остановились.
3. Перечитайте 2.9 — там порядок диагностики «сеть → IP → DNS → TLS → приложение», который экономит
   больше всего времени.
