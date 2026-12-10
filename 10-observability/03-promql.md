# 10.3. PromQL: запросы, которые отвечают на вопросы

**7 часов · `rate`, `histogram_quantile` и почему «пусто» — это тоже ответ**

---

## 1. Зачем это

PromQL — язык, на котором вы разговариваете с метриками. Плохой запрос даёт красивый, но бессмысленный график: `rate` за 5 секунд, среднее вместо p99, `sum` без `by (le)`. Хороший отвечает на вопросы: «какая доля 5xx за 5 минут», «какой эндпоинт самый медленный», «когда кончится диск».

На собеседовании PromQL спрашивают почти всегда: «посчитайте долю ошибок», «чем `rate` отличается от `irate`», «как получить p95». Этот урок — словарь, из которого потом собираются дашборды (10.5), алерты (10.4) и SLO (10.8).

---

## 2. Теоретический базис

### Типы и селекторы

Три типа значений: **scalar**, **instant vector** (одно значение на серию), **range vector** (несколько значений, `[5m]`). Функции `rate`, `increase`, `avg_over_time` принимают только range vector.

Селектор: имя метрики плюс матчеры `=`, `!=`, `=~`, `!~`. Регулярки **якорные**: `path=~"/api"` не совпадёт с `/api/users`, нужно `path=~"/api.*"`. `offset 1h` сдвигает запрос на час назад, `@ <ts>` — на конкретный момент.

### Counters: rate, irate, increase

Счётчик только растёт, поэтому «сколько сейчас» бесполезно — нужна скорость:

- `rate(x[5m])` — прирост в секунду, усреднённый по окну, с экстраполяцией на края;
- `irate(x[5m])` — скорость по двум последним точкам (резкие всплески, шумно);
- `increase(x[1h])` — прирост за окно целиком;
- `resets(x[1h])` — сколько раз счётчик обнулялся (перезапуск сервиса).

Правила: окно `rate` — минимум 4 `scrape_interval` (при 15 с это `[1m]` и больше), иначе мало точек и результат скачет. `rate` на gauge — ошибка: gauge не монотонен, «скорость» бессмысленна.

### Gauges: производные величины

Для величин «туда-сюда» (память, очередь) берут `avg_over_time`, `max_over_time`, `min_over_time`, `deriv` (наклон), `predict_linear(x[6h], 4*3600)` — прогноз через 4 часа. `predict_linear` — единственный способ увидеть «диск кончится к утру» заранее.

### Гистограммы и квантили

`histogram_quantile(0.95, ...)` считает квантиль по бакетам, а не по сырым значениям. Обязательный паттерн:

```promql
histogram_quantile(0.95,
  sum by (le) (rate(http_request_duration_seconds_bucket{job="app"}[5m])))
```

Разберём: `_bucket` — накопительные счётчики «сколько запросов быстрее `le`», `rate` даёт скорость прироста, `sum by (le)` складывает все серии по бакетам, `histogram_quantile` интерполирует. Забыли `sum by (le)` — получите квантиль по одной серии или `NaN`.

Точность ограничена сеткой бакетов: за последним бакетом начинается `+Inf`, поэтому p99 «за 2.5 с» может быть неточным. Бакеты задают под сервис, а не «по умолчанию».

### Агрегация

`sum`, `avg`, `min`, `max`, `count` с `by (label)` (оставить) или `without (label)` (убрать). `topk(3, ...)` — три самые большие серии. Отдельно `quantile(0.95, gauge)` — квантиль по **значениям серий** (например, p95 памяти по контейнерам), это не то же самое, что `histogram_quantile`.

Бинарные операции сопоставляют серии по меткам: `on(...)`/`ignoring(...)` задают, по каким меткам, `group_left` — «много к одному».

### absent и что делать с пустотой

`absent(x)` возвращает 1, если селектор не дал ни одной серии. Пустой результат `rate` — не «ноль», а «данных нет»: график просто исчезает. Для алертов «метрика пропала» используют `absent_over_time(x[10m])`.

### Recording rules

Правило записывает результат запроса как новую метрику:

```yaml
groups:
  - name: red
    interval: 30s
    rules:
      - record: job:http_requests:rate5m
        expr: sum by (job) (rate(http_requests_total[5m]))
```

Зачем: дорогие запросы считаются один раз, дашборды и алерты используют готовую серию, история хранится дольше. Именование — `level:metric:operations`. Проверка — `promtool check rules`.

### Стоимость запросов

Стоимость растёт от числа серий в селекторе, длины окна и числа шагов. `{__name__=~".+"}` читает всю базу и почти всегда убивает сервер. Дорогие выражения выносят в recording rules, селекторы сужают по `job` и меткам.

---

## 3. Команды и синтаксис

| Запрос / команда | Что делает | Когда использовать |
|---|---|---|
| `up{job="app"}` | 1/0 по цели | жив ли сервис |
| `sum(rate(http_requests_total{job="app"}[5m]))` | RPS | трафик |
| `sum(rate(http_requests_total{job="app",status=~"5.."}[5m])) / sum(rate(http_requests_total{job="app"}[5m]))` | доля 5xx | качество |
| `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="app"}[5m])))` | p95 | задержка |
| `topk(3, sum by (path) (rate(http_request_duration_seconds_sum[5m])) / sum by (path) (rate(http_request_duration_seconds_count[5m])))` | топ-3 медленных эндпоинта | поиск узкого места |
| `predict_linear(node_filesystem_avail_bytes{mountpoint="/"}[6h], 4*3600) < 0` | прогноз заполнения | диск |
| `absent(up{job="app"})` | 1, если серии нет | «метрика пропала» |
| `promtool check rules rules.yml` | валидация правил | перед деплоем |

---

## 4. Лабораторная работа

Стек из 10.1–10.2 запущен, метрики `http_requests_total` и `http_request_duration_seconds` собираются.

### Шаг 1. RED-запросы

```promql
sum(rate(http_requests_total{job="app"}[5m]))
sum(rate(http_requests_total{job="app",status=~"5.."}[5m])) / sum(rate(http_requests_total{job="app"}[5m]))
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="app"}[5m])))
```

```bash
for i in $(seq 1 200); do curl -s -o /dev/null http://127.0.0.1:8080/work & done; wait
```

**Проверка:** RPS > 0, доля 5xx около 0.02, p95 ≈ 0.25.

### Шаг 2. Разбить по эндпоинтам и найти худший

```promql
sum by (path) (rate(http_requests_total{job="app"}[5m]))
histogram_quantile(0.95, sum by (le, path) (rate(http_request_duration_seconds_bucket{job="app"}[5m])))
topk(3, sum by (path) (rate(http_request_duration_seconds_sum{job="app"}[5m])) / sum by (path) (rate(http_request_duration_seconds_count{job="app"}[5m])))
```

**Проверка:** `/slow` даёт p95 ≈ 1.5 с и попадает в топ; `/metrics` в выдаче нет.

### Шаг 3. Counters против gauges

```promql
rate(http_requests_total{job="app"}[1m])        # корректно: counter
avg_over_time(app_inflight_requests[10m])       # корректно: gauge
rate(app_inflight_requests[5m])                 # ошибка: rate по gauge
```

**Проверка:** третий запрос даёт мусор (в том числе отрицательные значения).

### Шаг 4. absent и честная пустота

```promql
count(http_requests_total{job="app"})
absent(up{job="app"})
count(rate(http_requests_total{job="app"}[10s]))   # окно короче двух scrape
```

**Проверка:** `absent` = 0 (серия есть); `count(rate(...[10s]))` пуст — в окне меньше двух точек.

### Шаг 5. Recording rule

```yaml
# prometheus/rules/red.yml
groups:
  - name: red
    interval: 30s
    rules:
      - record: job:http_requests:rate5m
        expr: sum by (job) (rate(http_requests_total[5m]))
      - record: job:http_errors:ratio5m
        expr: sum by (job) (rate(http_requests_total{status=~"5.."}[5m])) / sum by (job) (rate(http_requests_total[5m]))
```

```yaml
# в prometheus/prometheus.yml
rule_files: ["/etc/prometheus/rules/*.yml"]
```

```bash
docker compose restart prometheus
sleep 40
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=job:http_errors:ratio5m' | jq -c '.data.result'
```

**Проверка:** серия `job:http_errors:ratio5m{job="app"}` существует и совпадает с ручным запросом.

### Шаг 6. Оценить стоимость

```bash
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=count by (__name__)({__name__=~".+"})' | jq '.data.result | length'
curl -s 127.0.0.1:9090/api/v1/query --data-urlencode 'query=count(http_requests_total)' | jq -c '.data.result'
```

**Проверка:** видно общее число метрик и число серий у одной; `{__name__=~".+"}` — худшее, что можно сделать.

---

## 5. Частые ошибки новичков

1. **`rate` по gauge.** Скорость немонотонной величины бессмысленна, значения скачут и уходят в минус.
2. **Окно `rate` короче двух scrape.** Результат пуст или дёргается; минимум — 4 интервала.
3. **`irate` вместо `rate` в алертах.** `irate` видит только две точки и шумит: алерт флапает.
4. **`histogram_quantile` без `sum by (le)`.** Один бакет на серию — `NaN` или бессмысленная цифра.
5. **Среднее вместо квантиля.** «Средняя латентность 150 мс» при p99 в 2 с.
6. **Усреднение квантилей.** `avg(p95)` по инстансам неверно; складывают бакеты.
7. **`increase` в алерте на медленный рост.** Экстраполяция на краях окна даёт скачки при каждом scrape.
8. **Тяжёлые запросы в панели.** `{__name__=~".+"}` и часовые окна с шагом 15 с кладут сервер.

---

## 6. Сломай и почини

### Поломка 1: запрос возвращает пусто

```promql
count(rate(http_requests_total{job="app"}[10s]))
count(rate(http_requests_total{job="app"}[1m]))
```

**Симптом:** первый запрос пуст, второй работает. В Grafana панель просто исчезает, и кажется, что «метрик нет».

**Разбор:** `rate` нужно минимум два сэмпла в окне. При `scrape_interval: 15s` окно `[10s]` содержит 0–1 точку — результата нет. Пустота не равна нулю: `rate` не может вернуть 0, если данных не было.

**Лечение:** окно ≥ `4 × scrape_interval`; проверить `count_over_time(x[5m])` — если 0, проблема в сборе, а не в запросе. В панелях использовать `$__rate_interval` (10.5).

### Поломка 2: p95 показывает `NaN` или `+Inf`

```promql
histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{job="app",le!="+Inf"}[5m])))
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="app"}[5m])))
```

**Симптом:** первый вариант даёт `+Inf` (или `NaN`), второй — нормальные 0.25 с.

**Разбор:** `histogram_quantile` интерполирует внутри бакетов и требует границу `+Inf`. Отфильтровали её — верхняя граница неизвестна, квантиль уходит в бесконечность. `NaN` появляется, когда после агрегации осталось меньше двух бакетов.

**Лечение:** всегда `sum by (le)` по всем бакетам, без фильтров `le`; проверять `count by (le)` до расчёта. Если бакеты не подходят под SLO — переделать их в коде, а не «подкрутить» запрос.

---

## 7. Контрольные вопросы

<details><summary>1. Чем instant vector отличается от range vector?</summary>

Instant — одно значение на серию в текущий момент. Range — набор значений за окно `[5m]`; только его принимают `rate`, `increase`, `avg_over_time`.
</details>

<details><summary>2. Чем `rate` отличается от `irate`?</summary>

`rate` усредняет по всему окну с экстраполяцией — устойчив, годится для графиков и алертов. `irate` берёт две последние точки — резче, но шумно.
</details>

<details><summary>3. Почему `rate` нельзя применять к gauge?</summary>

Gauge не монотонен: «скорость» будет скакать и уходить в минус. Для gauge — `avg_over_time`, `deriv`, `predict_linear`.
</details>

<details><summary>4. Зачем `sum by (le)` перед `histogram_quantile`?</summary>

Квантиль считается по накопительным бакетам. Нужно сложить все серии по каждой границе `le`, иначе функция получает неполную гистограмму и возвращает `NaN` или `+Inf`.
</details>

<details><summary>5. Чем `histogram_quantile` отличается от `quantile`?</summary>

`histogram_quantile` считает квантиль распределения запросов по бакетам. `quantile(0.95, gauge)` — квантиль по значениям серий (например, по памяти контейнеров).
</details>

<details><summary>6. Почему пустой результат — не ноль?</summary>

Ноль — это значение, пустота — отсутствие данных. График исчезает, алерт на `> 0` не срабатывает. Для «данных нет» нужен `absent`/`absent_over_time`.
</details>

<details><summary>7. Зачем recording rules?</summary>

Считать дорогой запрос один раз и хранить результат серией: дешевле для дашбордов, консистентнее для алертов.
</details>

<details><summary>8. Что такое `offset` и `@`?</summary>

`offset 1h` сдвигает окно на час назад (сравнение с прошлым), `@ <timestamp>` фиксирует момент вычисления — удобно для запросов «на момент деплоя».
</details>

<details><summary>9. Что не так с `{__name__=~".+"}`?</summary>

Читает все серии базы: огромная нагрузка на CPU и память, часто таймаут. Сужайте селектор по `job`, метрике и меткам.
</details>

<details><summary>10. Как посчитать топ-3 самых медленных эндпоинта?</summary>

Средняя длительность по пути: `sum by (path)(rate(_sum[5m])) / sum by (path)(rate(_count[5m]))`, затем `topk(3, ...)`.
</details>

---

## 8. Критерий готовности

- [ ] Написал RED-запросы (RPS, доля 5xx, p95) и объяснил каждую функцию.
- [ ] Разбил метрики по `path` и нашёл самый медленный эндпоинт через `topk`.
- [ ] Показал разницу `rate` и `irate` на живых данных.
- [ ] Воспроизвёл пустой результат при коротком окне и объяснил причину.
- [ ] Получил `NaN`/`+Inf` от `histogram_quantile` и починил запрос.
- [ ] Создал recording rule, проверил `promtool` и сравнил с ручным запросом.
- [ ] Оценил стоимость запроса по числу серий.
- [ ] Объяснил, чем `absent` отличается от `up == 0`.

**Дальше:** [10.4. Alertmanager: чтобы алерт не был шумом](04-alertmanager.md).
