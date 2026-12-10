# 9.12. Жизненный цикл кластера
**6 часов · обновить, вывести из строя и восстановить кластер, не потеряв данные**

---

## 1. Зачем это

Кластер обновляют раз в квартал, ноды выводят на профилактику, сертификаты истекают, etcd ломается от переполненного диска. Цена ошибки — недоступность всего сразу, а не перезапуск контейнера.

Три вещи спасают карьеру: **порядок обновления** (control plane → ноды), **вывод ноды без потери трафика** (cordon/drain) и **бэкап etcd**, из которого можно восстановиться. kubeadm, сертификаты и HA обслуживают эти три.

Спрашивают: «в каком порядке обновлять кластер», «что делает drain и почему он висит», «как восстановить etcd», «когда истекают сертификаты и что будет». Ответы без облака — на локальном кластере в VM.

---

## 2. Теоретический базис

### Жизненный цикл через kubeadm

| Этап | Команда | Что происходит |
|---|---|---|
| Инициализация | `kubeadm init` | статические поды control plane, PKI, kubeconfig, токены |
| Вступление | `kubeadm join` | kubelet, kube-proxy, сертификат ноды |
| Проверка | `kubeadm upgrade plan` | доступные версии и несовместимости |
| Control plane | `kubeadm upgrade apply v1.32.x` | API server, controller, scheduler, сертификаты |
| Нода | `kubeadm upgrade node` | конфиг kubelet и static-поды |

Правило: **control plane → worker по одному**, на один minor за раз. Kubelet может отставать от apiserver на три minor, не больше.

### cordon, drain, uncordon

| Команда | Что делает |
|---|---|
| `kubectl cordon <node>` | `unschedulable: true`: новые поды не планируются, старые живут |
| `kubectl drain <node>` | cordon + eviction подов с соблюдением PDB |
| `kubectl uncordon <node>` | снимает запрет планирования |

Drain — не `delete node`: он шлёт eviction-запросы, контроллеры пересоздают поды, а `emptyDir` теряется. Флаги: `--ignore-daemonsets`, `--delete-emptydir-data`, `--force`, `--timeout`. Если PDB не разрешает эвакуировать всех — drain **ждёт**: это защита доступности, а не баг.

### Сертификаты

PKI лежит в `/etc/kubernetes/pki`. Корневой CA — 10 лет, leaf-сертификаты (apiserver, etcd, admin.conf) — **1 год**. `kubeadm upgrade apply` продлевает их автоматически; кластер, который «не трогали два года», однажды утром отвечает `x509: certificate has expired`.

```bash
sudo kubeadm certs check-expiration
sudo kubeadm certs renew all
```

После `renew` перезапускают статические поды: они держат старый сертификат в памяти. Сертификаты kubelet ротируются сами при `rotateCertificates`.

### etcd: бэкап и восстановление

etcd — единственный источник истины. Бэкап делается **снапшотом на уровне etcd**, а не копированием каталога на работающем процессе: копия «горячих» файлов почти всегда битая.

```bash
sudo ETCDCTL_API=3 etcdctl snapshot save /backup/etcd.db \
  --endpoints=https://127.0.0.1:2379 \
  --cacert=/etc/kubernetes/pki/etcd/ca.crt \
  --cert=/etc/kubernetes/pki/etcd/server.crt \
  --key=/etc/kubernetes/pki/etcd/server.key
```

Восстановление — всегда в **новый** `--data-dir`, затем etcd перезапускают с ним. Восстанавливать поверх работающего кластера нельзя: остальные control plane разъедутся с ним по raft-логу. Хранить снапшот на той же ноде — не бэкап: диск умрёт вместе с ним.

### HA: три control plane

| Компонент | Сколько | Почему |
|---|---|---|
| control plane | 3 или 5 | кворум etcd: 2 из 3 |
| etcd | stacked | меньше машин, но диск общий с API |
| load balancer | VIP или пара | kubelet и kubectl ходят на один `:6443` |

Чётное число control plane хуже: 2 ноды дают кворум 2, и падение любой останавливает кластер. Балансировщик обязателен. В VM 8 ГБ три control plane не поднять — это теория.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl get nodes -o wide` | версии kubelet, IP, статус `Ready` |
| `kubectl cordon <node>` | помечает ноду `SchedulingDisabled` |
| `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data` | eviction всех подов, кроме DaemonSet |
| `kubectl uncordon <node>` | снимает запрет планирования |
| `kubectl get pdb -A` | `ALLOWED DISRUPTIONS`: сколько подов можно тронуть |
| `kubectl get pods -o wide --field-selector spec.nodeName=<node>` | что именно живёт на ноде |
| `kubeadm upgrade plan` | список доступных версий и компонентов |
| `kubeadm upgrade apply v1.32.4` | обновление control plane и продление сертификатов |
| `kubeadm upgrade node` | обновление конфига kubelet на конкретной ноде |
| `kubeadm certs check-expiration` | даты истечения всех сертификатов |
| `kubeadm certs renew all` | перевыпуск leaf-сертификатов на 1 год |
| `etcdctl snapshot save/status` | создать снапшот и проверить его целостность |
| `k3s etcd-snapshot save --name <n>` | снапшот k3s (etcd или SQLite) в `/var/lib/rancher/k3s/server/db/snapshots` |
| `k3s server --cluster-reset --cluster-reset-restore-path=<f>` | восстановление k3s из снапшота |

---

## 4. Лабораторная работа

### Шаг 1. Кластер из двух нод

```bash
cat > ~/kind-2.yaml <<'EOF'
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
  - role: worker
EOF
kind create cluster --name life --config ~/kind-2.yaml
kubectl get nodes -o wide
```

**Проверка:** две ноды `Ready`. Для drain хватает одной worker-ноды, третья на VM 8 ГБ только отнимет память.

### Шаг 2. Нагрузка и cordon

```bash
kubectl create deployment web --image=nginx:1.27-alpine --replicas=4
kubectl get pods -o wide
kubectl cordon life-worker
kubectl run probe --image=nginx:1.27-alpine --overrides='{"spec":{"nodeSelector":{"kubernetes.io/hostname":"life-worker"}}}'
kubectl get pod probe
```

**Проверка:** нода `SchedulingDisabled`, под `probe` — `Pending` с `node(s) were unschedulable`. `uncordon life-worker` возвращает планирование.

### Шаг 3. Drain с флагами

```bash
kubectl drain life-worker --ignore-daemonsets --delete-emptydir-data --timeout=60s
kubectl get pods -o wide
kubectl get node life-worker
```

**Проверка:** поды `web` переехали на control-plane, `life-worker` — `Ready,SchedulingDisabled`. Без `--ignore-daemonsets` drain упадёт на поде `kindnet`/`kube-proxy`.

### Шаг 4. Возврат ноды

```bash
kubectl uncordon life-worker
kubectl delete pod probe --ignore-not-found
kubectl get nodes
```

**Проверка:** `SchedulingDisabled` исчез; новые поды снова могут попасть на ноду.

### Шаг 5. Сертификаты

```bash
NODE=life-control-plane
docker exec $NODE kubeadm certs check-expiration
docker exec $NODE kubeadm certs renew all
docker exec $NODE kubeadm certs check-expiration
```

**Проверка:** до `renew` дата истечения — меньше года от сегодня; после — снова ~365 дней. В k3s сертификаты лежат в `/var/lib/rancher/k3s/server/tls` и продлеваются при рестарте сервиса.

### Шаг 6. Снапшот k3s

```bash
sudo k3s etcd-snapshot save --name pre-lab
sudo k3s etcd-snapshot ls
ls -lh /var/lib/rancher/k3s/server/db/snapshots/
```

**Проверка:** файл `pre-lab-<timestamp>` размером десятки мегабайт. В k3s по умолчанию SQLite через Kine, но команда та же; при включённом etcd снапшот снимается с него.

### Шаг 7. Восстановление (по желанию, на одноразовом кластере)

```bash
sudo systemctl stop k3s
sudo k3s server --cluster-reset \
  --cluster-reset-restore-path=/var/lib/rancher/k3s/server/db/snapshots/pre-lab-<timestamp>
sudo systemctl start k3s
kubectl get nodes
```

**Проверка:** кластер вернулся к состоянию снапшота; объекты, созданные после, исчезли.

---

## 5. Частые ошибки новичков

1. **Drain без `--ignore-daemonsets`.** Падает на DaemonSet-поде и оставляет ноду в `SchedulingDisabled`.
2. **Drain без `--delete-emptydir-data`.** Отказ на подах с `emptyDir`; флаг разрешает потерю данных.
3. **Worker раньше control plane.** Kubelet новее API server на два minor — кластер нестабилен.
4. **Пропуск `kubeadm upgrade plan` и два minor за раз.** kubeadm отказывается, а обходные пути ломают схему etcd.
5. **Копирование каталога etcd.** На работающем etcd копия неконсистентна; нужен `snapshot save`.
6. **Снапшот на той же ноде.** Умирает вместе с диском.
7. **Восстановление поверх работающего etcd.** Раскол кластера.
8. **`kubectl delete node` вместо drain.** Поды остаются сиротами.
9. **HA из двух control plane.** Кворум 2: падение любой останавливает кластер.
10. **Забыть про сертификаты.** Через год кластер перестаёт отвечать.

---

## 6. Сломай и почини

### Поломка 1: drain висит и не заканчивается

```bash
kubectl create deployment hold --image=nginx:1.27-alpine --replicas=2
kubectl patch deploy hold -p '{"spec":{"template":{"spec":{"nodeSelector":{"kubernetes.io/hostname":"life-worker"}}}}}'
kubectl create pdb hold --selector=app=hold --min-available=2
kubectl drain life-worker --ignore-daemonsets --delete-emptydir-data --timeout=45s
```

**Симптом:** drain висит, затем падает с `Cannot evict pod as it would violate the pod's disruption budget`; нода остаётся `SchedulingDisabled`, поды живы.

**Разбор:** PDB с `minAvailable: 2` при двух репликах запрещает эвакуировать хоть один под: `ALLOWED DISRUPTIONS` равен нулю. Drain обязан соблюдать бюджет и честно ждёт.

**Лечение:** либо поднять реплики (`kubectl scale deploy/hold --replicas=3`), либо ослабить PDB (`minAvailable: 1`), либо принять простой и удалить PDB. После — `kubectl uncordon life-worker`, если работу прекратили. Проверка: `kubectl get pdb hold` показывает `ALLOWED DISRUPTIONS` больше нуля.

### Поломка 2: drain отказывается из-за `emptyDir`

```bash
kubectl delete pdb hold --ignore-not-found
kubectl delete deploy hold --ignore-not-found
cat > ~/scratch.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata: {name: scratch, labels: {app: scratch}}
spec:
  nodeSelector: {kubernetes.io/hostname: life-worker}
  containers:
    - name: c
      image: busybox:1.36
      command: ["sh", "-c", "echo data > /cache/f; sleep 3600"]
      volumeMounts: [{name: cache, mountPath: /cache}]
  volumes:
    - name: cache
      emptyDir: {}
EOF
kubectl apply -f ~/scratch.yaml
kubectl drain life-worker --ignore-daemonsets --timeout=30s
```

**Симптом:** `error when evicting pods/"scratch": cannot delete Pods with local storage (use --delete-emptydir-data to override)`.

**Разбор:** kubelet помечает поды с `emptyDir` как использующие local storage, и drain по умолчанию их не трогает: данные пропадут безвозвратно. Для подов без контроллера есть ещё один барьер — `--force`, потому что пересоздавать их будет некому.

**Лечение:** если данные не нужны — `kubectl drain life-worker --ignore-daemonsets --delete-emptydir-data --force`. Если нужны — сначала скопировать их (`kubectl cp`) или перевести сервис на PVC. После работы: `kubectl uncordon life-worker`.

---

## 7. Контрольные вопросы

<details><summary>1. В каком порядке обновляют кластер?</summary>

Сначала control plane (`kubeadm upgrade apply`), затем worker-ноды по одной (`kubeadm upgrade node`). На один minor за раз.
</details>

<details><summary>2. Чем cordon отличается от drain?</summary>

Cordon только запрещает планировать новые поды. Drain эвиктит существующие, соблюдая PDB, и сам ставит cordon.
</details>

<details><summary>3. Почему drain зависает?</summary>

PDB не разрешает эвакуацию: `ALLOWED DISRUPTIONS` равен нулю, и drain ждёт.
</details>

<details><summary>4. Зачем `--ignore-daemonsets`?</summary>

DaemonSet-поды привязаны к ноде и не эвиктятся. Без флага drain считает их препятствием.
</details>

<details><summary>5. Что теряется при `--delete-emptydir-data`?</summary>

Содержимое `emptyDir` — временное хранилище жизни пода. Данные PVC не затрагиваются.
</details>

<details><summary>6. Сколько живут сертификаты kubeadm?</summary>

CA — 10 лет, leaf-сертификаты — 1 год. `kubeadm upgrade apply` продлевает их автоматически.
</details>

<details><summary>7. Как восстановить etcd?</summary>

Остановить control plane, восстановить снапшот в новый `--data-dir`, запустить etcd с ним и остальные компоненты.
</details>

<details><summary>8. Почему снапшот нельзя делать копированием каталога?</summary>

Файлы меняются во время работы, копия выходит несогласованной. `snapshot save` делает снимок через API etcd.
</details>

<details><summary>9. Зачем HA-кластеру балансировщик?</summary>

Kubelet и kubectl ходят на один адрес `:6443`, а control plane меняется. Без VIP смена лидера ломает подключения.
</details>

<details><summary>10. Что будет, если удалить ноду вместо drain?</summary>

Объект ноды исчезнет, а поды останутся на живой машине сиротами, пока не истечёт таймаут.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил порядок обновления и правило одного minor.
- [ ] Сделал cordon и показал, что новые поды не планируются.
- [ ] Сделал drain с `--ignore-daemonsets --delete-emptydir-data`.
- [ ] Вернул ноду через uncordon и объяснил разницу с drain.
- [ ] Проверил срок сертификатов и выполнил `certs renew all`.
- [ ] Снял снапшот etcd/k3s и проверил его размер.
- [ ] Объяснил, почему восстановление идёт в новый `data-dir`.
- [ ] Воспроизвёл drain, заблокированный PDB, и починил.
- [ ] Воспроизвёл отказ drain из-за `emptyDir` и объяснил риск.
- [ ] Нарисовал схему HA с балансировщиком.

**Дальше:** [9.13. Сеть кластера: CNI и eBPF](13-cni-cilium.md).
