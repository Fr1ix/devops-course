# 9.8. Хранилище: PV, PVC и StorageClass

**6 часов · почему PVC висит в Pending и как данные переживают под**

---

## 1. Зачем это

Контейнер stateless — данные вне его. В Kubernetes это разбито на три объекта: **PersistentVolume** (кусок хранилища), **PersistentVolumeClaim** (заявка на кусок) и **StorageClass** (как такие куски создавать). Под не знает, где физически лежит диск; он монтирует claim.

Разделение нужно, чтобы разработчик не выбирал диск. Он пишет «мне 5 ГБ, режим ReadWriteOnce» — платформа решает, что это будет: локальный SSD, сетевой диск облака или NFS. Поэтому в манифесте приложения почти всегда только PVC, а StorageClass — инфраструктурная часть.

Вторая половина урока — самая частая заявка в поддержку локального кластера: `PVC в Pending`. Причин ровно четыре, и все проверяются за минуту, если понимать цепочку.

---

## 2. Теоретический базис

### Три объекта

| Объект | Кто создаёт | Что описывает |
|---|---|---|
| **PersistentVolume (PV)** | админ или provisioner | конкретный кусок хранилища: `hostPath`, `local`, `nfs`, облачный диск |
| **PersistentVolumeClaim (PVC)** | разработчик | заявка: размер, access mode, `storageClassName` |
| **StorageClass** | админ | как создавать PV: provisioner, `reclaimPolicy`, `volumeBindingMode` |

Цепочка: PVC попадает к provisioner'у из StorageClass → тот создаёт PV → контроллер связывает PV и PVC (`Bound`) → под монтирует PVC. Если StorageClass нет или provisioner не работает, PVC навсегда в `Pending`, а под — тоже.

### Access modes

| Режим | Смысл |
|---|---|
| `ReadWriteOnce` (RWO) | диск монтируется на **одну ноду**, но несколькими подами на ней |
| `ReadOnlyMany` (ROX) | только чтение, много нод |
| `ReadWriteMany` (RWX) | запись с многих нод — нужен NFS/CephFS; локальные диски так не умеют |
| `ReadWriteOncePod` (RWOP) | только один под во всём кластере |

Главная путаница: RWO — это про **ноды**, а не про поды. Два пода на одной ноде с одним RWO-диском уживутся, на разных — нет. Для баз это неважно (один экземпляр), для RWX нужен сетевой storage.

### reclaimPolicy и volumeBindingMode

`reclaimPolicy: Delete` (по умолчанию у динамических) — при удалении PVC удаляется PV и данные. `Retain` — PV остаётся в `Released`, данные целы, но переиспользовать его можно только вручную. Для баз — `Retain`, иначе `kubectl delete pvc` стирает базу без предупреждения.

`volumeBindingMode: WaitForFirstConsumer` — PV создаётся только когда появился под, и в той зоне, где он планируется. Иначе PV создастся в случайной зоне и под туда не попадёт. `Immediate` — сразу.

### StatefulSet + PVC

`volumeClaimTemplates` создаёт PVC на каждый под: `data-db-0`, `data-db-1`. При удалении пода PVC остаётся — поэтому `db-0` после пересоздания получает свой диск обратно. Удаляется PVC только вместе с StatefulSet (и то не всегда: с 1.27 есть `persistentVolumeClaimRetentionPolicy`).

### Локальный storage

- **k3s** ставит `local-path-provisioner` и делает его StorageClass по умолчанию. Диски лежат в `/var/lib/rancher/k3s/storage`, RWO, `reclaimPolicy: Delete`.
- **kind** StorageClass не имеет. Нужно поставить `local-path-provisioner` вручную (или использовать `hostPath` для лабы).

Отсюда типичная ситуация: манифест с `volumeClaimTemplates` без `storageClassName` работает в k3s и висит в kind.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl get sc` | список StorageClass; `(default)` — тот, что подставится без указания |
| `kubectl get pv,pvc -A` | статусы `Available`, `Bound`, `Pending`, `Released` |
| `kubectl -n demo describe pvc data-db-0` | события: почему не связался (`no volume plugin matched`) |
| `spec.storageClassName` | какую StorageClass использовать; `""` — без динамики |
| `spec.accessModes` | RWO/ROX/RWX/RWOP — влияет на планирование |
| `spec.resources.requests.storage` | размер; уменьшать нельзя, только увеличивать |
| `volumeClaimTemplates` | шаблон PVC на каждый под StatefulSet |
| `reclaimPolicy: Retain` | данные остаются после удаления PVC |
| `volumeBindingMode: WaitForFirstConsumer` | PV создаётся под конкретный под и зону |
| `kubectl -n demo get pod <p> -o yaml \| grep -A3 volumes` | какой PVC реально смонтирован |
| `kubectl -n demo delete pvc <pvc>` | удаляет PVC, а с `Delete` — и данные |

---

## 4. Лабораторная работа

### Шаг 1. Что есть в кластере

```bash
kubectl get sc
kubectl get pv
```

**Проверка:** в k3s — `local-path (default)`; в kind — пусто. Дальше для kind:

```bash
kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/v0.0.30/deploy/local-path-storage.yaml
kubectl -n local-path-storage rollout status deploy/local-path-provisioner --timeout=120s
kubectl get sc
```

### Шаг 2. PVC и под

```bash
kubectl create namespace demo
cat > ~/pvc.yaml <<'EOF'
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: data
  namespace: demo
spec:
  accessModes: ["ReadWriteOnce"]
  resources:
    requests:
      storage: 1Gi
---
apiVersion: v1
kind: Pod
metadata:
  name: writer
  namespace: demo
spec:
  containers:
    - name: app
      image: busybox:1.36
      command: ["sh", "-c", "echo hello > /data/file; sleep 3600"]
      volumeMounts:
        - name: data
          mountPath: /data
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: data
EOF
kubectl apply -f ~/pvc.yaml
kubectl -n demo get pvc
kubectl -n demo exec writer -- cat /data/file
```

**Проверка:** PVC `Bound`, в `/data/file` текст `hello`.

### Шаг 3. Данные переживают под

```bash
kubectl -n demo delete pod writer
kubectl apply -f ~/pvc.yaml
kubectl -n demo wait --for=condition=Ready pod/writer --timeout=60s
kubectl -n demo exec writer -- cat /data/file
```

**Проверка:** файл на месте — данные в PV, а не в контейнере.

### Шаг 4. StatefulSet с volumeClaimTemplates

```bash
cat > ~/db.yaml <<'EOF'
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
kubectl apply -f ~/db.yaml
kubectl -n demo rollout status sts/db --timeout=180s
kubectl -n demo get pvc
kubectl -n demo exec db-0 -- psql -U postgres -c 'create table t(x int);'
kubectl -n demo delete pod db-0
kubectl -n demo rollout status sts/db --timeout=180s
kubectl -n demo exec db-0 -- psql -U postgres -c 'select * from t;'
```

**Проверка:** два PVC `data-db-0` и `data-db-1`; после удаления пода таблица `t` существует — значит диск вернулся к `db-0`.

### Шаг 5. Уборка

```bash
kubectl delete namespace demo --wait=false
```

`delete namespace` не удаляет PV, созданные динамически, если у них `Retain`; проверьте `kubectl get pv` после уборки.

---

## 5. Частые ошибки новичков

1. **PVC без `storageClassName`, когда default нет.** В kind PVC висит в `Pending`, а под — тоже.
2. **`reclaimPolicy: Delete` на базе.** `delete pvc` стирает данные без предупреждения; для БД — `Retain`.
3. **Ждать RWX от локального диска.** `local-path` умеет только RWO: второй под на другой ноде не запустится.
4. **Путать RWO с «один под».** Это одна **нода**; несколько подов на ней смонтируют диск.
5. **Уменьшать `requests.storage`.** API отклонит: размер PVC только растёт.
6. **Удалять StatefulSet и ждать удаления PVC.** PVC остаются; удалять надо явно.
7. **`hostPath` в проде.** Данные привязаны к ноде, при переезде пода теряются.
8. **Не проверять `WaitForFirstConsumer`.** PV создастся в одной зоне, под запланируется в другую и не запустится.
9. **Забыть, что `Pending` бывает из-за планирования, а не storage.** Смотрите события и пода, и PVC.

---

## 6. Сломай и почини

### Поломка 1: PVC в Pending

```bash
kubectl create namespace demo
cat > ~/bad-pvc.yaml <<'EOF'
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: stuck
  namespace: demo
spec:
  accessModes: ["ReadWriteMany"]
  storageClassName: fast-ssd
  resources:
    requests:
      storage: 5Gi
EOF
kubectl apply -f ~/bad-pvc.yaml
kubectl -n demo get pvc
kubectl -n demo describe pvc stuck | tail -6
```

**Симптом:** `STATUS: Pending`, в событиях `storageclass.storage.k8s.io "fast-ssd" not found`.

**Разбор:** запрошена несуществующая StorageClass. Даже если бы она была, `ReadWriteMany` на локальном диске невозможен. Оба условия проверяются в `describe pvc`: сначала ищется класс, потом provisioner пытается создать PV и падает на неподдерживаемом режиме.

**Лечение:** `kubectl get sc` → указать существующий класс (`local-path`) и реальный режим (`ReadWriteOnce`). PVC неизменяем: удалить и создать заново. Порядок диагностики: `get sc` → `describe pvc` → `get events` → есть ли у provisioner'а поды.

### Поломка 2: под в Pending из-за PVC

```bash
kubectl create namespace demo
kubectl apply -f ~/bad-pvc.yaml   # тот же несуществующий класс
kubectl -n demo run p --image=busybox:1.36 --restart=Never \
  --overrides='{"spec":{"volumes":[{"name":"v","persistentVolumeClaim":{"claimName":"stuck"}}],"containers":[{"name":"p","image":"busybox:1.36","command":["sleep","3600"],"volumeMounts":[{"name":"v","mountPath":"/v"}]}]}}'
kubectl -n demo get pod p
kubectl -n demo describe pod p | grep -m2 -E 'unbound|FailedScheduling'
```

**Симптом:** под `Pending`, событие `pod has unbound immediate PersistentVolumeClaims`.

**Разбор:** под не может стартовать, пока его PVC не `Bound`. Scheduler придерживает под, потому что тому нечего монтировать. Это не ошибка планирования по ресурсам: `FailedScheduling` тут про volume, а не про CPU.

**Лечение:** сначала починить PVC, под создастся сам. Проверка порядка: `get pvc` → `describe pvc` → `get sc`. Если PVC уже `Bound`, но под в `Pending` — смотреть `describe pod` на предмет `node(s) had volume node affinity conflict`.

---

## 7. Контрольные вопросы

<details><summary>1. Зачем три объекта вместо одного?</summary>

Разделение ответственности: админ описывает StorageClass и PV, разработчик — только заявку PVC. Приложение не зависит от того, где физически лежит диск.
</details>

<details><summary>2. Кто связывает PVC и PV?</summary>

Контроллер в kube-controller-manager (или provisioner) подбирает PV по размеру, access mode и классу. После связывания оба объекта получают статус `Bound`.
</details>

<details><summary>3. Чем RWO отличается от RWOP?</summary>

RWO — диск монтируется на одну **ноду**, но несколькими подами на ней. RWOP — только один под во всём кластере. Второе появилось в 1.22 для баз.
</details>

<details><summary>4. Что означает `Pending` у PVC?</summary>

Не нашлось PV: нет StorageClass, нет provisioner'а, неподходящий access mode или размер. Причина всегда в событиях `describe pvc`.
</details>

<details><summary>5. Зачем `reclaimPolicy: Retain`?</summary>

При удалении PVC PV остаётся в `Released` с данными. Для баз это защита от случайного `delete pvc`; переиспользовать PV можно только вручную.
</details>

<details><summary>6. Что делает `WaitForFirstConsumer`?</summary>

Откладывает создание PV до появления пода и создаёт диск в его зоне. Без этого PV может оказаться в зоне, куда под не запланируется.
</details>

<details><summary>7. Почему в kind нет StorageClass?</summary>

kind — минимальный upstream-кластер без provisioner'а. В k3s `local-path-provisioner` включён по умолчанию, поэтому там PVC сразу `Bound`.
</details>

<details><summary>8. Что происходит с PVC при удалении пода StatefulSet?</summary>

PVC остаётся. Под после пересоздания получает тот же диск, и данные целы. Удаляются PVC только явно или при удалении StatefulSet.
</details>

<details><summary>9. Можно ли уменьшить размер PVC?</summary>

Нет. `requests.storage` может только расти (при поддержке `allowVolumeExpansion` у StorageClass). Уменьшение требует пересоздания PVC и переноса данных.
</details>

<details><summary>10. Чем `hostPath` плох для данных?</summary>

Он привязан к конкретной ноде: под на другой ноде не увидит данные. Для локальной лабы годится, для кластера из нескольких нод — нет.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил цепочку PVC → StorageClass → provisioner → PV → `Bound`.
- [ ] Показал, что данные переживают удаление пода.
- [ ] Развернул StatefulSet и увидел отдельный PVC на каждый под.
- [ ] Воспроизвёл PVC в `Pending` и назвал причину из `describe`.
- [ ] Объяснил разницу RWO и RWX и почему локальный диск только RWO.
- [ ] Назвал `reclaimPolicy` своей StorageClass и последствия `Delete`.
- [ ] Умею отличать `Pending` из-за storage от `Pending` из-за ресурсов.
- [ ] Рассказал, почему в kind нужен отдельный provisioner, а в k3s нет.

**Дальше:** [9.9. RBAC, NetworkPolicy и Pod Security](09-rbac-networkpolicy.md).
