# 2.8. Балансировка нагрузки: L4 и L7

**4 часа · урок про то, куда идёт трафик, когда бэкендов больше одного**

---

## 1. Зачем это

Один бэкенд — учебный стенд. В проде их два, три, десять: ради отказоустойчивости, ради масштабирования,
ради деплоя без простоя. Как только бэкендов больше одного, появляются вопросы, на которые нужно
отвечать руками:

- почему часть запросов падает, если один бэкенд «полуживой»?
- почему пользователь «вылетает из сессии» после переключения на другой бэкенд?
- почему деплой рвёт запросы, хотя «всё в rolling update»?
- почему health-check «зелёный», а сервис не работает?

Это ровно те вопросы, что задают на собеседовании в формулировке «как сделать zero-downtime деплой».

---

## 2. Теоретический базис

### L4 против L7

| | L4 (транспортный) | L7 (прикладной) |
|---|---|---|
| Что видит | IP, порт, TCP-сессию | HTTP-метод, путь, host, заголовки, cookie |
| Примеры | IPVS, AWS NLB, HAProxy (tcp), nginx `stream` | Nginx, Envoy, ALB, Traefik, Ingress |
| Плюсы | быстро, любой протокол, дёшево | умная маршрутизация, TLS-терминация, sticky по cookie, ретраи |
| Минусы | не видит содержимого | дороже по CPU, только HTTP/HTTPS |

Правило: **маршрутизация по пути/хосту — только L7**. Если балансировщик «не видит URL», он L4,
и вопрос «почему не работает маршрут `/api`» бессмысленен.

### Алгоритмы

| Алгоритм | Как работает | Когда использовать |
|---|---|---|
| round robin | по очереди | одинаковые бэкенды, однородные запросы |
| weighted | по весам | разная мощность серверов |
| least_conn | на сервер с наименьшим числом соединений | долгие соединения, неоднородная нагрузка |
| ip_hash | по хешу IP клиента | сессии без общего хранилища (с оговорками) |
| consistent hashing | по хешу ключа (URL, user id) | кэши: важно попадать на тот же сервер |

`least_conn` — хороший дефолт для API. `ip_hash` — компромисс: при смене набора бэкендов меняется
распределение, и часть клиентов «переезжает».

### Health checks

- **Пассивные** — по реальным запросам: N ошибок за время → сервер исключается (`max_fails`,
  `fail_timeout` в Nginx, `observe` в HAProxy).
- **Активные** — отдельные проверки (`GET /health` каждые N секунд) — Nginx Plus, HAProxy, ALB, K8s probes.

**Важная тонкость:** health-check должен отвечать на вопрос «я могу обслуживать запросы?», а не
«запущен ли процесс». **Глубокий** health-check (проверяет БД, внешние API) может устроить
каскадный отказ: упавшая БД выводит из строя все бэкенды сразу, и балансировщик отдаёт 503
всем. Поэтому часто делают два эндпоинта: `/healthz` (жив ли процесс) и `/readyz` (готов ли принимать
трафик, с проверкой зависимостей, но с таймаутом и кэшем).

### Sticky sessions

Нужны, если состояние сессии хранится **на бэкенде** (в памяти). Варианты:

- cookie-based affinity (L7);
- `ip_hash` (L4/L7, грубее);
- лучше — вынести сессии в Redis/БД и убрать sticky совсем (stateless).

Sticky не спасает при падении бэкенда: сессии на нём теряются. Это не отказоустойчивость, а обход
проблемы.

### Connection draining и zero-downtime

Порядок при деплое/выводе сервера:

1. Балансировщик **перестаёт слать новое** на бэкенд.
2. Ждёт, пока завершатся активные запросы (drain timeout).
3. Только потом убивает процесс.

В Nginx это `max_fails`/`fail_timeout` + `down` у сервера, в K8s — `preStop` + `terminationGracePeriodSeconds`.
Без этого получаете 502 на каждом деплое — ровно то, что разбирали в 2.3 и 2.7.

### Где терминировать TLS

| Вариант | Плюсы | Минусы |
|---|---|---|
| На балансировщике | централизованные сертификаты, бэкенды проще | внутри сети трафик открыт (нужен mTLS при zero trust) |
| Passthrough (L4) | end-to-end шифрование | LB не видит HTTP: нет маршрутизации по пути |
| Re-encrypt | и то, и то | сложнее, двойная работа |

---

## 3. Команды и синтаксис

| Команда/директива | Что делает |
|---|---|
| `upstream api { server 127.0.0.1:8081; server 127.0.0.1:8082; }` | группа бэкендов |
| `least_conn;` / `ip_hash;` / `server ... weight=3;` | алгоритм/вес |
| `server ... max_fails=3 fail_timeout=10s;` | пассивный health check |
| `server ... down;` | вывести из балансировки вручную |
| `proxy_next_upstream error timeout http_502;` | ретрай на другой бэкенд |
| `keepalive 16;` в `upstream` | пул keep-alive соединений к бэкендам |
| `curl -s http://127.0.0.1:8080/whoami` в цикле | увидеть распределение |
| `for i in $(seq 1 10); do curl -s ...; done` | проверить RR |
| `ss -tn state established '( dport = :8081 )'` | сколько соединений на бэкенд |

---

## 4. Лабораторная работа

Понадобятся бэкенды из 2.7 (`backend1.py` на 8081, `backend2.py` на 8082) — поднимите их снова:

```bash
nohup python3 /tmp/backend1.py > /tmp/b1.log 2>&1 &
nohup python3 /tmp/backend2.py > /tmp/b2.log 2>&1 &
sleep 1
```

### Шаг 1. Round robin

```bash
sudo tee /etc/nginx/conf.d/lb.conf > /dev/null <<'EOF'
upstream api_lb {
    server 127.0.0.1:8081;
    server 127.0.0.1:8082;
}

server {
    listen 8090;
    location / {
        proxy_pass http://api_lb;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
EOF
sudo nginx -t && sudo systemctl reload nginx

for i in $(seq 1 6); do curl -s http://127.0.0.1:8090/ | head -1; done
```

Ожидаемо: чередование `backend1` / `backend2`.

### Шаг 2. Веса и `least_conn`

```bash
sudo sed -i 's|server 127.0.0.1:8081;|server 127.0.0.1:8081 weight=3;|' /etc/nginx/conf.d/lb.conf
sudo nginx -t && sudo systemctl reload nginx
for i in $(seq 1 8); do curl -s http://127.0.0.1:8090/ | head -1; done
```

Затем `least_conn`:

```bash
sudo sed -i 's|upstream api_lb {|upstream api_lb {\n    least_conn;|' /etc/nginx/conf.d/lb.conf
sudo nginx -t && sudo systemctl reload nginx
```

### Шаг 3. `ip_hash` и «липкость»

```bash
sudo sed -i 's|    least_conn;|    ip_hash;|' /etc/nginx/conf.d/lb.conf
sudo sed -i 's| weight=3;||' /etc/nginx/conf.d/lb.conf
sudo nginx -t && sudo systemctl reload nginx

for i in $(seq 1 5); do curl -s http://127.0.0.1:8090/ | head -1; done
```

Все пять запросов — на один бэкенд. Проверка с другого адреса:

```bash
curl -s --interface 192.168.56.10 http://192.168.56.10:8090/ | head -1
curl -s --interface 127.0.0.1 http://127.0.0.1:8090/ | head -1
```

(Адреса должны быть вашими; если `--interface` не срабатывает, используйте второй адрес на интерфейсе
из лабы 2.2.)

**Вывод:** липкость привязана к IP клиента. За NAT (офис, мобильный оператор) тысячи клиентов
получат один бэкенд — это перекос. Ещё аргумент за stateless и общее хранилище сессий.

### Шаг 4. Пассивный health check и отказ

```bash
pkill -f backend2.py
sleep 1
for i in $(seq 1 6); do curl -s -o /dev/null -w "%{http_code} " http://127.0.0.1:8090/; done; echo
sudo tail -3 /var/log/nginx/error.log
```

Ожидаемо: часть запросов сначала даёт 502, затем Nginx исключает бэкенд (`max_fails`) и отдаёт 200
с живого. Это и есть пассивная проверка «по факту ошибок».

Включаем и смотрим явно:

```bash
sudo sed -i 's|server 127.0.0.1:8082;|server 127.0.0.1:8082 max_fails=2 fail_timeout=10s;|' /etc/nginx/conf.d/lb.conf
sudo nginx -t && sudo systemctl reload nginx
```

Верните бэкенд: `nohup python3 /tmp/backend2.py > /tmp/b2.log 2>&1 &` — и подождите `fail_timeout`,
пока Nginx снова начнёт на него ходить.

### Шаг 5. Ручной вывод из балансировки (`down`)

```bash
sudo sed -i 's|server 127.0.0.1:8082 max_fails=2 fail_timeout=10s;|server 127.0.0.1:8082 down;|' /etc/nginx/conf.d/lb.conf
sudo nginx -t && sudo systemctl reload nginx
for i in $(seq 1 4); do curl -s http://127.0.0.1:8090/ | head -1; done
```

Все запросы — на 8081. Это «канареечный» способ убрать сервер без правки кода: `down`, подождать
дренаж, обновить, вернуть.

### Шаг 6. Посчитать соединения

```bash
sudo ss -tn state established | awk '{print $4}' | grep -oE ':808[0-9]' | sort | uniq -c
```

Покажет, сколько установленных соединений к каждому порту — полезно при `least_conn` и при диагностике
«один бэкенд перегружен».

---

## 5. Частые ошибки новичков

1. **Ожидать, что L4-балансировщик маршрутизирует по пути.** Не может: он не видит HTTP.
2. **Глубокий health-check на все зависимости.** Упавшая БД выводит все бэкенды → каскадный 503.
3. **Использовать `ip_hash` вместо общего хранилища сессий.** За NAT — перекос, при смене состава —
   «вылеты».
4. **Деплой без дренажа.** Убить процесс сразу → 502 у пользователей. Нужен `preStop`/drain.
5. **Ретраи без ограничений.** `proxy_next_upstream` + клиентский retry → лавина. Ограничивать.
6. **Одинаковые веса при разной мощности серверов.** Один перегружен, второй простаивает.
7. **Балансировать stateless и sticky одновременно «на всякий случай».** Лишняя сложность.
8. **Забыть про keep-alive к бэкендам.** Лишние handshake, рост задержек.
9. **Игнорировать `upstream_response_time`.** Без него не видно, какой бэкенд тормозит.
10. **Считать, что LB решает проблему медленного бэкенда.** Нет: он только распределяет.

---

## 6. Сломай и почини

### Поломка 1: «полуживой» бэкенд

1. Оставьте оба бэкенда, но «сломайте» один — например, подмените ответ:

```bash
cat > /tmp/backend2_broken.py <<'EOF'
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body=b"broken\n"
        self.send_response(500); self.send_header("Content-Length",str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self,*a): pass
HTTPServer(("127.0.0.1",8082),H).serve_forever()
EOF
pkill -f backend2.py; sleep 0.5
nohup python3 /tmp/backend2_broken.py > /tmp/b2b.log 2>&1 &
sleep 1

for i in $(seq 1 6); do curl -s -o /dev/null -w "%{http_code} " http://127.0.0.1:8090/; done; echo
```

Ожидаемо: половина запросов — `500` (пассивный health-check не срабатывает, потому что соединение
успешно, а ответ 5xx). Nginx по умолчанию не считает 500 «отказом бэкенда», если не указать
`proxy_next_upstream http_500 http_502`.

2. Добавьте:

```bash
sudo sed -i 's|proxy_set_header Host $host;|proxy_set_header Host $host;\n        proxy_next_upstream error timeout http_500 http_502;|' /etc/nginx/conf.d/lb.conf
sudo nginx -t && sudo systemctl reload nginx
for i in $(seq 1 6); do curl -s -o /dev/null -w "%{http_code} " http://127.0.0.1:8090/; done; echo
```

**Вывод:** «полуживой» бэкенд опаснее мёртвого — он проходит health-check и отдаёт ошибки.
Решение — ретрай на другой бэкенд (с ограничением) или активные проверки, проверяющие **содержание**
ответа.

### Поломка 2: sticky не работает

1. Включите `ip_hash` (шаг 3) и проверьте: с одного IP — один бэкенд.
2. Теперь добавьте бэкенд (третий) — распределение изменится, «сессии» части клиентов уедут.

**Вывод:** `ip_hash` не «приклеивает навсегда»: при изменении состава бэкендов хеш пересчитывается.
Поэтому sticky на IP — временное решение; правильно — вынести состояние.

Уборка: вернуть `down` убрать, оставить два бэкенда, `sudo rm /etc/nginx/conf.d/lb.conf`, `nginx -t`,
`reload`.

---

## 7. Контрольные вопросы

<details><summary>1. Чем L4-балансировщик отличается от L7?</summary>

L4 работает с IP/портом и TCP-сессией, не разбирая приложение; L7 разбирает HTTP (путь, host, cookie)
и умеет маршрутизацию, TLS-терминацию, ретраи по коду ответа.
</details>

<details><summary>2. Почему `ip_hash` — компромисс, а не решение?</summary>

Привязка к IP: за NAT много клиентов попадает на один бэкенд; при изменении набора бэкендов
пересчитывается хеш и часть клиентов «переезжает». Правильнее — общее хранилище сессий.
</details>

<details><summary>3. Чем пассивный health check отличается от активного?</summary>

Пассивный — по реальным ошибкам (`max_fails`/`fail_timeout`). Активный — отдельные проверки
`/health` по расписанию (Nginx Plus, HAProxy, ALB, K8s probes).
</details>

<details><summary>4. Чем опасен глубокий health-check?</summary>

Если он проверяет БД/внешние зависимости, их падение выводит из строя все бэкенды сразу — балансировщик
начинает отдавать 503 всем. Нужны раздельные `healthz`/`readyz` и таймауты.
</details>

<details><summary>5. Что такое connection draining?</summary>

Вывод бэкенда из балансировки с ожиданием завершения активных запросов. Без него деплой рвёт
соединения и даёт 502.
</details>

<details><summary>6. Почему «полуживой» бэкенд опаснее упавшего?</summary>

Он отвечает (соединение устанавливается), поэтому пассивная проверка не исключает его, а пользователи
получают 5xx. Нужны ретраи по коду или проверки содержимого.
</details>

<details><summary>7. Где терминировать TLS и что при этом теряется?</summary>

На LB — удобно, но внутри сети трафик открыт; passthrough — end-to-end шифрование, но нет маршрутизации
по HTTP. Re-encrypt — компромисс.
</details>

<details><summary>8. Что такое consistent hashing и зачем он для кэшей?</summary>

Распределение по хешу ключа: при изменении числа серверов переезжает минимум ключей. Важно для
кэшей — иначе при масштабировании кэш «обнуляется».
</details>

<details><summary>9. Как проверить, на какой бэкенд ушёл запрос?</summary>

Логировать имя бэкенда в ответе/логе (`$upstream_addr` в Nginx), `curl` в цикле, `ss -tn` по портам,
`upstream_response_time` в access-логе.
</details>

<details><summary>10. Почему keep-alive к бэкендам важен?</summary>

Без него каждый запрос — новый TCP-handshake (и TLS, если есть): лишние задержки и нагрузка.
`keepalive N` в `upstream` + `proxy_http_version 1.1` + `Connection ""`.
</details>

---

## 8. Критерий готовности

- [ ] Объясняю, что видит L4 и что L7, и почему маршрут по пути невозможен на L4.
- [ ] Настроил `upstream` из двух бэкендов и увидел round robin в цикле `curl`.
- [ ] Проверил веса, `least_conn` и `ip_hash` — и объяснил ограничения последнего.
- [ ] Убил бэкенд и увидел, как Nginx исключает его после `max_fails`.
- [ ] Показал «полуживой» бэкенд (500) и починил через `proxy_next_upstream`.
- [ ] Убрал бэкенд через `down` и объяснил, как это делается при деплое.
- [ ] Понимаю, зачем `preStop`/drain и как это связано с 502 при релизе.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [2.9. Диагностика сети: тайминги, `tcpdump`, MTU](09-network-diagnostics.md).
