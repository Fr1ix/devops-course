# 9.2. Pod и рабочие нагрузки: от ReplicaSet до CronJob

**6 часов · почему Deployment не «запускает контейнер» и зачем ещё шесть типов объектов**

---

## 1. Зачем это

Pod — единственный объект, который действительно запускает контейнер. Остальные — контроллеры, создающие поды по правилам. Поняв это, выбор между Deployment и StatefulSet перестаёт быть вопросом «что моднее»: он сводится к тому, какие гарантии вам нужны — взаимозаменяемость, идентичность или однократность.

90% работы — Deployment и его стратегия обновления. Остальное — DaemonSet для агентов на каждой ноде, StatefulSet для баз, Job и CronJob для разовых и периодических задач. StatefulSet для stateless-сервиса — гарантированные проблемы с обновлением.

Спрашивают: «чем Deployment отличается от StatefulSet», «что такое `maxSurge` и `maxUnavailable`», «почему Job не завершается», «как CronJob не создаёт дубли».

---

## 2. Теоретический базис

### Pod

Минимальная единица планирования: один IP, один сетевой namespace, общие volumes. Контейнеры внутри живут и умирают вместе; второй контейнер (sidecar) нужен редко — прокси, сборщик логов. С 1.29 sidecar — это `initContainers` с `restartPolicy: Always`: стартуют первыми, гаснут последними.

`initContainers` выполняются до основных и должны завершиться успешно: миграции, ожидание БД, конфиг. Упал init — под в `Init:Error`, основные контейнеры даже не начнут стартовать. Жизненный цикл: `Pending` → `ContainerCreating` → `Running` (не обязательно `Ready`) → `Succeeded`/`Failed`. `Running` без `Ready` — самая частая путаница.

### Владельцы и гарантии

| Объект | Гарантия | Когда |
|---|---|---|
| **ReplicaSet** | N одинаковых взаимозаменяемых подов | почти никогда напрямую |
| **Deployment** | ReplicaSet + ревизии + стратегия обновления | stateless: API, фронтенд, воркеры |
| **DaemonSet** | ровно один под на каждой подходящей ноде | агенты: CNI, log-shipper, node-exporter |
| **StatefulSet** | стабильное имя, стабильный PVC, порядок | базы, Kafka, ZooKeeper |
| **Job** | N успешных завершений | миграции, бэкап, импорт |
| **CronJob** | Job по расписанию | бэкап ночью, чистка, отчёты |

### Deployment и стратегии обновления

Поля `strategy.type: RollingUpdate` и `strategy.rollingUpdate.maxSurge`/`maxUnavailable` задают, сколько подов можно добавить сверх `replicas` и сколько убрать из строя. Оба значения могут быть числом или процентом, и **оба нуля одновременно запрещены**: обновление не сдвинется, API отклонит манифест. `Recreate` сначала убивает все поды, потом создаёт новые: простой гарантирован, зато нет двух версий одновременно — нужно, когда схема БД несовместима.

Ревизии хранятся в ReplicaSets (`revisionHistoryLimit`, по умолчанию 10). `rollout undo` — это не «применить старый YAML», а переключение на предыдущий ReplicaSet с его образом и шаблоном.

### StatefulSet: три отличия

Имя и DNS: поды `db-0`, `db-1` получают `db-0.db-headless.demo.svc.cluster.local` через headless Service. Диск: `volumeClaimTemplates` создаёт PVC на каждый под, он переживает пересоздание пода. Порядок: `OrderedReady` — старт по одному, удаление в обратном порядке, обновление такое же медленное.

### Job и CronJob

`completions` — сколько успешных завершений нужно, `parallelism` — сколько подов работают одновременно, `backoffLimit` — ретраи до `Failed`, `activeDeadlineSeconds` — жёсткий таймаут. `restartPolicy` только `Never` или `OnFailure`: `Always` запрещён, иначе Job не завершится.

CronJob: `schedule` из 5 полей в **UTC**, `concurrencyPolicy: Forbid` — не запускать новый Job, пока жив предыдущий, `startingDeadlineSeconds` — ждать ли пропущенный запуск.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl create deploy web --image=... --replicas=3` | Deployment → ReplicaSet → 3 пода |
| `kubectl rollout status deploy/web` | ждёт, пока все поды новой ревизии станут Ready |
| `kubectl rollout undo deploy/web --to-revision=1` | переключает на ReplicaSet ревизии 1 |
| `kubectl rollout restart deploy/web` | новый ReplicaSet, плавная замена подов |
| `spec.strategy.rollingUpdate.maxSurge` | сколько лишних подов разрешено при обновлении |
| `spec.updateStrategy.type=Recreate` | удалить все поды, потом создать новые |
| `spec.volumeClaimTemplates` | шаблон PVC на каждый под StatefulSet |

---

## 4. Лабораторная работа

### Шаг 1. Deployment и его цепочка

```bash
kubectl create namespace demo
kubectl -n demo create deploy web --image=nginx:1.27-alpine --replicas=2
kubectl -n demo get deploy,rs,pods
kubectl -n demo rollout status deploy/web --timeout=60s
```

**Проверка:** `successfully rolled out`; один Deployment, один ReplicaSet, два пода.

### Шаг 2. Обновление без простоя

```bash
kubectl -n demo patch deploy/web --type=merge -p \
  '{"spec":{"replicas":3,"revisionHistoryLimit":5,
           "strategy":{"type":"RollingUpdate",
                       "rollingUpdate":{"maxSurge":1,"maxUnavailable":0}}}}'
kubectl -n demo get deploy web -o jsonpath='{.spec.strategy}{"\n"}'
kubectl -n demo get pods -l app=web -w &
sleep 12; kill %1
```

**Проверка:** число `Running`-подов не падает ниже 3 — это гарантирует `maxUnavailable: 0`.

### Шаг 3. Откат

```bash
kubectl -n demo set image deploy/web web=nginx:1.26-alpine
kubectl -n demo rollout history deploy/web
kubectl -n demo rollout undo deploy/web
kubectl -n demo rollout status deploy/web
kubectl -n demo get pods -l app=web -o jsonpath='{.items[0].spec.containers[0].image}'; echo
```

**Проверка:** после `undo` образ снова `nginx:1.27-alpine`, в `history` видна ревизия отката.

### Шаг 4. DaemonSet

```bash
cat > ~/ds.yaml <<'EOF'
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: agent
  namespace: demo
spec:
  selector:
    matchLabels:
      app: agent
  template:
    metadata:
      labels:
        app: agent
    spec:
      tolerations:
        - key: node-role.kubernetes.io/control-plane
          effect: NoSchedule
      containers:
        - name: agent
          image: busybox:1.36
          command: ["sh", "-c", "sleep 3600"]
EOF
kubectl apply -f ~/ds.yaml
kubectl -n demo get ds,pods -o wide
kubectl get nodes
```

**Проверка:** подов столько же, сколько нод.

### Шаг 5. StatefulSet с headless Service

```bash
cat > ~/sts.yaml <<'EOF'
apiVersion: v1
kind: Service
metadata:
  name: db-headless
  namespace: demo
spec:
  clusterIP: None
  selector:
    app: db
  ports:
    - port: 5432
---
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: db
  namespace: demo
spec:
  serviceName: db-headless
  replicas: 2
  selector:
    matchLabels:
      app: db
  template:
    metadata:
      labels:
        app: db
    spec:
      containers:
        - name: pg
          image: postgres:16
          env:
            - name: POSTGRES_PASSWORD
              value: devpass
            - name: PGDATA
              value: /var/lib/postgresql/data/pgdata
          volumeMounts:
            - name: data
              mountPath: /var/lib/postgresql/data
  volumeClaimTemplates:
    - metadata:
        name: data
      spec:
        accessModes: ["ReadWriteOnce"]
        resources:
          requests:
            storage: 1Gi
EOF
kubectl apply -f ~/sts.yaml
kubectl -n demo get pods -l app=db -w &
sleep 40; kill %1
kubectl -n demo get pvc
```

**Проверка:** `db-0` готов, затем `db-1`; PVC `data-db-0` и `data-db-1` в `Bound` (в kind без provisioner — `Pending`, см. 9.8).

### Шаг 6. Job и CronJob

```bash
kubectl -n demo create job migrate --image=busybox:1.36 -- sh -c 'sleep 5; echo done'
kubectl -n demo wait --for=condition=complete job/migrate --timeout=60s
kubectl -n demo logs job/migrate
kubectl -n demo create cronjob backup --image=busybox:1.36 --schedule='*/1 * * * *' -- sh -c 'date; echo backup'
sleep 70 && kubectl -n demo get jobs,pods
```

**Проверка:** Job `migrate` в `Completed`, под в `Succeeded`; CronJob создал Job `backup-<timestamp>`.

### Шаг 7. Уборка

```bash
kubectl delete namespace demo --wait=false
```

## 5. Частые ошибки новичков

1. **Создавать ReplicaSet напрямую.** Поды без истории и стратегии обновления.
2. **Менять `selector` у Deployment.** Поле неизменяемо: `field is immutable`, лечится пересозданием.
3. **`maxSurge: 0` и `maxUnavailable: 0`.** API отклонит: обновление не сдвинется. Обратная крайность — `maxUnavailable: 100%` без readiness: недоступность на весь период.
4. **StatefulSet без `serviceName`.** Под не получит DNS-имени, приложение не найдёт соседей.
5. **`restartPolicy: Always` в Job.** Под перезапускается бесконечно, Job не завершится.
6. **CronJob с локальным временем.** Расписание считается в UTC: бэкап «в 3 ночи» уедет на 3 часа.
7. **`concurrencyPolicy: Allow` для тяжёлой задачи.** Запуски накладываются и съедают ноду.
8. **Ждать, что `delete pod` обновит образ.** ReplicaSet воссоздаст под с тем же шаблоном: нужен `rollout restart`.
9. **DaemonSet без `tolerations` на control-plane.** На этой ноде агента не будет — иногда так и надо, но осознанно.

---

## 6. Сломай и почини

### Поломка 1: rollout навсегда зависает

```bash
kubectl -n demo create deploy stuck --image=nginx:1.27-alpine --replicas=2
kubectl -n demo set resources deploy/stuck -c nginx --requests=cpu=100 --limits=cpu=100
kubectl -n demo set image deploy/stuck nginx=nginx:1.26-alpine
kubectl -n demo rollout status deploy/stuck --timeout=90s
```

**Симптом:** `Waiting for deployment "stuck" rollout to finish: 1 out of 2 new replicas have been updated...` до таймаута.

**Разбор:** `requests.cpu: 100` — это 100 ядер, а не 100 милли-ядер. Новая реплика в `Pending` с событием `Insufficient cpu`, старые не удаляются, потому что `maxUnavailable` не позволяет. Rollout стоит вечно, в подах смесь версий.

**Лечение:** `set resources ... --requests=cpu=100m --limits=cpu=200m`, дождаться `rollout status`. Диагностика — `kubectl describe rs`: Deployment пишет причину в `ReplicaFailure`, но в статус rollout её не выносит.

### Поломка 2: StatefulSet не поднимается выше `db-0`

```bash
kubectl -n demo get pvc
kubectl -n demo describe pod db-1 | tail -15
```

**Симптом:** `db-0` работает, `db-1` в `Pending`, событие `pod has unbound immediate PersistentVolumeClaims`.

**Разбор:** StatefulSet стартует поды по порядку и ждёт `Ready` предыдущего. PVC для `db-1` не создался — в кластере нет StorageClass по умолчанию или кончилось место. Второй под висит, весь StatefulSet «замер» на первом.

**Лечение:** `kubectl get sc` (есть ли `(default)`), `kubectl get pvc` (статус `Pending`), при необходимости явный `storageClassName: local-path` в `volumeClaimTemplates`. После починки StorageClass под создастся сам, перезапуск StatefulSet не нужен.

---

## 7. Контрольные вопросы

<details><summary>1. Почему обычно не создают Pod напрямую?</summary>

Его никто не пересоздаст после удаления или падения ноды. Deployment даёт самовосстановление, стратегию обновления и историю ревизий.
</details>

<details><summary>2. Что делает ReplicaSet и почему его не трогают руками?</summary>

Держит заданное число одинаковых подов по `selector`. Им управляет Deployment, меняя ReplicaSet на каждой ревизии; ручное вмешательство ломает историю отката.
</details>

<details><summary>3. Что будет при `maxSurge: 1`, `maxUnavailable: 0`, `replicas: 3`?</summary>

Создаётся 4-й под с новой версией, и только когда он станет `Ready`, удаляется один старый. Готовых подов не меньше трёх — обновление без простоя.
</details>

<details><summary>4. Почему оба нуля запрещены?</summary>

Обновлению нужно либо добавить под, либо убрать: оба нуля означают, что нельзя ни то, ни другое. API отклоняет манифест.
</details>

<details><summary>5. Чем `Recreate` отличается от `RollingUpdate`?</summary>

`Recreate` удаляет все поды и создаёт новые: простой, зато нет двух версий одновременно — нужно при несовместимых миграциях.
</details>

<details><summary>6. Три отличия StatefulSet от Deployment?</summary>

Стабильные имена и DNS, свой PVC на каждый под, упорядоченный старт и остановка. Deployment даёт взаимозаменяемые поды без идентичности.
</details>

<details><summary>7. Зачем StatefulSet headless Service?</summary>

Даёт подам предсказуемые DNS-имена вместо одного виртуального IP: `db-0.db-headless`, `db-1.db-headless`. Без него соседи не адресуют конкретный экземпляр.
</details>

<details><summary>8. `completions` и `parallelism` — в чём разница?</summary>

`completions` — сколько успешных завершений нужно всего, `parallelism` — сколько подов работают одновременно. `10` и `3` означают десять задач по три параллельно.
</details>

<details><summary>9. Почему Job не завершается?</summary>

Чаще всего `restartPolicy: Always` (запрещён) или приложение не выходит с кодом 0. Смотреть `kubectl get job`, `logs`, `describe job` → `BackoffLimitExceeded`.
</details>

<details><summary>10. Зачем `concurrencyPolicy: Forbid`?</summary>

Запрещает новый Job, пока предыдущий не завершился. Иначе тяжёлый бэкап наложится сам на себя и съест CPU и диск.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил, почему Pod — минимальная единица и что даёт ReplicaSet сверху.
- [ ] Показал обновление с `maxUnavailable: 0` и отсутствие простоя.
- [ ] Сделал `rollout undo` и объяснил, что физически откатывается.
- [ ] Развернул DaemonSet и сверил число подов с числом нод.
- [ ] Развернул StatefulSet, показал имена подов и их PVC.
- [ ] Запустил Job, дождался `Completed`, прочитал логи.
- [ ] Создал CronJob и увидел Job по расписанию.
- [ ] Воспроизвёл зависший rollout и назвал причину по событиям.

**Дальше:** [9.3. Service, Endpoints и CoreDNS](03-services-dns.md).
