# 10.4. Alertmanager: чтобы алерт не был шумом

**6 часов · маршрутизация, `for`, inhibition и почему «у нас 200 алертов» — это не мониторинг**

---

## 1. Зачем это

Алерт — единственный механизм наблюдаемости, который будит человека. Если он срабатывает на каждую ерунду, через неделю его отключают — и тогда пропускают аварию. Если он не срабатывает, потому что маршрут настроен на `severity="crit"`, а правило пишет `critical`, мониторинга нет, хотя дашборды зелёные.

Alertmanager — не «отправлялка писем», а фильтр между «условие выполнилось» и «человек проснулся»: группирует, подавляет зависимые алерты, уважает тишину на время работ и повторяет уведомление, пока проблему не закрыли.

---

## 2. Теоретический базис

### Путь алерта

1. Правило в Prometheus вычисляется каждые `evaluation_interval`.
2. Если условие верно, появляется серия `ALERTS{alertname="...", alertstate="pending"}`.
3. Через `for` состояние становится `firing` — только тогда алерт уходит в Alertmanager.
4. Alertmanager раскладывает его по маршрутам, группирует, проверяет inhibition и silences и отправляет в `receiver` (webhook, email, Slack, PagerDuty).

### `for` — главный инструмент против шума

`for: 5m` означает: условие должно держаться непрерывно пять минут. Всё это время алерт в состоянии `pending` и никого не будит. Кратковременный всплеск 5xx за 30 секунд не разбудит дежурного, а устойчивая деградация — разбудит.

Без `for` (или с `for: 0m`) любой единичный сэмпл — событие: алерт флапает, уведомления идут пачками, доверие к системе падает.

### Симптом, а не причина

Правильный алерт описывает то, что чувствует пользователь: «доля 5xx выше 5% пять минут», «p99 выше 1 с десять минут», «сервис недоступен две минуты». Неправильный — «CPU выше 80%»: процессор может быть загружен полезной работой. Причина (CPU, диск, память) — материал для дашборда и для диагностики, в алертах она допустима только с низким severity.

### Маршрутизация

```yaml
route:
  receiver: chat
  group_by: [alertname, job]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
  routes:
    - matchers: ['severity="critical"']
      receiver: pager
      group_wait: 10s
      repeat_interval: 1h
```

Дерево маршрутов читается сверху вниз: первый совпавший узел забирает алерт, если не выставлен `continue: true`. `matchers` — список строк `label="value"` (в старых конфигах — `match`).

### Группировка

`group_by` задаёт, по каким меткам склеивать алерты в одно уведомление; `group_wait` — сколько подождать, чтобы собрать пачку; `group_interval` — как часто обновлять отправленную группу; `repeat_interval` — через сколько повторять активный алерт. Плохой `group_by` — главная причина «спама»: если группировать по `instance`, двадцать подов дадут двадцать писем вместо одного.

### Inhibition

Подавление зависимых алертов: если упал узел, нет смысла присылать пять алертов о сервисах на нём. Работает по `equal`-меткам — подавляется только алерт с совпадающими метками.

```yaml
inhibit_rules:
  - source_matchers: ['alertname="ServiceDown"']
    target_matchers: ['severity="warning"']
    equal: [job]
```

### Silences

Тишина — временное отключение уведомлений по матчерам, с обязательным сроком и комментарием: «деплой 14:00–15:00». В отличие от inhibition, создаётся руками (или CI) и не зависит от другого алерта.

### Dead man's switch

Алерт, который **всегда** в состоянии firing: `expr: vector(1)`. Если он перестал приходить — сломан сам конвейер (Prometheus, Alertmanager, маршрут). Это единственный способ заметить, что мониторинг умер.

---

## 3. Команды и синтаксис

| Команда | Что делает | Когда использовать |
|---|---|---|
| `amtool check-config alertmanager.yml` | проверяет конфиг и маршруты | перед деплоем |
| `amtool config routes test --config.file=... severity=critical` | показывает, какой receiver получит алерт | отладка маршрута |
| `amtool silence add alertname=HighLatencyP99 --duration=1h --comment="deploy"` | создаёт тишину | работы |
| `amtool silence query` | активные тишины | «почему молчит» |
| `curl -s localhost:9093/api/v2/status` | состояние кластера AM | health |
| `curl -X POST localhost:9093/-/reload` | перечитать конфиг | правка маршрутов |

---

## 4. Лабораторная работа

Продолжаем стек из 10.3. Добавляем Alertmanager, правила и приёмник уведомлений.

### Шаг 1. Приёмник и Alertmanager

```yaml
# добавить в services
  alertmanager:
    image: prom/alertmanager:v0.27.0
    volumes: ["./alertmanager:/etc/alertmanager:ro"]
    ports: ["127.0.0.1:9093:9093"]
  sink:
    image: mendhak/http-https-echo:31
    ports: ["127.0.0.1:8085:8080"]
```

```yaml
# prometheus/prometheus.yml
alerting:
  alertmanagers:
    - static_configs: [{targets: ["alertmanager:9093"]}]
```

### Шаг 2. Пять алертов

```yaml
# prometheus/rules/alerts.yml
groups:
  - name: red
    interval: 30s
    rules:
      - alert: ServiceDown
        expr: up{job="app"} == 0
        for: 2m
        labels: {severity: critical}
        annotations:
          summary: "app недоступен"
          runbook_url: "https://example.com/runbooks/service-down"
      - alert: HighErrorRate
        expr: sum(rate(http_requests_total{job="app",status=~"5.."}[5m])) / sum(rate(http_requests_total{job="app"}[5m])) > 0.05
        for: 5m
        labels: {severity: critical}
        annotations: {summary: "доля 5xx выше 5%"}
      - alert: HighLatencyP99
        expr: histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{job="app"}[5m]))) > 1
        for: 10m
        labels: {severity: warning}
        annotations: {summary: "p99 выше 1 с"}
      - alert: DiskWillFill
        expr: predict_linear(node_filesystem_avail_bytes{mountpoint="/"}[6h], 4*3600) < 0
        for: 30m
        labels: {severity: warning}
        annotations: {summary: "диск заполнится за 4 часа"}
      - alert: ContainerOOM
        expr: increase(container_oom_events_total[10m]) > 0
        for: 1m
        labels: {severity: critical}
        annotations: {summary: "контейнер убит OOM"}
```

### Шаг 3. Маршрутизация в два канала

```yaml
# alertmanager/alertmanager.yml
route:
  receiver: chat
  group_by: [alertname, job]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
  routes:
    - matchers: ['severity="critical"']
      receiver: pager
      group_wait: 10s
      repeat_interval: 1h
    - matchers: ['alertname="Watchdog"']
      receiver: chat
      repeat_interval: 5m
receivers:
  - name: chat
    webhook_configs: [{url: "http://sink:8080/chat"}]
  - name: pager
    webhook_configs: [{url: "http://sink:8080/pager"}]
```

```bash
docker compose up -d --wait
docker compose exec alertmanager amtool check-config /etc/alertmanager/alertmanager.yml
docker compose exec alertmanager amtool config routes test --config.file=/etc/alertmanager/alertmanager.yml severity=critical
```

**Проверка:** `routes test` даёт `pager` для `critical` и `chat` для `warning`.

### Шаг 4. Dead man's switch

```yaml
      - alert: Watchdog
        expr: vector(1)
        labels: {severity: none}
        annotations: {summary: "конвейер алертов жив"}
```

**Проверка:** в Alertmanager всегда есть один firing-алерт `Watchdog`. Если его нет — сломан конвейер, а не сервис.

### Шаг 5. Сломать сервис и посмотреть, что придёт

```bash
docker compose stop app
sleep 150
docker compose logs --tail 40 sink | grep -E 'alertname|pager' | tail -10
docker compose start app
```

**Проверка:** через ~2 минуты в лог `sink` пришёл JSON с `alertname: ServiceDown`; уведомление ушло в `pager`.

### Шаг 6. Inhibition и silence

```yaml
inhibit_rules:
  - source_matchers: ['alertname="ServiceDown"']
    target_matchers: ['severity="critical"']
    equal: [job]
```

```bash
docker compose exec alertmanager amtool silence add alertname=HighLatencyP99 --duration=30m --comment="deploy 10.5"
docker compose exec alertmanager amtool silence query
```

**Проверка:** при активном `ServiceDown` алерты того же `job` подавлены; silence виден в списке и истечёт через 30 минут.

### Шаг 7. Уборка

```bash
docker compose down
```

---

## 5. Частые ошибки новичков

1. **`for: 0m` у всего.** Каждый единичный сэмпл — инцидент; алерт флапает и обесценивается.
2. **Алерт на причину.** «CPU 85%» будит ночью, хотя сервис отвечает за 20 мс.
3. **Нет `runbook_url`.** Дежурный идёт читать конфиг вместо инструкции.
4. **`group_by` по `instance`.** Двадцать подов — двадцать писем.
5. **`repeat_interval: 5m` для warning.** Один алерт приходит 12 раз в час и перестаёт читаться.
6. **Маршрут-сирота.** Правило ставит `severity: warning`, маршрут ждёт `sev="warning"` — уведомлений нет.
7. **Silence без срока.** Тишина «навсегда» однажды скрывает аварию; всегда `--duration`.
8. **Inhibition без `equal`.** Подавляет все алерты подряд, включая чужие сервисы.

---

## 6. Сломай и почини

### Поломка 1: алерт firing, уведомление не приходит

```bash
docker compose exec alertmanager amtool alert query
docker compose logs --tail 30 alertmanager | grep -iE 'notify|error|route'
```

**Симптом:** в Prometheus `ALERTS{alertstate="firing"} = 1`, в Alertmanager алерт виден, но в `sink` пусто.

**Разбор:** смотреть по цепочке. Алерт в AM, но не уходит — маршрут не совпал, receiver указан с опечаткой, `group_wait` ещё не истёк или уведомление подавлено inhibition/silence. `amtool config routes test` показывает решение маршрутизатора за секунду.

**Лечение:** проверить имя receiver, прогнать `amtool config routes test` с реальными метками, посмотреть `group_wait` (30 с — норма, а не «не приходит»), затем `amtool silence query` и inhibition.

### Поломка 2: алерт флапает

```yaml
      - alert: Flicker
        expr: sum(rate(http_requests_total{job="app",status=~"5.."}[1m])) > 0
        for: 0m
        labels: {severity: warning}
```

```bash
docker compose restart prometheus
sleep 120
docker compose exec alertmanager amtool alert query | head -20
```

**Симптом:** уведомления приходят пачками каждые несколько минут, состояние `firing`/`resolved` меняется десятки раз.

**Разбор:** окно `[1m]` при scrape раз в 15 с — это 4 точки; порог `> 0` срабатывает от одного 500-го, а `for: 0m` не даёт условию устояться. Каждое колебание счётчика становится событием.

**Лечение:** `for` ≥ 5 минут, окно `rate` ≥ 5 минут, порог с запасом (не «> 0», а «> 1% доли ошибок»), `repeat_interval` больше окна. Флап — признак порога, выставленного по границе шума.

---

## 7. Контрольные вопросы

<details><summary>1. Какой путь проходит алерт от правила до человека?</summary>

Правило → `ALERTS` → `pending` → `for` → `firing` → Alertmanager → route → group → inhibit/silence → receiver.
</details>

<details><summary>2. Что делает `for`?</summary>

Требует, чтобы условие держалось непрерывно заданное время. До этого алерт в `pending` и не уведомляет — так отсекаются кратковременные всплески.
</details>

<details><summary>3. Чем inhibition отличается от silence?</summary>

Inhibition — автоматическое подавление зависимых алертов по правилу и совпадению меток. Silence — ручное отключение уведомлений по матчерам с обязательным сроком.
</details>

<details><summary>4. Что такое `group_by`, `group_wait`, `group_interval`?</summary>

`group_by` — по каким меткам склеивать алерты в одно уведомление; `group_wait` — сколько ждать сбора пачки; `group_interval` — как часто обновлять отправленную группу.
</details>

<details><summary>5. Почему алерт на CPU — плохой алерт?</summary>

CPU — причина, а не симптом: он может быть загружен полезной работой. Пользователю важно «медленно» или «ошибки», а причина — материал для дашборда.
</details>

<details><summary>6. Зачем `runbook_url` в аннотации?</summary>

Дежурный получает ссылку на инструкцию: что проверить, что откатить, кого позвать. Без неё алерт — просто тревога без действия.
</details>

<details><summary>7. Что такое dead man's switch?</summary>

Алерт, который всегда firing (`vector(1)`). Если он перестал приходить — сломан конвейер уведомлений, а не сервис.
</details>

<details><summary>8. Почему `group_by` по `instance` даёт спам?</summary>

Каждый под — отдельная группа, поэтому одно событие превращается в десятки писем. Группируют по `alertname`, `job`, `service`.
</details>

<details><summary>9. Как проверить, куда уйдёт алерт, не отправляя его?</summary>

`amtool config routes test --config.file=... severity=critical` — показывает receiver, который выберет маршрутизатор.
</details>

<details><summary>10. Что делать, если алертов слишком много?</summary>

Сначала убрать причинные и добавить `for`, затем объединить группы (`group_by`), потом увеличить `repeat_interval`. Цель — не «меньше алертов», а «каждый алерт требует действия».
</details>

---

## 8. Критерий готовности

- [ ] Настроил пять алертов с `for`, `severity` и `runbook_url`.
- [ ] Проверил конфиг `amtool check-config` и маршрут через `routes test`.
- [ ] Получил уведомление в приёмник и показал JSON с метками.
- [ ] Показал, что `for` отсекает короткий всплеск (алерт в `pending`, не уведомляет).
- [ ] Настроил inhibition и объяснил, какие алерты подавляются.
- [ ] Создал silence с комментарием, проверил `silence query`.
- [ ] Поднял Watchdog и объяснил, зачем он.
- [ ] Воспроизвёл обе поломки: «не приходит» и «флапает».

**Дальше:** [10.5. Grafana: дашборд как код](05-grafana.md).
