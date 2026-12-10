# 9.7. Планирование, HPA и PDB

**7 часов · куда scheduler посадит под, как кластер масштабируется и что не даст уронить сервис при drain**

---

## 1. Зачем это

Scheduler по умолчанию выбирает ноду по свободным requests. Этого мало: база и приложение не должны жить на одной ноде, три реплики одного сервиса не должны оказаться в одной зоне. Это правила планирования, и они пишутся в манифесте.

HPA меняет `replicas` по метрикам; ему нужен metrics-server, заданные requests и понимание, что именно вы масштабируете. PDB не даёт обновлению или drain уронить сервис целиком — это обязательный элемент продакшн-манифеста рядом с probes.

Спрашивают: «чем affinity отличается от taints», «как работает HPA и что ему нужно», «зачем PDB, если есть replicas».

---

## 2. Теоретический базис

### Куда сажать под

| Механизм | Смысл | Кто отвергает |
|---|---|---|
| `nodeSelector` | простые метки: `disktype=ssd` | scheduler, если метки нет |
| `nodeAffinity` | правила `In`, `NotIn`, `Exists`, `Gt`; `required` и `preferred` | scheduler |
| `podAffinity` | «рядом с подом с меткой X» (одна зона, одна нода) | scheduler |
| `podAntiAffinity` | «не рядом с подом с меткой X» — так разводят реплики | scheduler |
| `taints`/`tolerations` | нода отталкивает поды, под «терпит» | kubelet/scheduler |

Ключевое различие: **affinity — предпочтение пода, taints — запрет ноды**. Taint ставит админ («на этой ноде только системные») и без toleration под туда не попадёт вообще. Affinity ставит разработчик («хочу на SSD»), и при `required` под останется в `Pending`, если условие невыполнимо — это частая причина «Pending без внятной ошибки».

`topologySpreadConstraints` — современная замена anti-affinity для равномерности: «не более одного пода на зону» или `maxSkew: 1` по домену `topology.kubernetes.io/zone`. В локальном кластере из одной ноды все три механизма работают вырожденно, поэтому проверять их надо логически, а не наблюдением.

### HPA

Объект `autoscaling/v2` ссылается на Deployment через `scaleTargetRef`, задаёт `minReplicas`/`maxReplicas` и список метрик; для CPU это `type: Resource` с `averageUtilization: 60`. Считает так: `desiredReplicas = ceil(currentReplicas × currentMetric / targetMetric)`. При 4 подах и 90% CPU против цели 60% получится `ceil(4 × 1.5) = 6`. Отсюда: **HPA работает в процентах от requests**, поэтому без `requests.cpu` метрика `Utilization` не определена и HPA молчит в `unknown`.

Метрики берутся из `metrics.k8s.io` (metrics-server) для CPU/RAM и из `custom.metrics.k8s.io` (Prometheus Adapter, KEDA) для RPS и длины очереди. `behavior.scaleDown.stabilizationWindowSeconds` (по умолчанию 300) не даёт снижать реплики сразу после короткого всплеска.

### PDB

`PodDisruptionBudget` ограничивает **добровольные** нарушения: `minAvailable` или `maxUnavailable`. Добровольные — это `drain`, обновление ноды, ручное выселение. Аварийное падение ноды PDB не спасает: поды просто исчезают.

`minAvailable: 2` при трёх репликах: drain подождёт, пока две останутся доступными. Если поды не готовы, drain зависнет — поэтому PDB и readiness связаны.

### VPA (обзор)

Vertical Pod Autoscaler меняет `requests`/`limits` вместо числа реплик. Режимы: `Off` (только рекомендации), `Initial` (при создании), `Auto` (пересоздаёт поды). В проде чаще берут `Off`: вертикальное масштабирование требует рестартов и конфликтует с HPA по тем же метрикам.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl get nodes --show-labels` | метки нод — основа `nodeSelector` и affinity |
| `kubectl label node <n> disktype=ssd` | добавляет метку, по которой можно планировать |
| `kubectl taint node <n> dedicated=db:NoSchedule` | нода отталкивает поды без toleration |
| `spec.affinity.nodeAffinity.required…` | жёсткое правило: не выполнено — `Pending` |
| `spec.topologySpreadConstraints[].maxSkew` | допустимая неравномерность по домену |
| `kubectl -n kube-system top pods` | проверка, что metrics-server отдаёт метрики |
| `kubectl -n demo get hpa -w` | текущие/целевые метрики и число реплик |
| `kubectl -n demo describe hpa web` | события масштабирования и причина `unknown` |
| `minAvailable` / `maxUnavailable` в PDB | сколько подов должно остаться / можно убрать |
| `kubectl -n demo get pdb` | `ALLOWED DISRUPTIONS` — сколько drain может забрать |
| `kubectl drain <n> --ignore-daemonsets --delete-emptydir-data` | выселение с учётом PDB |

---

## 4. Лабораторная работа

### Шаг 1. metrics-server

```bash
kubectl get apiservice v1beta1.metrics.k8s.io 2>/dev/null
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
# для kind и самоподписанных сертификатов kubelet:
kubectl -n kube-system patch deploy metrics-server --type=json -p \
  '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
kubectl -n kube-system rollout status deploy/metrics-server --timeout=120s
kubectl top nodes
```

**Проверка:** `kubectl top nodes` печатает CPU/RAM. Если `error: Metrics API not available` — под ещё не готов или патч не применился.

### Шаг 2. Deployment с requests и HPA

```bash
kubectl create namespace demo
cat > ~/web.yaml <<'EOF'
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
      containers:
        - name: web
          image: registry.k8s.io/hpa-example
          resources:
            requests:
              cpu: 100m
              memory: 64Mi
            limits:
              cpu: 200m
              memory: 128Mi
          readinessProbe:
            httpGet: {path: /, port: 80}
---
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: web
  namespace: demo
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: web
  minReplicas: 2
  maxReplicas: 6
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 50
EOF
kubectl apply -f ~/web.yaml
kubectl -n demo expose deploy/web --port=80 --target-port=80
kubectl -n demo get hpa web
```

**Проверка:** `TARGETS` показывает `0%/50%` (или небольшой процент), а не `<unknown>`.

### Шаг 3. Нагрузка и масштабирование

```bash
kubectl -n demo run load --image=busybox:1.36 --restart=Never -- \
  sh -c 'while true; do wget -q -O- http://web >/dev/null; done'
kubectl -n demo get hpa web -w &
sleep 120; kill %1
kubectl -n demo get pods -l app=web
```

**Проверка:** `TARGETS` вырос, `REPLICAS` увеличились до 3–6. Остановить нагрузку: `kubectl -n demo delete pod load`.

### Шаг 4. PDB и drain

```bash
cat > ~/pdb.yaml <<'EOF'
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: web
  namespace: demo
spec:
  minAvailable: 2
  selector:
    matchLabels:
      app: web
EOF
kubectl apply -f ~/pdb.yaml
kubectl -n demo get pdb
NODE=$(kubectl get nodes -o jsonpath='{.items[0].metadata.name}')
kubectl drain $NODE --ignore-daemonsets --delete-emptydir-data --force --dry-run=server
```

**Проверка:** `ALLOWED DISRUPTIONS` = число реплик минус `minAvailable`; `drain --dry-run` сообщает об ошибке, если PDB не даёт тронуть поды.

### Шаг 5. Taint и toleration

```bash
kubectl taint node $NODE demo=only:NoSchedule
kubectl -n demo create deploy blocked --image=nginx:1.27-alpine --replicas=1
sleep 15 && kubectl -n demo get pods -l app=blocked
kubectl -n demo describe pod -l app=blocked | grep -i -m2 -E 'untolerated|FailedScheduling'
kubectl taint node $NODE demo=only:NoSchedule-
kubectl -n demo get pods -l app=blocked
```

**Проверка:** после taint под в `Pending` с `untolerated taint`, после снятия — `Running`.

### Шаг 6. Уборка

```bash
kubectl delete namespace demo --wait=false
```

---

## 5. Частые ошибки новичков

1. **HPA без `requests.cpu`.** `Utilization` не определена, HPA в `<unknown>` и не масштабирует.
2. **`nodeAffinity` с `required` на метку, которой нет ни у одной ноды.** Вечный `Pending`; `preferred` в такой ситуации безопаснее.
3. **Anti-affinity `required` при одной ноде.** Вторая реплика не запустится: кластер из одной ноды физически не может их развести.
4. **Забыть toleration для control-plane в kind.** Deployment не создаст поды: taint `node-role.kubernetes.io/control-plane`.
5. **`minAvailable` = числу реплик.** `ALLOWED DISRUPTIONS: 0`, drain и обновление ноды висят вечно.
6. **PDB на поды без readiness.** Под считается доступным всегда, PDB врёт.
7. **`maxReplicas` без оглядки на ноды.** HPA создаёт поды, которые остаются в `Pending`.
8. **Масштабировать по CPU сервис, ограниченный сетью или БД.** Реплики растут, latency не падает.
9. **Ставить `limits.cpu` и ждать линейного масштабирования.** Троттлинг маскирует нагрузку, `Utilization` упирается в 100%.

---

## 6. Сломай и почини

### Поломка 1: HPA в unknown

```bash
kubectl create namespace demo
kubectl -n demo create deploy nores --image=nginx:1.27-alpine --replicas=1
kubectl -n demo autoscale deploy/nores --min=2 --max=5 --cpu-percent=50
sleep 60 && kubectl -n demo get hpa
kubectl -n demo describe hpa nores | tail -5
```

**Симптом:** `TARGETS: <unknown>/50%`, реплики не меняются, в событиях `failed to get cpu utilization: missing request for cpu`.

**Разбор:** HPA считает процент от `requests.cpu`. Пода не имеет requests, значит база для процента отсутствует. Метрика есть (metrics-server работает), но HPA не может её применить.

**Лечение:** `kubectl -n demo set resources deploy/nores -c nginx --requests=cpu=100m`. Через минуту `TARGETS` станет числом, HPA начнёт работать. Общее правило: **HPA и requests — одно целое**, проверять в первую очередь.

### Поломка 2: drain не идёт

```bash
kubectl create namespace demo
kubectl -n demo create deploy web --image=nginx:1.27-alpine --replicas=2
kubectl -n demo create pdb web --min-available=2 --selector=app=web
kubectl -n demo get pdb
NODE=$(kubectl get nodes -o jsonpath='{.items[0].metadata.name}')
kubectl drain $NODE --ignore-daemonsets --delete-emptydir-data --force --dry-run=server
```

**Симптом:** `Cannot evict pod as it would violate the pod's disruption budget`, `ALLOWED DISRUPTIONS: 0`.

**Разбор:** `minAvailable: 2` при `replicas: 2` означает «оба пода должны быть доступны всегда», то есть убрать нельзя ни один. PDB не запрещает удалять поды вообще — он запрещает **добровольное** выселение сверх бюджета. Deployment сам пересоздаст под, но drain этого не дождётся.

**Лечение:** `minAvailable: 1` (или `maxUnavailable: 1`) при двух-трёх репликах. Для однонодового кластера drain вообще не имеет смысла — он выселит всё; проверять PDB лучше на двух нодах kind.

---

## 7. Контрольные вопросы

<details><summary>1. Чем affinity отличается от taints?</summary>

Affinity — требование пода к ноде, его задаёт разработчик. Taint — запрет ноды, его ставит админ; под без toleration туда не попадёт. Одно дополняет другое.
</details>

<details><summary>2. Что будет при `required` nodeAffinity без подходящих нод?</summary>

Под останется в `Pending` с событием `FailedScheduling: node(s) didn't match Pod's node affinity`. Это не ошибка кластера, а невозможное условие.
</details>

<details><summary>3. Зачем `topologySpreadConstraints`, если есть anti-affinity?</summary>

Anti-affinity говорит «не рядом», spread задаёт равномерность числом: `maxSkew` и домен (зона, нода). Для «по одному в зоне» spread читается проще и работает предсказуемо.
</details>

<details><summary>4. Как HPA вычисляет число реплик?</summary>

`ceil(currentReplicas × currentMetric / targetMetric)`. При 4 подах и 90% против цели 60% — шесть подов. Всё считается в процентах от requests.
</details>

<details><summary>5. Что нужно, чтобы HPA работал по CPU?</summary>

metrics-server (API `metrics.k8s.io`), заданные `requests.cpu` и цель `averageUtilization`. Без requests метрика не определена.
</details>

<details><summary>6. Откуда HPA берёт кастомные метрики?</summary>

Из `custom.metrics.k8s.io`, который отдаёт адаптер: Prometheus Adapter, KEDA. Голый metrics-server умеет только CPU и память.
</details>

<details><summary>7. Что ограничивает PDB?</summary>

Только добровольные нарушения: `drain`, обновление ноды, ручное выселение. При аварийном падении ноды поды исчезают независимо от PDB.
</details>

<details><summary>8. Почему `ALLOWED DISRUPTIONS: 0` — плохо?</summary>

Любой `drain` блокируется, обновление ноды висит. Обычно это значит `minAvailable` равен числу реплик или поды не готовы.
</details>

<details><summary>9. Чем VPA отличается от HPA?</summary>

HPA меняет число реплик, VPA — requests/limits. VPA в режиме `Auto` пересоздаёт поды и плохо сочетается с HPA по тем же метрикам; чаще берут режим `Off` для рекомендаций.
</details>

<details><summary>10. Почему HPA не помог, хотя реплики выросли?</summary>

Метрика не та: сервис упирается в БД, сеть или диск, реплики добавляют нагрузку на общий ресурс.
</details>

---

## 8. Критерий готовности

- [ ] Установил metrics-server и увидел `kubectl top nodes`.
- [ ] Создал HPA и объяснил формулу расчёта реплик.
- [ ] Воспроизвёл `<unknown>` из-за отсутствия requests и починил.
- [ ] Поднял нагрузку и увидел рост реплик, затем стабилизацию.
- [ ] Создал PDB и объяснил `ALLOWED DISRUPTIONS`.
- [ ] Воспроизвёл блокировку drain и назвал причину.
- [ ] Показал `Pending` из-за taint и починил toleration.
- [ ] Объяснил разницу affinity, taints и topologySpread.
- [ ] Рассказал, чем VPA отличается от HPA и почему его редко включают в `Auto`.

**Дальше:** [9.8. Хранилище: PV, PVC и StorageClass](08-storage.md).
