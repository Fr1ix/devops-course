# 9.6. Probes, requests/limits и graceful shutdown

**6 часов · как кластер узнаёт, что под жив, и почему его убивают**

---

## 1. Зачем это

Kubernetes не знает, что происходит внутри контейнера. Процесс может быть запущен и при этом не обслуживать запросы: миграции ещё идут, пул соединений не поднялся, приложение зависло. Без probes кластер считает такой под здоровым и льёт в него трафик.

Дальше — ресурсы. `requests` — сколько нужно гарантированно, по ним scheduler выбирает ноду. `limits` — потолок: превысил память — `OOMKilled`, превысил CPU — троттлинг. Перепутать `OOMKilled` и `Evicted` — классика, которую ловят первым вопросом. И graceful shutdown: это продолжение М5.4, где был `docker stop`, а здесь `terminationGracePeriodSeconds`.

---

## 2. Теоретический базис

### Три probes

| Probe | Вопрос | Что делает при провале |
|---|---|---|
| **livenessProbe** | процесс жив? | **убивает** контейнер и перезапускает его |
| **readinessProbe** | готов принимать трафик? | убирает под из Endpoints, контейнер живёт |
| **startupProbe** | приложение уже стартовало? | пока не прошла — liveness и readiness не работают |

Параметры одинаковые: `initialDelaySeconds`, `periodSeconds`, `timeoutSeconds`, `successThreshold`, `failureThreshold`. Способы: `httpGet`, `tcpSocket`, `exec` (код 0 — успех), `grpc`.

Ключевое правило: **liveness должна проверять только то, что лечится перезапуском**. Если БД недоступна, рестарт пода не поможет — это работа readiness. Liveness на зависимостях даёт лавину рестартов.

`startupProbe` нужна приложениям, которые стартуют дольше `failureThreshold × periodSeconds` liveness: пока она не прошла, liveness не запускается, и медленный старт не выглядит как зависание.

### requests, limits и QoS

`requests` резервируются на ноде: сумма requests всех подов не может превысить allocatable. `limits` — потолок потребления.

| QoS-класс | Условие | Кого убивают первым при нехватке |
|---|---|---|
| **Guaranteed** | у всех контейнеров requests = limits, заданы и CPU, и память | последними |
| **Burstable** | requests < limits, хотя бы что-то задано | в порядке превышения requests |
| **BestEffort** | ничего не задано | первыми |

Практика: `requests` всегда, `limits` на память всегда (иначе под съест ноду), `limits` на CPU осторожно — троттлинг.

### OOMKilled, throttling, eviction

- **OOMKilled** — контейнер превысил `limits.memory`, ядро убило процесс в cgroup. Код 137, `lastState.terminated.reason: OOMKilled`. Это про лимит контейнера.
- **Троттлинг** — упёрся в `limits.cpu`. Не убивает, но добавляет задержки.
- **Evicted** — kubeletу не хватает места на **ноде** (`DiskPressure`, `MemoryPressure`), он выселяет поды по классу QoS. Это про ноду, а не про лимит.

Практика: `OOMKilled` лечится увеличением `limits.memory` или снижением потребления; `Evicted` — добавлением requests, освобождением диска, выравниванием нагрузки.

### Graceful shutdown

При удалении пода:

1. под помечается `Terminating`, и одновременно **убирается из Endpoints**;
2. выполняется `preStop`-хук (если есть);
3. контейнеру отправляется SIGTERM;
4. ждём `terminationGracePeriodSeconds` (по умолчанию 30);
5. по таймауту — SIGKILL, код 137.

Правильная настройка: приложение ловит SIGTERM, перестаёт принимать новое, дожидается текущих запросов и закрывает соединения. `preStop` компенсирует задержку обновления правил kube-proxy и ingress — `sleep 5` спасает от 502 на релизе. Таймаут должен быть больше худшего запроса.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `livenessProbe.httpGet.path` | GET на путь; код 200–399 — успех, иначе рестарт |
| `readinessProbe.httpGet.path` | GET; успех — под в Endpoints, провал — вывод из балансировки |
| `startupProbe.failureThreshold: 30` | до 30 попыток; liveness ждёт всё это время |
| `failureThreshold` × `periodSeconds` | сколько секунд терпеть до реакции |
| `resources.requests.memory` | резерв на ноде, учитывается scheduler |
| `resources.limits.memory` | потолок cgroup; превышение — `OOMKilled` |
| `terminationGracePeriodSeconds` | сколько ждать между SIGTERM и SIGKILL |
| `lifecycle.preStop.exec.command` | команда перед SIGTERM (например `sleep 5`) |
| `kubectl -n demo get pod <p> -o jsonpath='{.status.qosClass}'` | QoS-класс пода |
| `kubectl -n demo describe pod <p>` | `Last State: Terminated, Reason: OOMKilled` и события |
| `kubectl top pod -n demo` | фактическое потребление (нужен metrics-server) |

---

## 4. Лабораторная работа

### Шаг 1. Под с тремя probes

```bash
kubectl create namespace demo
cat > ~/probe.yaml <<'EOF'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: web
  namespace: demo
spec:
  replicas: 2
  selector:
    matchLabels:
      app: web
  template:
    metadata:
      labels:
        app: web
    spec:
      terminationGracePeriodSeconds: 30
      containers:
        - name: web
          image: nginx:1.27-alpine
          resources:
            requests:
              cpu: 50m
              memory: 64Mi
            limits:
              memory: 128Mi
          startupProbe:
            httpGet: {path: /, port: 80}
            failureThreshold: 30
            periodSeconds: 2
          readinessProbe:
            httpGet: {path: /, port: 80}
            periodSeconds: 3
          livenessProbe:
            httpGet: {path: /, port: 80}
            periodSeconds: 10
EOF
kubectl apply -f ~/probe.yaml
kubectl -n demo rollout status deploy/web --timeout=90s
kubectl -n demo get pods -l app=web
kubectl -n demo get pod -l app=web -o jsonpath='{.items[0].status.qosClass}'; echo
```

**Проверка:** поды `2/2 Running`, QoS-класс `Burstable` (requests ≠ limits).

### Шаг 2. Ломаем readiness

```bash
kubectl -n demo patch deploy/web --type=json \
  -p '[{"op":"replace","path":"/spec/template/spec/containers/0/readinessProbe/httpGet/path","value":"/nope"}]'
kubectl -n demo rollout status deploy/web --timeout=60s
kubectl -n demo get pods -l app=web
kubectl -n demo get endpoints web 2>/dev/null || kubectl -n demo get endpointslice -l kubernetes.io/service-name=web
```

**Проверка:** поды `Running`, но `0/1` в `READY`; Endpoints пустые. Рестартов нет — readiness не убивает.

### Шаг 3. Ломаем liveness

```bash
kubectl -n demo patch deploy/web --type=json \
  -p '[{"op":"replace","path":"/spec/template/spec/containers/0/readinessProbe/httpGet/path","value":"/"}]'
kubectl -n demo patch deploy/web --type=json \
  -p '[{"op":"replace","path":"/spec/template/spec/containers/0/livenessProbe/httpGet/path","value":"/nope"}]'
sleep 60 && kubectl -n demo get pods -l app=web
kubectl -n demo describe pod -l app=web | grep -E 'Restart Count|Unhealthy' | head -4
```

**Проверка:** растёт `RESTARTS`, в событиях `Liveness probe failed: HTTP probe failed with statuscode: 404`.

### Шаг 4. OOMKilled

```bash
kubectl -n demo create deploy hog --image=python:3.12-slim --replicas=1 -- \
  python -c "a=bytearray(300*1024*1024); print('allocated')"
kubectl -n demo set resources deploy/hog -c python --limits=memory=64Mi --requests=memory=32Mi
kubectl -n demo get pods -l app=hog -w &
sleep 45; kill %1
kubectl -n demo describe pod -l app=hog | grep -A3 'Last State'
```

**Проверка:** под в `CrashLoopBackOff`, в `Last State` — `Reason: OOMKilled`, `Exit Code: 137`.

### Шаг 5. preStop и замер остановки

```bash
kubectl -n demo patch deploy web --type=json -p \
  '[{"op":"add","path":"/spec/template/spec/containers/0/lifecycle","value":{"preStop":{"exec":{"command":["sleep","5"]}}}}]'
kubectl -n demo rollout status deploy/web --timeout=90s
POD=$(kubectl -n demo get pod -l app=web -o jsonpath='{.items[0].metadata.name}')
time kubectl -n demo delete pod $POD
```

**Проверка:** удаление занимает ~5 секунд — ровно `preStop`. Без `preStop` было бы мгновенно, но с риском 502 у клиентов.

### Шаг 6. Уборка

```bash
kubectl delete namespace demo --wait=false
```

---

## 5. Частые ошибки новичков

1. **Liveness без startupProbe на медленном приложении.** Рестарт на середине инициализации, вечный цикл.
2. **Проверять в liveness зависимость (БД, Redis).** Упала БД — все поды в рестартах, а проблема не в них.
3. **Readiness на путь, которого нет.** Под `Running`, но `0/1` и вне Endpoints.
4. **Нет `requests` вообще.** Под `BestEffort` — первый на eviction, и scheduler не знает, куда его сажать.
5. **`limits` ниже реального потребления.** `OOMKilled` на старте или под нагрузкой.
6. **`limits.cpu`, равный `requests.cpu` у latency-критичного сервиса.** Троттлинг и рост p99.
7. **`terminationGracePeriodSeconds: 0`.** SIGKILL сразу: соединения рвутся, задачи теряются.
8. **Ждать, что `preStop` вызывается при `OOMKilled`.** Нет: при OOM и SIGKILL хуки не выполняются.
9. **Путать `OOMKilled` и `Evicted`.** Первое — лимит контейнера, второе — давление на ноду.

---

## 6. Сломай и почини

### Поломка 1: под рестартится каждые 30 секунд на старте

```bash
kubectl -n demo create deploy slow --image=python:3.12-slim --replicas=1 -- \
  sh -c 'sleep 25; python -m http.server 8000'
kubectl -n demo patch deploy/slow --type=json -p \
  '[{"op":"add","path":"/spec/template/spec/containers/0/livenessProbe","value":{"httpGet":{"path":"/","port":8000},"initialDelaySeconds":2,"periodSeconds":5,"failureThreshold":2}}]'
sleep 40 && kubectl -n demo get pods -l app=slow
```

**Симптом:** `RESTARTS` растёт, приложение никогда не доходит до работы: 2 + 2×5 = 12 секунд, а стартует оно 25.

**Разбор:** liveness проверяет через 2 секунды и после двух провалов убивает контейнер. Приложение не успевает запуститься ни разу — `CrashLoopBackOff` «на ровном месте», хотя код в порядке.

**Лечение:** `startupProbe` с `failureThreshold: 30` и `periodSeconds: 2` — liveness ждёт до 60 секунд. Либо увеличить `initialDelaySeconds`. Проверка: `describe pod` → `Events` с `Liveness probe failed`, `Last State: Terminated` с кодом 137.

### Поломка 2: приложение получает SIGKILL на каждом релизе

```bash
kubectl -n demo create deploy kill --image=nginx:1.27-alpine
kubectl -n demo patch deploy/kill --type=json -p \
  '[{"op":"add","path":"/spec/template/spec/containers/0/lifecycle","value":{"preStop":{"exec":{"command":["sleep","40"]}}}}]'
kubectl -n demo rollout status deploy/kill --timeout=30s
sleep 5 && kubectl -n demo get pods -l app=kill
```

**Симптом:** новый под висит в `Terminating` около 30 секунд вместо 40, старый уже удалён, в событиях `Killing container ... after 30s`.

**Разбор:** `terminationGracePeriodSeconds` по умолчанию 30, а `preStop` спит 40. Отсчёт идёт с момента удаления: `preStop` получает 30 секунд, потом SIGKILL. Хук не продлевает таймаут, он в него входит.

**Лечение:** `terminationGracePeriodSeconds` больше суммы `preStop` и худшего времени запроса, например 50 при `preStop 10`.

---

## 7. Контрольные вопросы

<details><summary>1. Чем liveness отличается от readiness?</summary>

Liveness при провале перезапускает контейнер. Readiness убирает под из Endpoints, не убивая его. Liveness — «жив ли процесс», readiness — «можно ли давать трафик».
</details>

<details><summary>2. Зачем startupProbe, если есть initialDelaySeconds?</summary>

`initialDelaySeconds` — фиксированная пауза, которая либо слишком мала, либо слишком велика. Startup probe опрашивает до успеха с ограничением по числу попыток и не даёт liveness убить приложение во время старта.
</details>

<details><summary>3. Что произойдёт, если liveness проверяет доступность БД?</summary>

При падении БД все поды начнут рестартовать одновременно, не имея шанса восстановиться. Зависимости — только в readiness.
</details>

<details><summary>4. Чем requests отличаются от limits?</summary>

`requests` резервируются на ноде и учитываются scheduler. `limits` — потолок потребления в cgroup: память сверх лимита → `OOMKilled`, CPU сверх лимита → троттлинг.
</details>

<details><summary>5. Какие QoS-классы существуют и кто страдает первым?</summary>

Guaranteed (requests = limits), Burstable (requests < limits), BestEffort (ничего не задано). Первыми выселяют BestEffort, затем Burstable с наибольшим превышением requests.
</details>

<details><summary>6. Чем OOMKilled отличается от Evicted?</summary>

`OOMKilled` — контейнер превысил `limits.memory`, его убило ядро внутри cgroup. `Evicted` — kubelet выселил под целиком из-за давления на ноду (`MemoryPressure`, `DiskPressure`).
</details>

<details><summary>7. Что означает код выхода 137?</summary>

128 + 9: процесс убит SIGKILL. Причины: превышение лимита памяти, истёкший `terminationGracePeriodSeconds`, ручной `kill`. Различать по `lastState.terminated.reason`.
</details>

<details><summary>8. Зачем `preStop`, если есть SIGTERM?</summary>

Он компенсирует задержку обновления правил kube-proxy и ingress: пока трафик ещё идёт, приложение не должно закрываться. Обычно `sleep 5` перед остановкой.
</details>

<details><summary>9. В каком порядке идёт остановка пода?</summary>

`Terminating` и удаление из Endpoints → `preStop` → SIGTERM → ожидание `terminationGracePeriodSeconds` → SIGKILL с кодом 137.
</details>

<details><summary>10. Почему под без requests выселяют первым?</summary>

Он получает класс BestEffort, и kubelet выбирает жертв по этому классу. Плюс scheduler не резервирует для него место.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил, что делает каждая из трёх probes и когда какая нужна.
- [ ] Показал под с `0/1 Ready` вне Endpoints без рестартов.
- [ ] Показал рост `RESTARTS` после поломки liveness.
- [ ] Воспроизвёл `OOMKilled` и нашёл его в `describe`.
- [ ] Отличил `OOMKilled` от `Evicted` по статусу и событиям.
- [ ] Замерил остановку пода с `preStop` и без него.
- [ ] Назвал QoS-класс своего пода и объяснил, почему он такой.
- [ ] Воспроизвёл рестарт-цикл из-за liveness без startupProbe.

**Дальше:** [9.7. Планирование, HPA и PDB](07-scheduling-hpa-pdb.md).
