# М10. Проект модуля: `observability`

**Артефакт: compose-стек Prometheus + Grafana + Loki + OTel, RED-дашборд в Git, 5 алертов с runbook, SLO 99.9% с расчётом error budget**

---

## Что сдаётся

Репозиторий `observability` в вашем `devops-journey`:

```text
observability/
  compose.yaml
  .env.example
  app/
    app.py            # сервис с /metrics, JSON-логами и OTel-инструментацией
    Dockerfile
  prometheus/
    prometheus.yml
    rules/
      red.yml         # RPS, ошибки, латентность
      alerts.yml      # 5 алертов
      slo.yml         # окна SLI и остаток бюджета
    targets/app.json  # file_sd
  alertmanager/
    alertmanager.yml
  grafana/
    provisioning/
      datasources/ds.yaml
      dashboards/dash.yaml
    dashboards/red.json
  loki/loki.yml
  alloy/config.alloy
  otel/config.yaml
  tempo/tempo.yml
  runbooks/
    service-down.md
    burn-rate.md
    latency.md
    disk.md
  slo.md
  README.md
  notes/
    incidents.md
```

Приложение — HTTP-сервис с маршрутами `/`, `/work`, `/slow`, `/health`, `/metrics`, JSON-логами (`rid`, `path`, `status`, `ms`) и OTel-инструментацией через `opentelemetry-instrument`. Этого достаточно, чтобы все пять сигналов были настоящими.

---

## 1. Стек: требования

| Компонент | Образ | Особенности |
|---|---|---|
| `app` | собирается из `Dockerfile` | `/metrics`, JSON-логи, OTLP в коллектор |
| `prometheus` | `prom/prometheus:v2.54` | retention time+size, rules, remote write (опционально) |
| `alertmanager` | `prom/alertmanager:v0.27.0` | два receiver, inhibition, silence |
| `grafana` | `grafana/grafana:11.2` | provisioning datasource + дашборд |
| `loki` | `grafana/loki:3.1` | retention 168h, compactor |
| `alloy` | `grafana/alloy:1.4` | сбор логов контейнеров |
| `tempo` | `grafana/tempo:2.6` | локальное хранилище трейсов |
| `otel-collector` | `otel/opentelemetry-collector-contrib:0.110` | batch, memory_limiter, tail_sampling |
| `node-exporter` | `prom/node-exporter:v1.8` | метрики хоста |
| `cadvisor` | `gcr.io/cadvisor/cadvisor:v0.49` | метрики контейнеров |
| `sink` | `mendhak/http-https-echo:31` | приёмник уведомлений для проверки |

Обязательные условия:

- [ ] Наружу опубликованы только `127.0.0.1:3000` (Grafana), `:9090` (Prometheus), `:9093` (Alertmanager), `:3100` (Loki), `:3200` (Tempo); остальное — внутри сети.
- [ ] `docker compose up -d --wait` возвращает 0, у всех сервисов есть healthcheck или проверка готовности.
- [ ] Все конфиги — файлы в репозитории, никакой ручной настройки в UI.
- [ ] `docker compose down` не теряет данные, `down -v` — осознанно.
- [ ] Версии зафиксированы, `latest` не используется.

**Проверка стека:**

```bash
docker compose config >/dev/null && echo "конфиг валиден"
docker compose up -d --wait; echo "код: $?"
docker compose ps --format 'table {{.Name}}\t{{.Status}}'
for p in 3000 9090 9093 3100 3200; do curl -s -o /dev/null -w "$p %{http_code}\n" 127.0.0.1:$p/; done
```

---

## 2. RED-дашборд: требования

`grafana/dashboards/red.json` — валидный JSON, загружается provisioning'ом, а не руками.

| # | Панель | Запрос (суть) | Единицы |
|---|---|---|---|
| 1 | RPS | `sum(rate(http_requests_total{...}[$__rate_interval]))` | `reqps` |
| 2 | Доля 5xx | отношение двух `sum(rate(...))` | `percentunit` |
| 3 | p50/p95/p99 | `histogram_quantile` по `sum by (le)` | `s` |
| 4 | Насыщение CPU | `sum(rate(container_cpu_usage_seconds_total{...}[...]))` | `percentunit` |
| 5 | Память и inflight | `container_memory_working_set_bytes`, `app_inflight_requests` | `bytes`, `short` |

Обязательные свойства:

- [ ] Переменная `$service` (query, multi, includeAll) и `$instance`.
- [ ] Ни одного жёсткого `[5m]` в `rate` — только `$__rate_interval`.
- [ ] У каждой панели задан `unit`, у ключевых — `thresholds`.
- [ ] Аннотации деплоев: `POST /api/annotations` из скрипта, отображаются на графиках.
- [ ] Ссылка на runbook в описании панели.
- [ ] Дашборд переживает `docker compose down` + `up` без потери.

```bash
jq -e '.panels | length >= 5' grafana/dashboards/red.json >/dev/null && echo "панелей достаточно"
jq -r '.panels[].targets[]?.expr' grafana/dashboards/red.json | grep -c '\$__rate_interval'
curl -s -u admin:admin 127.0.0.1:3000/api/dashboards/uid/red | jq -r '.dashboard.title'
```

---

## 3. Пять алертов с runbook

Все — по симптомам, с `for`, `severity` и `runbook_url`. В `runbooks/` — файл на каждый алерт: что проверить, что откатить, кого позвать.

```yaml
# prometheus/rules/alerts.yml
groups:
  - name: symptoms
    interval: 30s
    rules:
      - alert: ServiceDown
        expr: up{job="app"} == 0
        for: 2m
        labels: {severity: critical}
        annotations:
          summary: "app недоступен более 2 минут"
          runbook_url: "https://github.com/<owner>/observability/blob/main/runbooks/service-down.md"
      - alert: ErrorBudgetBurnFast
        expr: |
          slo:error_ratio:1h > (14.4 * 0.001)
          and
          slo:error_ratio:5m > (14.4 * 0.001)
        for: 2m
        labels: {severity: critical}
        annotations:
          summary: "сгорает 2% бюджета за час"
          runbook_url: "https://github.com/<owner>/observability/blob/main/runbooks/burn-rate.md"
      - alert: ErrorBudgetBurnSlow
        expr: |
          slo:error_ratio:6h > (6 * 0.001)
          and
          slo:error_ratio:1h > (6 * 0.001)
        for: 15m
        labels: {severity: warning}
        annotations:
          summary: "бюджет уходит за 6 часов"
          runbook_url: "https://github.com/<owner>/observability/blob/main/runbooks/burn-rate.md"
      - alert: HighLatencyP99
        expr: histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{job="app"}[5m]))) > 1
        for: 10m
        labels: {severity: warning}
        annotations:
          summary: "p99 выше 1 секунды 10 минут"
          runbook_url: "https://github.com/<owner>/observability/blob/main/runbooks/latency.md"
      - alert: DiskWillFill
        expr: predict_linear(node_filesystem_avail_bytes{mountpoint="/"}[6h], 4 * 3600) < 0
        for: 30m
        labels: {severity: warning}
        annotations:
          summary: "диск заполнится в течение 4 часов"
          runbook_url: "https://github.com/<owner>/observability/blob/main/runbooks/disk.md"
```

Требования к алертам:

- [ ] Каждый описывает симптом, а не причину.
- [ ] У всех есть `for` (2–30 минут) и `severity`.
- [ ] У всех есть `runbook_url`, ведущий на существующий файл.
- [ ] В `runbooks/` для каждого — «проверить», «откатить», «эскалация».
- [ ] Watchdog (`vector(1)`) настроен и доставляется в тот же канал.
- [ ] Проверено, что уведомление реально приходит в `sink` с нужной меткой `severity`.

**Упражнение «20 → 5».** Выпишите 10–20 алертов, которые хочется поставить «на всякий случай», и объясните в README, что выкинули: алерты на CPU/память как причину, алерты на каждый 4xx, дубли по каждому поду, алерты без действия. Цель — не меньше алертов, а «каждый алерт требует действия».

---

## 4. SLO 99.9% и error budget

`slo.md` — не отчёт, а рабочий документ:

```markdown
# SLO: app

## SLI
Доля запросов без 5xx среди всех запросов за 28 дней.
Формула: sum(rate(http_requests_total{job="app",status!~"5.."}[5m]))
        / sum(rate(http_requests_total{job="app"}[5m]))

## SLO
99.9% за 28 дней (окно 672 часа).
Бюджет ошибок: 0.1% = 0.672 часа = 40 минут 19 секунд.

## Владелец
Команда платформы, дежурный — по графику.

## Политика бюджета
- 50% бюджета израсходовано: приоритет надёжности на недельном планировании.
- 100% израсходовано: заморозка релизов фич до восстановления бюджета.
- Исключения: плановые работы по согласованию, не более 1 часа в месяц.

## Как считается и где смотреть
Recording rules: prometheus/rules/slo.yml, панели «Бюджет» и «Burn rate» в RED-дашборде.
```

Требования:

- [ ] SLI сформулирован как отношение good/valid, формула приведена.
- [ ] Бюджет посчитан в минутах и совпадает с 40 мин 19 с.
- [ ] Recording rules для окон 5m/1h/6h и остатка бюджета.
- [ ] Оба burn-rate алерта (14.4 и 6) настроены и проверены на деградации.
- [ ] Политика отвечает на «кто» и «что делать», а не только «99.9%».
- [ ] Деградация смоделирована: бюджет падает, алерт срабатывает, уведомление приходит.

**Проверка:**

```bash
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=slo:error_budget:remaining' | jq -c '.data.result[].value[1]'
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=slo:error_ratio:1h / 0.001' | jq -c '.data.result[].value[1]'
```

---

## 5. Логи и трейсы: минимум для проекта

- [ ] Loki собирает логи всех контейнеров через Alloy, метки низкокардинальные.
- [ ] Запрос «топ-3 эндпоинта по числу 500-х за час» работает через LogQL.
- [ ] В логах есть `rid`; `trace_id` связан с логом (или объяснено, почему нет).
- [ ] Трейс запроса через два сервиса виден в Tempo как одно дерево.
- [ ] Tail sampling настроен; в README указано, какие трейсы сохраняются всегда.
- [ ] Retention логов и трейсов задан и обоснован.

---

## 6. README: что обязательно

```markdown
# observability

Одна фраза: что это и зачем.

## Архитектура
схема: app → otel-collector → tempo; prometheus → alertmanager → sink;
       alloy → loki; grafana читает prometheus/loki/tempo

## Запуск
cp .env.example .env && docker compose up -d --wait

## Дашборды
какие есть, что показывают, откуда берутся (provisioning)

## Алерты
таблица: алерт — условие — for — severity — runbook

## SLO
99.9%, бюджет 40 мин 19 с, ссылка на slo.md

## Разбор инцидентов
два реальных разбора: симптом → метрика → лог/трейс → причина → лечение

## Стоимость
число серий, размер базы, объём логов за сутки, что выкинули

## Ограничения
что не покрыто: HA, multi-cluster, долгий retention
```

---

## 7. Критерии приёмки

```bash
cd ~/observability

# 1. стек
docker compose up -d --wait; echo "up: $?"
docker compose ps --format 'table {{.Name}}\t{{.Status}}'

# 2. цели
curl -s 127.0.0.1:9090/api/v1/targets?state=active \
  | jq -r '[.data.activeTargets[] | select(.health!="up")] | length'   # 0

# 3. правила
docker compose exec prometheus promtool check config /etc/prometheus/prometheus.yml
docker compose exec prometheus promtool check rules /etc/prometheus/rules/*.yml

# 4. дашборд
jq -e '.panels | length >= 5' grafana/dashboards/red.json
curl -s -u admin:admin 127.0.0.1:3000/api/dashboards/uid/red | jq -r '.dashboard.title'

# 5. SLO
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=slo:error_budget:remaining' \
  | jq -c '.data.result[].value[1]'

# 6. алерт доходит
docker compose stop app && sleep 150 && docker compose logs --tail 20 sink | grep -c ServiceDown
docker compose start app
```

- [ ] Стек поднимается `--wait` с кодом 0, все цели `up`.
- [ ] Конфиг и правила проходят `promtool`.
- [ ] RED-дашборд из Git: ≥ 5 панелей, переменные, `$__rate_interval`, аннотации.
- [ ] Пять алертов с `for`, `severity`, `runbook_url`; уведомление доходит.
- [ ] SLO 99.9% считается, бюджет и burn rate видны на панели.
- [ ] Два burn-rate алерта проверены на искусственной деградации.
- [ ] Логи ищутся через LogQL, трейс из двух сервисов виден в Tempo.
- [ ] `slo.md` содержит расчёт бюджета и политику.
- [ ] README с архитектурой, таблицей алертов и двумя разборами инцидентов.
- [ ] `notes/incidents.md`: ≥ 3 записи «симптом → причина → лечение → как не повторить».

---

## 8. Как это звучит на собеседовании

**Вопрос:** «Расскажи про свою наблюдаемость».

**Плохо:** «Поднял Prometheus и Grafana, сделал дашборды».

**Хорошо:** «Стек в Compose: Prometheus с file_sd и remote write, Grafana с provisioning из Git, Loki с Alloy, OTel Collector с tail sampling в Tempo. Дашборд RED: RPS, доля 5xx, p50/p95/p99, насыщение, переменная сервиса, аннотации деплоев через API. Пять алертов по симптомам с `for` и runbook: недоступность, два burn-rate (14.4 и 6), p99, диск. SLO 99.9% за 28 дней — бюджет 40 минут 19 секунд, считаю через recording rules, политика в `slo.md`: при исчерпании бюджета релизы фич замораживаются. Кардинальность держу под контролем: нормализованные пути, `sample_limit`, ежемесячный `tsdb analyze`, выкинул `go_*` и `process_*` через metric_relabel. В README два разбора: как нашли деградацию payments по трейсу и логу и как диск предсказали по `predict_linear`».

Такой ответ закрывает observability, SRE-мышление и работу с инцидентами — три пункта, которые спрашивают на junior- и middle-собеседованиях.
