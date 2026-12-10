# 10.6. Логи: Loki, Alloy и LogQL

**6 часов · почему логи нельзя индексировать как базу и что делать вместо этого**

---

## 1. Зачем это

Метрика говорит «доля 5xx выросла», но не говорит, какое исключение и на каком запросе. Логи отвечают на «почему», и в инциденте это самый частый вопрос. Проблема в том, что логи растут на порядки быстрее метрик: гигабайты в день на маленький сервис — норма. Поэтому централизованный сбор логов — это всегда компромисс между полнотой и ценой.

Loki решает задачу иначе, чем Elasticsearch: он индексирует **только метки**, а текст хранит сжатыми чанками. Отсюда его дешевизна и его главное ограничение — поиск по тексту идёт перебором, а количество меток жёстко ограничено. Понимание этого отличает «настроил сбор» от «настроил сбор, который не падает через месяц».

---

## 2. Теоретический базис

### Как устроен Loki

Loki хранит два вида данных: **индекс меток** (небольшой) и **чанки** (сжатый текст логов). Запрос сначала выбирает потоки по меткам `{job="docker", container="app"}`, затем перебирает строки и применяет фильтры. Поэтому:

- дешёвый по CPU и диску по сравнению с полнотекстовым индексом;
- медленный на больших диапазонах без узкого селектора;
- **нельзя** искать «по всем логам за месяц» без меток — это полный перебор.

### Labels и кардинальность

Поток (stream) — уникальная комбинация меток. Метки должны быть низкокардинальными: `job`, `container`, `namespace`, `level` (осторожно), `app`. Категорически нельзя: `request_id`, `user_id`, `ip`, `trace_id`, `path` с идентификатором. Каждое новое значение метки — новый поток и новые чанки; тысяча stream'ов вместо десяти убивает производительность.

Данные с высокой кардинальностью (например, `trace_id`) хранят в **structured metadata** или просто в тексте строки, а не в метках.

### Агенты: Promtail и Alloy

**Promtail** — исторический агент Loki, сейчас в режиме поддержки; новые установки делают на **Grafana Alloy**. Alloy — единый агент (метрики, логи, трейсы) с конфигом на языке Alloy: компоненты `discovery.docker` (находит контейнеры), `loki.source.docker` (читает stdout/stderr), `loki.write` (отправляет).

Альтернативы: драйвер Docker `loki` (пишет логи напрямую в Loki, без агента) и Vector как агрегатор. Для VM с Compose Alloy — самый предсказуемый вариант.

### LogQL

Три уровня запроса:

1. **Селектор потока** — обязателен: `{job="docker", container="obs-app-1"}`.
2. **Фильтры строк** — `|= "error"`, `!= "debug"`, `|~ "timeout|refused"`, `!~ "health"`.
3. **Парсеры и метрики** — `| json`, `| logfmt`, `| pattern`, затем `count_over_time`, `rate`, `sum by`, `topk`, `quantile_over_time` с `unwrap`.

Пример: `{job="docker"} | json | status >= 500` — сначала парсит JSON, потом сравнивает поле. Порядок важен: фильтр по тексту до парсера дешевле, парсер — только после сужения.

### Ретенция

Loki не удаляет данные сам: нужен `compactor` с `retention_enabled: true` и `limits_config.retention_period` (например, `168h`). Без этого диск заполнится, и Loki перестанет принимать логи. Для продакшена хранение выносят в S3, локально оставляя только индекс.

---

## 3. Команды и синтаксис

| Команда / запрос | Что делает | Когда использовать |
|---|---|---|
| `curl -s localhost:3100/ready` | Loki готов | после старта |
| `curl -s localhost:3100/loki/api/v1/labels` | какие метки есть | `{job="..."}` не находит |
| `curl -sG localhost:3100/loki/api/v1/query_range --data-urlencode 'query={job="docker"}' --data-urlencode 'limit=5'` | последние строки | быстрый взгляд |
| `curl -sG localhost:3100/loki/api/v1/series --data-urlencode 'match[]={job="docker"}'` | список потоков | проверка кардинальности |
| `{job="docker"} \|= "error"` | фильтр по тексту | поиск ошибок |
| `{job="docker"} \| json \| status >= 500` | парсинг и числовое условие | разбор 5xx |
| `sum by (path) (count_over_time({job="docker"} \| json \| status >= 500 [5m]))` | ошибки по путям | топ проблемных |
| `topk(3, sum by (path) (rate({job="docker"} \| json \| status >= 500 [5m])))` | три худших эндпоинта | приоритет |
| `quantile_over_time(0.95, {job="docker"} \| json \| unwrap ms [5m])` | p95 по полю `ms` | задержка из логов |
| `logcli query '{job="docker"}' --since=1h --limit=20` | CLI-клиент | терминал |
| `docker compose logs --since 10m app` | локальные логи | до Loki |

---

## 4. Лабораторная работа

Стек из 10.5. Добавляем Loki и Alloy, собираем логи приложения из 10.1.

### Шаг 1. Loki и Alloy в compose

```yaml
# добавить в services
  loki:
    image: grafana/loki:3.1
    command: ["-config.file=/etc/loki/loki.yml"]
    volumes: ["./loki:/etc/loki:ro", "lokidata:/loki"]
    ports: ["127.0.0.1:3100:3100"]
  alloy:
    image: grafana/alloy:1.4
    command: ["run", "/etc/alloy/config.alloy", "--server.http.listen-addr=0.0.0.0:12345"]
    volumes:
      - ./alloy/config.alloy:/etc/alloy/config.alloy:ro
      - /var/run/docker.sock:/var/run/docker.sock:ro
    ports: ["127.0.0.1:12345:12345"]
volumes:
  lokidata:
```

```yaml
# loki/loki.yml
auth_enabled: false
server: {http_listen_port: 3100}
common:
  path_prefix: /loki
  storage: {filesystem: {chunks_directory: /loki/chunks, rules_directory: /loki/rules}}
  replication_factor: 1
  ring: {kvstore: {store: inmemory}}
schema_config:
  configs:
    - from: 2024-01-01
      store: tsdb
      object_store: filesystem
      schema: v13
      index: {prefix: index_, period: 24h}
limits_config: {retention_period: 168h, allow_structured_metadata: true}
compactor:
  working_directory: /loki/compactor
  retention_enabled: true
  delete_request_store: filesystem
```

```alloy
// alloy/config.alloy
discovery.docker "c" { host = "unix:///var/run/docker.sock" }

discovery.relabel "c" {
  targets = []
  rule {
    source_labels = ["__meta_docker_container_name"]
    regex         = "/(.*)"
    target_label  = "container"
  }
}

loki.source.docker "c" {
  host          = "unix:///var/run/docker.sock"
  targets       = discovery.docker.c.targets
  relabel_rules = discovery.relabel.c.rules
  labels        = {job = "docker"}
  forward_to    = [loki.write.local.receiver]
}

loki.write "local" { endpoint { url = "http://loki:3100/loki/api/v1/push" } }
```

```bash
docker compose up -d --wait
curl -s 127.0.0.1:3100/ready
curl -s 127.0.0.1:3100/loki/api/v1/labels | jq .
```

**Проверка:** `ready`, в списке меток есть `job` и `container`.

### Шаг 2. Найти свои логи

```bash
for i in $(seq 1 50); do curl -s -o /dev/null http://127.0.0.1:8080/work; done
sleep 5
curl -sG 127.0.0.1:3100/loki/api/v1/query_range \
  --data-urlencode 'query={job="docker", container="obs-app-1"}' \
  --data-urlencode 'limit=5' | jq -r '.data.result[].values[][1]'
```

**Проверка:** в выводе — JSON-строки с `rid`, `path`, `status`, `ms`.

### Шаг 3. Разобрать JSON и отфильтровать по статусу

```logql
{job="docker"} | json | status >= 500
sum by (path) (count_over_time({job="docker"} | json | status >= 500 [10m]))
```

```bash
curl -sG 127.0.0.1:3100/loki/api/v1/query_range \
  --data-urlencode 'query={job="docker"} | json | status >= 500' \
  --data-urlencode 'limit=5' | jq -r '.data.result[].values[][1]'
```

**Проверка:** только строки с `"status": 500`; текст ошибки сохраняется целиком.

### Шаг 4. Посчитать ошибки по эндпоинтам

```bash
curl -sG 127.0.0.1:3100/loki/api/v1/query \
  --data-urlencode 'query=topk(3, sum by (path) (count_over_time({job="docker"} | json | status >= 500 [10m])))' \
  | jq -c '.data.result[] | {path: .metric.path, errors: .value[1]}'
```

**Проверка:** три пути с наибольшим числом 500-х; `/work` в топе.

### Шаг 5. Задержка из логов

```bash
curl -sG 127.0.0.1:3100/loki/api/v1/query \
  --data-urlencode 'query=quantile_over_time(0.95, {job="docker"} | json | unwrap ms [10m])' \
  | jq -c '.data.result[] | .value[1]'
```

**Проверка:** p95 близок к значению из Prometheus (10.3) — логи и метрики сходятся.

### Шаг 6. Ретенция и уборка

```bash
docker compose exec loki ls /loki/chunks | head -3
docker compose down
```

**Проверка:** чанки на месте; `retention_period: 168h` и compactor включены, иначе диск будет расти бесконечно.

---

## 5. Частые ошибки новичков

1. **Высококардинальные метки.** `trace_id` или `user_id` в метках создают поток на каждый запрос; Loki задыхается.
2. **Метка из распарсенного поля.** `level` нужно доставать `| json`, а не делать меткой; иначе кардинальность растёт с каждым значением.
3. **Поиск без селектора.** «Найти error за месяц по всем логам» — полный перебор; сначала сузить `job` и `container`.
4. **`| json` до фильтра по тексту.** Дороже: парсится всё, что можно было отсечь строкой.
5. **Нет ретенции.** Через месяц диск переполнен, Loki не принимает новые логи.
6. **Multiline-логи без настройки.** Стек-трейс разбивается на строки и ищется по одной.
7. **Сбор через `docker logs` в cron.** Дубли, пропуски, никакой связи с контейнером.
8. **Агент без доступа к `/var/run/docker.sock`.** Alloy запускается, но потоков нет — «Loki пустой».

---

## 6. Сломай и почини

### Поломка 1: Loki не собирает логи

```bash
docker compose logs alloy | tail -20
curl -s 127.0.0.1:3100/loki/api/v1/labels | jq -r '.data[]' | sort
```

**Симптом:** `ready` отвечает, но `{job="docker"}` пуст; в `labels` нет `container`.

**Разбор:** три причины. Нет прав на `docker.sock` (пользователь внутри контейнера не в группе `docker`) — Alloy пишет `permission denied`. `discovery.docker` не нашёл контейнеры — не смонтирован сокет. Метка называется иначе — фильтр не совпадает.

**Лечение:** проверить монтирование сокета, права (`docker compose exec alloy ls -l /var/run/docker.sock`), затем `loki.source.docker` и `relabel`. Правило: сначала `labels` и `series`, потом запросы.

### Поломка 2: запрос возвращает пусто

```bash
curl -sG 127.0.0.1:3100/loki/api/v1/query_range \
  --data-urlencode 'query={job="docker", container="app"} | json | status >= 500' \
  --data-urlencode 'limit=5' | jq '.data.result | length'
docker compose ps --format '{{.Name}}' | grep app
```

**Симптом:** запрос «правильный», но `result` пуст.

**Разбор:** метка `container` — это имя контейнера (`obs-app-1`), а не имя сервиса (`app`). Вторая причина — диапазон: Loki по умолчанию смотрит последний час, а логи старше. Третья — `| json` на не-JSON строке: парсер молча ничего не извлекает, и `status >= 500` не с чем сравнивать.

**Лечение:** посмотреть точные значения `container` через `/series`, расширить диапазон (`start`/`end`), проверить, что строка — валидный JSON. Для не-JSON использовать `| logfmt` или `| pattern`.

---

## 7. Контрольные вопросы

<details><summary>1. Чем Loki отличается от Elasticsearch?</summary>

Loki индексирует только метки, текст хранит сжатыми чанками. Дешевле и проще, но полнотекстовый поиск — перебор, а не индекс.
</details>

<details><summary>2. Почему метки должны быть низкокардинальными?</summary>

Каждая комбинация меток — отдельный поток и чанки. Тысячи потоков убивают производительность и память.
</details>

<details><summary>3. Что делать с `trace_id`, если его нельзя в метку?</summary>

Хранить в тексте строки или в structured metadata и искать фильтром `|= "<id>"` по узкому селектору.
</details>

<details><summary>4. Из чего состоит LogQL-запрос?</summary>

Селектор потока `{...}`, фильтры строк `|=`/`|~`, парсеры `| json`/`| logfmt`, затем агрегация (`count_over_time`, `rate`) или `unwrap` + функция.
</details>

<details><summary>5. Зачем `unwrap`?</summary>

Извлекает числовое поле из строки и позволяет считать по нему `quantile_over_time`, `avg_over_time`, `max_over_time`.
</details>

<details><summary>6. Почему логи нельзя читать без ретенции?</summary>

Объём растёт линейно, а диск — нет. Без `retention_period` и compactor Loki заполнит диск и перестанет принимать данные.
</details>

<details><summary>7. Чем Alloy лучше Promtail?</summary>

Единый агент для метрик, логов и трейсов, активная разработка; Promtail — в режиме поддержки.
</details>

<details><summary>8. Почему фильтр по тексту ставят до `| json`?</summary>

Так отсекаются строки без парсинга: дешевле по CPU и быстрее по времени ответа.
</details>

<details><summary>9. Как найти все логи одного запроса?</summary>

По `trace_id`/`rid`: `{job="docker"} |= "<id>"` — селектор узкий, фильтр по тексту точный.
</details>

<details><summary>10. Как оценить объём логов?</summary>

`sum(bytes_over_time({job="docker"}[1h]))` и размер чанков на диске; сравнивать с ретенцией и стоимостью хранения.
</details>

---

## 8. Критерий готовности

- [ ] Loki и Alloy подняты, `/ready` отвечает, метки `job` и `container` видны.
- [ ] Логи приложения находятся по селектору и фильтру `|=`.
- [ ] JSON парсится, `status >= 500` работает как числовое условие.
- [ ] Посчитал топ-3 эндпоинта по числу 500-х через `count_over_time`.
- [ ] Извлёк p95 задержки из логов через `unwrap` и сравнил с метрикой.
- [ ] Настроил `retention_period` и compactor, объяснил, что будет без них.
- [ ] Воспроизвёл обе поломки: «не собирает» и «пустой результат».
- [ ] Объяснил, почему `trace_id` не место в метках.

**Дальше:** [10.7. Трейсы: OpenTelemetry и Tempo](07-tracing-otel.md).
