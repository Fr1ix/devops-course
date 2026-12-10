# 2.7. Nginx как reverse proxy

**5 часов · самый практический урок модуля: reverse proxy есть почти в каждом проде**

---

## 1. Зачем это

Nginx в проде встречается в трёх ролях, и все три вы будете настраивать:

1. **Reverse proxy** — принимает запросы, проксирует их на приложение (часто на `127.0.0.1:8080`).
2. **TLS-терминатор** — расшифровывает HTTPS, дальше внутри сети идёт HTTP.
3. **Точка входа с балансировкой** — несколько бэкендов, таймауты, лимиты, gzip.

И почти все инциденты «сайт не работает» проходят через него: `502 Bad Gateway`, `504 Gateway Timeout`,
`413 Request Entity Too Large`, обрезанные тела запросов, «в логах приложения IP прокси».

После этого урока вы сможете собрать полноценный edge-слой: HTTP → редирект на HTTPS → терминация
TLS → два бэкенда по путям → реальный IP клиента в логах → 502/504 с понятной причиной.

---

## 2. Теоретический базис

### Архитектура и файлы

- **master/worker**: master читает конфиг, worker'ы обрабатывают соединения.
- Основной конфиг: `/etc/nginx/nginx.conf` (в нём `include /etc/nginx/conf.d/*.conf;`
  и `include /etc/nginx/sites-enabled/*;`).
- Сайты: `/etc/nginx/sites-available/<name>` + симлинк в `sites-enabled/` (Ubuntu-конвенция).
  Можно и просто `conf.d/*.conf`.

### Структура конфига

```nginx
http {
    # общие настройки: log_format, gzip, keepalive, include mime.types

    server {                       # виртуальный хост
        listen 8080;
        server_name mysite.test;

        location / {               # правила для путей
            root /var/www/html;
            try_files $uri $uri/ /index.html;
        }
    }
}
```

`location` матчится по приоритету:

| Тип | Пример | Приоритет |
|---|---|---|
| точное | `location = /health` | 1 |
| префикс с `^~` | `location ^~ /static/` | 2 |
| регулярка `~` / `~*` | `location ~ \.php$` | 3 |
| обычный префикс | `location /api/` | 4 (самый длинный побеждает) |

### `proxy_pass`: главная ловушка

```nginx
location /api1/ {
    proxy_pass http://127.0.0.1:8081/;    # со слешем на конце — префикс ОТРЕЗАЕТСЯ
}
location /api2/ {
    proxy_pass http://127.0.0.1:8082;     # без слеша — путь передаётся целиком
}
```

Запрос `/api1/orders`:

- первый вариант → бэкенд получает `/orders`;
- второй → бэкенд получает `/api2/orders`.

Это классика «404 на бэкенде»: путь пришёл не тот.

### Заголовки для реального клиента

```nginx
proxy_set_header Host              $host;
proxy_set_header X-Real-IP         $remote_addr;
proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_http_version 1.1;
proxy_set_header Connection        "";
```

- `Host` — чтобы приложение знало, какой домен запрошен (важно для редиректов и cookie).
- `X-Forwarded-For` — цепочка IP; `$proxy_add_x_forwarded_for` добавляет клиента к существующему.
- `Connection: ""` + `1.1` — включает keep-alive до бэкенда (по умолчанию Nginx ходит по 1.0
  и закрывает соединения).

### Почему 502 и 504

| Код | Что случилось | Что в `error.log` |
|---|---|---|
| 502 | Nginx не смог получить валидный ответ | `connect() failed (111: Connection refused)`, `upstream prematurely closed connection` |
| 504 | Бэкенд не ответил за `proxy_read_timeout` | `upstream timed out (110: Connection timed out)` |
| 413 | Тело больше `client_max_body_size` | — |
| 499 | Клиент ушёл, не дождавшись (nginx-специфичный) | — |

Таймауты:

```nginx
proxy_connect_timeout 2s;
proxy_send_timeout    10s;
proxy_read_timeout    10s;
```

`proxy_read_timeout` — время между чтениями, а не «общее время ответа»: медленный, но постоянно
отдающий данные бэкенд не упадёт в 504.

### Балансировка и health checks

```nginx
upstream api {
    least_conn;
    server 127.0.0.1:8081 max_fails=3 fail_timeout=10s;
    server 127.0.0.1:8082 max_fails=3 fail_timeout=10s;
}
```

- Алгоритмы: `round_robin` (по умолчанию), `least_conn`, `ip_hash`.
- Пассивные health checks: `max_fails`/`fail_timeout` — Nginx исключает бэкенд после N ошибок.
- Активные проверки — в Nginx Plus (или через отдельный `/health` + мониторинг).

### Лимиты и gzip

```nginx
client_max_body_size 10m;

limit_req_zone $binary_remote_addr zone=api:10m rate=10r/s;
limit_conn_zone $binary_remote_addr zone=conn:10m;

location /api/ {
    limit_req zone=api burst=20 nodelay;
    limit_conn conn 20;
}
```

`limit_req` отдаёт `503` при превышении (можно настроить `limit_req_status 429`).

### TLS-терминация

```nginx
server {
    listen 8080;
    server_name mysite.test;
    return 301 https://$host:8443$request_uri;
}

server {
    listen 8443 ssl;
    http2 on;
    server_name mysite.test;

    ssl_certificate     /etc/nginx/tls/mysite.crt;
    ssl_certificate_key /etc/nginx/tls/mysite.key;
    ssl_protocols       TLSv1.2 TLSv1.3;
    ...
}
```

Порт `8443` здесь потому, что 443 может быть занят; в проде — `listen 443 ssl; http2 on;`.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `nginx -t` | **проверить конфиг** (обязательно перед reload) |
| `nginx -T` | вывести итоговый конфиг со всеми include |
| `systemctl reload nginx` / `nginx -s reload` | применить без простоя |
| `systemctl restart nginx` | перезапуск (рвёт соединения; нужен редко) |
| `tail -f /var/log/nginx/error.log` | ошибки (тут причины 502/504) |
| `tail -f /var/log/nginx/access.log` | запросы (коды, время, upstream) |
| `curl -H 'Host: mysite.test' http://127.0.0.1:8080/` | проверить виртуальный хост без DNS |
| `curl --resolve mysite.test:8443:127.0.0.1 https://mysite.test:8443/` | TLS-проверка без DNS |
| `nginx -s quit` | корректная остановка |

---

## 4. Лабораторная работа

### Шаг 1. Два бэкенда

```bash
mkdir -p ~/lab/edge && cd ~/lab/edge

# бэкенд 1
cat > /tmp/backend1.py <<'EOF'
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"backend1 path={self.path} host={self.headers.get('Host')} xff={self.headers.get('X-Forwarded-For')}\n".encode()
        self.send_response(200); self.send_header("Content-Type","text/plain")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self,*a): pass
HTTPServer(("127.0.0.1",8081),H).serve_forever()
EOF

# бэкенд 2 (тот же код, другой порт и текст)
sed 's/backend1/backend2/; s/8081/8082/' /tmp/backend1.py > /tmp/backend2.py

nohup python3 /tmp/backend1.py > /tmp/b1.log 2>&1 &
nohup python3 /tmp/backend2.py > /tmp/b2.log 2>&1 &
sleep 1
curl -s http://127.0.0.1:8081/x; curl -s http://127.0.0.1:8082/y
```

### Шаг 2. Конфиг реверс-прокси

```bash
sudo tee /etc/nginx/sites-available/edge > /dev/null <<'EOF'
upstream api1 { server 127.0.0.1:8081; }
upstream api2 { server 127.0.0.1:8082; }

server {
    listen 8080;
    server_name mysite.test;

    location /api1/ {
        proxy_pass http://api1/;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Connection        "";
        proxy_connect_timeout 2s;
        proxy_read_timeout    5s;
    }

    location /api2/ {
        proxy_pass http://api2/;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header Connection        "";
    }

    location /health {
        add_header Content-Type text/plain;
        return 200 "ok\n";
    }
}
EOF

sudo ln -sf /etc/nginx/sites-available/edge /etc/nginx/sites-enabled/edge
sudo rm -f /etc/nginx/sites-enabled/default      # чтобы не мешал на 80
sudo nginx -t
sudo systemctl reload nginx
```

Проверка:

```bash
curl -s http://127.0.0.1:8080/api1/orders
curl -s http://127.0.0.1:8080/api2/users
curl -s http://127.0.0.1:8080/health
```

Обратите внимание на строку `path=`: `/orders` и `/users` — префикс `/apiN/` отрезан (потому что
в `proxy_pass` есть слеш). Это и есть та самая ловушка.

### Шаг 3. Реальный IP клиента в логах

Сначала добавим свой формат лога:

```bash
sudo tee /etc/nginx/conf.d/log-format.conf > /dev/null <<'EOF'
log_format main '$remote_addr - [$time_local] "$request" $status '
                'body=$body_bytes_sent rt=$request_time '
                'urt=$upstream_response_time xff="$http_x_forwarded_for" ua="$http_user_agent"';
access_log /var/log/nginx/access.log main;
EOF
sudo nginx -t && sudo systemctl reload nginx

curl -s -o /dev/null http://127.0.0.1:8080/api1/test
sudo tail -1 /var/log/nginx/access.log
```

Затем проверим, что бэкенд видит `X-Forwarded-For`:

```bash
curl -s http://127.0.0.1:8080/api1/echo
# в ответе: xff=127.0.0.1
```

### Шаг 4. Воспроизвести 502

```bash
pkill -f backend1.py
sleep 1
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/api1/x
sudo tail -3 /var/log/nginx/error.log
```

Ожидаемо: `502` и в `error.log` — `connect() failed (111: Connection refused) while connecting to upstream`.

**Вывод:** 502 = прокси не достучался до бэкенда. Смотреть: жив ли процесс, слушает ли порт
(`ss -tulpn | grep 8081`), совпадает ли порт в конфиге.

Верните бэкенд: `nohup python3 /tmp/backend1.py > /tmp/b1.log 2>&1 &`.

### Шаг 5. Воспроизвести 504

```bash
cat > /tmp/slow_backend.py <<'EOF'
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(8)
        body=b"slow\n"
        self.send_response(200); self.send_header("Content-Length",str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self,*a): pass
HTTPServer(("127.0.0.1",8083),H).serve_forever()
EOF
nohup python3 /tmp/slow_backend.py > /tmp/slow.log 2>&1 &
sleep 1

# добавим location /slow/ с коротким таймаутом
sudo tee /etc/nginx/conf.d/slow.conf > /dev/null <<'EOF'
server {
    listen 8085;
    location /slow/ {
        proxy_pass http://127.0.0.1:8083/;
        proxy_connect_timeout 2s;
        proxy_read_timeout 2s;
    }
}
EOF
sudo nginx -t && sudo systemctl reload nginx

time curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8085/slow/
sudo tail -3 /var/log/nginx/error.log
```

Ожидаемо: через ~2 секунды `504`, в `error.log` — `upstream timed out (110: Connection timed out)
while reading response header from upstream`.

**Вывод:** 504 = бэкенд не ответил вовремя. Смотреть: `upstream_response_time` в access-логе (если
есть), latency бэкенда, таймаут. Увеличивать таймаут — не лечение, а отсрочка.

Уборка: `pkill -f slow_backend.py; sudo rm /etc/nginx/conf.d/slow.conf; sudo nginx -t && sudo systemctl reload nginx`.

### Шаг 6. TLS-терминация и редирект

```bash
# сертификаты из 2.6
sudo mkdir -p /etc/nginx/tls
sudo cp ~/lab/tls/mysite.crt ~/lab/tls/mysite.key /etc/nginx/tls/
sudo chmod 600 /etc/nginx/tls/mysite.key

sudo tee -a /etc/nginx/sites-available/edge > /dev/null <<'EOF'

server {
    listen 8443 ssl;
    http2 on;
    server_name mysite.test;

    ssl_certificate     /etc/nginx/tls/mysite.crt;
    ssl_certificate_key /etc/nginx/tls/mysite.key;
    ssl_protocols       TLSv1.2 TLSv1.3;

    location /api1/ { proxy_pass http://api1/; }
}
EOF
sudo nginx -t && sudo systemctl reload nginx

curl -s -o /dev/null -w "%{http_code}\n" --resolve mysite.test:8443:127.0.0.1 https://mysite.test:8443/api1/tls
```

Редирект HTTP→HTTPS (на отдельном порту, чтобы не мешать лабе):

```bash
sudo tee /etc/nginx/conf.d/redirect.conf > /dev/null <<'EOF'
server {
    listen 8086;
    server_name mysite.test;
    return 301 https://$host:8443$request_uri;
}
EOF
sudo nginx -t && sudo systemctl reload nginx

curl -s -o /dev/null -w "%{http_code} -> %{redirect_url}\n" http://127.0.0.1:8086/api1/x
```

### Шаг 7. Gzip и лимит тела

```bash
sudo tee /etc/nginx/conf.d/limits.conf > /dev/null <<'EOF'
gzip on;
gzip_types text/plain text/css application/json application/javascript;
gzip_min_length 100;

client_max_body_size 1m;
EOF
sudo nginx -t && sudo systemctl reload nginx

# тело больше лимита — 413
dd if=/dev/zero of=/tmp/big.bin bs=1M count=2 status=none
curl -s -o /dev/null -w "%{http_code}\n" -X POST --data-binary @/tmp/big.bin http://127.0.0.1:8080/api1/upload
```

Ожидаемо: `413`. Лечение — `client_max_body_size` под реальные нужды (или отдача больших файлов
напрямую в storage, а не через приложение).

### Шаг 8. Посмотреть итоговый конфиг

```bash
sudo nginx -T | grep -A5 "listen 8080"
sudo nginx -T | wc -l
```

`nginx -T` — самый быстрый способ понять, что реально применилось (все include раскрыты).

---

## 5. Частые ошибки новичков

1. **`proxy_pass` без/со слешем не осознанно.** Путь на бэкенде приходит не тот → 404. Правило:
   смотрите, что реально пришло (`path` в ответе), а не гадайте.
2. **Забыть `proxy_set_header Host $host`.** Приложение делает редиректы на внутренний хост/порт.
3. **Не передавать `X-Forwarded-For`.** В логах приложения все клиенты — прокси; ломаются rate limit
   и аудит.
4. **Не включить keep-alive до бэкенда** (`proxy_http_version 1.1` + `Connection ""`). Лишние
   handshake на каждый запрос.
5. **Искать 502 в коде приложения.** 502 — это Nginx; в `error.log` прямо написано `Connection refused`.
6. **Увеличивать `proxy_read_timeout` «чтобы не было 504».** Это отсрочка; причина — медленный бэкенд.
7. **`reload` без `nginx -t`.** Опечатка в конфиге — и Nginx не подхватит изменения (или упадёт при restart).
8. **Правка `sites-enabled` вместо `sites-available`.** Симлинк перезаписан — потеряли конфиг.
9. **Забыть `client_max_body_size`** → 413 на загрузке файлов, при этом в приложении всё «нормально».
10. **`limit_req` без `burst`** → легитимные всплески получают 503. И `limit_req_status` по умолчанию
    503, а не 429.
11. **TLS-ключ с правами 644.** Ключ должен быть `600` и принадлежать `root` (Nginx читает как root
    на старте).
12. **`listen 443` без `ssl`** → «HTTP на HTTPS-порту», клиент получает битый ответ.

---

## 6. Сломай и почини

### Поломка 1: конфиг, который не применяется

```bash
sudo cp /etc/nginx/sites-available/edge /tmp/edge.bak
sudo sed -i 's/location \/health {/location \/health { ;%#$/' /etc/nginx/sites-available/edge
sudo nginx -t
sudo systemctl reload nginx
```

`nginx -t` покажет файл и строку с ошибкой; `reload` откажется применять (старый конфиг продолжает
работать — это плюс Nginx).

**Лечение:**

```bash
sudo cp /tmp/edge.bak /etc/nginx/sites-available/edge
sudo nginx -t && sudo systemctl reload nginx
```

**Вывод:** `nginx -t` перед каждым reload — правило. И бэкап конфига перед правкой.

### Поломка 2: 502, которого «не должно быть»

1. Убейте бэкенд (`pkill -f backend2.py`) — получите 502 на `/api2/`.
2. Восстановите, но **на другом порту** (`sed -i 's/8082/8092/' /tmp/backend2.py` и запустите).
3. `curl` снова 502, хотя процесс жив.

**Разбор:** Nginx ходит на порт 8082, а бэкенд слушает 8092. Симптом тот же, причина другая.
Диагностика: `ss -tulpn | grep 808`, сверить с конфигом, `error.log`.

**Вывод:** «502» — это всегда «прокси не получил ответ», а не «приложение сломалось». Дальше — три
проверки: процесс жив → порт совпадает → приложение отвечает локально.

---

## 7. Контрольные вопросы

<details><summary>1. Чем отличается `proxy_pass http://host/` от `http://host`?</summary>

Со слешем на конце префикс `location` отрезается (`/api/x` → `/x`), без слеша путь передаётся
целиком. Отсюда 404 на бэкенде.
</details>

<details><summary>2. Что такое 502 и где искать причину?</summary>

Прокси не получил валидный ответ от бэкенда. Причина — в `/var/log/nginx/error.log` (Connection
refused, upstream prematurely closed) и в состоянии бэкенда (процесс, порт, ответ локально).
</details>

<details><summary>3. Что такое 504 и как отличить от 502?</summary>

504 — бэкенд не ответил за `proxy_read_timeout` (таймаут). 502 — ответа не было вовсе/он битый.
В обоих случаях смотреть error.log и время ответа бэкенда.
</details>

<details><summary>4. Зачем `X-Forwarded-For` и как его проставлять?</summary>

Чтобы приложение знало реальный IP клиента: `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for`
(добавляет к существующей цепочке). Доверять заголовку можно только от своего прокси.
</details>

<details><summary>5. Почему `proxy_http_version 1.1` и `Connection ""`?</summary>

Nginx по умолчанию ходит на бэкенд по HTTP/1.0 и закрывает соединение. `1.1` + пустой `Connection`
включают keep-alive — меньше TCP-handshake на каждый запрос.
</details>

<details><summary>6. Что делает `nginx -t` и `nginx -T`?</summary>

`-t` — проверка конфигурации без применения (обязательно перед reload). `-T` — вывести итоговый
конфиг со всеми `include`, чтобы понять, что реально применилось.
</details>

<details><summary>7. Как настроить балансировку между двумя бэкендами?</summary>

`upstream api { least_conn; server 127.0.0.1:8081 max_fails=3 fail_timeout=10s; server ...:8082; }`
и `proxy_pass http://api;`. Пассивные проверки — `max_fails`/`fail_timeout`.
</details>

<details><summary>8. Что означает 413 и как это исправить?</summary>

Тело запроса больше `client_max_body_size`. Увеличить лимит или не проксировать большие файлы через
приложение (отдавать напрямую в object storage).
</details>

<details><summary>9. Как сделать редирект HTTP → HTTPS?</summary>

Отдельный `server` на 80 с `return 301 https://$host$request_uri;`. Для API, где важны POST,
используют 308 (сохраняет метод и тело).
</details>

<details><summary>10. Какие заголовки безопасности стоит добавить?</summary>

`Strict-Transport-Security` (HSTS), `X-Content-Type-Options: nosniff`, `X-Frame-Options`/`frame-ancestors`,
`Referrer-Policy`, `Content-Security-Policy` (аккуратно). Подробнее — в М11.
</details>

<details><summary>11. Почему `limit_req` возвращает 503, а не 429?</summary>

Это поведение Nginx по умолчанию; меняется директивой `limit_req_status 429`. Семантически 429
корректнее для rate limit.
</details>

<details><summary>12. Что произойдёт при `reload` и чем это лучше `restart`?</summary>

`reload` применяет конфиг без разрыва соединений: старые worker'ы дорабатывают, новые стартуют с новым
конфигом. `restart` рвёт всё (и на короткое время сервис недоступен).
</details>

---

## 8. Критерий готовности

- [ ] Поднял два бэкенда и два `location` с разными префиксами.
- [ ] Объяснил и проверил разницу `proxy_pass` со слешем и без.
- [ ] Настроил передачу `Host`, `X-Real-IP`, `X-Forwarded-For` и увидел их на бэкенде.
- [ ] Настроил `log_format` с `$upstream_response_time` и `$http_x_forwarded_for`.
- [ ] Воспроизвёл 502 (убить бэкенд) и 504 (медленный бэкенд), нашёл строки в `error.log`.
- [ ] Сделал TLS-терминацию на 8443 и редирект 301 на HTTPS.
- [ ] Настроил gzip и `client_max_body_size`, получил 413.
- [ ] Проверил `nginx -T` и понял, что реально применилось.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [2.8. Балансировка L4/L7](08-balancing.md).
