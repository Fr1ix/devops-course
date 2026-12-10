# 12.8. Chaos engineering и game day

**5 часов · как проверить надёжность, ломая её по плану, а не по расписанию аварий**

---

## 1. Зачем это

Все предыдущие уроки отвечали на вопрос «что делать, когда сломалось». Этот отвечает на другой: «а мы уверены, что не сломается?» Пока система не встречалась с отказом пода, ноды или базы, её устойчивость — предположение. Chaos engineering превращает предположение в эксперимент: формулируем гипотезу, создаём отказ в контролируемых условиях и смотрим, удержался ли SLO.

Game day — это chaos-эксперимент, проведённый командой по плану: с ролями, ограниченным радиусом поражения, критериями остановки и разбором. Он проверяет не только код, но и людей: заметили ли алерт, сработал ли runbook, успели ли откатить.

Спрашивают: «чем chaos отличается от тестирования», «что такое blast radius», «зачем game day». После урока — три эксперимента и ответ, удержался ли SLO.

---

## 2. Теоретический базис

### Принципы

1. **Гипотеза до эксперимента.** «Если убить один под, сервис продолжит отвечать 200, потому что реплик три и PDB разрешает одно недоступное».
2. **Steady state.** Измеримое нормальное состояние: доля ошибок, p99, число реплик, SLO.
3. **Blast radius.** Ограничение: namespace, доля подов, длительность, время суток.
4. **Abort criteria.** Заранее решено, когда останавливаемся: ошибки выше 10%, бюджет сгорел на 5%, IC сказал «стоп».
5. **Наблюдаемость.** Во время эксперимента смотрим те же метрики, что и в проде, а не «кажется, работает».
6. **Разбор.** Результат — не «прошло/не прошло», а список обнаруженных слабых мест и action items.

Chaos engineering — не «сломать всё и посмотреть». Это контролируемый эксперимент с измеримым результатом.

### Инструменты

| Инструмент | Модель | Что умеет |
|---|---|---|
| **Chaos Mesh** | CRD в Kubernetes | pod-kill, network delay/loss, stress CPU/RAM, IO, DNS, time |
| **Litmus** | ChaosEngine + эксперименты из Hub | pod-delete, node-drain, network, disk fill |
| **Chaos Toolkit** | Python-эксперименты | провайдеры для разных платформ |

Chaos Mesh ставится Helm-ом в свой namespace, экспериментами управляют CRD:

- `PodChaos` — `pod-kill`, `pod-failure`, `container-kill`;
- `NetworkChaos` — `delay`, `loss`, `partition`, `bandwidth`;
- `StressChaos` — CPU и память;
- `IOChaos` — задержки и ошибки файловых операций;
- `DNSChaos` — ошибки и подмена DNS;
- `TimeChaos` — сдвиг времени.

Litmus устроен похоже: `ChaosEngine` ссылается на эксперимент, но каталог готовых сценариев шире. Концептуально это тот же chaos engineering.

### Отказы и что они проверяют

| Отказ | Что проверяем | Частая находка |
|---|---|---|
| убить под | readiness, PDB, распределение реплик | все реплики на одной ноде |
| задержка сети | таймауты, retries, circuit breaker | retry без backoff усиливает шторм |
| потеря DNS | кэш, `ndots`, резолв | приложение падает без DNS |
| CPU stress | requests/limits, HPA | throttling и рост latency |
| убить ноду | PDB, anti-affinity, переезд подов | нет свободной ёмкости |
| убить БД | бэкап, restore, retry | единственная реплика = SPOF |

### Game day

| Элемент | Содержание |
|---|---|
| Гипотеза | что должно произойти и почему |
| Steady state | метрики до начала |
| Эксперимент | конкретный CRD и параметры |
| Blast radius | namespace, `mode`, duration |
| Abort | порог ошибок и ответственный |
| Роли | ведущий, оператор, наблюдатель, scribe |
| Результат | SLO удержан/нет, найденные слабости, action items |

Проводится сначала на staging, затем на проде в согласованное окно. В учебном стенде «прод» — это `demo-prod` в вашем k3s.

### Ограничение одного узла

На k3s в одной VM убийство ноды означает смерть всего кластера: control plane и etcd там же. Это не проверка отказоустойчивости, а проверка восстановления. Для настоящего теста «нода умерла» нужен кластер из нескольких нод: kind с тремя нодами (если хватает RAM) или k3s с отдельной worker-VM. В лабораторной ниже основной путь — `kubectl drain` как имитация потери ноды; честно фиксируйте, что при одной ноде поды некуда переезжать.

### Проверка SLO

Эксперимент оценивается не по «сервис жив», а по SLO: доля ошибок за окно, burn rate, p99, время восстановления. Если после убийства пода SLO не изменился — гипотеза подтверждена. Если изменился — вы нашли предел, и это результат, а не провал.

---

## 3. Команды и синтаксис

| Команда / поле | Что делает |
|---|---|
| `helm install chaos-mesh chaos-mesh/chaos-mesh -n chaos-mesh` | ставит контроллер и dashboard |
| `kubectl apply -f podchaos.yaml` | запускает эксперимент |
| `kubectl -n chaos-mesh get podchaos` | состояние эксперимента |
| `kubectl -n chaos-mesh describe podchaos <name>` | параметры и ошибки |
| `kubectl delete podchaos --all -n chaos-mesh` | аварийная остановка всех экспериментов |
| `kubectl -n demo-prod get pods -w` | наблюдение за пересозданием |
| `kubectl -n demo-prod get events --sort-by=.lastTimestamp` | kill/restart и причины |
| `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data` | имитация потери ноды |
| `kubectl cordon <node>` | запрет новых подов |
| `kubectl -n demo-prod get pdb` | бюджет прерываний |
| `hey -z 10m -c 20 http://demo.local/` | нагрузка на время эксперимента |
| `kubectl -n monitoring port-forward svc/... 9090:9090` | Prometheus для SLO |

---

## 4. Лабораторная работа

### Шаг 1. Установить Chaos Mesh

```bash
helm repo add chaos-mesh https://charts.chaos-mesh.org
helm install chaos-mesh chaos-mesh/chaos-mesh -n chaos-mesh --create-namespace \
  --set chaosDaemon.runtime=containerd \
  --set chaosDaemon.socketPath=/run/k3s/containerd/containerd.sock
kubectl -n chaos-mesh get pods
```

**Проверка:** `chaos-controller-manager`, `chaos-daemon` и dashboard в `Running`.

### Шаг 2. Зафиксировать steady state

```bash
hey -z 10m -c 20 http://demo.local/ >/tmp/load.log 2>&1 &
curl -s 'http://127.0.0.1:9090/api/v1/query' \
  --data-urlencode 'query=slo:availability:ratio' | jq '.data.result[0].value[1]'
kubectl -n demo-prod get pods -l app=demo
```

**Проверка:** SLI ≥ 0,999, три пода `Running`, нагрузка идёт.

### Шаг 3. Pod kill

```yaml
apiVersion: chaos-mesh.org/v1alpha1
kind: PodChaos
metadata: {name: demo-pod-kill, namespace: chaos-mesh}
spec:
  action: pod-kill
  mode: one
  selector:
    namespaces: [demo-prod]
    labelSelectors: {app: demo}
  gracePeriod: 0
```

```bash
kubectl apply -f podchaos.yaml
kubectl -n demo-prod get pods -w
kubectl -n demo-prod get events --sort-by=.lastTimestamp | tail
```

**Проверка:** один под исчез и пересоздался, остальные два отвечают, SLI не упал ниже цели.

### Шаг 4. Network delay

```yaml
apiVersion: chaos-mesh.org/v1alpha1
kind: NetworkChaos
metadata: {name: demo-delay, namespace: chaos-mesh}
spec:
  action: delay
  mode: all
  selector: {namespaces: [demo-prod], labelSelectors: {app: demo}}
  delay: {latency: "500ms", jitter: "100ms"}
  duration: "2m"
```

**Проверка:** p99 вырос, но сервис отвечает; в логах видны таймауты, если они есть. Сравните с SLO по latency.

### Шаг 5. Имитация потери ноды

```bash
kubectl get nodes
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data --force
kubectl -n demo-prod get pods -o wide
kubectl uncordon <node>
```

**Проверка:** поды ушли с ноды; если ехать некуда — зафиксируйте это как ограничение одной ноды, а не как успех.

### Шаг 6. Убить БД

```bash
kubectl -n demo-prod delete pod postgres-0
kubectl -n demo-prod get pods -w
kubectl -n demo-prod exec postgres-0 -- psql -U app -d app -c 'select count(*) from events;'
```

**Проверка:** под пересоздался, данные на месте (PVC), сервис восстановился. Запишите время восстановления и потери.

### Шаг 7. Остановить эксперименты и посчитать SLO

```bash
kubectl delete podchaos,networkchaos --all -n chaos-mesh
grep -c "200" /tmp/load.log
# в Prometheus: доля ошибок и burn rate за период эксперимента
```

**Проверка:** эксперименты удалены, SLO посчитан за окно, вывод записан в `notes/`.

---

## 5. Частые ошибки новичков

1. **Эксперимент без гипотезы.** «Сломаем и посмотрим» — не chaos engineering, а авария.
2. **Нет steady state.** Не с чем сравнить, результат нельзя интерпретировать.
3. **Слишком широкий selector.** `app: demo` без namespace убивает поды во всех окружениях.
4. **Нет abort criteria.** Эксперимент продолжается, когда уже всё лежит.
5. **Chaos на проде без окна.** Люди не готовы, бизнес не предупреждён.
6. **Нет нагрузки.** Под убит, но трафика нет — SLO не изменился, вывод ложный.
7. **Один эксперимент за раз.** Несколько отказов одновременно не дают понять причину.
8. **Забыть удалить эксперимент.** `PodChaos` с scheduler продолжает убивать поды.
9. **Считать «сервис жив» доказательством.** Надёжность измеряется SLO.

---

## 6. Сломай и почини

### Поломка 1: chaos убил не то

```bash
kubectl -n chaos-mesh get podchaos demo-pod-kill -o yaml | grep -A6 selector
kubectl get pods -A -l app=demo
```

**Симптом:** вместе с `demo-prod` перезапустились поды в `demo-dev` и `demo-stage`; в худшем случае — мониторинг.

**Разбор:** в `selector` не указан `namespaces`, и Chaos Mesh выбрал все namespace с меткой `app: demo`. `mode: one` ограничивает количество, но не область.

**Лечение:** всегда указывать `namespaces`, сузить `labelSelectors`, начать с `mode: one` и `duration`. Проверка: `kubectl get podchaos -o yaml` показывает namespace, а `kubectl get pods -A -l app=demo` — только ожидаемые.

### Поломка 2: эксперимент ничего не проверил

```bash
kubectl -n demo-prod get pods
kubectl -n demo-prod get events | grep -i kill
curl -s -o /dev/null -w "%{http_code}\n" http://demo.local/health
```

**Симптом:** под убит и пересоздан, SLO не изменился, вывод «система устойчива». Но нагрузки не было, и запросы не шли.

**Разбор:** без трафика ошибки не возникают, метрики пустые, эксперимент проверяет только пересоздание пода, а не влияние на пользователя.

**Лечение:** перед экспериментом запустить нагрузку, зафиксировать steady state, измерять SLI во время окна. Проверка: в Prometheus есть рост запросов, а в результате — число ошибок и p99, а не только `Running`.

---

## 7. Контрольные вопросы

<details><summary>1. Чем chaos engineering отличается от тестирования?</summary>

Тест проверяет известный сценарий. Chaos-эксперимент проверяет гипотезу о поведении в условиях отказа.
</details>

<details><summary>2. Что такое blast radius?</summary>

Ограничение эксперимента: какие namespace, поды, доля и время затрагиваются. Чем меньше радиус, тем безопаснее первый запуск.
</details>

<details><summary>3. Зачем фиксировать steady state?</summary>

Чтобы сравнить «до» и «во время» по одним метрикам. Без базовой линии результат эксперимента нельзя интерпретировать.
</details>

<details><summary>4. Чем `pod-kill` отличается от `pod-failure`?</summary>

`pod-kill` убивает под, и контроллер создаёт новый. `pod-failure` делает под недоступным на заданное время, не удаляя его.
</details>

<details><summary>5. Что проверяет убийство пода?</summary>

Readiness, PDB, распределение реплик и скорость пересоздания. Часто выясняется, что все реплики на одной ноде.
</details>

<details><summary>6. Почему на одной ноде нельзя проверить отказоустойчивость?</summary>

Подам некуда переезжать: control plane и etcd на той же машине. Это проверка восстановления, а не HA.
</details>

<details><summary>7. Что проверяет убийство БД?</summary>

Перезапуск, сохранность данных на PVC, время восстановления и поведение приложения при недоступной базе.
</details>

<details><summary>8. Какие abort criteria задать?</summary>

Порог ошибок (например, 10%), расход бюджета SLO, деградация latency и решение IC. Критерии фиксируются до старта.
</details>

<details><summary>9. Зачем game day, если есть chaos-тесты в CI?</summary>

Game day проверяет людей и процесс: алерты, runbook, роли, коммуникацию. CI проверяет код, но не дежурного в 3 часа ночи.
</details>

<details><summary>10. Что считать результатом эксперимента?</summary>

Удержан ли SLO, какие слабости найдены, сколько времени заняло восстановление и какие action items появились. «Прошло» без чисел — не результат.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил принципы chaos engineering и blast radius.
- [ ] Установил Chaos Mesh и проверил контроллер.
- [ ] Зафиксировал steady state под нагрузкой.
- [ ] Провёл pod-kill и измерил влияние на SLI.
- [ ] Провёл network delay и объяснил рост latency.
- [ ] Проверил потерю ноды и честно описал ограничение одной ноды.
- [ ] Убил под БД и проверил сохранность данных.
- [ ] Остановил эксперименты и посчитал SLO за окно.

**Дальше:** [12.9. FinOps: где деньги в облаке](09-finops.md).
