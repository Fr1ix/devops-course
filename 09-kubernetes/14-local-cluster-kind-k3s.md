# 9.14. Локальный кластер: kind и k3s в VM
**5 часов · поднять, сломать и снести кластер за вечер, не выходя из VM**

---

## 1. Зачем это

Все лабораторные модуля требуют кластера, а облака в курсе нет. Значит, кластер живёт внутри VirtualBox на 8 ГБ RAM, рядом с браузером и редактором, и его надо уметь поднять за пять минут, сбросить за минуту и не удивляться, почему `LoadBalancer` висит в `<pending>`.

Два инструмента закрывают почти все сценарии. **kind** — Kubernetes в Docker-контейнерах: настоящий upstream, несколько нод, удобно ломать. **k3s** — один бинарник на систему: легче, быстрее, уже с Ingress и storage. Minikube знают все, но в 8 ГБ он добавляет лишний слой и свой драйвер, поэтому в курсе его нет.

Спрашивают: «чем kind отличается от k3s», «почему в kind нет LoadBalancer», «где хранится состояние кластера», «как удалить всё дочиста». Ответы — с командами, которые вы выполните в этой лабораторной.

---

## 2. Теоретический базис

### Три варианта

| | kind | k3s | minikube |
|---|---|---|---|
| Что это | ноды как Docker-контейнеры | один бинарник + containerd | VM или контейнер с аддонами |
| RAM на кластер | 1.5–2 ГБ (1 нода) | 0.7–1 ГБ | 2–3 ГБ |
| Запуск | 30–60 с | 20–40 с | 60–120 с |
| Много нод | да, до 3 в 8 ГБ | редко, обычно 1 | нет смысла |
| Ingress | ставится отдельно | Traefik из коробки | аддон |
| LoadBalancer | нет, `<pending>` | ServiceLB отдаёт IP ноды | `minikube tunnel` |
| Storage | нет StorageClass | local-path из коробки | аддон |
| Сброс | `kind delete cluster` | `/usr/local/bin/k3s-uninstall.sh` | `minikube delete` |

Для курса: **k3s — основной путь**, kind — когда нужны две-три ноды (drain, affinity, HA-обзор).

### Как устроен kind

`kind create cluster` поднимает контейнеры из образа `kindest/node`: внутри systemd, containerd и kubeadm, то есть настоящие ноды с настоящим kubelet. Kubeconfig дописывается в `~/.kube/config` с контекстом `kind-<имя>`.

`extraPortMappings` пробрасывает порт контейнера-ноды на порт VM: Ingress слушает `:80` внутри и доступен на `127.0.0.1:8080`. Это порт **VM**, а не физического хоста — проброс из VirtualBox настраивается отдельно.

```yaml
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
    extraPortMappings:
      - containerPort: 80
        hostPort: 8080
        protocol: TCP
```

### Как устроен k3s

`k3s server` заменяет apiserver, controller-manager, scheduler, kubelet, kube-proxy и containerd. В комплекте Traefik, ServiceLB для `LoadBalancer`, local-path для PVC, metrics-server. База — SQLite через Kine; etcd включается `--cluster-init`.

Скрипт скачивает бинарник и создаёт systemd-юнит; конфиг — `/etc/rancher/k3s/config.yaml`. Kubeconfig `/etc/rancher/k3s/k3s.yaml` принадлежит root, поэтому для работы без sudo нужна копия.

### Где что лежит

| Что | kind | k3s |
|---|---|---|
| Состояние кластера | Docker-контейнеры `kind-*` | `/var/lib/rancher/k3s/server/db` |
| Конфиг | аргументы контейнера | `/etc/rancher/k3s/config.yaml` |
| Kubeconfig | `~/.kube/config` | `/etc/rancher/k3s/k3s.yaml` |
| Образы | Docker daemon | `/var/lib/rancher/k3s/agent/containerd` |
| Тома | внутри контейнера-ноды | `/var/lib/rancher/k3s/storage` |
| Логи | `docker logs <node>` | `journalctl -u k3s` |

`kind delete cluster` удаляет контейнеры и содержимое нод, но не чистит `~/.kube/config`: старый контекст останется и будет ругаться на недоступный сервер.

### Ресурсы в 8 ГБ

| Что запущено | Примерно |
|---|---|
| Ubuntu + VirtualBox guest | 1.5–2 ГБ |
| k3s пустой | 0.7–1 ГБ |
| kind, 1 нода | 1.5–2 ГБ |
| kind, 3 ноды | 4–4.5 ГБ |
| Ingress + приложение + PostgreSQL | +0.7–1 ГБ |

Вывод: **один кластер за раз**. Перед лабораторной — `free -h` и `docker system prune -f`. Три kind-ноды в 8 ГБ поднимаются, но приложение с базой уже не поместится.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kind create cluster --name lab --config kind.yaml` | создаёт контейнеры-ноды и ставит kubeadm-кластер |
| `kind get clusters` | список кластеров, которые видит Docker |
| `kind delete cluster --name lab` | удаляет контейнеры и сеть кластера |
| `kubectl config use-context kind-lab` | переключает контекст на нужный кластер |
| `extraPortMappings[].hostPort` | порт VM, который смотрит в порт ноды |
| `curl -sfL https://get.k3s.io \| sh -` | скачивает k3s, ставит бинарник и systemd-юнит |
| `sudo systemctl status k3s` | состояние сервера, причина падения |
| `export KUBECONFIG=/etc/rancher/k3s/k3s.yaml` | переключает kubectl на k3s |
| `sudo k3s kubectl get nodes` | kubectl с root-правами, без копии конфига |
| `sudo k3s kubectl get pods -A` | системные поды: traefik, coredns, metrics-server |
| `kubectl get svc -A` | `LoadBalancer` получает IP ноды через ServiceLB |
| `sudo /usr/local/bin/k3s-uninstall.sh` | удаляет k3s, юнит и данные |
| `journalctl -u k3s -n 50` | логи запуска: почему не поднялся API |

---

## 4. Лабораторная работа

### Шаг 1. Проверить бюджет

```bash
free -h
df -h /
docker system df
docker ps
```

**Проверка:** свободно ≥ 4 ГБ RAM; в `docker ps` нет чужих контейнеров. Если меньше — `docker system prune -f`.

### Шаг 2. kind с пробросом порта

```bash
cat > ~/kind-lab.yaml <<'EOF'
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
    kubeadmConfigPatches:
      - |
        kind: InitConfiguration
        nodeRegistration:
          kubeletExtraArgs:
            node-labels: "ingress-ready=true"
    extraPortMappings:
      - containerPort: 80
        hostPort: 8080
        protocol: TCP
      - containerPort: 443
        hostPort: 8443
        protocol: TCP
EOF
kind create cluster --name lab --config ~/kind-lab.yaml
kubectl get nodes -o wide
```

**Проверка:** одна нода `Ready`, контекст `kind-lab`, в `docker ps` — контейнер `lab-control-plane`.

### Шаг 3. Ingress на kind

```bash
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml
kubectl -n ingress-nginx wait --for=condition=Ready pod \
  -l app.kubernetes.io/component=controller --timeout=180s
kubectl create deployment web --image=nginx:1.27-alpine
kubectl expose deployment web --port=80
kubectl create ingress web --class=nginx --rule="app.local/*=web:80"
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: app.local" http://127.0.0.1:8080/
```

**Проверка:** `200`: порт 8080 проброшен в контейнер-ноду, где слушает контроллер.

### Шаг 4. Сброс kind

```bash
kind delete cluster --name lab
kind get clusters
docker ps --filter name=lab
```

**Проверка:** список пуст, контейнеров нет, `~/.kube/config` всё ещё содержит контекст `kind-lab` — его можно удалить `kubectl config delete-context kind-lab`.

### Шаг 5. k3s одной командой

```bash
curl -sfL https://get.k3s.io | sh -
sudo systemctl status k3s --no-pager | head -5
sudo k3s kubectl get nodes
sudo k3s kubectl get pods -A
```

**Проверка:** нода `Ready`, в `kube-system` — `traefik`, `coredns`, `local-path-provisioner`, `metrics-server`, `svclb-traefik`.

### Шаг 6. Kubeconfig и проверка приложения

```bash
mkdir -p ~/.kube
sudo cp /etc/rancher/k3s/k3s.yaml ~/.kube/config
sudo chown "$USER":"$USER" ~/.kube/config
kubectl get nodes
kubectl create deployment web --image=nginx:1.27-alpine
kubectl expose deployment web --port=80 --type=NodePort
kubectl get svc web
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:$(kubectl get svc web -o jsonpath='{.spec.ports[0].nodePort}')
```

**Проверка:** `kubectl` работает без sudo, `200` по NodePort. В k3s `LoadBalancer` тоже отдал бы IP ноды через ServiceLB — попробуйте `--type=LoadBalancer` и сравните `EXTERNAL-IP`.

### Шаг 7. Снос k3s

```bash
sudo /usr/local/bin/k3s-uninstall.sh
sudo systemctl status k3s --no-pager
```

**Проверка:** юнит не найден, `/var/lib/rancher/k3s` удалён, `kubectl get nodes` ругается на соединение. Копию `~/.kube/config` удалите вручную.

---

## 5. Частые ошибки новичков

1. **Три kind-ноды в 8 ГБ вместе с приложением.** VM уходит в своп, API отвечает по секундам.
2. **Ждать `LoadBalancer` в kind.** `<pending>` навсегда: балансировщика нет, нужен NodePort или `port-forward`.
3. **Проброс 8080, когда порт занят.** `kind create cluster` падает на `port is already allocated`.
4. **Искать kubectl на физическом хосте.** Всё внутри VM; снаружи — только проброшенные порты.
5. **Забыть про `KUBECONFIG`.** Kubectl смотрит в `~/.kube/config` и не видит k3s, пока конфиг не скопирован.
6. **`kind delete cluster` без имени при нескольких кластерах.** Удалится не тот.
7. **Minikube в 8 ГБ с драйвером virtualbox.** Двойная виртуализация и 2–3 ГБ сверху.
8. **Ставить kind из snap.** Конфликты с Docker и старые версии.
9. **Не чистить образы.** `docker system df` растёт, диск кончается в середине лабораторной.
10. **Считать, что k3s-кластер переживёт переустановку Docker.** Нет: containerd внутри k3s, но состояние в `/var/lib/rancher`.

---

## 6. Сломай и почини

### Поломка 1: kind не создаётся из-за занятого порта

```bash
python3 -m http.server 8080 &
kind create cluster --name port --config ~/kind-lab.yaml
ss -tulpn | grep :8080
kill %1
kind delete cluster --name port 2>/dev/null
kind create cluster --name port --config ~/kind-lab.yaml
```

**Симптом:** `ERROR: failed to create cluster: ... Bind for 0.0.0.0:8080 failed: port is already allocated`.

**Разбор:** `extraPortMappings` — это обычный `-p 8080:80` для Docker. Порт занимает любой процесс на VM: dev-сервер, другой кластер, забытый `python -m http.server`. Kind не ищет свободный порт сам, он просто падает.

**Лечение:** найти владельца (`ss -tulpn | grep :8080` или `docker ps --filter publish=8080`), освободить порт или поменять `hostPort` на 8081 в конфиге. Проверка: `curl 127.0.0.1:8080` отвечает от приложения, кластер `Ready`.

### Поломка 2: после перезагрузки VM kubectl не подключается

```bash
sudo systemctl stop k3s
kubectl get nodes
sudo systemctl start k3s
kubectl get nodes
```

**Симптом:** `The connection to the server 127.0.0.1:6443 was refused — did you specify the right host or port?` Кластер «исчез», хотя данные на диске.

**Разбор:** API server — это процесс `k3s`, а не что-то само собой работающее. Если юнит остановлен, отключён (`systemctl disable`) или упал на старте, kubectl видит закрытый порт. Вторая причина — `server:` в kubeconfig указывает на старый IP VM.

**Лечение:** `sudo systemctl status k3s` и `journalctl -u k3s -n 50` — первым делом. Поднять юнит, включить автозапуск `sudo systemctl enable k3s`, проверить `server:` в `~/.kube/config`. Если IP VM изменился — поправить адрес или пересоздать kubeconfig.

---

## 7. Контрольные вопросы

<details><summary>1. Чем kind отличается от k3s?</summary>

Kind запускает ноды как Docker-контейнеры с kubeadm — это upstream-кластер. K3s — один бинарник, заменяющий компоненты, с Traefik и storage из коробки.
</details>

<details><summary>2. Почему в kind `LoadBalancer` в `<pending>`?</summary>

Нет провайдера, который создаст балансировщик. Нужен MetalLB, ServiceLB (как в k3s) или NodePort.
</details>

<details><summary>3. Что делает `extraPortMappings`?</summary>

Пробрасывает порт VM в порт контейнера-ноды, чтобы Ingress на `:80` был доступен на `127.0.0.1:8080`.
</details>

<details><summary>4. Где k3s хранит состояние?</summary>

В `/var/lib/rancher/k3s`: база `server/db`, образы `agent/containerd`, тома `storage`. Kubeconfig — `/etc/rancher/k3s/k3s.yaml`.
</details>

<details><summary>5. Зачем копировать k3s.yaml в `~/.kube/config`?</summary>

Файл принадлежит root и лежит в системном каталоге. Копия с правами пользователя позволяет работать `kubectl` без sudo.
</details>

<details><summary>6. Как полностью удалить kind-кластер?</summary>

`kind delete cluster --name <имя>`: удаляются контейнеры, сеть и состояние. Контекст в kubeconfig остаётся, его убирают отдельно.
</details>

<details><summary>7. Почему в 8 ГБ не поднять три kind-ноды с приложением?</summary>

Три ноды — 4–4.5 ГБ плюс система, Ingress и база: VM уходит в своп.
</details>

<details><summary>8. Что ставит k3s вместе с Kubernetes?</summary>

Traefik (Ingress), ServiceLB (LoadBalancer), local-path-provisioner (PVC), metrics-server и CoreDNS. Отключается флагами `--disable`.
</details>

<details><summary>9. Где смотреть логи k3s?</summary>

`journalctl -u k3s` — запуск и ошибки сервера; `kubectl -n kube-system logs` — системные поды.
</details>

<details><summary>10. Почему kubectl внутри VM, а не на хосте?</summary>

Кластер живёт в VM со своей сетью. Хост видит только проброшенные порты; kubectl снаружи потребовал бы отдельного проброса API и правки сертификатов.
</details>

---

## 8. Критерий готовности

- [ ] Сравнил kind, k3s и minikube по памяти и возможностям.
- [ ] Поднял kind с `extraPortMappings` и открыл приложение на `127.0.0.1:8080`.
- [ ] Объяснил, почему в kind нет `LoadBalancer`.
- [ ] Снёс kind-кластер и проверил, что контейнеров не осталось.
- [ ] Поставил k3s одной командой и увидел системные поды.
- [ ] Настроил `KUBECONFIG` и работал без sudo.
- [ ] Открыл приложение через NodePort, объяснил разницу с LoadBalancer.
- [ ] Снёс k3s и проверил, что данные удалены.
- [ ] Воспроизвёл занятый порт и починил сменой `hostPort`.
- [ ] Воспроизвёл отказ kubectl после остановки k3s и объяснил причину.

**Дальше:** [М9. Проект: Helm-чарт `k8s-app`](project.md).
