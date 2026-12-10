# 2.5. HTTP/1.1, HTTP/2, HTTP/3

**5 часов · урок про коды ответов, заголовки и «кто именно вернул 502»**

---

## 1. Зачем это

HTTP — язык, на котором разговаривают браузер, балансировщик, прокси и приложение. Каждый день вы
будете смотреть на коды ответов и заголовки:

- `502` — прокси не получил ответ от бэкенда (часто «бэкенд упал»);
- `504` — бэкенд не ответил за таймаут (часто «бэкенд тормозит»);
- `401`/`403` — «не авторизован» против «авторизован, но нельзя»;
- `301` вместо `307` — и POST превращается в GET (реальная поломка при редиректах);
- `X-Forwarded-For` — почему в логах приложения адрес прокси, а не клиента.

Умение читать HTTP — это половина диагностики «сайт не работает». На собеседовании спрашивают коды,
разницу 1.1/2/3 и что происходит при `keep-alive`.

---

## 2. Теоретический базис

### Структура запроса и ответа

```
GET /api/orders?limit=10 HTTP/1.1        ← метод, путь, версия
Host: api.example.com                    ← обязателен в 1.1
Authorization: Bearer <token>
Accept: application/json
Connection: keep-alive

{тело — для POST/PUT}
```

Ответ:

```
HTTP/1.1 200 OK
Content-Type: application/json
Content-Length: 1234
Cache-Control: no-store

{...}
```

### Методы

| Метод | Идемпотентный | Безопасный | Обычно |
|---|---|---|---|
| `GET` | да | да | чтение |
| `HEAD` | да | да | только заголовки |
| `POST` | **нет** | нет | создание, действия |
| `PUT` | да | нет | полная замена |
| `PATCH` | нет | нет | частичное изменение |
| `DELETE` | да | нет | удаление |
| `OPTIONS` | да | да | CORS, возможности |

Идемпотентность важна для ретраев: повторный `PUT` безопасен, повторный `POST` может создать два заказа.

### Коды: кто их возвращает

| Код | Значение | Кто обычно |
|---|---|---|
| 200 | OK | приложение |
| 201 | Created | приложение |
| 204 | No Content | приложение |
| 301 | Moved Permanently (**кэшируется!**) | приложение/nginx |
| 302 | Found (временный) | приложение |
| 304 | Not Modified | приложение/кэш |
| 307/308 | временный/постоянный **с сохранением метода** | приложение/nginx |
| 400 | Bad Request | приложение |
| 401 | Unauthorized (нет/неверные креды) | приложение |
| 403 | Forbidden (креды есть, прав нет) | приложение/nginx |
| 404 | Not Found | приложение |
| 429 | Too Many Requests | приложение/nginx |
| 499 | Client Closed Request (**не стандарт**, nginx) | nginx |
| 500 | Internal Server Error | приложение |
| 502 | Bad Gateway | **прокси/балансировщик** |
| 503 | Service Unavailable | прокси/приложение (перегрузка) |
| 504 | Gateway Timeout | **прокси/балансировщик** |

Ключевое: **502/503/504 приходят не от приложения, а от того, кто стоит перед ним**. Поэтому искать
причину нужно в логах прокси и в состоянии бэкенда, а не в коде приложения.

### Заголовки, которые надо знать

| Заголовок | Зачем |
|---|---|
| `Host` | какой сайт запрошен (виртуальные хосты) |
| `Content-Type` | тип тела (`application/json`) |
| `Content-Length` / `Transfer-Encoding: chunked` | как определить конец тела |
| `Cache-Control`, `ETag`, `Last-Modified`, `If-None-Match` | кэширование и 304 |
| `Location` | куда редирект |
| `Set-Cookie` / `Cookie` | сессии |
| `Authorization` | токен/Basic |
| `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Real-IP` | реальный клиент за прокси |
| `Retry-After` | когда повторить (429/503) |
| `Connection` | keep-alive/close |
| `Vary` | от чего зависит кэш (например, `Accept-Encoding`) |

### Версии протокола

| | HTTP/1.1 | HTTP/2 | HTTP/3 |
|---|---|---|---|
| Транспорт | TCP | TCP | **QUIC (UDP)** |
| Мультиплексирование | нет (по одному запросу на соединение, keep-alive) | да (потоки) | да |
| Head-of-line blocking | на уровне соединения | на уровне TCP (потери блокируют все потоки) | нет TCP — блокировки на потерях нет |
| Заголовки | текст | HPACK (сжатие) | QPACK |
| Handshake | TCP+TLS | TCP+TLS | 1 RTT / 0-RTT при повторном |

Практика: HTTP/2 и HTTP/3 дают больше всего на страницах с десятками ресурсов; для API с одним
запросом разница невелика.

### Кэширование в двух словах

- `Cache-Control: max-age=3600, public` — кэшировать час.
- `no-store` — не кэшировать (секретные данные).
- `ETag` + `If-None-Match` → `304 Not Modified` — «не изменилось, бери из кэша».
- `301` кэшируется браузером надолго — поэтому «тестовый редирект» может «залипнуть» на клиенте.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `curl -v URL` | запрос/ответ с заголовками и этапами |
| `curl -I URL` | только заголовки (HEAD) |
| `curl -i URL` | заголовки + тело |
| `curl -X POST -H 'Content-Type: application/json' -d '{"a":1}' URL` | POST JSON |
| `curl -L URL` | следовать редиректам |
| `curl -w "%{http_code} %{time_total}\n" -o /dev/null -s URL` | код и время |
| `curl --http2 -v URL` | попытаться HTTP/2 (нужен TLS/ALPN) |
| `curl --http3 -v URL` | HTTP/3 (если curl собран с поддержкой) |
| `curl --resolve mysite.test:443:127.0.0.1 https://mysite.test` | подставить IP, не трогая DNS |
| `curl -k` | игнорировать проверку сертификата (только для тестов!) |
| `curl -H 'If-None-Match: "abc"' URL` | проверить 304 |
| `printf 'GET / HTTP/1.1\r\nHost: x\r\n\r\n' \| nc -w 2 127.0.0.1 8080` | сырой HTTP-запрос |

---

## 4. Лабораторная работа

### Шаг 1. Разобрать запрос руками

```bash
curl -v -o /dev/null https://example.com 2>&1 | sed -n '1,40p'
```

Найдите по порядку: `Trying`, `Connected`, `TLS`, `> GET / HTTP/2`, `< HTTP/2 200`, заголовки ответа,
`Connection #0 to host ... left intact`.

Повторите для `http://` — увидите разницу (`HTTP/1.1` и отсутствие TLS).

### Шаг 2. Коды ответов без сервера

Сырые ответы через `nc` — самый наглядный способ увидеть, что «код» — это просто текст в ответе.

```bash
# 404
(printf 'HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n'; sleep 1) | nc -l 9301 &
sleep 0.3; curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:9301/; wait

# 500
(printf 'HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\n\r\n'; sleep 1) | nc -l 9302 &
sleep 0.3; curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:9302/; wait

# 301 с Location
(printf 'HTTP/1.1 301 Moved Permanently\r\nLocation: http://127.0.0.1:9304/\r\nContent-Length: 0\r\n\r\n'; sleep 1) | nc -l 9303 &
sleep 0.3; curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:9303/; wait
```

Убедитесь: `curl` показывает ровно тот код, который вы написали. Теперь вы знаете, что «502» — это
всего лишь ответ прокси, и он не обязан приходить от приложения.

### Шаг 3. Редирект и потеря POST

```bash
cat > /tmp/redirect_server.py <<'EOF'
from http.server import BaseHTTPRequestHandler, HTTPServer

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path == "/301":
            self.send_response(301); self.send_header("Location", "/done")
        elif self.path == "/307":
            self.send_response(307); self.send_header("Location", "/done")
        else:
            self.send_response(200)
        self.send_header("Content-Length", "0"); self.end_headers()
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length", "2")
        self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a): pass

HTTPServer(("127.0.0.1", 9310), H).serve_forever()
EOF
nohup python3 /tmp/redirect_server.py > /tmp/redirect.log 2>&1 &
sleep 1

# смотрим, каким методом уходит запрос после редиректа
curl -s -o /dev/null -w "%{http_code} %{url_effective}\n" -L -X POST -d 'a=1' http://127.0.0.1:9310/301
curl -v -L -X POST -d 'a=1' http://127.0.0.1:9310/301 2>&1 | grep -E '^> (POST|GET)'
```

**Разбор:** после `301` браузер/curl переходит **GET**-ом, тело POST теряется. После `307` метод
и тело сохраняются. Поэтому «редирект на HTTPS» для API делают `308`, а не `301`.

Проверьте `307`:

```bash
curl -v -L -X POST -d 'a=1' http://127.0.0.1:9310/307 2>&1 | grep -E '^> (POST|GET)'
```

Уберите сервер: `pkill -f redirect_server.py`.

### Шаг 4. `304 Not Modified` и `ETag`

```bash
(printf 'HTTP/1.1 200 OK\r\nETag: "v1"\r\nContent-Length: 3\r\n\r\nabc'; sleep 1) | nc -l 9320 &
sleep 0.3
curl -s -D - -o /dev/null http://127.0.0.1:9320/ | head -5
wait

(printf 'HTTP/1.1 304 Not Modified\r\nETag: "v1"\r\n\r\n'; sleep 1) | nc -l 9321 &
sleep 0.3
curl -s -D - -H 'If-None-Match: "v1"' -o /dev/null http://127.0.0.1:9321/ | head -3
wait
```

**Вывод:** 304 — это «бери из кэша», тело не передаётся. Так работает кэширование статики и API
с ETag.

### Шаг 5. Keep-alive и HTTP/2

```bash
nohup python3 -m http.server 8080 > /tmp/http.log 2>&1 &
sleep 1
curl -v -s -o /dev/null http://127.0.0.1:8080/ http://127.0.0.1:8080/ 2>&1 | grep -E 'Re-using|Connected'
```

Ожидаемо: второй запрос использует существующее соединение (`Re-using existing connection`).
Это и есть keep-alive.

HTTP/2:

```bash
curl -s --http2 -v https://example.com -o /dev/null 2>&1 | grep -E 'ALPN|HTTP/2|h2'
```

Если curl собран с HTTP/2, увидите `ALPN, server accepted to use h2` и `HTTP/2 200`.

Уберите сервер: `pkill -f "http.server 8080"`.

### Шаг 6. Собрать таблицу «код → кто виноват»

В `notes/02-network/04-http-codes.md` — таблица для 10 кодов: что значит, кто возвращает, что
проверять первым. Например:

```
502 — прокси не получил ответ от бэкенда → проверить: жив ли бэкенд, логи прокси, таймауты
504 — бэкенд не ответил за таймаут → проверить: latency бэкенда, таймаут прокси
```

Эта таблица — заготовка для разбора инцидентов в М2 (502/504) и дальше.

---

## 5. Частые ошибки новичков

1. **Искать 502 в коде приложения.** 502 возвращает прокси; искать надо в логах прокси и в живости
   бэкенда.
2. **Путать 401 и 403.** 401 — «не представился/неверный токен», 403 — «представился, но прав нет».
3. **Использовать 301 для редиректа на HTTPS в API.** POST станет GET, тело потеряется (нужен 308).
4. **Забыть `Host`.** В 1.1 он обязателен; без него виртуальные хосты и TLS-SNI работают неправильно.
5. **`Content-Length` и `chunked` одновременно.** Невалидно; прокси могут отвечать 400/502.
6. **Отдавать `no-store` на статику** (или наоборот `public` на приватное). Кэширование — часть
   контракта, а не «настройка потом».
7. **`301` в тестах.** Браузер закэширует навсегда; тестовые редиректы делают `302`.
8. **Игнорировать `X-Forwarded-For`.** В логах приложения все клиенты — IP прокси; rate limiting
   и аудит ломаются.
9. **`curl -k` в продакшене.** Отключает проверку сертификата; допустимо только в лабе.
10. **Считать, что HTTP/2 «быстрее всегда».** Для одного запроса разницы нет; выигрыш — на множестве
    ресурсов и при потерях (HTTP/3).

---

## 6. Сломай и почини

### Поломка 1: редирект «съел» тело запроса

См. шаг 3. Воспроизведите оба варианта и объясните, почему в реальном API для перехода на HTTPS
используют `308`.

**Разбор в терминах прода:** клиент отправляет `POST /orders` на `http://`, получает `301` на `https://`,
переходит GET-ом без тела → `400` или «заказ не создан». В логах приложения — GET, которого не должно
быть.

### Поломка 2: «в логах приложения не те IP»

1. Поднимите простой сервер, логирующий адрес клиента:

```bash
cat > /tmp/echo_ip.py <<'EOF'
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"client": self.client_address[0],
                           "xff": self.headers.get("X-Forwarded-For")}).encode()
        self.send_response(200); self.send_header("Content-Type","application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", 9330), H).serve_forever()
EOF
nohup python3 /tmp/echo_ip.py > /tmp/echo.log 2>&1 &
sleep 1

curl -s http://127.0.0.1:9330/
curl -s -H 'X-Forwarded-For: 203.0.113.10' http://127.0.0.1:9330/
```

Первый запрос: `client` = 127.0.0.1, `xff` = null. Второй: `xff` заполнен, но `client_address` всё
равно 127.0.0.1.

**Вывод:** приложение видит адрес того, кто к нему подключился (прокси). Реальный клиент передаётся
заголовком, который прокси обязан проставлять (настроим в 2.7).

---

## 7. Контрольные вопросы

<details><summary>1. Чем 401 отличается от 403?</summary>

401 — аутентификация не пройдена (нет/неверный токен), обычно с `WWW-Authenticate`. 403 — клиент
опознан, но прав на ресурс нет.
</details>

<details><summary>2. Кто возвращает 502 и 504?</summary>

Прокси/балансировщик. 502 — получил невалидный/пустой ответ от бэкенда (или бэкенд недоступен),
504 — не дождался ответа за таймаут.
</details>

<details><summary>3. Чем 301 отличается от 307 при POST?</summary>

301/302 клиенты обычно выполняют как GET (тело теряется). 307/308 сохраняют метод и тело.
Поэтому для API — 308.
</details>

<details><summary>4. Зачем нужен `ETag` и как получается 304?</summary>

`ETag` — версия ресурса. Клиент присылает `If-None-Match`, сервер отвечает `304 Not Modified` без
тела, если версия та же. Экономит трафик.
</details>

<details><summary>5. Что такое keep-alive и зачем он?</summary>

Переиспользование одного TCP-соединения для нескольких HTTP-запросов. Экономит handshake и TLS.
Ломается при несогласованных таймаутах с балансировщиком.
</details>

<details><summary>6. Чем HTTP/2 отличается от 1.1?</summary>

Мультиплексирование потоков в одном соединении, бинарный формат, сжатие заголовков (HPACK),
приоритеты. Проблема остаётся на уровне TCP: потеря пакета блокирует все потоки.
</details>

<details><summary>7. Что даёт HTTP/3?</summary>

Работает поверх QUIC (UDP): нет TCP head-of-line blocking, быстрый handshake (0-RTT при повторе),
лучше на нестабильных сетях.
</details>

<details><summary>8. Зачем `X-Forwarded-For` и чем он опасен?</summary>

Передаёт реальный IP клиента через прокси. Опасен: заголовок можно подделать, поэтому доверять ему
можно только от доверенного прокси и перезаписывать на входе.
</details>

<details><summary>9. Что означает 304 в логах и нормально ли это?</summary>

`Not Modified` — ресурс не изменился, отдан из кэша. Нормально и полезно; много 304 на статике —
хороший знак.
</details>

<details><summary>10. Как отличить 500 от 502 по симптомам?</summary>

500 — приложение ответило ошибкой (значит, оно живо); в его логах будет трейс. 502 — приложение
не ответило корректно/недоступно; в логах прокси — ошибка соединения/парсинга ответа.
</details>

<details><summary>11. Почему `301` опасен в тестах?</summary>

Кэшируется браузером надолго; после теста клиенты продолжают ходить по редиректу, и «исправить»
это можно только сменой URL или очисткой кэша у клиентов.
</details>

<details><summary>12. Что такое `Transfer-Encoding: chunked`?</summary>

Передача тела кусками без заранее известной длины — удобно для потоковых ответов. `Content-Length`
и `chunked` не используются одновременно.
</details>

---

## 8. Критерий готовности

- [ ] Читаю `curl -v` и называю этапы: DNS, TCP, TLS, запрос, ответ.
- [ ] Объясняю 10 кодов и кто их генерирует (приложение/прокси).
- [ ] Воспроизвёл 301/307 и показал, как теряется тело POST.
- [ ] Понимаю `ETag`/`304` и зачем это нужно.
- [ ] Увидел keep-alive (`Re-using existing connection`) и HTTP/2 (`ALPN h2`).
- [ ] Объясняю, почему в логах приложения IP прокси и как это исправляется заголовками.
- [ ] Собрал таблицу «код → что проверять» в `notes/02-network/04-http-codes.md`.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [2.6. TLS и сертификаты](06-tls.md).
