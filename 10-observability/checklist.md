# Гейт М10 — чек-лист

Модуль закрыт, когда каждый пункт проверен командой. «Смотрел дашборд» — не аргумент: наблюдаемость прощает красивые графики и не прощает отсутствие цифры в нужный момент.

---

## 1. Уроки и конспекты

- [ ] Все 9 уроков пройдены, лабораторные сделаны.
- [ ] В `notes/10-observability/` есть конспект по каждому уроку.
- [ ] Вопросы модуля — 32 из 40 минимум.
- [ ] Журнал ошибок: ≥ 6 записей, в каждой — «как не повторить».

---

## 2. Стек и доступы

```bash
cd ~/lab/obs
docker compose config >/dev/null && echo "конфиг ок"
docker compose up -d --wait; echo "код: $?"
docker compose ps --format 'table {{.Name}}\t{{.Status}}'
curl -s 127.0.0.1:9090/-/ready
curl -s 127.0.0.1:3000/api/health
curl -s 127.0.0.1:3100/ready
curl -s 127.0.0.1:3200/ready
curl -s 127.0.0.1:9093/api/v2/status | jq -r '.cluster.status'
```

- [ ] Все сервисы стека запущены, `up -d --wait` возвращает 0.
- [ ] Порты опубликованы только на `127.0.0.1` и проброшены через VirtualBox.
- [ ] Версии совпадают с ориентирами: Prometheus 2.54, Grafana 11.2, Loki 3.1, Alloy 1.4, Collector 0.110.
- [ ] Grafana отвечает `database: ok`, Prometheus — `Ready`.

---

## 3. Prometheus: scrape и цели

```bash
curl -s 127.0.0.1:9090/api/v1/targets?state=active \
  | jq -r '.data.activeTargets[] | "\(.labels.job)\t\(.health)\t\(.lastError)"'
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=up' | jq -c '.data.result[].metric'
docker compose exec prometheus promtool check config /etc/prometheus/prometheus.yml
docker compose exec prometheus du -sh /prometheus
```

- [ ] Все цели `up`, ошибок в `lastError` нет.
- [ ] node_exporter и cAdvisor собираются, метрики хоста и контейнеров есть.
- [ ] Конфиг проходит `promtool check config`.
- [ ] Retention задан по времени **и** по размеру, значения объяснены.
- [ ] Настроен remote write (или объяснено, почему нет) и `external_labels`.

---

## 4. PromQL и правила

```bash
curl -s 127.0.0.1:9090/api/v1/rules | jq -r '.data.groups[].rules[] | "\(.name) \(.type)"'
docker compose exec prometheus promtool check rules /etc/prometheus/rules/*.yml
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=job:http_errors:ratio5m' | jq -c '.data.result'
```

- [ ] RED-запросы (RPS, доля 5xx, p95) выполняются и объяснены.
- [ ] `topk` находит самый медленный эндпоинт.
- [ ] Recording rules загружены и дают те же значения, что ручные запросы.
- [ ] Воспроизведены пустой `rate` и `NaN`/`+Inf` у `histogram_quantile`.
- [ ] Объяснена стоимость запроса через число серий.

---

## 5. Alertmanager: маршруты и тишина

```bash
docker compose exec alertmanager amtool check-config /etc/alertmanager/alertmanager.yml
docker compose exec alertmanager amtool config routes test \
  --config.file=/etc/alertmanager/alertmanager.yml severity=critical
docker compose exec alertmanager amtool alert query | jq -r '.[].labels.alertname'
docker compose exec alertmanager amtool silence query
```

- [ ] Пять алертов с `for`, `severity` и `runbook_url`.
- [ ] `routes test` показывает `pager` для critical и `chat` для warning.
- [ ] Уведомление реально пришло в приёмник (виден JSON с метками).
- [ ] Inhibition подавляет зависимые алерты по `equal`.
- [ ] Silence создаётся с `--duration` и комментарием.
- [ ] Watchdog активен; объяснено, что будет, если он исчезнет.

---

## 6. Grafana: дашборд как код

```bash
curl -s -u admin:admin 127.0.0.1:3000/api/dashboards/uid/red | jq -r '.dashboard.title'
jq '.panels[].targets[]?.expr' grafana/dashboards/red.json
docker compose down && docker compose up -d --wait
curl -s -u admin:admin 127.0.0.1:3000/api/dashboards/uid/red | jq -r '.dashboard.title'
```

- [ ] Datasource и дашборд поднимаются из файлов (provisioning).
- [ ] Дашборд переживает `down` + `up` без ручных действий.
- [ ] RED-дашборд: RPS, ошибки, p50/p95/p99, насыщение — с единицами.
- [ ] Переменная `$service` работает в режиме одного значения и `All`.
- [ ] Используется `$__rate_interval`, а не жёсткое `[5m]`.
- [ ] Аннотация деплоя ставится через API и видна на панелях.

---

## 7. Логи: Loki и Alloy

```bash
curl -s 127.0.0.1:3100/loki/api/v1/labels | jq -r '.data[]'
curl -sG 127.0.0.1:3100/loki/api/v1/series --data-urlencode 'match[]={job="docker"}' | jq '.data | length'
curl -sG 127.0.0.1:3100/loki/api/v1/query_range \
  --data-urlencode 'query={job="docker"} |= "error"' --data-urlencode 'limit=3' | jq '.data.result | length'
```

- [ ] Логи контейнеров собираются, метки `job` и `container` на месте.
- [ ] Поиск по тексту и по `|=` работает.
- [ ] `| json | status >= 500` фильтрует как число.
- [ ] `count_over_time` и `topk` дают топ ошибок по путям.
- [ ] `retention_period` и compactor включены, размер чанков измерен.
- [ ] Высококардинальных меток нет (проверено `/series`).

---

## 8. Трейсы: OTel и Tempo

```bash
curl -s 127.0.0.1:3200/ready
docker compose logs --tail 20 otel-collector | grep -ciE 'error|failed' || true
curl -sG 127.0.0.1:3200/api/search --data-urlencode 'tags=service.name=orders-api' | jq '.traces | length'
```

- [ ] Два сервиса инструментированы, `service.name` задан.
- [ ] Трейс одного запроса виден как дерево из двух span'ов.
- [ ] Найдено звено с максимальным self time.
- [ ] Трейс находится по `trace_id` из лога.
- [ ] Настроен tail sampling; ошибки сохраняются всегда.
- [ ] Воспроизведён разрыв трейса и починен проброс контекста.

---

## 9. SLO и burn-rate

```bash
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=slo:error_budget:remaining' | jq -c '.data.result[].value[1]'
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=slo:error_ratio:1h / 0.001' | jq -c '.data.result[].value[1]'
curl -s 127.0.0.1:9090/api/v1/rules | jq -r '.data.groups[] | select(.name=="slo") | .rules[].name'
```

- [ ] SLI сформулирован как `good/valid` и посчитан.
- [ ] Бюджет 99.9% за 28 дней = 40 мин 19 с, расчёт показан.
- [ ] Recording rules для 5m/1h/6h и остатка бюджета работают.
- [ ] Два burn-rate алерта с разными окнами и `for`.
- [ ] Деградация смоделирована, burn rate вырос, алерт сработал.
- [ ] `slo.md` содержит владельца и политику бюджета.

---

## 10. Стоимость и кардинальность

```bash
docker compose exec prometheus promtool tsdb analyze /prometheus | head -20
curl -s 127.0.0.1:9090/api/v1/status/tsdb | jq '.data.headStats.numSeries'
curl -s 127.0.0.1:9090/api/v1/query \
  --data-urlencode 'query=topk(5, count by (__name__)({__name__=~".+"}))' | jq -c '.data.result | length'
docker compose exec loki du -sh /loki
```

- [ ] Число серий, размер базы и топ-5 метрик записаны.
- [ ] Объяснено, как бакеты гистограммы умножают кардинальность.
- [ ] Воспроизведён рост серий после добавления метки.
- [ ] Чистка через `metric_relabel_configs` дала измеримый эффект.
- [ ] `sample_limit` стоит и объяснён.
- [ ] Объём логов за час посчитан, месячный диск прикинут.

---

## 11. Инцидент за 5 минут

Смоделируйте отказ и найдите его, не подглядывая в код:

```bash
docker compose stop app
# таймер: 5 минут
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=up{job="app"}' | jq -c '.data.result'
docker compose start app
```

- [ ] За 5 минут сформулирован диагноз по схеме «что — где — когда — сколько».
- [ ] Названы затронутые SLI и алерт, который сработал.
- [ ] Проверено, что уведомление дошло до приёмника.
- [ ] Записан разбор: симптом, гипотезы, что подтвердилось.

---

## 12. Проект и README

```bash
cd ~/observability
test -f README.md && test -f slo.md && echo "документы на месте"
grep -c "alert:" prometheus/rules/*.yml
ls grafana/dashboards/*.json alertmanager/*.yml loki/*.yml otel/*.yaml
git log --oneline -5
```

- [ ] Репозиторий `observability` собран по [project.md](project.md).
- [ ] JSON-дашборд, правила, конфиги Alertmanager/Loki/OTel — в Git.
- [ ] Пять алертов с runbook-ссылками и записями в `runbooks/`.
- [ ] `slo.md` с расчётом error budget и политикой.
- [ ] README: архитектура, запуск, разбор двух инцидентов.
- [ ] Скриншот/лог сработавшего алерта приложен.

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. Стек и доступы | ☐ | |
| 3. Prometheus: scrape и цели | ☐ | |
| 4. PromQL и правила | ☐ | |
| 5. Alertmanager | ☐ | |
| 6. Grafana как код | ☐ | |
| 7. Логи: Loki и Alloy | ☐ | |
| 8. Трейсы: OTel и Tempo | ☐ | |
| 9. SLO и burn-rate | ☐ | |
| 10. Стоимость и кардинальность | ☐ | |
| 11. Инцидент за 5 минут | ☐ | |
| 12. Проект и README | ☐ | |

Все 12 — гейт М10 сдан. Отметить в трекере и переходить к М11 (DevSecOps и данные), где наблюдаемость превратится в источник сигналов безопасности.
