# 9.1. Архитектура кластера: control plane, worker и reconciliation

**6 часов · кто на самом деле создаёт под после `kubectl apply`**

---

## 1. Зачем это

`kubectl apply -f pod.yaml` — одна строка, после которой работают шесть процессов. Новичок видит результат: под появился. Когда он не появляется, гипотез нет, кроме «перезапустить ещё раз». Архитектура — не теория для собеседования, а список мест, где искать причину.

Главная идея Kubernetes в одном предложении: **вы описываете желаемое состояние, а контроллеры бесконечно приводят к нему фактическое**. Никто не «запускает под»: есть объект в etcd с `replicas: 3`, контроллер считает разницу и scheduler решает, куда посадить недостающий под. Удалили под руками — вы не сломали кластер, вы создали работу для контроллера.

Спрашивают на каждом junior-собеседовании: «что происходит после `kubectl apply`», «зачем etcd», «чем scheduler отличается от kubelet». И ловушка: «зачем вам K8s на одном сервере».

---

## 2. Теоретический базис

### Control plane

| Компонент | Что делает | Если упадёт |
|---|---|---|
| **kube-apiserver** | точка входа: REST, аутентификация, RBAC, admission, запись в etcd | `kubectl` мёртв, контроллеры слепы; поды живы |
| **etcd** | key-value, **единственный** источник истины | API не читает и не пишет; только restore |
| **kube-scheduler** | выбирает ноду поду без `.spec.nodeName` | новые поды в `Pending` |
| **kube-controller-manager** | Deployment, ReplicaSet, Node, Job, Endpoints | нет самовосстановления |

`kubectl` не общается с нодами — только с API server, а тот с etcd. Любой `kubectl get pods` это `GET /api/v1/namespaces/demo/pods` плюс авторизация по вашему сертификату.

### Worker

| Компонент | Что делает |
|---|---|
| **kubelet** | агент ноды: получает PodSpec, дёргает CRI, выполняет probes, рапортует статус |
| **container runtime** (containerd, CRI-O) | запускает контейнеры через runc; говорит с kubelet по gRPC-протоколу **CRI** |
| **kube-proxy** | реализует Service: iptables/IPVS-правила на виртуальный IP |
| **CNI-плагин** (Flannel, Calico, Cilium) | выдаёт подам IP и прокладывает маршруты между нодами |

Разделение важное: **scheduler только пишет поле `nodeName`**, запускает контейнер kubelet. Между «запланирован» и «работает» стоят образ, sandbox-сеть и старт процесса — каждый шаг ломается по-своему.

### Reconciliation loop

Цикл контроллера: **наблюдать** (из кэша informer, не из etcd) → **сравнить** с `spec` → **действовать** → **повторить**. Два следствия наизусть. Действия идемпотентны: контроллер не «запускает один раз», он сходится к состоянию. И `status` — результат работы контроллера, а не то, что написали вы. Вы пишете `spec`, кластер пишет `status`; расхождение между ними и есть предмет отладки.

### Declarative против imperative

`kubectl run` и `create` задают команду: повтор даёт второй объект или `AlreadyExists`. `apply -f` задаёт файл целиком и при повторе сходится к тому же состоянию — история живёт в git, откат это `git revert` + `apply`. Imperative годится для разовой отладки и экзамена, declarative — для всего, что живёт дольше пяти минут.

`apply` считает diff между тремя состояниями: файл, `last-applied-configuration`, живой объект. Поэтому он не удаляет поля, которых нет в файле, а `replace` — удаляет.

### Когда Kubernetes НЕ нужен

K8s продаёт три вещи: самовосстановление, горизонтальное масштабирование, стандарт деплоя. Не нужна ни одна — платите сложностью за воздух. Один сервер и одно приложение — Compose + systemd. Нет команды, которая будет это эксплуатировать, — Compose. Нужен только автозапуск и рестарт — `Restart=always` в юните.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl cluster-info` | GET к API server: жив ли control plane и где он |
| `kubectl explain deployment.spec.strategy` | документация поля из API server, без интернета |
| `kubectl describe pod <p>` | объект + статусы контейнеров + **последние события** |
| `kubectl get events --sort-by=.lastTimestamp` | события namespace по времени |
| `metadata.ownerReferences` | кто владеет объектом: Deployment → ReplicaSet → Pod |
| `kubectl get pod <p> -o jsonpath='{.spec.nodeName}'` | назначенная нода; пусто — scheduler не работал |

---

## 4. Лабораторная работа

Кластер — k3s: одна команда, ~700 МБ. Вариант на kind — в 9.14.

### Шаг 1. Кластер и память

```bash
free -h && df -h /
curl -sfL https://get.k3s.io | INSTALL_K3S_CHANNEL=v1.31 sh -s - --write-kubeconfig-mode 644
sleep 20 && sudo k3s kubectl get nodes -o wide
mkdir -p ~/.kube && sudo cp /etc/rancher/k3s/k3s.yaml ~/.kube/config && sudo chown $USER ~/.kube/config
kubectl get nodes
```

**Проверка:** нода `Ready`, доступно ≥ 5 ГБ памяти.

### Шаг 2. Кто живёт в кластере

```bash
kubectl get pods -n kube-system -o wide
kubectl get --raw /readyz?verbose | tail -5
ps aux | grep -c "[k]3s server"
```

**Проверка:** в `kube-system` есть `coredns`, `local-path-provisioner`, `metrics-server`, `traefik`. Подов `kube-apiserver` и `etcd` **нет**: в k3s это один процесс `k3s server`. В kind наоборот — компоненты как поды. Это и есть «дистрибутив против upstream».

### Шаг 3. Imperative и declarative

```bash
kubectl create namespace demo
kubectl -n demo run manual --image=nginx:1.27-alpine
cat > ~/pod.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: declared
  namespace: demo
spec:
  containers:
    - name: web
      image: nginx:1.27-alpine
EOF
kubectl apply -f ~/pod.yaml
kubectl apply -f ~/pod.yaml
kubectl -n demo get pods -o wide
```

**Проверка:** оба пода `Running`; второй `apply` печатает `unchanged` — идемпотентность.

### Шаг 4. Кто чей владелец

```bash
kubectl -n demo create deployment web --image=nginx:1.27-alpine --replicas=2
kubectl -n demo get deploy,rs,pods
kubectl -n demo get pods -o jsonpath='{.items[0].metadata.ownerReferences[0].kind}'; echo
```

**Проверка:** цепочка `Deployment web → ReplicaSet web-<hash> → Pod`; имена подов содержат хэш ReplicaSet.

### Шаг 5. Reconciliation в действии

```bash
kubectl -n demo delete pod -l app=web
sleep 3 && kubectl -n demo get pods -l app=web
kubectl -n demo scale deploy web --replicas=4
kubectl -n demo get pods -l app=web
```

**Проверка:** удалённые поды вернулись, при `replicas=4` появились два новых; в `describe` у них `Controlled By: ReplicaSet`.

### Шаг 6. Что видит scheduler, а что kubelet

```bash
kubectl -n demo get pod declared -o jsonpath='{.spec.nodeName}{"\n"}'
kubectl run -n demo stuck --image=nginx:1.27-alpine --dry-run=client -o yaml \
  | sed 's/^  containers:/  nodeName: node-that-does-not-exist\n  containers:/' | kubectl apply -f -
kubectl -n demo describe pod stuck | tail -8
```

**Проверка:** под `stuck` в `Pending`, в событиях **нет** ошибки планирования: scheduler не участвовал, поле `nodeName` уже заполнено. `Pending` бывает «нет ноды» и «kubelet не может запустить» — разные диагнозы.

### Шаг 7. Уборка

```bash
kubectl delete namespace demo --wait=false
kubectl get ns && free -h
```

**Проверка:** namespace исчез вместе с объектами, память вернулась к исходной.

---

## 5. Частые ошибки новичков

1. **Думать, что `kubectl` управляет нодами.** Он говорит только с API server: сервер недоступен — `kubectl` мёртв, поды живы.
2. **Перезапускать поды вместо `describe`.** Перезапуск не меняет `spec`, контроллер создаст такой же сломанный под.
3. **Править живой объект `kubectl edit` и забывать про git.** Потом `apply` вернёт старое — «кластер сам сбросился».
4. **Считать `Running` признаком работоспособности.** `Running`, но `0/1 Ready` — трафик не идёт.
5. **Путать `create` и `apply`.** `create` на существующий объект падает с `AlreadyExists` и рвёт пайплайн.
6. **Забыть `--namespace`.** Объект в `default`, ищете в `demo`. Лечится `kubectl config set-context --current --namespace=demo`.
7. **Ставить kind из трёх нод на VM 8 ГБ.** Каждая control-plane нода — etcd с требованиями к диску; VM уходит в swap.
8. **«Почистить etcd руками».** Единственный источник истины; связанные объекты рассыпятся, лечение — бэкап.
9. **Читать только `kubectl logs`.** Когда под не запущен, логи пусты: нужны события.
10. **Считать, что `delete pod` убьёт Deployment.** Удаляется под, ReplicaSet создаёт новый; удалять надо Deployment.

---

## 6. Сломай и почини

### Поломка 1: удалили владельца — поды исчезли

```bash
kubectl -n demo create deployment victim --image=nginx:1.27-alpine --replicas=3
kubectl -n demo delete deployment victim
kubectl -n demo get pods -l app=victim
kubectl -n demo get rs
```

**Симптом:** после `delete deployment` исчезли все три пода, хотя их никто не удалял.

**Разбор:** удаление каскадное по `ownerReferences`. Удалили Deployment — сборщик мусора удалил ReplicaSet, а тот владел подами. Режим по умолчанию `Background`: владелец удаляется сразу, зависимые — асинхронно.

**Лечение:** удаляйте тот уровень, которым управляете. `delete deploy` — приложение; `delete pod` — рестарт экземпляра; `--cascade=orphan` — отвязать под от владельца.

### Поломка 2: нода NotReady, поды живы, кластер «странный»

```bash
# в kind с двумя нодами
docker stop kind-worker
sleep 50
kubectl get nodes
kubectl -n demo get pods -o wide
```

**Симптом:** нода `NotReady`, а поды на ней — `Running` с прошлого раза.

**Разбор:** `NotReady` ставит Node-контроллер, когда kubelet перестал слать heartbeats. Поды никто не убивает: пока нода не ушла в `Unknown` и не сработал таймаут eviction, контейнеры работают. Это разделение «control plane недоступен» и «нагрузка не работает»: падение API server приложение не выключает.

**Лечение:** вернуть ноду, дождаться `Ready`, проверить `kubectl describe node` → `Allocated resources`. Если нода не возвращается — `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data` и ремонт, а не удаление.

---

## 7. Контрольные вопросы

<details><summary>1. Что происходит после `kubectl apply -f deployment.yaml`?</summary>

Валидация и запись в etcd → контроллер Deployment создаёт ReplicaSet → тот создаёт поды → scheduler пишет `nodeName` → kubelet скачивает образ, создаёт sandbox, запускает контейнер → статус возвращается в API.
</details>

<details><summary>2. Зачем etcd и почему это «единственный источник истины»?</summary>

Он хранит всё состояние: объекты, `spec`, `status`. API server — фасад, кэши контроллеров — производные. Потеряли etcd без бэкапа — кластер создаётся заново.
</details>

<details><summary>3. Чем scheduler отличается от kubelet?</summary>

Scheduler только выбирает ноду и пишет `spec.nodeName`; к контейнерам доступа не имеет. Kubelet на этой ноде читает PodSpec и запускает контейнер через CRI.
</details>

<details><summary>4. Что такое reconciliation loop и почему действия идемпотентны?</summary>

Цикл «наблюдай → сравни → действуй → повтори». Контроллер не помнит прошлых действий: каждый раз считает разницу между `spec` и фактом, поэтому повтор после сбоя не создаёт дубликаты.
</details>

<details><summary>5. Кто пишет `status`, а кто `spec`?</summary>

`spec` — вы, CI или Helm; `status` — контроллеры и kubelet. Если `apply` меняет `status`, файл неверный.
</details>

<details><summary>6. Поды работают, а `kubectl` отвечает `connection refused`. Как?</summary>

Упал API server или etcd: kubectl общается только с ними. Kubelet держит контейнеры по последнему PodSpec.
</details>

<details><summary>7. Зачем нужен CRI?</summary>

gRPC-протокол между kubelet и runtime. Позволяет менять containerd на CRI-O без изменения kubelet — поэтому Kubernetes не привязан к Docker.
</details>

<details><summary>8. Почему нельзя «почистить etcd руками»?</summary>

Объекты связаны: `ownerReferences`, Service→Endpoints, PV→PVC. Удаление мимо API server не запускает контроллеры и не удаляет зависимые объекты.
</details>

<details><summary>9. Разница `apply` и `replace`?</summary>

`apply` патчит точечно и сохраняет поля, которых нет в файле. `replace` заменяет объект целиком. Для деплоя из git нужен `apply`.
</details>

<details><summary>10. Три случая, когда Kubernetes не нужен.</summary>

Один сервер и одно приложение; нет команды для дежурств и обновлений; нет требований к отказоустойчивости и масштабированию.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил путь `apply` → etcd → ReplicaSet → Pod → scheduler → kubelet, не подглядывая.
- [ ] Назвал компоненты control plane и worker и что сломается при отказе каждого.
- [ ] Показал в кластере цепочку `ownerReferences` от Deployment до Pod.
- [ ] Воспроизвёл самовосстановление: удалил под — вернулся.
- [ ] Отличил `Pending` «нет ноды» от `Pending` «kubelet не запустил» по событиям.
- [ ] Объяснил, почему `kubectl` не работает при живых подах.
- [ ] Перечислил три случая, когда K8s не нужен.
- [ ] Показал `kubectl explain` на двух полях.

**Дальше:** [9.2. Pod и рабочие нагрузки](02-pods-workloads.md).
