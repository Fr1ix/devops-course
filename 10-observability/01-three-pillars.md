# 10.1. Три столпа: метрики, логи, трейсы

**6 часов · как за 5 минут ответить «что именно сломалось», а не «кажется, что-то не так»**

---

## 1. Зачем это

В три часа ночи приходит «сайт тормозит». Один инженер открывает четыре дашборда и не понимает, куда смотреть. Другой за минуту выясняет: «в 02:58 p99 на `/work` вырос со 120 мс до 2.4 с, ошибок нет, в логах таймауты к платёжному шлюзу, трейс показывает 1.9 с в вызове `payments`». Инструменты одинаковые — разница в том, что второй знает, **какой столп на какой вопрос отвечает**, и не ищет медленный SQL в метриках, а причину 500-й — в графике p99.

На собеседовании спрашивают базу: чем метрика отличается от лога, что такое USE и RED, почему нельзя алертить на CPU и почему средняя латентность — плохой показатель. Связывает столпы сквозной идентификатор: сервис пишет в лог `rid`, и по нему склеивается вся история.

---

## 2. Теоретический базис

### Три столпа и их вопросы

| Столп | Что это физически | Вопрос | Цена | Пример |
|---|---|---|---|---|
| Метрики | числа с метками, сэмпл раз в 15 с | **что** и **сколько** | низкая | `http_requests_total{status="500"}` = 42 |
| Логи | текстовые события с контекстом | **почему** | средняя | `{"level":"error","rid":"a1b2","msg":"timeout"}` |
| Трейсы | дерево вызовов одного запроса | **где** ушло время | высокая | `orders → payments` 1.9 с из 2.1 |

Формула: **метрики — «что», логи — «почему», трейсы — «где»**. Метрика поднимает тревогу, трейс локализует звено, лог объясняет причину.

Метрика — имя плюс метки плюс значение в момент времени; комбинация значений меток называется **серией**. Дешевизна следует из агрегации: хранится счётчик, а не событие. Отсюда два ограничения: в метку нельзя класть многозначные поля (`user_id`, `request_id`, полный URL) — это кардинальность; и нельзя восстановить детали — видно «8% ошибок», но не видно исключения. Типы: `counter`, `gauge`, `histogram`, `summary`.

### USE для ресурсов

Методология Брендана Грегга для железа и инфраструктуры:

| Ресурс | Utilization | Saturation | Errors |
|---|---|---|---|
| CPU | `1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m]))` | load average, runqueue | throttling |
| Память | `1 - MemAvailable/MemTotal` | swap in/out | OOM kills |
| Диск | заполненность | `iowait`, длина очереди | ошибки ввода-вывода |

Главное: **насыщение важнее загрузки**. CPU 90% без очереди — норма; CPU 60% с растущей очередью — инцидент. Поэтому «алерт на utilization > 80%» — алерт на причину, а не на симптом.

### RED и «золотые сигналы»

RED (Том Уилки) — для сервисов: **Rate** (запросов в секунду), **Errors** (доля неуспешных), **Duration** (время ответа, обязательно в квантилях). Это то, что чувствует пользователь, поэтому дашборд и алерты на RED шумят меньше, чем «дашборд про сервер».

«Золотые сигналы» Google — latency, traffic, errors, saturation. Отличие от RED: добавлено насыщение и требование **разделять задержку успешных и неуспешных запросов**. Успех за 2 с и мгновенный 500 — разные проблемы, смешивание скрывает обе.

### Почему среднее врёт

100 запросов: 95 по 50 мс, 5 по 2 с. Среднее 147 мс выглядит прилично, но 5% ждут 2 секунды. Смотрят квантили: p50 — типичный пользователь, p95/p99 — хвост, где живут злые проблемы. Квантили нельзя усреднять между инстансами: `avg(p99)` бессмыслен, нужен `histogram_quantile` по агрегированным бакетам.

---

## 3. Команды и синтаксис

| Команда / запрос | Что делает | Когда использовать |
|---|---|---|
| `up{job="app"}` | 1/0 — цель скрейпится | первый вопрос |
| `sum(rate(http_requests_total[1m]))` | RPS | RED: Rate |
| `sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))` | доля 5xx | RED: Errors |
| `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[5m])))` | p95 | RED: Duration |
| `docker compose logs app \| grep <rid>` | история одного запроса | корреляция |
| `curl -s -o /dev/null -w "%{http_code} %{time_total}\n" URL` | код и время снаружи | «как у пользователя» |

---

## 4. Лабораторная работа

Стенд: Ubuntu 24.04 в VirtualBox, Docker Compose, порты на `127.0.0.1` (проброс — см. README). Grafana будет в 10.5.

### Шаг 1. Сервис, который умеет рассказывать о себе

```bash
mkdir -p ~/lab/obs/app ~/lab/obs/prometheus && cd ~/lab/obs
cat > app/app.py <<'EOF'
import json, random, time, uuid
from flask import Flask, Response, request
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

app = Flask(__name__)
REQ = Counter("http_requests_total", "requests", ["path", "status"])
LAT = Histogram("http_request_duration_seconds", "latency", ["path"],
                buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5))

@app.before_request
def t0():
    request.t0, request.rid = time.time(), uuid.uuid4().hex[:8]

@app.after_request
def log(resp):
    if request.path != "/metrics":
        d = time.time() - request.t0
        LAT.labels(path=request.path).observe(d)
        REQ.labels(path=request.path, status=str(resp.status_code)).inc()
        print(json.dumps({"rid": request.rid, "path": request.path,
                          "status": resp.status_code, "ms": round(d * 1000, 1)}), flush=True)
    return resp

@app.get("/health")
def health(): return {"ok": True}

@app.get("/work")
def work():
    time.sleep(random.uniform(0.01, 0.25))
    return ({"err": "internal"}, 500) if random.random() < 0.02 else {"ok": True}

@app.get("/slow")
def slow():
    time.sleep(1.5)
    return {"ok": True}

@app.get("/metrics")
def metrics(): return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

app.run(host="0.0.0.0", port=8000)
EOF
printf 'FROM python:3.12-slim\nWORKDIR /app\nRUN pip install --no-cache-dir flask==3.0.3 prometheus-client==0.21.0\nCOPY app.py .\nEXPOSE 8000\nCMD ["python","app.py"]\n' > app/Dockerfile
```

### Шаг 2. Prometheus рядом

```yaml
# compose.yaml
name: obs
services:
  app:
    build: ./app
    ports: ["127.0.0.1:8080:8000"]
  prometheus:
    image: prom/prometheus:v2.54
    command: ["--config.file=/etc/prometheus/prometheus.yml",
              "--storage.tsdb.retention.time=7d"]
    volumes: ["./prometheus:/etc/prometheus:ro", "promdata:/prometheus"]
    ports: ["127.0.0.1:9090:9090"]
volumes:
  promdata:
```

```yaml
# prometheus/prometheus.yml
global:
  scrape_interval: 15s
scrape_configs:
  - job_name: prometheus
    static_configs: [{targets: ["localhost:9090"]}]
  - job_name: app
    static_configs: [{targets: ["app:8000"]}]
```

```bash
docker compose up -d --build --wait
curl -s 127.0.0.1:9090/-/ready && echo
```

**Проверка:** Prometheus `Ready`, цель `app` в `/targets` — `UP`.

### Шаг 3. Нагрузка и метрики

```bash
for i in $(seq 1 300); do curl -s -o /dev/null http://127.0.0.1:8080/work & done; wait
for i in $(seq 1 20); do curl -s -o /dev/null http://127.0.0.1:8080/slow & done; wait
```

В Prometheus (`127.0.0.1:9090`) выполните:

```promql
sum(rate(http_requests_total{job="app"}[1m]))
sum(rate(http_requests_total{job="app",status=~"5.."}[5m])) / sum(rate(http_requests_total{job="app"}[5m]))
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[5m])))
```

**Проверка:** RPS ≈ запросов в секунду, p95 ≈ 0.25 с, из-за `/slow` хвост к 1.5 с.

### Шаг 4. Ответить на «почему» по логам

```bash
docker compose logs --since 10m app | jq -r 'select(.status==500) | [.rid,.path,.ms] | @tsv' | tail -5
RID=$(docker compose logs app | jq -r 'select(.status==500) | .rid' | tail -1)
docker compose logs app | grep "$RID"
```

По `rid` находится ровно одна строка с `path`, `status`, `ms` — ручной трейс одного сервиса.

### Шаг 5. Собрать ответ и убрать стенд

Заполните по стенду: RPS — `sum(rate(...))`; доля ошибок — метрика RED; p95 — `histogram_quantile`; причина — лог по `rid`; место задержки — `ms` в логе (трейс будет в 10.7). Проверьте, что данные не «врут»:

```bash
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=count by (path)(http_requests_total)' | jq -c '.data.result'
docker compose down        # тома остаются
```

Видно, сколько серий у сервиса и что `/metrics` не попал в счётчик.

---

## 5. Частые ошибки новичков

1. **Смотреть на средние.** «Средняя 150 мс» при p99 в 2 с — это «95% не замечают, 5% страдают».
2. **Путать причину и симптом.** «CPU 90%» — причина; пользователю важно «ошибки выросли» и «стало медленно».
3. **Искать в метриках детали.** На «почему упал этот запрос» метрика не ответит никогда.
4. **Считать `/metrics` бизнес-трафиком.** Тогда RPS завышен на частоту скрейпов.
5. **Логи без идентификатора запроса.** Склеить цепочку из четырёх сервисов невозможно.
6. **Считать 200 успехом для латентности.** Быстрые 500-е «улучшают» p99: задержку меряют отдельно.
7. **Один дашборд на 40 панелей.** Его не читают; RED — это 4–6 графиков.
8. **Метрика с меткой `user_id`.** Кардинальность растёт неограниченно (10.9).

---

## 6. Сломай и почини

### Поломка 1: дашборд зелёный, а пользователи жалуются

Измените панель p95 так, чтобы считались только успешные запросы:

```promql
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="app",status="200"}[5m])))
```

и одновременно создайте ошибки и медленные ответы:

```bash
for i in $(seq 1 100); do curl -s -o /dev/null http://127.0.0.1:8080/work & done; wait
```

**Симптом:** доля 5xx растёт, а p95 на панели **падает** — упавшие запросы исключены, успешные остались быстрыми.

**Разбор:** латентность по успешным — половина картины; ошибка и задержка — независимые сигналы.

**Лечение:** мерить задержку по всем запросам отдельно от доли ошибок; на панели две кривые — `p95 ok` и `p95 error`.

### Поломка 2: запрос есть в метрике, но не находится в логах

Уберите из лога `rid`:

```bash
sed -i 's/"rid": request.rid, //' app/app.py
docker compose up -d --build app
for i in $(seq 1 50); do curl -s -o /dev/null http://127.0.0.1:8080/work & done; wait
```

**Симптом:** метрики показывают рост 500-х, строки в логах есть, но сопоставить их с запросом нельзя: точности до секунды при 50 запросах в секунду не хватает.

**Разбор:** без сквозного идентификатора три столпа не склеиваются — это не «мелочь логов», а отсутствие наблюдаемости.

**Лечение:** вернуть `rid` (в 10.7 — `trace_id` из контекста OTel) и отдавать клиенту в `X-Request-Id`.

---

## 7. Контрольные вопросы

<details><summary>1. На какой вопрос отвечают метрики, а на какой — логи?</summary>

Метрики — «что и сколько» (агрегированные числа). Логи — «почему»: исключение, аргумент, пользователь. Трейсы — «где» ушло время.
</details>

<details><summary>2. Что такое USE и для чего он?</summary>

Utilization, Saturation, Errors — методология для ресурсов: загрузка, очередь, ошибки. Насыщение важнее загрузки.
</details>

<details><summary>3. Что такое RED?</summary>

Rate, Errors, Duration для сервисов: запросы в секунду, доля неуспешных, время ответа.
</details>

<details><summary>4. Чем «золотые сигналы» отличаются от RED?</summary>

Добавлено насыщение и требование разделять задержку успешных и неуспешных запросов.
</details>

<details><summary>5. Почему средняя латентность — плохой показатель?</summary>

Скрывает хвост: 5% запросов по 2 с дают среднее 150 мс. График «в норме», а пользователи страдают. Нужны p95/p99.
</details>

<details><summary>6. Почему нельзя усреднять p99 между инстансами?</summary>

Квантиль нелинейна: среднее из двух p99 не равно p99 объединённой выборки. Сначала агрегируют бакеты, потом считают `histogram_quantile`.
</details>

<details><summary>7. Зачем нужен `rid` или `trace_id`?</summary>

Сквозной идентификатор связывает метрику, лог и трейс одного запроса.
</details>

<details><summary>8. Что не стоит класть в метку метрики?</summary>

`user_id`, `request_id`, полный URL, email, IP: каждая комбинация — новая серия, память и диск растут неограниченно.
</details>

<details><summary>9. Когда метрика говорит «всё хорошо», а система сломана?</summary>

Когда меряется не то: задержка только по успешным, ошибки не логируются как 5xx, таймаут на клиенте, `/health` отвечает при мёртвой зависимости.
</details>

<details><summary>10. Как за 5 минут локализовать проблему по трём столпам?</summary>

1) `up` и доля ошибок; 2) p95/p99 по эндпоинтам; 3) логи; 4) трейс по `trace_id`. Диагноз цифрами: «p99 2.4 с с 02:58, 8% 5xx, таймаут payments».
</details>

---

## 8. Критерий готовности

- [ ] Объяснил, на какой вопрос отвечает каждый столп, с примером со стенда.
- [ ] Собрал сервис с `/metrics`, `/health` и JSON-логами с `rid`.
- [ ] Поднял Prometheus, цель `app` — `UP`.
- [ ] Посчитал RPS, долю 5xx и p95 и объяснил каждый запрос.
- [ ] Нашёл строку по `rid` и восстановил путь запроса.
- [ ] Показал, что среднее скрывает хвост: сравнил среднее и p95.
- [ ] Воспроизвёл обе поломки и записал разбор в журнал ошибок.
- [ ] Сформулировал диагноз по схеме «что — где — когда — сколько».

**Дальше:** [10.2. Prometheus: pull-модель, scrape и exporters](02-prometheus.md).
