# 9.11. Отладка: 12 сценариев
**8 часов · двенадцать поломок, которые встречаются на дежурстве каждую неделю**

---

## 1. Зачем это

До этого урока кластер был учебным: вы применяли манифесты и радовались `Running`. На дежурстве наоборот — приходит алерт, и за минуты надо понять, кто виноват: приложение, манифест, нода или сеть. Kubernetes не прячет причину, он пишет её **событиями**, но в трёх разных местах, и новичок смотрит не туда.

Отладка — не набор заклинаний, а алгоритм: состояние объекта, события, логи, проверка гипотезы командой. Сценариев конечное число: планировщик, kubelet, образ, приложение, сеть, хранилище, права.

Восемь часов здесь не из-за объёма материала: каждый сценарий надо сломать руками. Прочитанное выветривается за день, пережитое остаётся.

---

## 2. Теоретический базис

### Куда смотреть

| Инструмент | Что даёт |
|---|---|
| `kubectl get` | состояние и возраст пода |
| `kubectl describe` | `Events` — причина, а не статус |
| `kubectl logs` | stdout; `--previous` — прошлый запуск |
| `kubectl exec` | DNS, порты, файлы изнутри |
| `kubectl get events` | хронология namespace |
| `kubectl top` | потребление, нужен metrics-server |
| `kubectl port-forward` | туннель мимо Ingress |
| `kubectl debug` | эфемерный контейнер с инструментами |
| `crictl` | нода: контейнеры и логи без API |

Правило порядка: **статус → describe → logs → exec**. События — в конце вывода; если причина не ясна, вы читали не те события.

### Состояния и что они значат

| Состояние | Кто сообщает | Что произошло |
|---|---|---|
| `Pending` | scheduler | не привязан к ноде: ресурсы, taints, PVC |
| `ImagePullBackOff` | kubelet | образ не скачался |
| `CrashLoopBackOff` | kubelet | падает и перезапускается |
| `Running`, но `0/1` | readiness | жив, но трафика не дают |
| `OOMKilled` | ядро | превышен `limits.memory` |
| `Evicted` | kubelet | давление на ноду: диск, память |
| `Terminating` | API server | ждём finalizer или kubelet |

`CrashLoopBackOff` — не причина, а **режим ожидания перед следующим запуском**. Причина всегда в коде выхода и в логах предыдущего контейнера.

### Двенадцать сценариев

| Сценарий | Первая команда | Что ищем |
|---|---|---|
| Pending | `describe pod` | `FailedScheduling`, ресурсы, taints, PVC |
| CrashLoopBackOff | `logs --previous` | код выхода, паника |
| ImagePullBackOff | `describe pod` | `401`, `not found` |
| OOMKilled | `describe pod` | `Last State: OOMKilled` |
| Evicted | `describe node` | `DiskPressure`, `MemoryPressure` |
| Init:Error | `logs -c <init>` | упавший init-контейнер |
| Service без Endpoints | `get endpoints` | пустой список, порт, селектор |
| Ingress 502/504 | логи контроллера | порт, readiness, таймаут |
| Unauthorized | `auth can-i` | 401 — токен, 403 — RBAC |
| DNS в поде | `resolv.conf`, `nslookup` | `ndots`, CoreDNS, egress |
| Terminating залип | `get pod -o yaml` | `finalizers` |
| PVC Pending | `describe pvc` | StorageClass, режим доступа |

### crictl

`crictl` говорит с CRI-рантаймом напрямую, минуя API server: нужен, когда kubelet жив, а `kubectl` нет. Конфиг — `/etc/crictl.yaml` с `runtime-endpoint` на сокет containerd; в kind и k3s он уже на месте.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl -n demo get pods -o wide` | нода и IP: видно, планировался ли под |
| `kubectl -n demo describe pod <p>` | `Status`, `Conditions`, `Events` от scheduler и kubelet |
| `kubectl -n demo logs <p> --previous` | логи **прошлого** контейнера, если текущий перезапущен |
| `kubectl -n demo logs <p> -c <init> --previous` | логи конкретного контейнера, включая init |
| `kubectl -n demo get events --sort-by=.lastTimestamp` | хронология namespace: `FailedScheduling`, `Unhealthy` |
| `kubectl -n demo exec -it <p> -- sh` | оболочка внутри; в distroless её нет |
| `kubectl -n demo top pod <p> --containers` | потребление по контейнерам против `limits` |
| `kubectl -n demo port-forward svc/web 8080:80` | проверка сервиса без Ingress и DNS |
| `kubectl -n demo debug <p> -it --image=busybox:1.36 --target=web` | эфемерный контейнер рядом с подом |
| `kubectl debug node/<node> -it --image=busybox:1.36` | под на ноде с доступом к её `/host` |
| `kubectl -n demo get endpoints web` | реальные IP:порты; пусто — селектор или readiness |
| `kubectl -n demo describe ingress web` | `Backends` и события контроллера |
| `kubectl -n demo get pod <p> -o jsonpath='{.metadata.finalizers}'` | кто держит объект в `Terminating` |
| `sudo crictl ps -a`, `sudo crictl logs <id>` | контейнеры и логи на ноде без API |

---

## 4. Лабораторная работа

Шесть поломок из двенадцати, каждая на пять минут.

### Шаг 1. Pending из-за requests

```bash
kubectl create namespace demo
kubectl -n demo create deploy big --image=nginx:1.27-alpine
kubectl -n demo set resources deploy/big --requests=cpu=8,memory=16Gi
kubectl -n demo get pods
kubectl -n demo describe pod -l app=big | tail -15
```

**Проверка:** `Pending`, в событиях `0/1 nodes are available: Insufficient cpu`. Лечение — `set resources` до реальных значений; под встанет сам, без пересоздания.

### Шаг 2. CrashLoopBackOff и `--previous`

```bash
kubectl -n demo create deploy crash --image=busybox:1.36 \
  -- sh -c 'echo start; sleep 2; exit 3'
kubectl -n demo get pods -l app=crash
kubectl -n demo logs deploy/crash --previous
kubectl -n demo describe pod -l app=crash | grep -A3 "Last State"
```

**Проверка:** `CrashLoopBackOff`, в логах `start`, в `Last State` — `Exit Code: 3`. Это код приложения, а не платформы.

### Шаг 3. ImagePullBackOff

```bash
kubectl -n demo create deploy pull --image=nginx:9.99
kubectl -n demo describe pod -l app=pull | tail -6
kubectl -n demo set image deploy/pull pull=nginx:1.27-alpine
kubectl -n demo get pods -l app=pull
```

**Проверка:** `ErrImagePull` с `manifest unknown`, после смены тега — `Running`. Для приватного registry нужен `imagePullSecret`, а не пересоздание пода.

### Шаг 4. OOMKilled

```bash
kubectl -n demo create deploy oom --image=polinux/stress \
  -- stress --vm 1 --vm-bytes 200M --vm-hang 0
kubectl -n demo set resources deploy/oom --requests=memory=32Mi --limits=memory=64Mi
sleep 30; kubectl -n demo get pods -l app=oom
kubectl -n demo describe pod -l app=oom | grep -E "Reason|Exit Code"
```

**Проверка:** `OOMKilled`, `Exit Code: 137`. Логов нет — процесс убит, не успел ничего написать.

### Шаг 5. Service без Endpoints

```bash
kubectl -n demo create deploy web --image=nginx:1.27-alpine
kubectl -n demo expose deploy/web --port=80
kubectl -n demo patch svc web -p '{"spec":{"selector":{"app":"webapp"}}}'
kubectl -n demo get endpoints web
kubectl -n demo patch svc web -p '{"spec":{"selector":{"app":"web"}}}'
kubectl -n demo get endpoints web
```

**Проверка:** первый `get endpoints` — `<none>`, после правки — IP пода и `80`. Причина — селектор; неверный `targetPort` даёт другую картину: Endpoints есть, а соединение отклоняется.

### Шаг 6. Init:Error

```bash
cat > ~/init.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata: {name: initfail, namespace: demo}
spec:
  initContainers:
    - name: wait-db
      image: busybox:1.36
      command: ["sh", "-c", "until nslookup postgres; do echo waiting; sleep 3; done"]
  containers:
    - name: app
      image: nginx:1.27-alpine
EOF
kubectl apply -f ~/init.yaml
kubectl -n demo get pod initfail
kubectl -n demo logs initfail -c wait-db --tail=5
```

**Проверка:** `Init:0/1`, в логах `waiting` — init ждёт сервис, которого нет. Под не перезапускается, а стоит в init.

### Шаг 7. `kubectl debug` вместо `exec`

```bash
POD=$(kubectl -n demo get pod -l app=web -o jsonpath='{.items[0].metadata.name}')
kubectl -n demo debug $POD -it --image=busybox:1.36 --target=nginx -- sh
NODE=$(kubectl get nodes -o name | head -1 | cut -d/ -f2)
kubectl debug node/$NODE -it --image=busybox:1.36 -- chroot /host crictl ps | head
```

**Проверка:** эфемерный контейнер видит сеть пода; `crictl` на ноде показывает те же контейнеры.

### Шаг 8. Уборка

```bash
kubectl delete namespace demo --wait=false
```

---

## 5. Частые ошибки новичков

1. **`kubectl logs` без `--previous`.** Текущий контейнер ещё не упал, лог пуст; причина — в прошлом запуске.
2. **Смотреть только `get pods`.** Статус говорит «что», события — «почему».
3. **Считать `CrashLoopBackOff` причиной.** Это пауза; причину даёт код выхода.
4. **Путать `OOMKilled` и `Evicted`.** Первое — лимит контейнера, второе — давление на ноду.
5. **Лечить `ImagePullBackOff` удалением пода.** Новый под получит тот же тег.
6. **`exec` в distroless.** Оболочки нет; для этого есть `kubectl debug`.
7. **`kubectl top` без metrics-server.** Вернёт `Metrics API not available`.
8. **`--force --grace-period=0` для `Terminating`.** Объект останется в etcd, контейнер — сиротой.
9. **События только в своём namespace.** Проблемы ноды — в `default` и `kube-system`.
10. **`rollout restart` как лечение.** Скрывает симптом и стирает `--previous`.

---

## 6. Сломай и почини

### Поломка 1: Ingress отдаёт 502 после релиза

```bash
kubectl create namespace demo
kubectl -n demo create deploy web --image=nginx:1.27-alpine
kubectl -n demo expose deploy/web --port=80 --target-port=8080
kubectl -n demo create ingress web --class=traefik \
  --rule="app.local/*=web:80"   # в kind класс — nginx
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: app.local" http://127.0.0.1:8080/
kubectl -n demo get endpoints web
```

**Симптом:** `502`/`503`, под `Running 1/1`.

**Разбор:** Ingress ссылается на Service, Service — на `targetPort: 8080`, а nginx слушает 80. Endpoints пусты, потому что readiness на 8080 не проходит, либо порт есть, но соединение отклоняется. Контроллер получает `connection refused`.

**Лечение:** `get endpoints web` — первая команда. Пусто → смотреть `targetPort`, `containerPort` и readiness. Есть IP, но 502 → `port-forward` на Service и на под, сравнить. Проверять цепочку целиком: Ingress → Service → Endpoints → контейнер.

### Поломка 2: под навсегда в `Terminating`

```bash
kubectl create namespace demo
kubectl -n demo run stuck --image=nginx:1.27-alpine
kubectl -n demo patch pod stuck -p '{"metadata":{"finalizers":["example.com/hold"]}}'
kubectl -n demo delete pod stuck --wait=false
sleep 5; kubectl -n demo get pod stuck
```

**Симптом:** под висит в `Terminating` минутами; `kubectl delete` возвращается без ошибки, но объект не исчезает.

**Разбор:** у объекта есть `metadata.finalizers`, и API server не удалит запись, пока контроллер не уберёт свой финализатор. В жизни это `kubernetes.io/pvc-protection`, недоступная нода или сломанный оператор. `deletionTimestamp` уже стоит — под обречён.

**Лечение:** `kubectl get pod stuck -o jsonpath='{.metadata.finalizers}'` и понять, **чей** финализатор. Свой — снять патчем `--type=merge -p '{"metadata":{"finalizers":null}}'`. Чужой (PVC-protection) — сначала удалить PVC или восстановить ноду. `--force` — последним: он убирает объект из etcd, но оставляет контейнер на ноде.

---

## 7. Контрольные вопросы

<details><summary>1. С чего начинать разбор пода в Pending?</summary>

С `kubectl describe pod` и блока Events: `FailedScheduling` называет причину — ресурсы, taints, affinity или PVC.
</details>

<details><summary>2. Зачем `kubectl logs --previous`?</summary>

Это логи прошлого запуска. Текущий контейнер ещё не упал, его лог пуст, а причина — в предыдущем.
</details>

<details><summary>3. `CrashLoopBackOff` — это причина?</summary>

Нет, это пауза перед следующей попыткой. Причина — код выхода и сообщение в логах.
</details>

<details><summary>4. Как отличить `OOMKilled` от `Evicted`?</summary>

`OOMKilled` — превышен `limits.memory` контейнера, код 137, есть `Last State`. `Evicted` — kubeletу не хватило места на ноде.
</details>

<details><summary>5. Почему Service без Endpoints, хотя поды Running?</summary>

Несовпадение `selector`, неверный `targetPort` или под не проходит readiness и исключён из Endpoints.
</details>

<details><summary>6. Что проверять при ImagePullBackOff?</summary>

`Failed to pull image`: 404 — тег, 401/403 — нет `imagePullSecret`, `toomanyrequests` — лимит registry.
</details>

<details><summary>7. Зачем `kubectl debug`, если есть `exec`?</summary>

`exec` требует оболочки в образе; в distroless её нет. `debug` добавляет эфемерный контейнер рядом с подом.
</details>

<details><summary>8. О чём говорит 502 от Ingress-контроллера?</summary>

Контроллер не получил ответ: пустые Endpoints, неверный порт, упавший под. 504 — таймаут ожидания.
</details>

<details><summary>9. Почему под залипает в `Terminating`?</summary>

Не снят `finalizer`, недоступна нода или kubelet не может остановить контейнер.
</details>

<details><summary>10. Когда идти в `crictl`, а не в `kubectl`?</summary>

Когда API недоступен или надо увидеть контейнеры, которых в API уже нет.
</details>

---

## 8. Критерий готовности

- [ ] Назвал порядок разбора: статус → describe → logs → exec.
- [ ] Довёл под до Pending через requests и объяснил `FailedScheduling`.
- [ ] Воспроизвёл CrashLoopBackOff и прочитал причину через `--previous`.
- [ ] Починил ImagePullBackOff сменой тега, объяснил роль `imagePullSecret`.
- [ ] Воспроизвёл OOMKilled и отличил его от Evicted.
- [ ] Сломал Service через селектор и нашёл это по Endpoints.
- [ ] Воспроизвёл Init:Error и объяснил, почему под не рестартует.
- [ ] Зашёл в под через `kubectl debug`, посмотрел ноду через `crictl`.
- [ ] Разобрал 502 на Ingress по цепочке Ingress → Service → Endpoints.
- [ ] Снял финализатор и объяснил, когда этого делать нельзя.

**Дальше:** [9.12. Жизненный цикл кластера](12-cluster-lifecycle.md).
