# 10.5. Grafana: дашборд как код

**5 часов · почему дашборд, собранный мышкой, исчезает после пересоздания контейнера**

---

## 1. Зачем это

Grafana — то, на что смотрят люди. Prometheus хранит метрики, но дежурный в три часа ночи открывает дашборд, а не API. И здесь начинается разница между «у меня красиво» и «по этому можно работать»: панель с `rate[5m]` при шаге 1 минута врёт, дашборд без единиц измерения не читается, а собранный в UI дашборд теряется при `docker compose down -v`.

Правильный подход: datasource и дашборд лежат в Git как YAML и JSON, Grafana подхватывает их при старте (provisioning), а аннотации отмечают деплои прямо на графике. На собеседовании спрашивают: «чем аннотация отличается от алерта», «как версионировать дашборды», «что такое `$__rate_interval`».

---

## 2. Теоретический базис

### Источники данных

Grafana не хранит метрики — она запрашивает их у datasource. Для нашего стека их три: Prometheus (`http://prometheus:9090`), Loki (`http://loki:3100`), Tempo (`http://tempo:3200`). Доступ обычно `proxy` — запрос идёт через сервер Grafana, а не из браузера, поэтому внутренние имена сервисов работают.

Каждому источнику задаётся `uid` (`prom`, `loki`, `tempo`). Панели и дашборды ссылаются на `uid`, а не на имя: имя можно переименовать, `uid` — нет.

### Панели

| Тип | Для чего | Важные настройки |
|---|---|---|
| `timeseries` | график во времени | unit, legend, thresholds, min/max |
| `stat` | одно число (SLO, RPS) | unit, color mode, thresholds |
| `table` | топ-N, сравнение | transformations, sort, cell type |
| `heatmap` | распределение латентности | buckets, unit |

`unit` — не украшение: `reqps` отличит «запросы в секунду» от «запросы в минуту», `s` покажет секунды, `percentunit` — долю 0–1. Без unit график читается только автором.

### Переменные

Переменная — параметр дашборда: `$service`, `$instance`, `$interval`. Типы: `query` (список значений из метрики), `custom` (руками), `interval` (шаг), `datasource`.

Стандартные подстановки Grafana: `$__rate_interval` (безопасное окно для `rate`, учитывает шаг и scrape), `$__range` (весь диапазон дашборда), `$__interval`. Главная ошибка — писать `rate(x[5m])` при шаге панели 10 секунд: окно должно быть не меньше 4 шагов, иначе график «пилит».

### Аннотации

Аннотация — вертикальная линия на графике с текстом и тегами. Аннотации деплоев отвечают на вопрос «это началось после релиза?». Источники: API Grafana (`POST /api/annotations`), запрос к datasource или ручное добавление.

### Provisioning as code

Grafana читает два каталога при старте:

```yaml
# /etc/grafana/provisioning/datasources/ds.yaml
apiVersion: 1
datasources:
  - name: Prometheus
    uid: prom
    type: prometheus
    url: http://prometheus:9090
    isDefault: true
```

```yaml
# /etc/grafana/provisioning/dashboards/dash.yaml
apiVersion: 1
providers:
  - name: lab
    folder: Lab
    type: file
    options:
      path: /var/lib/grafana/dashboards
```

Дашборд — JSON-файл в этом каталоге. Grafana перечитывает его при старте и по интервалу (`updateIntervalSeconds`). Изменения в UI поверх provisioning-файла будут перезаписаны — это правильно: истина в Git.

### API и сервисные аккаунты

`POST /api/dashboards/db` сохраняет дашборд, `GET /api/dashboards/uid/<uid>` читает, `POST /api/annotations` добавляет аннотацию. Для CI создаётся service account с токеном (`Authorization: Bearer <token>`), а не логин `admin`.

### RED-дашборд: что на нём должно быть

Минимум: RPS, доля 5xx, p50/p95/p99, насыщение. Сверху — переменная сервиса и ссылки на runbook. Не 40 панелей: дашборд, который не помещается на экран, не читают в инциденте.

---

## 3. Команды и синтаксис

| Команда / запрос | Что делает | Когда использовать |
|---|---|---|
| `curl -s localhost:3000/api/health` | статус Grafana и база | после старта |
| `curl -s -u admin:admin localhost:3000/api/datasources` | список источников | проверка provisioning |
| `curl -s -u admin:admin localhost:3000/api/dashboards/uid/red \| jq '.dashboard.title'` | прочитать дашборд | проверка загрузки |
| `curl -X POST -u admin:admin -H 'Content-Type: application/json' localhost:3000/api/dashboards/db -d @dash.json` | сохранить дашборд через API | CI, миграция |
| `curl -X POST -u admin:admin -H 'Content-Type: application/json' localhost:3000/api/annotations -d '{"text":"deploy v1.4.2","tags":["deploy"],"time":1700000000000}'` | аннотация деплоя | разметка релизов |
| `jq '.panels[].targets[].expr' dash.json` | все запросы дашборда | ревью дашборда |
| `docker compose restart grafana` | перечитать provisioning | после правки YAML |
| `GF_AUTH_ANONYMOUS_ENABLED=true` | гостевой доступ | демо, не прод |

---

## 4. Лабораторная работа

Стек из 10.1–10.4. Добавляем Grafana с provisioning и RED-дашбордом в Git.

### Шаг 1. Provisioning datasource

```yaml
# добавить в services
  grafana:
    image: grafana/grafana:11.2
    environment:
      GF_SECURITY_ADMIN_PASSWORD: admin
      GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH: /var/lib/grafana/dashboards/red.json
    volumes:
      - ./grafana/provisioning:/etc/grafana/provisioning:ro
      - ./grafana/dashboards:/var/lib/grafana/dashboards:ro
    ports: ["127.0.0.1:3000:3000"]
```

```yaml
# grafana/provisioning/datasources/ds.yaml
apiVersion: 1
datasources:
  - name: Prometheus
    uid: prom
    type: prometheus
    url: http://prometheus:9090
    isDefault: true
  - name: Loki
    uid: loki
    type: loki
    url: http://loki:3100
```

```yaml
# grafana/provisioning/dashboards/dash.yaml
apiVersion: 1
providers:
  - name: lab
    folder: Lab
    type: file
    options: {path: /var/lib/grafana/dashboards}
```

### Шаг 2. RED-дашборд как JSON

```json
{
  "uid": "red",
  "title": "RED: app",
  "schemaVersion": 39,
  "refresh": "30s",
  "time": {"from": "now-1h", "to": "now"},
  "templating": {"list": [
    {"name": "service", "type": "query", "datasource": {"type": "prometheus", "uid": "prom"},
     "query": "label_values(up, job)", "includeAll": true, "multi": true}
  ]},
  "panels": [
    {"id": 1, "type": "timeseries", "title": "RPS", "gridPos": {"h": 8, "w": 12, "x": 0, "y": 0},
     "datasource": {"type": "prometheus", "uid": "prom"},
     "targets": [{"refId": "A", "expr": "sum(rate(http_requests_total{job=~\"$service\"}[$__rate_interval]))"}],
     "fieldConfig": {"defaults": {"unit": "reqps"}}},
    {"id": 2, "type": "timeseries", "title": "Доля 5xx", "gridPos": {"h": 8, "w": 12, "x": 12, "y": 0},
     "datasource": {"type": "prometheus", "uid": "prom"},
     "targets": [{"refId": "A", "expr": "sum(rate(http_requests_total{job=~\"$service\",status=~\"5..\"}[$__rate_interval])) / sum(rate(http_requests_total{job=~\"$service\"}[$__rate_interval]))"}],
     "fieldConfig": {"defaults": {"unit": "percentunit", "max": 1}}},
    {"id": 3, "type": "timeseries", "title": "p95 / p99", "gridPos": {"h": 8, "w": 24, "x": 0, "y": 8},
     "datasource": {"type": "prometheus", "uid": "prom"},
     "targets": [
       {"refId": "A", "expr": "histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job=~\"$service\"}[$__rate_interval])))", "legendFormat": "p95"},
       {"refId": "B", "expr": "histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{job=~\"$service\"}[$__rate_interval])))", "legendFormat": "p99"}
     ],
     "fieldConfig": {"defaults": {"unit": "s"}}}
  ]
}
```

```bash
docker compose up -d --wait
curl -s 127.0.0.1:3000/api/health
curl -s -u admin:admin 127.0.0.1:3000/api/dashboards/uid/red | jq -r '.dashboard.title'
```

**Проверка:** дашборд `RED: app` в папке `Lab`, переменная `service` содержит `app`.

### Шаг 3. Проверить переменные и единицы

Переключите `$service` на `All`, затем на `app`; поменяйте диапазон на 6 часов и шаг на 1 минуту.

**Проверка:** графики не «пилят» при смене шага — это заслуга `$__rate_interval`, а не `[5m]`.

### Шаг 4. Аннотация деплоя

```bash
curl -s -X POST -u admin:admin -H 'Content-Type: application/json' \
  127.0.0.1:3000/api/annotations \
  -d "{\"text\":\"deploy v1.4.2\",\"tags\":[\"deploy\"],\"time\":$(date +%s000)}"
curl -s -u admin:admin '127.0.0.1:3000/api/annotations?from=now-1h&to=now' | jq -r '.[] | "\(.time) \(.text)"'
```

**Проверка:** на всех панелях появилась вертикальная линия `deploy v1.4.2`.

### Шаг 5. Дашборд переживает пересоздание

```bash
docker compose down
docker compose up -d --wait
curl -s -u admin:admin 127.0.0.1:3000/api/dashboards/uid/red | jq -r '.dashboard.title'
```

**Проверка:** дашборд на месте — он в Git. Правки в UI после рестарта откатятся.

### Шаг 6. Уборка

```bash
docker compose down
```

Дашборд остаётся в репозитории — это артефакт модуля.

---

## 5. Частые ошибки новичков

1. **Дашборд только в UI.** `down -v` — и его нет; ревью в PR невозможно.
2. **Datasource по имени.** После переименования источника панели ломаются; нужен `uid`.
3. **`rate[5m]` при шаге 10 с.** График «пилит»; нужен `$__rate_interval`.
4. **Нет `unit`.** «0.0004» вместо «0.4 мс» — панель бесполезна.
5. **40 панелей.** В инциденте его не читают; RED — это 4–6 графиков.
6. **Нет аннотаций деплоев.** «Стало хуже вчера» — и полчаса на выяснение, что был релиз.
7. **`admin/admin` и анонимный доступ в проде.** Grafana — доступ ко всем метрикам.
8. **Нет ссылки на runbook.** График показывает проблему, но не говорит, что делать.

---

## 6. Сломай и почини

### Поломка 1: «No data» после пересоздания контейнера

```bash
docker compose exec grafana ls /var/lib/grafana/dashboards
curl -s -u admin:admin 127.0.0.1:3000/api/search?query=RED | jq -r '.[].title'
```

**Симптом:** дашборд пропал из списка или панели пустые, хотя Prometheus отвечает.

**Разбор:** три частые причины. Дашборд не был в provisioning-каталоге (собран в UI) — исчез вместе с томом. Каталог смонтирован, но `path` в провайдере другой — Grafana его не видит. Или время: `time.from` в JSON — `now-1h`, а данные есть только за последние 10 минут после рестарта Prometheus.

**Лечение:** проверить `ls` внутри контейнера, `docker compose logs grafana | grep -i provision`, `path` в провайдере и `time` в JSON. Тест на «пустоту по времени»: переключить диапазон на `Last 5 minutes` и на `Last 6 hours`.

### Поломка 2: панель показывает не то

```promql
sum(rate(http_requests_total{job="$service"}[5m]))            # было
sum(rate(http_requests_total{job=~"$service"}[$__rate_interval]))  # стало
```

**Симптом:** при выборе `All` панель пустеет, а при шаге 10 с график становится рваным.

**Разбор:** `$service` со `includeAll` подставляется как `app,node`, и матчер `=` не совпадает ни с чем; нужен `=~`. Окно `[5m]` не связано с шагом панели — при 10 с это 30 точек, при 5 минутах — одна.

**Лечение:** для переменных с `All`/`multi` — `=~`; для `rate` — `$__rate_interval`; проверить итоговый запрос кнопкой `Query inspector` (в Grafana 11 — `Inspect → Query`).

---

## 7. Контрольные вопросы

<details><summary>1. Почему дашборд должен быть в Git?</summary>

Provisioning-файлы переживают пересоздание контейнера, ревьюятся в PR и откатываются вместе с кодом. Дашборд в UI живёт только в базе Grafana.
</details>

<details><summary>2. Чем `uid` datasource отличается от имени?</summary>

`uid` — стабильный идентификатор, на который ссылаются панели. Имя можно переименовать, `uid` — нет, поэтому панели не ломаются.
</details>

<details><summary>3. Что такое `$__rate_interval`?</summary>

Окно для `rate`, которое Grafana вычисляет из шага панели и `scrape_interval`. Гарантирует минимум 4 точки, поэтому график не «пилит».
</details>

<details><summary>4. Зачем аннотации деплоев?</summary>

Сопоставить изменение поведения с релизом. Вертикальная линия `deploy v1.4.2` на графике отвечает на вопрос «это после деплоя?» за секунды.
</details>

<details><summary>5. Что произойдёт с правками, сделанными в UI?</summary>

Они сохранятся в базе Grafana, но при следующем provisioning-цикле (или рестарте) файл из Git перезапишет дашборд. Истина — в репозитории.
</details>

<details><summary>6. Почему `job="$service"` ломается при `All`?</summary>

`All` подставляет несколько значений через запятую, и точное совпадение не срабатывает. Нужен `=~` и переменная с `multi`.
</details>

<details><summary>7. Какой минимум панелей у RED-дашборда?</summary>

RPS, доля ошибок, p50/p95/p99 и насыщение (CPU, память, inflight). Плюс переменная сервиса и ссылка на runbook.
</details>

<details><summary>8. Зачем `unit` в панели?</summary>

Чтобы число читалось: `reqps` вместо «0.4», `s` вместо «0.0004», `percentunit` вместо «0.02». Без единиц график понимает только автор.
</details>

<details><summary>9. Как сохранить дашборд из CI?</summary>

`POST /api/dashboards/db` с JSON и токеном service account. Логин `admin` для CI — плохая практика.
</details>

<details><summary>10. Как проверить, что панель запрашивает именно то?</summary>

`Inspect → Query` показывает итоговый PromQL, время выполнения и ошибки; `jq '.panels[].targets[].expr'` — все запросы дашборда при ревью.
</details>

---

## 8. Критерий готовности

- [ ] Datasource и дашборд поднимаются из файлов при старте Grafana.
- [ ] Дашборд переживает `docker compose down` + `up` без ручных действий.
- [ ] RED-дашборд: RPS, доля 5xx, p95/p99, насыщение — с единицами измерения.
- [ ] Переменная `$service` работает в режимах одного значения и `All`.
- [ ] Использован `$__rate_interval`, а не жёсткое окно.
- [ ] Аннотация деплоя ставится через API и видна на панелях.
- [ ] JSON дашборда лежит в репозитории и проверяется `jq`.
- [ ] Объяснил, почему правки в UI не сохранятся после рестарта.

**Дальше:** [10.6. Логи: Loki, Alloy и LogQL](06-logs-loki.md).
