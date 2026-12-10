# М10. Troubleshooting: 12 проблем наблюдаемости

Формат: **симптом → почему → что делать**. Все команды — для Ubuntu Server 24.04 внутри VM, стек из уроков модуля.

---

## 1. Prometheus target down

**Симптом:** `up{job="node"} == 0`, в `/targets` цель красная, остальные живы.

**Почему:** Prometheus не получил успешный HTTP-ответ. По частоте: процесс цели не запущен, порт не тот, сеть или фаервол, неверный `metrics_path`, TLS/авторизация. Текст ошибки в `lastError` почти всегда указывает причину.

**Что делать:**

```bash
curl -s 127.0.0.1:9090/api/v1/targets?state=active \
  | jq -r '.data.activeTargets[] | select(.health!="up") | "\(.labels.job) \(.lastError)"'
docker compose ps
docker compose exec prometheus wget -qO- http://node-exporter:9100/metrics | head -3
```

- `connection refused` — процесс не слушает порт;
- `context deadline exceeded` — таймаут: сеть, фаервол, перегрузка;
- `403`/`401` — авторизация;
- `server returned HTTP status 404` — неверный `metrics_path`.

Проверять по порядку: цель жива → порт открыт из контейнера Prometheus → DNS/имя сервиса → конфиг job.

**Как не повторить:** smoke-тест после каждого `docker compose up`: `curl` к `/metrics` каждой цели и алерт `up == 0` с `for: 2m`.

---

## 2. «No data» в Grafana

**Симптом:** панель пустая или пишет `No data`, хотя в Prometheus те же запросы работают.

**Почему:** в 80% случаев — время. Диапазон дашборда (`now-1h`) не пересекается с данными: контейнер пересоздан, история в новом томе началась десять минут назад. Дальше по частоте: datasource не тот, переменная пустая, `$__rate_interval` меньше двух scrape, метрика переименована.

**Что делать:**

```bash
curl -s -u admin:admin '127.0.0.1:3000/api/datasources' | jq -r '.[] | "\(.name) \(.uid) \(.url)"'
curl -s '127.0.0.1:9090/api/v1/query?query=up' | jq -c '.data.result | length'
```

В UI: `Inspect → Query` покажет итоговый запрос и ошибку; `Inspect → Data` — сырой ответ. Переключить диапазон на `Last 15 minutes`, затем на `Last 6 hours`. Проверить, что переменная не пустая при `includeAll: false`.

**Как не повторить:** в JSON дашборда задавать явный `time` и `refresh`; проверять панели на пустом диапазоне; помнить, что удаление тома Prometheus стирает историю.

---

## 3. PromQL возвращает пусто

**Симптом:** `rate(http_requests_total[5m])` не даёт ничего, панель исчезает, алерт `> 0` молчит.

**Почему:** пустота — это не ноль. Причины: окно короче двух scrape; селектор не совпал (опечатка в метке, `job` другой); метрика называется иначе (суффиксы `_total`, `_bucket`); данные старше retention; `rate` по метрике, которая не counter, даёт результат, но бессмысленный.

**Что делать:**

```promql
count(http_requests_total{job="app"})            # есть ли серии вообще
count_over_time(http_requests_total{job="app"}[5m])  # есть ли точки в окне
count(rate(http_requests_total{job="app"}[20s]))     # окно короче scrape
count(rate(http_requests_total{job="app"}[1m]))      # окно достаточно
```

```bash
curl -s 127.0.0.1:9090/api/v1/label/__name__/values | jq -r '.data[]' | grep http
```

**Как не повторить:** окно `rate` ≥ 4 × `scrape_interval`; в панелях `$__rate_interval`; в алертах дополнительно `absent_over_time` как отдельное правило.

---

## 4. Алерт не приходит

**Симптом:** в Prometheus `ALERTS{alertstate="firing"} = 1`, в Alertmanager алерт виден, уведомлений нет.

**Почему:** цепочка длинная, ломается в одном месте: правило не загружено (`rule_files`), `alerting.alertmanagers` указывает не туда, маршрут не совпал по `matchers`, receiver назван с опечаткой, `group_wait` ещё не истёк, сработали silence или inhibition.

**Что делать:**

```bash
curl -s 127.0.0.1:9090/api/v1/rules | jq -r '.data.groups[].rules[] | "\(.name) \(.state)"'
docker compose exec alertmanager amtool config routes test --config.file=/etc/alertmanager/alertmanager.yml severity=critical
docker compose exec alertmanager amtool alert query
docker compose exec alertmanager amtool silence query
docker compose logs --tail 30 alertmanager | grep -iE 'notify|error'
```

Порядок: правило существует → алерт в AM → маршрут совпал → receiver доступен → не подавлен.

**Как не повторить:** `amtool check-config` в CI, dead man's switch `Watchdog` с `repeat_interval: 5m`, одинаковые значения `severity` в правилах и маршрутах.

---

## 5. Алерт флапает

**Симптом:** уведомления приходят пачками, состояние `firing`/`resolved` меняется десятки раз в час.

**Почему:** порог выставлен по границе шума, `for` слишком короткий, окно `rate` короткое, нет гистерезиса, метрика периодически пропадает (scrape timeout).

**Что делать:**

```promql
# насколько шумно у порога
max_over_time(sum(rate(http_requests_total{job="app",status=~"5.."}[5m]))[1h:1m])
min_over_time(sum(rate(http_requests_total{job="app",status=~"5.."}[5m]))[1h:1m])
```

```bash
docker compose exec alertmanager amtool alert query | jq -r '.[] | "\(.labels.alertname) \(.status.state) \(.startsAt)"' | head
```

**Как не повторить:** порог выше шума в 2–3 раза, `for` ≥ 5 минут, окно `rate` ≥ 5 минут, `repeat_interval` больше окна; для латентности — квантиль, а не среднее.

---

## 6. Loki не собирает логи

**Симптом:** `/ready` отвечает, но `{job="docker"}` пуст; в метках нет `container`.

**Почему:** Alloy без доступа к `/var/run/docker.sock` (не смонтирован или нет прав), `discovery.docker` ничего не нашёл, метка называется иначе, Loki отвергает поток из-за лимита, агент пишет ошибку `permission denied`.

**Что делать:**

```bash
docker compose logs --tail 30 alloy
docker compose exec alloy ls -l /var/run/docker.sock
curl -s 127.0.0.1:3100/loki/api/v1/labels | jq -r '.data[]'
curl -sG 127.0.0.1:3100/loki/api/v1/series --data-urlencode 'match[]={job="docker"}' | jq '.data | length'
```

Проверить монтирование сокета в `compose.yaml`, права пользователя внутри контейнера, `loki.source.docker` и `relabel_rules`. Убедиться, что Loki отвечает `ready`, а не только слушает порт.

**Как не повторить:** healthcheck у alloy и loki, алерт на `absent(rate({job="docker"}[10m]))`, тестовый запрос после `up`.

---

## 7. Высокая кардинальность убивает Prometheus

**Симптом:** `too many samples` в `/targets`, `sample limit exceeded`, память растёт, запросы таймаутят, иногда OOM.

**Почему:** метка с неограниченным числом значений (`user_id`, полный URL, имя пода), гистограмма с лишними бакетами, дубли экспортёров. Без `sample_limit` это заканчивается OOM, с ним — падением цели.

**Что делать:**

```bash
curl -s 127.0.0.1:9090/api/v1/query \
  --data-urlencode 'query=topk(10, count by (__name__)({__name__=~".+"}))' \
  | jq -c '.data.result[] | {metric: .metric.__name__, series: .value[1]}'
curl -s 127.0.0.1:9090/api/v1/status/tsdb | jq '.data.seriesCountByLabelValuePair[0:5]'
docker compose exec prometheus promtool tsdb analyze /prometheus | head -20
```

Лечение: нормализовать путь (`/items/{id}`), убрать метку через `metric_relabel_configs` (`action: drop`), уменьшить бакеты, увеличить `scrape_interval` для тяжёлых job, добавить `sample_limit`.

**Как не повторить:** ревью новых метрик на кардинальность, `sample_limit` в каждом job, ежемесячный `tsdb analyze`.

---

## 8. OTLP exporter не доставляет

**Симптом:** сервис работает, в Grafana трейсов нет, в логах приложения `failed to export spans`.

**Почему:** неверный endpoint (`localhost` вместо имени сервиса), перепутаны порты 4317 (gRPC) и 4318 (HTTP), коллектор не запущен, нет `tls: insecure: true` для локального Tempo, в pipeline коллектора нет экспортёра, tail sampling отбрасывает всё.

**Что делать:**

```bash
docker compose exec orders env | grep OTEL_
docker compose logs --tail 40 otel-collector | grep -iE 'error|refused|export'
docker compose exec otel-collector wget -qO- http://tempo:3200/ready
curl -s 127.0.0.1:3200/ready
```

Проверить по шагам: SDK → коллектор (`docker compose logs`), коллектор → Tempo (`tempo:4317`), Tempo (`/ready`). Порт и протокол должны совпадать: `OTEL_EXPORTER_OTLP_PROTOCOL=grpc` → 4317.

**Как не повторить:** healthcheck коллектора, smoke-тест «один трейс после деплоя», единый шаблон env в compose.

---

## 9. Grafana datasource unauthorized

**Симптом:** панели пишут `Unauthorized`, `401`, `Bad Gateway`, дашборд зелёный, но данных нет.

**Почему:** Prometheus за reverse proxy с basic auth, а datasource без кредов; `access: direct` вместо `proxy` и браузер не может достучаться; истёк токен service account; неверный `url` (внутри сети — имя сервиса, а не `localhost`).

**Что делать:**

```bash
curl -s -u admin:admin 127.0.0.1:3000/api/datasources | jq -r '.[] | "\(.name) \(.type) \(.url) \(.access)"'
curl -s -u admin:admin 127.0.0.1:3000/api/datasources/uid/prom/health | jq
docker compose exec grafana wget -qO- http://prometheus:9090/-/ready
```

Проверить `url`, `access: proxy`, `basicAuth`/`secureJsonData`, срок жизни токена. Для Prometheus без авторизации — убедиться, что запрос идёт через прокси Grafana.

**Как не повторить:** provisioning datasource с явными `url` и `access`, health-check datasource в CI, отказ от `direct` во внутренней сети.

---

## 10. Time drift между узлами

**Симптом:** `rate` даёт отрицательные значения или провалы, алерты срабатывают и гаснут без причины, в Grafana «дырки», TLS-соединения падают с `certificate is not yet valid`.

**Почему:** рассинхронизация часов. В VM время «уезжает» после сна/возобновления хоста, при отключённом NTP, при ручной смене часового пояса. Prometheus ставит метку времени по своим часам, а приложение — по своим; расхождение ломает сравнения и окна.

**Что делать:**

```bash
timedatectl
systemctl status systemd-timesyncd --no-pager
chronyc tracking 2>/dev/null || true
date -u; curl -sI https://example.com | grep -i '^date'
docker compose exec prometheus date -u
```

`System clock synchronized: no` — включать синхронизацию:

```bash
sudo timedatectl set-ntp true
sudo systemctl restart systemd-timesyncd
```

**Как не повторить:** NTP на всех узлах, мониторинг `node_timex_offset_seconds` с алертом на `> 0.5`, отключить «спящий режим» VM.

---

## 11. MemoryOOM у Prometheus

**Симптом:** контейнер Prometheus перезапускается с кодом 137, `docker inspect` показывает `OOMKilled: true`, в логах — `out of memory`, часть истории потеряна.

**Почему:** слишком много активных серий (head-блок в памяти), тяжёлые запросы (`{__name__=~".+"}`, большие окна), высокая конкурентность, маленький лимит памяти при большом retention, загруженный WAL после долгого простоя.

**Что делать:**

```bash
docker inspect -f '{{.State.OOMKilled}} {{.State.ExitCode}}' obs-prometheus-1
curl -s 127.0.0.1:9090/api/v1/status/tsdb | jq '.data.headStats.numSeries'
curl -s 127.0.0.1:9090/metrics | grep -E 'process_resident_memory_bytes|prometheus_tsdb_head_series'
```

Порядок: сократить кардинальность → ограничить тяжёлые запросы (`--query.max-samples`, `--query.timeout`) → поднять лимит памяти (`mem_limit`, `deploy.resources.limits`) → вынести историю в remote write.

**Как не повторить:** лимит памяти в compose, алерт на `process_resident_memory_bytes / limit > 0.85`, `sample_limit` и ревью метрик.

---

## 12. SLO не считается (нет событий)

**Симптом:** панель SLO пустая или `NaN`, burn-rate алерт молчит, хотя сервис работает.

**Почему:** SLI — отношение двух `rate`; если нет валидных событий, знаменатель 0 → `NaN`, серия исчезает. Причины: сервис не получает трафик; селектор не совпал с метками; recording rule не загружено; окно 28 дней больше retention, и `avg_over_time` не находит данных; правило считает по `status="500"` вместо `status=~"5.."`.

**Что делать:**

```bash
curl -s 127.0.0.1:9090/api/v1/rules | jq -r '.data.groups[] | select(.name=="slo") | .rules[].name'
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=sum(rate(http_requests_total{job="app"}[5m]))' | jq -c '.data.result'
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=slo:error_ratio:5m' | jq -c '.data.result'
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=absent(slo:error_ratio:5m)' | jq -c '.data.result'
```

Проверить: есть ли трафик, совпадают ли метки, загружены ли правила (`promtool check rules`), покрывает ли retention окно SLO.

**Как не повторить:** минимальный порог трафика для расчёта SLO, отдельный алерт на `absent(slo:error_ratio:5m)`, retention ≥ окна SLO, `or vector(0)` для знаменателя только там, где это осознанно.
