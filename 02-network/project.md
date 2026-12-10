# М2. Проект модуля: `edge-proxy`

**Артефакт: рабочий edge-слой с TLS, двумя бэкендами и разобранными инцидентами**

---

## Что это

Репозиторий `projects/edge-proxy`, который разворачивается одной командой и показывает, что вы умеете:

- поднимать reverse proxy с маршрутизацией по путям;
- терминировать TLS и делать редирект HTTP → HTTPS;
- передавать реальный IP клиента и логировать тайминги;
- воспроизводить и объяснять 502/504, а не «перезапускать на удачу».

Это же — заготовка для М9: тот же сервис потом поедет в Kubernetes через Ingress.

---

## Состав

```
edge-proxy/
  docker-compose.yml
  nginx/
    nginx.conf              # http-уровень: log_format, gzip, лимиты
    conf.d/
      00-upstreams.conf     # upstream api1 / api2
      10-http.conf          # :80 → редирект на https
      20-https.conf         # :443 ssl, http2, два location
  backends/
    backend1.py             # отвечает "backend1", отдаёт path/host/xff
    backend2.py             # то же, но "backend2"
  certs/
    .gitkeep                # сертификаты не коммитим!
    README.md               # как выпустить через mkcert
  docs/
    diagnostics.md          # три инцидента: 502, 504, TLS
  README.md
  Makefile                  # make up / down / test / certs
```

**Почему Docker Compose, а не «просто nginx на хосте»:** одинаковый запуск на любой машине и
тренировка конфигурации через файлы, а не через «я помню, что нажимал». Docker подробно будет в М5,
здесь — только как способ упаковать стенд.

---

## Требования

| # | Что должно быть | Как проверяется |
|---|---|---|
| 1 | `docker compose up -d` поднимает nginx + 2 бэкенда | `docker compose ps` — 3 сервиса healthy |
| 2 | `curl -k https://localhost/api1/x` → ответ backend1, `/api2/x` → backend2 | в ответе есть имя бэкенда |
| 3 | `curl http://localhost/` → 301 на `https://` | код 301 и `Location` |
| 4 | В логах nginx виден реальный IP и `X-Forwarded-For` | `docker compose logs nginx`, свой `log_format` |
| 5 | Бэкенд получает корректный `Host` и `X-Forwarded-Proto` | ответ бэкенда содержит эти заголовки |
| 6 | `docker compose stop backend1` → `/api1/` отдаёт 502, `/api2/` продолжает работать | коды 502 и 200 |
| 7 | Медленный бэкенд (искусственная задержка 5 с) → 504 при `proxy_read_timeout 2s` | код 504, запись в error.log |
| 8 | Сертификат выпущен `mkcert`, `openssl verify` проходит | команда из `docs` |
| 9 | `docker compose down -v` → `up -d` восстанавливает стенд | повторный запуск |
| 10 | `docs/diagnostics.md` — три разбора с реальными выводами | ручная проверка |

---

## Конфиг: ключевые места

`nginx/conf.d/00-upstreams.conf`:

```nginx
upstream api1 { server backend1:8081; }
upstream api2 { server backend2:8082; }
```

`20-https.conf`:

```nginx
server {
    listen 443 ssl;
    http2 on;
    server_name localhost mysite.test;

    ssl_certificate     /etc/nginx/certs/mysite.crt;
    ssl_certificate_key /etc/nginx/certs/mysite.key;
    ssl_protocols       TLSv1.2 TLSv1.3;

    location /api1/ {
        proxy_pass http://api1/;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Connection        "";
        proxy_connect_timeout 2s;
        proxy_read_timeout    2s;
    }

    location /api2/ {
        proxy_pass http://api2/;
        include /etc/nginx/conf.d/proxy-common.conf;   # вынести общее — правильная привычка
    }
}
```

`nginx/nginx.conf` — свой формат лога:

```nginx
log_format edge '$remote_addr - [$time_local] "$request" $status '
                'rt=$request_time urt=$upstream_response_time '
                'xff="$http_x_forwarded_for" up="$upstream_addr"';
access_log /var/log/nginx/access.log edge;
```

**Обязательное требование:** не дублировать `proxy_set_header` в каждом location — вынести в
`proxy-common.conf` через `include`. Дублирование — главная причина «в одном месте работает, в другом
нет».

---

## Как проверять (и что показать)

```bash
# 1. поднять
docker compose up -d --build
docker compose ps

# 2. маршрутизация
curl -k -s https://localhost/api1/orders
curl -k -s https://localhost/api2/users

# 3. редирект
curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" http://localhost/

# 4. заголовки на бэкенде
curl -k -s https://localhost/api1/whoami   # в ответе host/xff/proto

# 5. логи
docker compose logs --tail=5 nginx

# 6. 502
docker compose stop backend1
curl -k -s -o /dev/null -w "%{http_code}\n" https://localhost/api1/x     # 502
curl -k -s -o /dev/null -w "%{http_code}\n" https://localhost/api2/x     # 200
docker compose start backend1

# 7. 504 (медленный бэкенд запускается отдельным профилем)
docker compose --profile slow up -d slow-backend
curl -k -s -o /dev/null -w "%{http_code} %{time_total}\n" https://localhost/api3/x   # 504 ~2s

# 8. сертификат
mkcert -install
mkcert -key-file certs/mysite.key -cert-file certs/mysite.crt localhost mysite.test
openssl x509 -in certs/mysite.crt -noout -ext subjectAltName
```

---

## `docs/diagnostics.md`: три обязательных разбора

Формат: **симптом → что проверил → вывод → лечение**. С реальными вставками логов.

### 1. 502 Bad Gateway

```markdown
Симптом: /api1/ отдаёт 502, /api2/ работает.
Проверил:
  docker compose ps                 → backend1 Exited
  nginx error.log                   → connect() failed (111: Connection refused) while connecting to upstream
  curl http://127.0.0.1:8081/       → refused
Вывод: бэкенд не запущен; прокси живо, приложение нет.
Лечение: docker compose start backend1; добавить healthcheck и depends_on.
```

### 2. 504 Gateway Timeout

```markdown
Симптом: /api3/ висит 2 секунды и отдаёт 504.
Проверил:
  nginx error.log → upstream timed out (110) while reading response header
  запрос к бэкенду напрямую из контейнера → 5 секунд
  proxy_read_timeout = 2s
Вывод: бэкенд медленнее таймаута; таймаут прокси — не причина, а порог.
Лечение: профилировать бэкенд (или, как временная мера, согласовать таймауты).
```

### 3. Ошибка TLS

```markdown
Симптом: curl: (60) SSL certificate problem / hostname mismatch.
Проверил:
  openssl x509 -ext subjectAltName  → SAN не содержит запрошенный домен
  openssl verify -CAfile ...        → ok/ошибка
  curl -v                           → на каком этапе падает
Вывод: сертификат выдан на другой SAN (или самоподписанный, не установленный в trust store).
Лечение: перевыпустить через mkcert с нужными SAN; не отключать проверку.
```

---

## README: что должно быть

- Схема (Mermaid): `клиент → nginx :443 → api1/api2`.
- Как поднять (2 команды) и как проверить (5 команд).
- Где сертификаты и почему они не в Git.
- Что происходит при остановке бэкенда (ссылка на diagnostics).
- Ограничения: «это учебный стенд, нет production-grade rate limiting и WAF».

---

## Критерии приёмки

- [ ] `docker compose up -d` поднимает всё, `ps` показывает healthy.
- [ ] Маршрутизация по путям работает, префикс отрезается корректно.
- [ ] Редирект 301 на HTTPS.
- [ ] Сертификат mkcert, `openssl verify` проходит, SAN содержит нужные имена.
- [ ] `X-Forwarded-For`/`Proto` доходят до бэкенда, логи содержат `urt` и `up`.
- [ ] 502 воспроизводится и объясняется.
- [ ] 504 воспроизводится и объясняется.
- [ ] Конфиг не дублируется (общий `proxy-common.conf`).
- [ ] `docs/diagnostics.md` — три разбора с реальными строками логов.
- [ ] Секретов и ключей в Git нет (`.gitignore`), `certs/README.md` объясняет генерацию.

---

## Как это звучит на собеседовании

Вопрос: «Расскажи про инфраструктуру, которую ты собирал».

Плохо: «Настроил nginx как reverse proxy по курсу».

Хорошо: «Собрал edge-стенд в Compose: nginx терминирует TLS, маршрутизирует `/api1` и `/api2` на два
бэкенда, передаёт `X-Forwarded-*`. Таймауты выставил осознанно: `connect 2s`, `read 2s` — чтобы 504
приходил быстро, а не через 60 секунд. Отдельно воспроизвёл 502 и 504: 502 — процесс упал
(`Connection refused` в error.log), 504 — бэкенд медленнее таймаута. Вынес общие `proxy_set_header`
в include, чтобы не расходились настройки в разных location».
