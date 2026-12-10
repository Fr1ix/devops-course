# 9.13. Сеть кластера: CNI и eBPF
**5 часов · как пакет находит под и почему kube-proxy можно выключить**

---

## 1. Зачем это

Сеть — самая непрозрачная часть Kubernetes. Под запустился, Service создан, а `curl` висит; или работает через `port-forward` и не работает через ClusterIP. Причина почти всегда в одном из двух слоёв: **CNI** раздаёт подам IP и прокладывает маршруты, **kube-proxy** превращает виртуальный ClusterIP в реальный IP пода.

Оба слоя меняются. В k3s стоит Flannel, в kind — kindnet, в Cilium kube-proxy вообще не нужен: его заменяют eBPF-программы в ядре. Инженер, который знает только «поставь Calico», не сможет объяснить, почему после установки Cilium сломался DNS или почему в кластере с 5 000 сервисов kube-proxy съел CPU.

Спрашивают: «что такое CNI», «как пакет от пода доходит до сервиса», «чем iptables отличается от IPVS и eBPF», «что показывает Hubble».

---

## 2. Теоретический базис

### Что такое CNI

CNI — спецификация, а не программа. Kubelet при создании пода вызывает бинарник из `/opt/cni/bin` с командой `ADD`, передавая ID контейнера, network namespace и имя интерфейса. Плагин создаёт veth-пару, выдаёт IP через IPAM, прописывает маршруты и возвращает JSON с результатом. При удалении пода — `DEL`, при проверке — `CHECK`.

| Часть | Где живёт | Что делает |
|---|---|---|
| плагин | `/opt/cni/bin` | `ADD`/`DEL`/`CHECK`: veth, IP, маршруты |
| конфиг | `/etc/cni/net.d/*.conflist` | какой плагин, какой пул, какие фичи |
| IPAM | `host-local`, `calico-ipam` | выдача адресов подам |
| маршруты | ядро, таблицы нод | как пакет попадает на другую ноду |

Пока CNI не установлен, kubelet не может создать sandbox пода: ноды висят `NotReady`, поды — в `ContainerCreating`.

### Кто что делает

| CNI | Транспорт | NetworkPolicy | Особенность |
|---|---|---|---|
| **Flannel** | VXLAN-оверлей | сам нет, нужен контроллер | простой, мало настроек, есть в k3s |
| **Calico** | BGP или IPIP | да, полноценно | маршрутизация без оверлея, популярен в проде |
| **Cilium** | eBPF, native routing или tunnel | да, плюс L7 и DNS-правила | заменяет kube-proxy, даёт Hubble |
| **kindnet** | простой bridge | нет | дефолт kind, только для лабораторий |

Flannel не реализует политики сам: в k3s рядом работает встроенный контроллер, а в kind с kindnet `NetworkPolicy` создаётся и ничего не блокирует.

### Путь pod → pod

Пакет выходит из namespace пода через veth, попадает на bridge `cni0`, дальше решает маршрут ноды. На одном узле — коммутация, между нодами — оверлей (VXLAN в UDP 8472) или обычный маршрут по BGP.

```mermaid
flowchart LR
  A[Pod A 10.244.1.5] -->|veth| B[bridge cni0]
  B --> C{та же нода?}
  C -->|да| D[Pod B 10.244.1.7]
  C -->|нет| E[VXLAN 8472]
  E --> F[нода 2]
  F --> G[bridge cni0]
  G --> H[Pod B 10.244.2.7]
```

### Путь pod → service

ClusterIP — виртуальный адрес без интерфейса. Пакет матчится в `KUBE-SERVICES`, затем `KUBE-SVC-<hash>` с вероятностью 1/N выбирает `KUBE-SEP-<hash>` и делает DNAT в IP:порт пода. Обратный трафик разворачивает conntrack.

```mermaid
flowchart LR
  P[Pod A] -->|dst 10.96.0.10:80| N[netfilter PREROUTING]
  N --> S[KUBE-SERVICES]
  S --> V[KUBE-SVC-x]
  V -->|DNAT 1 из N| E[KUBE-SEP-y]
  E --> R[Pod B 10.244.2.7:80]
  R -->|conntrack| P
```

### iptables, IPVS и eBPF

`iptables` линеен: правило на каждый сервис и endpoint, на тысячах сервисов — задержка и постоянная пересборка. `IPVS` держит их в хеш-таблицах: поиск O(1), балансировка (`rr`, `lc`, `sh`), но нужен модуль ядра и `ipset`.

Cilium идёт глубже: eBPF на сокетах и `tc`-хуках решает DNAT при `connect()`. Отсюда замена kube-proxy, идентичность вместо IP в политиках и Hubble с метками пода.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `ls /etc/cni/net.d/` | какой CNI-конфиг активен на ноде |
| `kubectl -n kube-system get pods` | `cilium`, `calico-node`, `kube-proxy`, `coredns` |
| `kubectl -n kube-system get ds` | DaemonSet-агенты CNI, по поду на ноду |
| `kubectl -n kube-system get cm kube-proxy -o yaml` | `mode: iptables` или `ipvs` |
| `iptables -t nat -L KUBE-SERVICES -n` | цепочки сервисов и счётчики пакетов |
| `iptables -t nat -L KUBE-SVC-<hash> -n` | выбор endpoint и DNAT |
| `conntrack -L \| grep <ip>` | записи conntrack для обратного трафика |
| `ipvsadm -Ln` | таблица IPVS: сервис и real servers |
| `kubectl -n demo get endpoints <svc>` | реальные IP:порты за ClusterIP |
| `cilium status` | состояние агента, режим kube-proxy, туннель |
| `cilium hubble enable` | включает Hubble и relay |
| `hubble observe -n demo` | поток событий: src, dst, verdict |
| `kubectl -n kube-system logs ds/cilium` | ошибки eBPF и политик |

---

## 4. Лабораторная работа

### Шаг 1. Кто в кластере за сеть

```bash
kubectl -n kube-system get pods -o wide
kubectl -n kube-system get ds
sudo ls /var/lib/rancher/k3s/agent/etc/cni/net.d/ 2>/dev/null
```

**Проверка:** в k3s — конфиг `10-flannel.conflist` и поды `kube-flannel`, в kind — `10-kindnet.conflist` и `kindnet`. `kube-proxy` есть в обоих, пока не заменён.

### Шаг 2. Режим kube-proxy

```bash
kubectl -n kube-system get cm kube-proxy -o yaml | grep -E "mode|scheduler"
kubectl -n kube-system logs ds/kube-proxy --tail=5
```

**Проверка:** `mode: ""` означает iptables по умолчанию, `mode: ipvs` — IPVS. В логах видна строка `Using iptables Proxier` или `Using ipvs Proxier`.

### Шаг 3. Цепочки iptables

```bash
kubectl create deployment web --image=nginx:1.27-alpine --replicas=2
kubectl expose deployment web --port=80
kubectl get svc web
sudo iptables -t nat -L KUBE-SERVICES -n | grep -A1 web
sudo iptables -t nat -L KUBE-SVC-$(sudo iptables -t nat -L KUBE-SERVICES -n \
  | grep web | awk '{print $1}' | head -1) -n 2>/dev/null | head
```

**Проверка:** видны ClusterIP, цепочка `KUBE-SVC-...` и два `KUBE-SEP-...` с вероятностью `0.5`. В kind команды выполняются через `docker exec kind-control-plane`.

### Шаг 4. Пакет до сервиса и обратно

```bash
kubectl run client --image=busybox:1.36 --restart=Never -- sleep 3600
kubectl exec client -- wget -qO- --timeout=3 http://web | head -2
kubectl get endpoints web
sudo conntrack -L 2>/dev/null | grep -E "10.96|10.244" | head -5
```

**Проверка:** ответ `200`, в Endpoints два IP, в conntrack — пара записей `ESTABLISHED` с подменённым адресом. Это и есть DNAT в действии.

### Шаг 5. Кластер без CNI

```bash
cat > ~/kind-nocni.yaml <<'EOF'
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
networking:
  disableDefaultCNI: true
  kubeProxyMode: "none"
nodes:
  - role: control-plane
  - role: worker
EOF
kind create cluster --name ebpf --config ~/kind-nocni.yaml
kubectl get nodes
kubectl run test --image=nginx:1.27-alpine
kubectl get pod test
```

**Проверка:** ноды `NotReady`, под висит в `ContainerCreating`, в `describe` — `network plugin is not ready`.

### Шаг 6. Cilium вместо kube-proxy

```bash
cilium install --version 1.16.3 --set kubeProxyReplacement=true
cilium status --wait
kubectl get nodes
kubectl -n kube-system get ds
```

**Проверка:** ноды `Ready`, `cilium status` показывает `KubeProxyReplacement: True`, поды `cilium` и `cilium-operator` в `Running`. Отдельного `kube-proxy` нет.

### Шаг 7. Hubble

```bash
cilium hubble enable
cilium status --wait
hubble observe -n default --last 20
kubectl exec test -- wget -qO- --timeout=3 http://web >/dev/null; echo "rc=$?"
hubble observe -n default --last 20
```

**Проверка:** в потоке видно `default/test -> default/web:80` с вердиктом `FORWARDED`.

---

## 5. Частые ошибки новичков

1. **Ждать NetworkPolicy от Flannel или kindnet.** Объект создаётся, трафик идёт; нужен CNI с поддержкой политик.
2. **Ставить второй CNI поверх первого.** Два агента борются за маршруты и IP-пул, поды получают адреса из разных сетей.
3. **Cilium и kube-proxy одновременно.** Двойной DNAT и хаос; при `kubeProxyReplacement=true` kube-proxy должен быть выключен.
4. **Пересечение pod CIDR с сетью офиса или VM.** Пакет уходит не туда; проверяется `kubectl get pods -o wide` и `ip route`.
5. **Менять MTU «на глаз».** Маленькие запросы работают, TLS-хендшейк и большие ответы висят.
6. **Пинговать ClusterIP.** Виртуальный адрес не отвечает на ICMP; проверять надо `curl` или `nc`.
7. **Смотреть только `get svc`.** Без Endpoints сервис бесполезен: проверяйте `get endpoints`.
8. **Забыть `--enable-hubble`.** `hubble observe` ругается на отсутствующий relay.
9. **Искать причину в приложении, когда нода `NotReady`.** Сначала CNI и kubelet, потом код.

---

## 6. Сломай и почини

### Поломка 1: Service перестал отвечать, прямой IP пода работает

```bash
kubectl -n kube-system scale ds kube-proxy --replicas=0
kubectl create deployment breakweb --image=nginx:1.27-alpine
kubectl expose deployment breakweb --name=web2 --port=80
kubectl run client2 --image=busybox:1.36 --restart=Never -- sleep 3600
kubectl exec client2 -- wget -qO- --timeout=3 http://web2; echo "rc=$?"
kubectl get pod -o wide -l app=breakweb
```

**Симптом:** запрос к `http://web2` висит и падает по таймауту, а `wget http://<IP-пода>:80` отвечает `200`. `get endpoints` показывает адреса.

**Разбор:** ClusterIP существует только как набор iptables-правил, которые пишет kube-proxy. Пока он работал, правила были; после масштабирования в ноль новые правила для пересозданного сервиса писать некому. Пакет на `10.96.0.10` уходит в никуда. Прямой IP пода работает: маршрутизацией занимается CNI.

**Лечение:** вернуть `kubectl -n kube-system scale ds kube-proxy --replicas=1` и подождать 10–20 секунд, пока правила пересоберутся. Проверка: `iptables -t nat -L KUBE-SERVICES -n | grep web` и успешный `wget` из пода. Если kube-proxy заменён на Cilium, проверяют `cilium status` и агент, а не DaemonSet.

### Поломка 2: кластер поднялся, но поды не стартуют

```bash
kind create cluster --name broken --config ~/kind-nocni.yaml
kubectl wait --for=condition=Ready node --all --timeout=30s; echo "rc=$?"
kubectl run stuck --image=nginx:1.27-alpine
kubectl describe pod stuck | tail -8
```

**Симптом:** `kubectl get nodes` — `NotReady`, под в `ContainerCreating`, событие `network plugin is not ready: cni config uninitialized`.

**Разбор:** в конфиге kind отключён дефолтный CNI (`disableDefaultCNI: true`), а новый не установлен. Kubelet не может создать network namespace пода и не помечает ноду готовой. Это не поломка Kubernetes, а незакрытый шаг установки: CNI — обязательный компонент.

**Лечение:** поставить CNI (`cilium install` или `kubectl apply -f` для Calico/Flannel), дождаться `cilium status --wait` и `Ready` у нод. Проверка: `kubectl get pods -A` — все системные поды `Running`. Если CNI не нужен, кластер пересоздают без `disableDefaultCNI`.

---

## 7. Контрольные вопросы

<details><summary>1. Что такое CNI?</summary>

Спецификация плагина сети: kubelet вызывает бинарник с `ADD`/`DEL`/`CHECK`, а тот создаёт интерфейсы, выдаёт IP и маршруты.
</details>

<details><summary>2. Что делает kube-proxy?</summary>

Превращает ClusterIP в реальный адрес пода через iptables, IPVS или передаёт это eBPF. Сам трафик не проксирует, только настраивает правила.
</details>

<details><summary>3. Как пакет попадает на ClusterIP?</summary>

Через `KUBE-SERVICES` → `KUBE-SVC-<hash>` → `KUBE-SEP-<hash>`, где делается DNAT в IP:порт пода. Обратно — по записи conntrack.
</details>

<details><summary>4. Чем IPVS лучше iptables?</summary>

Хеш-таблицы вместо линейного поиска: O(1) на тысячи сервисов. Цена — модуль ядра и `ipset`.
</details>

<details><summary>5. Почему Cilium не нужен kube-proxy?</summary>

eBPF-программа принимает решение о DNAT на `connect()`, до выхода пакета. Это заменяет цепочки iptables целиком.
</details>

<details><summary>6. Что такое VXLAN и зачем он?</summary>

Оверлей: пакет пода инкапсулируется в UDP и распаковывается на другой ноде. Нужен, когда сеть не умеет маршрутизировать pod CIDR.
</details>

<details><summary>7. Почему ClusterIP не пингуется?</summary>

Это виртуальный адрес без интерфейса: правила реагируют на TCP/UDP, ICMP не обрабатывается. Проверять надо `curl` или `nc`.
</details>

<details><summary>8. Что показывает Hubble?</summary>

Потоки между подами с метками и вердиктом политики. Наблюдаемость без tcpdump.
</details>

<details><summary>9. Почему под висит в ContainerCreating при живых нодах?</summary>

CNI не смог выдать IP: агент не запущен, конфиг битый или пул исчерпан. Смотреть `describe pod` и логи CNI.
</details>

<details><summary>10. Когда NetworkPolicy не работает?</summary>

Когда CNI её не реализует: kindnet и чистый Flannel игнорируют объект, трафик идёт. Проверяется реальным запросом, а не `get netpol`.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил контракт CNI: бинарник, конфиг, `ADD`/`DEL`.
- [ ] Определил CNI и его агенты в своём кластере.
- [ ] Показал режим kube-proxy и цепочки `KUBE-SERVICES`.
- [ ] Проследил пакет от пода до ClusterIP и обратно по conntrack.
- [ ] Воспроизвёл кластер без CNI и объяснил `NotReady`.
- [ ] Поставил Cilium с `kubeProxyReplacement=true`.
- [ ] Включил Hubble и увидел поток между подами.
- [ ] Воспроизвёл отказ Service при выключенном kube-proxy.
- [ ] Объяснил разницу iptables, IPVS и eBPF.

**Дальше:** [9.14. Локальный кластер: kind и k3s в VM](14-local-cluster-kind-k3s.md).
