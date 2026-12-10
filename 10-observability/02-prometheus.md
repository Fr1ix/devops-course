# 10.2. Prometheus: pull-модель, scrape и exporters

**7 часов · откуда берутся метрики и почему «target down» — это не всегда сеть**

---

## 1. Зачем это

Prometheus — стандарт метрик: его понимает Grafana, на его модель данных опираются SLO и алерты. Но устроен он не так, как привычные системы мониторинга: здесь нет агента, который «пушит» данные на сервер. Prometheus сам ходит к целям по HTTP. Из этой одной особенности следуют и достоинства (бесплатный health-check, контроль частоты, никакого демона на каждом хосте), и характерные поломки: цель за NAT, короткоживущая задача, неверный `metrics_path`.

Урок о том, как метрика попадает в базу: scrape, discovery, relabeling, exporters, хранение. Без этого `up == 0` лечится перезапуском контейнера.

---

## 2. Теоретический базис

### Модель данных

Метрика — это **имя** плюс **метки** плюс **значение** с временной меткой. Комбинация имени и меток — **серия**. `node_cpu_seconds_total{cpu="0",mode="idle",job="node"}` — одна серия; для 8 ядер и 8 режимов это 64 серии. Всё лежит в **TSDB**: сэмплы пишутся в WAL, каждые 2 часа собираются в неизменяемый блок, блоки компактируются, старые удаляются по retention. Метки `__name__`, `job`, `instance` добавляются при scrape автоматически.

### Pull вместо push

В pull-модели сервер сам опрашивает цели: частота задаётся централизованно (а не агентом), `up` даёт бесплатный health-check, на хостах не нужен демон. Цена — Prometheus должен достучаться до каждой цели. Для cron и батчей есть Pushgateway, но это компромисс: у метрик нет `instance`, и они «залипают» навсегда.

### Scrape и его параметры

```yaml
scrape_interval: 15s      # как часто опрашивать
scrape_timeout: 10s       # сколько ждать (меньше interval)
evaluation_interval: 15s  # как часто считать правила
```

После каждого scrape появляются служебные серии: `up` (1 — ответ получен, 0 — нет), `scrape_duration_seconds`, `scrape_samples_scraped`. `up` — первый запрос при любом инциденте.

### Service discovery и relabeling

Цели задаются статически или находятся через discovery: `file_sd` (файл JSON/YAML), `dns_sd`, `kubernetes_sd`, `consul_sd`. Найденные цели проходят через **`relabel_configs`** — правила, которые переименовывают метки, сохраняют (`keep`) или выбрасывают (`drop`) цель. Это инструмент «какие цели вообще скрейпить».

**`metric_relabel_configs`** — второй этап, после scrape: фильтрует и переименовывает конкретные серии. Здесь обычно спасаются от кардинальности (10.9). Разница принципиальна: первый работает с целью до запроса, второй — с метриками после ответа.

### Exporters

Сервис редко отдаёт метрики в нужном формате, поэтому рядом ставят экспортёр:

- **node_exporter** — хост: CPU, память, диск, сеть. Порт 9100; textfile collector отдаёт свои метрики из cron-скриптов.
- **cAdvisor** — контейнеры через cgroups: CPU, память, сеть по каждому. Порт 8080, требует привилегий и доступа к `/var/lib/docker`.
- **blackbox_exporter** — проверки снаружи (HTTP, TCP, ICMP).

### Retention и remote write

По умолчанию хранится 15 дней. Ограничители: `--storage.tsdb.retention.time=15d` и `--storage.tsdb.retention.size=10GB` — срабатывает тот, что наступит раньше. Ориентир: 1–2 байта на сэмпл; 100 тыс. серий при 15 с — около 0.9 ГБ в сутки, ~13 ГБ на 15 дней. Диск планируется по числу серий, а не по числу хостов.

Когда данных больше, чем тянет один сервер, включают **remote write**: сэмплы уходят в Thanos, Mimir, VictoriaMetrics или облако. Работает через WAL и очередь: при недоступности приёмника данные копятся на диске. `external_labels` (`cluster`, `env`) добавляются при отправке, чтобы кластеры не смешивались. Логи и трейсы Prometheus не хранит, а для HA ставят два сервера с дедупликацией на уровне запросов.

---

## 3. Команды и синтаксис

| Команда / запрос | Что делает | Когда использовать |
|---|---|---|
| `promtool check config prometheus.yml` | проверяет конфиг и правила | перед каждым деплоем |
| `curl -s localhost:9090/-/ready` | готов принимать запросы | после старта и reload |
| `curl -s localhost:9090/api/v1/targets?state=active` | цели и последняя ошибка | «почему down» |
| `curl -s localhost:9090/api/v1/query --data-urlencode 'query=up'` | мгновенный запрос без UI | быстрая проверка |
| `curl -X POST localhost:9090/-/reload` | перечитать конфиг (`--web.enable-lifecycle`) | правка без рестарта |
| `promtool tsdb analyze /prometheus` | распределение серий по метрикам | диагностика кардинальности |
| `docker compose exec prometheus wget -qO- http://app:8000/metrics` | проверить цель изнутри | сеть или конфиг |

---

## 4. Лабораторная работа

Продолжаем стек из 10.1 (`~/lab/obs`): добавляем экспортёры, discovery и второе хранилище.

### Шаг 1. node_exporter и cAdvisor

```yaml
# добавить в services в compose.yaml
  node-exporter:
    image: prom/node-exporter:v1.8
    command: ["--path.rootfs=/host"]
    pid: host
    volumes: ["/:/host:ro,rslave"]
    ports: ["127.0.0.1:9100:9100"]
  cadvisor:
    image: gcr.io/cadvisor/cadvisor:v0.49
    privileged: true
    devices: ["/dev/kmsg"]
    volumes:
      - /:/rootfs:ro
      - /var/run:/var/run:ro
      - /sys:/sys:ro
      - /var/lib/docker/:/var/lib/docker:ro
    ports: ["127.0.0.1:8090:8080"]
```

```yaml
# prometheus/prometheus.yml — добавить job-ы
  - job_name: node
    static_configs: [{targets: ["node-exporter:9100"]}]
  - job_name: cadvisor
    static_configs: [{targets: ["cadvisor:8080"]}]
```

```bash
docker compose up -d --wait
curl -s 127.0.0.1:9090/api/v1/targets?state=active | jq -r '.data.activeTargets[] | "\(.labels.job) \(.health) \(.lastError)"'
```

**Проверка:** четыре цели (`prometheus`, `app`, `node`, `cadvisor`) в статусе `up`.

### Шаг 2. Метрики хоста и контейнеров

```promql
1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m]))
1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"}
sum by (name) (rate(container_cpu_usage_seconds_total{name=~".+"}[5m]))
container_memory_working_set_bytes{name=~".+"} / 1024 / 1024
```

**Проверка:** загрузка CPU растёт при нагрузке из 10.1; в списке контейнеров видны `obs-app-1`, `obs-prometheus-1`.

### Шаг 3. file_sd вместо статики

```bash
mkdir -p prometheus/targets
cat > prometheus/targets/app.json <<'EOF'
[{"targets": ["app:8000"], "labels": {"env": "dev", "team": "platform"}}]
EOF
```

```yaml
  - job_name: app
    file_sd_configs: [{files: ["/etc/prometheus/targets/*.json"]}]
    relabel_configs:
      - source_labels: [__address__]
        regex: "app:8000"
        target_label: instance
        replacement: app-1
```

```bash
curl -X POST 127.0.0.1:9090/-/reload
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=up{job="app"}' | jq -c '.data.result[].metric'
```

**Проверка:** у серии появились `env="dev"`, `team="platform"`, `instance="app-1"`.

### Шаг 4. Remote write и оценка размера

```yaml
# добавить в services
  prometheus-b:
    image: prom/prometheus:v2.54
    command: ["--config.file=/etc/prometheus/prometheus-b.yml",
              "--web.enable-remote-write-receiver"]
    ports: ["127.0.0.1:9091:9090"]
    volumes: ["./prometheus/prometheus-b.yml:/etc/prometheus/prometheus-b.yml:ro"]
```

```yaml
# prometheus/prometheus.yml — в global и корень
global:
  external_labels: {cluster: lab, env: dev}
remote_write:
  - url: http://prometheus-b:9090/api/v1/write
    queue_config: {capacity: 5000, max_shards: 4, max_samples_per_send: 1000}
```

```bash
docker compose up -d --wait && sleep 20
curl -s 127.0.0.1:9091/api/v1/query --data-urlencode 'query=up{job="app"}' | jq -c '.data.result[].metric'
docker compose exec prometheus promtool tsdb analyze /prometheus | head -20
docker compose exec prometheus du -sh /prometheus
```

**Проверка:** во втором Prometheus появились серии с `cluster="lab"`; `tsdb analyze` показывает число серий — база для расчёта диска.

### Шаг 5. Проверить конфиг и убрать стенд

```bash
docker compose exec prometheus promtool check config /etc/prometheus/prometheus.yml
docker compose down
```

**Проверка:** `SUCCESS: ... config file is valid`. Тома `promdata` остаются.

---

## 5. Частые ошибки новичков

1. **`scrape_interval: 5s` для всего.** Нагрузка и диск растут втрое, решений не прибавляется: 15 с — дефолт.
2. **`scrape_timeout` больше `scrape_interval`.** Prometheus не успевает закончить опрос до следующего.
3. **Не задан retention.** Через месяц диск заполнен на 100%.
4. **`localhost` внутри контейнера.** Для Prometheus это он сам; цели задаются именами сервисов.
5. **Путать relabel и metric_relabel.** Первый фильтрует цели, второй — серии; правило «не туда» даёт пустоту.
6. **Нет `external_labels`.** В общем хранилище два кластера сливаются в один `job`.
7. **Скрейпить счётчик раз в минуту.** `rate` по двум точкам даёт шум.
8. **Один Prometheus «на всё» без remote write.** Retention упирается в 15 дней, истории для разбора не хватает.

---

## 6. Сломай и почини

### Поломка 1: цель `node` в статусе DOWN

```bash
docker compose stop node-exporter
curl -s 127.0.0.1:9090/api/v1/targets?state=active | jq -r '.data.activeTargets[] | select(.labels.job=="node") | "\(.health) \(.lastError)"'
docker compose start node-exporter
```

**Симптом:** `up{job="node"} == 0`, в `/targets` ошибка `connection refused`, остальные цели живы.

**Разбор:** «down» значит «Prometheus не получил ответ». По частоте: процесс не запущен, порт не тот, сеть, неверный путь. Смотрите `lastError`: `connection refused` — процесс/порт, `context deadline exceeded` — таймаут.

**Лечение:** проверить изнутри контейнера Prometheus (`wget -qO- http://node-exporter:9100/metrics`), затем `docker compose ps` и `ss -tulpn` на хосте, и только потом править конфиг. Перезапуск Prometheus тут не помогает.

### Поломка 2: цель UP, но серий нет

```bash
sed -i 's|static_configs: \[{targets: \["app:8000"\]}\]|static_configs: [{targets: ["app:8000"]}]\n    metrics_path: /metric|' prometheus/prometheus.yml
docker compose restart prometheus
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=count(http_requests_total)' | jq -c '.data.result'
```

**Симптом:** `up{job="app"} == 1`, `scrape_samples_scraped` около нуля, запросы по `http_requests_total` пусты.

**Разбор:** `up` означает лишь «HTTP 200 получен». Если `metrics_path` ведёт на страницу без метрик, Prometheus получает пустой набор и считает scrape успешным. Та же картина при `metric_relabel_configs` с ошибочным `drop`.

**Лечение:** посмотреть `scrape_samples_scraped` и сырой ответ (`curl app:8000/metrics`), проверить `metrics_path`, затем `metric_relabel_configs`. Правило: `up == 1` — ещё не «метрики есть».

---

## 7. Контрольные вопросы

<details><summary>1. Почему Prometheus работает по pull-модели?</summary>

Сервер сам опрашивает цели: частота задаётся централизованно, `up` даёт бесплатный health-check, на хостах не нужен агент. Минус — нужна сеть от Prometheus к цели.
</details>

<details><summary>2. Чем `scrape_interval` отличается от `evaluation_interval`?</summary>

Первый — частота опроса целей, второй — частота пересчёта правил по уже собранным данным.
</details>

<details><summary>3. Что означает `up == 0`?</summary>

Успешный HTTP-ответ при scrape не получен. Причина в процессе, порте, сети или конфиге, но не в качестве самих метрик.
</details>

<details><summary>4. Чем `relabel_configs` отличается от `metric_relabel_configs`?</summary>

Первый применяется к цели до scrape (какие цели брать, как назвать), второй — к сериям после scrape (что сохранить и как переименовать).
</details>

<details><summary>5. Зачем `external_labels`?</summary>

Добавляются при remote write, чтобы различать кластеры и окружения в общем хранилище и не смешивать одинаковые `job`.
</details>

<details><summary>6. Как оценить размер базы?</summary>

По числу активных серий: 1–2 байта на сэмпл. 100 тыс. серий при 15 с — около 0.9 ГБ в сутки, ~13 ГБ на 15 дней.
</details>

<details><summary>7. Что будет с remote write при недоступности приёмника?</summary>

Данные копятся в очереди поверх WAL. Когда место на диске кончится — начнётся потеря сэмплов.
</details>

<details><summary>8. Что даёт `file_sd`?</summary>

Список целей читается из файла, который обновляет другая система; изменения подхватываются без рестарта — компромисс между статикой и discovery.
</details>

<details><summary>9. Почему Pushgateway — антипаттерн для cron?</summary>

Метрики не имеют `instance`, не истекают и «залипают»: задача может не запускаться месяц, а график показывает старое значение.
</details>

<details><summary>10. Как понять, что цель отдаёт не те метрики?</summary>

Сравнить `scrape_samples_scraped` с ожидаемым, посмотреть `curl <target>/metrics`, проверить `metrics_path` и `metric_relabel_configs`.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил pull-модель и её ограничения, привёл два случая, где нужен push.
- [ ] Поднял node_exporter и cAdvisor, обе цели в статусе `up`.
- [ ] Показал `up`, `scrape_duration_seconds`, `scrape_samples_scraped` по своим целям.
- [ ] Перевёл job на `file_sd` и добавил метки через relabel.
- [ ] Посчитал число активных серий и оценил размер базы на 15 дней.
- [ ] Настроил remote write и увидел `external_labels` во втором хранилище.
- [ ] Проверил конфиг `promtool` до запуска.
- [ ] Воспроизвёл обе поломки и объяснил разницу между `up` и наличием метрик.

**Дальше:** [10.3. PromQL: запросы, которые отвечают на вопросы](03-promql.md).
