# 10.7. Трейсы: OpenTelemetry, Collector и Tempo

**7 часов · как найти «медленное звено» в цепочке из пяти сервисов за один запрос**

---

## 1. Зачем это

Метрика говорит «p99 вырос до 2 секунд». Логи говорят «в 14:03 было 40 таймаутов к payments». Ни то, ни другое не отвечает: **в каком месте цепочки** ушло время. Если запрос проходит через gateway → orders → payments → bank, каждая метрика видит свой кусок, и склеить их можно только по одному идентификатору.

Трейс — это и есть склейка: дерево span'ов одного запроса с длительностями. Он отвечает «где», лог — «почему»: 1.9 с в вызове `payments` — место, таймаут — причина. На собеседовании спрашивают: «что такое span», «чем head sampling отличается от tail», «зачем нужен OTel Collector, если есть SDK».

---

## 2. Теоретический базис

### Trace, span и контекст

**Trace** — весь путь запроса, идентифицируется `trace_id` (16 байт). **Span** — одна операция внутри: имя, начало, длительность, атрибуты, статус, `span_id` и `parent_span_id`. Корневой span не имеет родителя; остальные образуют дерево.

Контекст передаётся между сервисами через HTTP-заголовок **W3C `traceparent`**: `00-<trace_id>-<span_id>-01`. Получив его, следующий сервис создаёт свой span с тем же `trace_id` и `parent_span_id` — так дерево и собирается. Если заголовок потерян (нет инструментации клиента, забыли пробросить в асинхронную задачу), трейс рвётся на два независимых.

### Инструментация

**Автоматическая** — библиотека патчит фреймворк: `opentelemetry-instrument python app.py` включает Flask и `requests` без правок кода. **Ручная** — `tracer.start_as_current_span("checkout")` вокруг бизнес-операции, которую библиотека не видит.

Правила: один span на значимую операцию, имя — шаблон (`GET /orders/{id}`), атрибуты — по семантическим конвенциям (`http.request.method`, `http.response.status_code`).

### OTel Collector

Коллектор — конвейер из трёх частей: **receivers** (откуда, `otlp` на 4317/4318), **processors** (`memory_limiter`, `batch`, `tail_sampling`) и **exporters** (куда, `otlp` в Tempo).

`memory_limiter` всегда первый (защита от OOM), `batch` — последний перед экспортом (меньше сетевых вызовов). Коллектор может стоять агентом на каждом узле или шлюзом на одном: для VM достаточно шлюза.

### Сэмплирование

Хранить 100% трейсов дорого. Два подхода: **head sampling** решает в начале по `trace_id` (10%), дешево, но можно потерять медленный трейс; **tail sampling** ждёт завершения и сохраняет все ошибки и медленные, остальное — по проценту. Tail дороже по памяти, но не теряет интересное и работает, только если все span'ы трейса попадают в один коллектор.

### Tempo, Jaeger и TraceQL

**Tempo** — хранилище трейсов от Grafana: не индексирует span'ы, хранит блоки, ищет по `trace_id` и через TraceQL. **Jaeger** — исторический проект с собственным UI; концептуально то же. TraceQL — язык поиска по трейсам: `{ resource.service.name = "orders-api" }`, `{ duration > 1s }`, `{ status = error }`. Поиск по атрибутам дороже, чем по `trace_id`.

### Как читать трейс

1. Открыть корневой span и посмотреть общую длительность.
2. Найти span с наибольшим **self time** (длительность минус дети) — обычно там и проблема.
3. Проверить `status = error` и события span'а.
4. Сверить с логами по `trace_id`: в логах причина, в трейсе место.

---

## 3. Команды и синтаксис

| Команда / запрос | Что делает | Когда использовать |
|---|---|---|
| `curl -s localhost:3200/ready` | Tempo готов | после старта |
| `docker compose logs otel-collector \| grep -i error` | ошибки приёма/экспорта | трейсы не доходят |
| `{ resource.service.name = "orders-api" }` | TraceQL по сервису | все трейсы сервиса |
| `{ duration > 1s }` | TraceQL по длительности | медленные запросы |
| `{ status = error }` | TraceQL по ошибкам | разбор инцидента |
| `curl -s localhost:3200/api/traces/<trace_id>` | трейс по id | переход из логов |
| `OTEL_SERVICE_NAME=orders-api` | имя сервиса | обязательный ресурс |

---

## 4. Лабораторная работа

Стек из 10.6. Добавляем Tempo, OTel Collector и два инструментированных сервиса.

### Шаг 1. Tempo и коллектор

```yaml
# добавить в services
  tempo:
    image: grafana/tempo:2.6
    command: ["-config.file=/etc/tempo/tempo.yml"]
    volumes: ["./tempo:/etc/tempo:ro", "tempodata:/var/tempo"]
    ports: ["127.0.0.1:3200:3200"]
  otel-collector:
    image: otel/opentelemetry-collector-contrib:0.110
    command: ["--config=/etc/otel/config.yaml"]
    volumes: ["./otel:/etc/otel:ro"]
    ports: ["127.0.0.1:4317:4317", "127.0.0.1:4318:4318"]
volumes:
  tempodata:
```

```yaml
# tempo/tempo.yml
server: {http_listen_port: 3200}
distributor: {receivers: {otlp: {protocols: {grpc: {endpoint: 0.0.0.0:4317}}}}}
storage: {trace: {backend: local, local: {path: /var/tempo/blocks}, wal: {path: /var/tempo/wal}}}
```

```yaml
# otel/config.yaml
receivers:
  otlp:
    protocols:
      grpc: {endpoint: 0.0.0.0:4317}
      http: {endpoint: 0.0.0.0:4318}
processors:
  memory_limiter: {check_interval: 1s, limit_mib: 400}
  batch: {timeout: 5s, send_batch_size: 1024}
exporters:
  otlp/tempo: {endpoint: tempo:4317, tls: {insecure: true}}
  debug: {verbosity: basic}
service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlp/tempo, debug]
```

```yaml
# grafana/provisioning/datasources/ds.yaml — добавить
  - name: Tempo
    uid: tempo
    type: tempo
    url: http://tempo:3200
```

### Шаг 2. Два сервиса с инструментацией

```bash
mkdir -p ~/lab/obs/trace && cd ~/lab/obs/trace
cat > app.py <<'EOF'
import os, random, time, requests
from flask import Flask, jsonify

app = Flask(__name__)
ROLE = os.environ.get("ROLE", "orders")
PAY = os.environ.get("PAY_URL", "http://payments:8000")

@app.get("/order")
def order():
    if ROLE == "orders":
        r = requests.get(f"{PAY}/pay", timeout=5)
        return jsonify({"role": ROLE, "pay": r.status_code})
    time.sleep(random.uniform(0.01, 0.2))
    return jsonify({"role": ROLE})

app.run(host="0.0.0.0", port=8000)
EOF
printf 'FROM python:3.12-slim\nWORKDIR /app\nRUN pip install --no-cache-dir flask requests opentelemetry-distro opentelemetry-exporter-otlp \\\n && opentelemetry-bootstrap -a install\nCOPY app.py .\nCMD ["opentelemetry-instrument","python","app.py"]\n' > Dockerfile
```

```yaml
# в services
  orders:
    build: ./trace
    environment:
      ROLE: orders
      PAY_URL: http://payments:8000
      OTEL_SERVICE_NAME: orders-api
      OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-collector:4317
    ports: ["127.0.0.1:8081:8000"]
  payments:
    build: ./trace
    environment:
      ROLE: payments
      OTEL_SERVICE_NAME: payments-api
      OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-collector:4317
```

```bash
docker compose up -d --build --wait
for i in $(seq 1 20); do curl -s -o /dev/null http://127.0.0.1:8081/order; done
curl -s 127.0.0.1:3200/ready
```

**Проверка:** `ready`, в логе `otel-collector` видны принятые span'ы.

### Шаг 3. Найти трейс в Grafana

Откройте `Explore → Tempo`, запрос `{ resource.service.name = "orders-api" }`, выберите трейс.

**Проверка:** в дереве два span'а: `orders-api` (корень) и `payments-api` (ребёнок); общая длительность ≈ длительность `payments-api`, потому что orders почти всё время ждёт.

### Шаг 4. Tail sampling

```yaml
# otel/config.yaml — добавить процессор и в pipeline
processors:
  tail_sampling:
    decision_wait: 10s
    policies:
      - name: errors
        type: status_code
        status_code: {status_codes: [ERROR]}
      - name: baseline
        type: probabilistic
        probabilistic: {sampling_percentage: 10}
```

```yaml
    traces:
      receivers: [otlp]
      processors: [memory_limiter, tail_sampling, batch]
      exporters: [otlp/tempo, debug]
```

```bash
docker compose restart otel-collector
for i in $(seq 1 50); do curl -s -o /dev/null http://127.0.0.1:8081/order; done
```

**Проверка:** в Tempo есть все трейсы с ошибкой и только часть успешных — политика работает.

### Шаг 5. Сломать проброс контекста

```bash
sed -i 's/opentelemetry-bootstrap -a install/opentelemetry-bootstrap -a install \&\& pip uninstall -y opentelemetry-instrumentation-requests/' trace/Dockerfile
docker compose build orders && docker compose up -d orders
for i in $(seq 1 10); do curl -s -o /dev/null http://127.0.0.1:8081/order; done
```

**Проверка:** в Tempo вместо одного дерева — два независимых трейса: `orders-api` и `payments-api`. Заголовок `traceparent` не передаётся, дерево рассыпалось.

### Шаг 6. Уборка

```bash
docker compose down
```

---

## 5. Частые ошибки новичков

1. **100% сэмплирование в проде.** Объём растёт линейно нагрузке; через неделю кончится диск.
2. **Нет `service.name`.** Все span'ы сваливаются в `unknown_service`.
3. **Span на каждую функцию.** Трейс превращается в свалку из сотен span'ов, в которой не видно узкого места.
4. **Сырой URL в имени span.** `/orders/12345` создаёт кардинальность; нужно `GET /orders/{id}`.
5. **Забытый `batch`.** Каждый span — отдельный сетевой вызов, коллектор и сеть захлёбываются.
6. **`memory_limiter` не первым.** Без него коллектор падает по OOM при всплеске.
7. **Tail sampling на нескольких коллекторах.** Span'ы одного трейса расходятся, решение принять не над чем.
8. **Трейс без логов.** Трейс показывает место, но не причину; нужен `trace_id` в логах.

---

## 6. Сломай и почини

### Поломка 1: OTLP exporter не доставляет

```bash
docker compose logs otel-collector | grep -iE 'error|refused' | tail -10
docker compose exec orders env | grep OTEL
docker compose exec otel-collector wget -qO- http://tempo:3200/ready
```

**Симптом:** сервис работает, в Grafana трейсов нет, в логах приложения — `failed to export`.

**Разбор:** три причины. Неверный endpoint: `localhost:4317` внутри контейнера — это сам контейнер, нужен `otel-collector:4317`. Порт не тот: 4317 — gRPC, 4318 — HTTP. Коллектор не запущен. Плюс `tls: insecure: true` обязателен для локального Tempo.

**Лечение:** проверить env, `docker compose ps`, доступность коллектора из контейнера приложения (`wget -qO- http://otel-collector:13133`), затем экспортёр в конфиге коллектора. Смотреть ошибки на каждом шаге: SDK → коллектор → Tempo.

### Поломка 2: трейс рвётся на два

```bash
curl -s 127.0.0.1:8081/order > /dev/null
curl -sG 127.0.0.1:3200/api/search --data-urlencode 'tags=service.name=orders-api' | jq '.traces[0].traceID'
```

**Симптом:** в Tempo два трейса на один запрос: один с `orders-api`, второй с `payments-api`; у второго нет родителя.

**Разбор:** контекст не проброшен. Причины: клиент не инструментирован (в шаге 5 убрали `opentelemetry-instrumentation-requests`), заголовок `traceparent` теряется на прокси, работа ушла в поток/процесс без `ContextVar`, ручной HTTP-клиент не добавляет заголовок.

**Лечение:** проверить заголовки на границе (`curl -v`), включить автоинструментацию клиента, для ручных вызовов — `propagate.inject(headers)`. Признак здоровья: в дереве один корень.

---

## 7. Контрольные вопросы

<details><summary>1. Что такое трейс и span?</summary>

Трейс — весь путь запроса с общим `trace_id`. Span — одна операция: имя, время, атрибуты, статус, `span_id` и `parent_span_id`.
</details>

<details><summary>2. Как контекст передаётся между сервисами?</summary>

Заголовком W3C `traceparent` с `trace_id`, `span_id` и флагами. Получатель создаёт span-ребёнка с тем же `trace_id`.
</details>

<details><summary>3. Зачем OTel Collector, если есть SDK?</summary>

Централизует приём, батчинг, сэмплирование и экспорт; приложение не знает, куда уходят данные.
</details>

<details><summary>4. Чем head sampling отличается от tail?</summary>

Head решает в начале по `trace_id` (дешево, но теряет медленные). Tail ждёт завершения и сохраняет ошибки и медленные всегда.
</details>

<details><summary>5. Почему tail sampling требует одного коллектора?</summary>

Решение принимается по всем span'ам трейса; если они разошлись по разным экземплярам, полной картины нет.
</details>

<details><summary>6. Что такое self time?</summary>

Длительность span'а минус длительность дочерних. Показывает, сколько времени операция потратила сама, а не в вызовах.
</details>

<details><summary>7. Как связать трейс с логами?</summary>

`trace_id` в каждом логе (`|= "<trace_id>"` в Loki). Трейс даёт место, лог — причину.
</details>

<details><summary>8. Почему имя span не должно содержать URL целиком?</summary>

`/orders/12345` даёт кардинальность в хранилище трейсов; используют шаблон `GET /orders/{id}`.
</details>

<details><summary>9. Зачем `memory_limiter` первым в конвейере?</summary>

Защищает коллектор от OOM при всплеске: сбрасывает данные, а не падает вместе с приёмом.
</details>

<details><summary>10. Чем Tempo отличается от Elasticsearch для трейсов?</summary>

Tempo не индексирует span'ы: хранит блоки, быстрый поиск по `trace_id`, поиск по атрибутам — дороже.
</details>

---

## 8. Критерий готовности

- [ ] Поднял Tempo и OTel Collector, `/ready` и health-check отвечают.
- [ ] Два сервиса инструментированы, трейс виден в Grafana.
- [ ] Показал дерево span'ов и нашёл звено с максимальным self time.
- [ ] Нашёл трейс по `trace_id` из лога.
- [ ] Настроил tail sampling и объяснил, какие трейсы сохраняются всегда.
- [ ] Воспроизвёл разрыв трейса и починил проброс контекста.
- [ ] Объяснил, почему 100% сэмплирование — плохая идея.
- [ ] Сформулировал, чем трейс отличается от лога при разборе инцидента.

**Дальше:** [10.8. SLO и error budget: сколько минут можно ломаться](08-slo-burnrate.md).
