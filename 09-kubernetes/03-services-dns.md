# 9.3. Service, Endpoints и CoreDNS

**6 часов · почему `curl` до пода работает, а до сервиса нет**

---

## 1. Зачем это

Поды рождаются и умирают, их IP меняются. Сервис решает две задачи: даёт постоянное имя и IP для группы подов и балансирует трафик между ними. Без него приложение не находит базу: DNS-имя `postgres` в `demo` — это и есть Service, а не хост.

Вторая половина урока — диагностика. «Сервис не работает» в 90% случаев означает одно из трёх: селектор не совпал с метками подов, порт в `targetPort` не тот, или под не `Ready` и потому исключён из Endpoints. Все три видны двумя командами, если понимать, как устроены Endpoints и EndpointSlice.

Спрашивают: «чем ClusterIP отличается от NodePort», «что такое headless Service», «как работает DNS внутри кластера», «что такое `ndots:5` и почему первый запрос к внешнему домену медленный».

---

## 2. Теоретический базис

### Типы Service

| Тип | Что даёт | Когда |
|---|---|---|
| **ClusterIP** | виртуальный IP внутри кластера, доступен только подам | обращение app → db, по умолчанию |
| **NodePort** | порт `30000–32767` на **каждой** ноде | отладка, когда нет балансировщика |
| **LoadBalancer** | внешний LB от облака/металл-LB | прод в облаке; в k3s — ServiceLB |
| **ExternalName** | CNAME на внешний DNS-имя, без прокси | обратиться к managed-БД по имени |

`ClusterIP` — не адрес процесса. Это виртуальный IP, которого нет ни на одной ноде: kube-proxy создаёт правила iptables/IPVS, которые подменяют адрес назначения на IP одного из подов. Поэтому `ping` до ClusterIP не работает — ICMP никто не обрабатывает, а TCP работает.

### Endpoints и EndpointSlice

Service не хранит список подов. Его вычисляет контроллер Endpoints: берёт `selector` сервиса, находит поды с этими метками, оставляет только `Ready` и пишет пары `IP:port`. EndpointSlice — то же самое, но порезанное на куски по 100 адресов (для масштаба).

Отсюда главный практический вывод: **под не `Ready` — его нет в Endpoints — трафик на него не идёт**. Это не баг, а механизм: именно так readiness probe выводит инстанс из балансировки. И именно поэтому «сервис без Endpoints» — самая частая причина 503 на Ingress.

```bash
kubectl -n demo get endpointslices -l kubernetes.io/service-name=web
kubectl -n demo get endpoints web
```

### Headless Service

`clusterIP: None` — сервис без виртуального IP. DNS-запрос возвращает **A-записи всех готовых подов** напрямую. Нужен там, где клиент должен знать конкретные экземпляры: StatefulSet, базы, кластеры с собственной репликацией. Ещё он даёт `db-0.db-headless` — DNS-имя на каждый под.

### CoreDNS

В кластере есть DNS-сервис `kube-dns` в `kube-system` (обычно это CoreDNS). В поде `/etc/resolv.conf` выглядит так:

```text
search demo.svc.cluster.local svc.cluster.local cluster.local
nameserver 10.43.0.10
options ndots:5
```

Порядок резолва `postgres`: `postgres.demo.svc.cluster.local`, `postgres.svc.cluster.local`, `postgres.cluster.local`, `postgres.` — по числу точек в имени и `ndots`.

`ndots:5` означает: если в имени **меньше пяти точек**, сначала пробуем дописать все `search`-домены. Для `postgres` это три лишних запроса, но они попадают в CoreDNS и мгновенны. Для `api.example.com` точек две — снова три лишних запроса, только теперь наружу, к внешнему DNS, и каждый может ждать таймаут. Отсюда классика: **первый запрос к внешнему API из пода медленный, второй быстрый** (кэш). Лечится либо `ndots:2` в `dnsConfig`, либо точкой на конце: `api.example.com.`.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl expose deploy/web --port=80 --target-port=80` | создаёт Service с селектором из Deployment |
| `spec.selector` | по каким меткам собираются поды в Endpoints |
| `spec.ports[].port` | порт **сервиса** (на него идут клиенты) |
| `spec.ports[].targetPort` | порт **контейнера**, куда проксируется трафик |
| `spec.clusterIP: None` | headless: DNS отдаёт IP подов, виртуального IP нет |
| `spec.type: NodePort` + `nodePort: 30080` | порт на каждой ноде, от 30000 до 32767 |
| `spec.externalName` | тип ExternalName: CNAME на внешний домен |
| `kubectl -n demo get endpoints web` | фактические пары IP:port — пусто значит нет готовых подов |
| `kubectl -n demo get endpointslices` | то же, но по кускам, с `ready`-флагами |
| `kubectl -n demo port-forward svc/web 8080:80` | туннель через API server, мимо Service |
| `kubectl -n demo run net --rm -it --image=busybox:1.36 -- sh` | отладочный под для `nslookup`/`wget` |
| `spec.template.spec.dnsConfig.options[].ndots` | меняет число точек перед поиском по search-доменам |

---

## 4. Лабораторная работа

### Шаг 1. ClusterIP и проверка изнутри

```bash
kubectl create namespace demo
kubectl -n demo create deploy web --image=nginx:1.27-alpine --replicas=2
kubectl -n demo expose deploy/web --port=80 --target-port=80
kubectl -n demo get svc,endpoints web
kubectl -n demo run net --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'wget -qO- --timeout=3 http://web | head -3'
```

**Проверка:** `endpoints` содержит два IP, `wget` вернул HTML nginx.

### Шаг 2. DNS-имя и поиск по namespace

```bash
kubectl -n demo run dns --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'nslookup web; nslookup web.demo; nslookup web.demo.svc.cluster.local; cat /etc/resolv.conf'
```

**Проверка:** все три имени резолвятся в один ClusterIP; в `resolv.conf` видны `search demo.svc.cluster.local` и `ndots:5`.

### Шаг 3. NodePort и port-forward

```bash
kubectl -n demo patch svc web -p '{"spec":{"type":"NodePort","ports":[{"port":80,"targetPort":80,"nodePort":30080}]}}'
kubectl -n demo get svc web
IP=$(hostname -I | awk '{print $1}')
curl -s -o /dev/null -w "nodeport=%{http_code}\n" http://$IP:30080
kubectl -n demo port-forward svc/web 8080:80 &
sleep 2; curl -s -o /dev/null -w "pf=%{http_code}\n" http://127.0.0.1:8080; kill %1
```

**Проверка:** оба кода `200`. `port-forward` идёт через API server, а не через kube-proxy.

### Шаг 4. Headless и адреса подов

```bash
cat > ~/headless.yaml <<'EOF'
apiVersion: v1
kind: Service
metadata:
  name: web-headless
  namespace: demo
spec:
  clusterIP: None
  selector:
    app: web
  ports:
    - port: 80
EOF
kubectl apply -f ~/headless.yaml
kubectl -n demo run dig --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'nslookup web-headless; nslookup web'
```

**Проверка:** `web-headless` вернул **два** IP подов, `web` — один ClusterIP.

### Шаг 5. Сервис без Endpoints — руками

```bash
kubectl -n demo patch svc web-headless -p '{"spec":{"selector":{"app":"wrong"}}}'
kubectl -n demo get endpoints web-headless
kubectl -n demo patch svc web-headless -p '{"spec":{"selector":{"app":"web"}}}'
kubectl -n demo get endpoints web-headless
```

**Проверка:** после первого патча `ENDPOINTS` = `<none>`, после второго — два адреса.

### Шаг 6. Уборка

```bash
kubectl delete namespace demo --wait=false
```

---

## 5. Частые ошибки новичков

1. **`targetPort` не совпадает с портом контейнера.** Трафик приходит на закрытый порт: соединение висит или `connection refused`, а Endpoints заполнены.
2. **`port` и `targetPort` путают местами.** Клиент идёт на `port`, приложение слушает `targetPort`; ошибка через один порт ломает всё.
3. **Селектор не совпадает с метками.** `Endpoints` пустые, все симптомы «сервис не работает».
4. **Поды не `Ready`.** Endpoints пустые, хотя метки верные: readiness probe не проходит.
5. **`NodePort` вне диапазона 30000–32767.** API вернёт ошибку валидации.
6. **`ping` до ClusterIP.** Не работает by design: ICMP не проксируется, проверять надо `curl`/`nc`.
7. **Ждать `LoadBalancer` в kind.** EXTERNAL-IP навсегда `<pending>`: балансировщика нет, нужен MetalLB/k3s ServiceLB.
8. **Headless для обычного сервиса.** Клиент получает несколько IP и сам решает, куда идти; балансировки нет.
9. **`ndots:5` и внешние домены.** Лишние запросы и таймауты; лечится `ndots:2` или точкой в конце имени.

---

## 6. Сломай и почини

### Поломка 1: Service не отвечает, Endpoints пустые

```bash
kubectl create namespace demo
kubectl -n demo create deploy api --image=nginx:1.27-alpine --replicas=2
kubectl -n demo expose deploy/api --port=80 --target-port=8080
kubectl -n demo get endpoints api
kubectl -n demo run net --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'wget -qO- --timeout=3 http://api; echo "rc=$?"'
```

**Симптом:** `wget` падает с `download timed out`, `Endpoints` показывает два IP.

**Разбор:** Endpoints **не** пустые — поды готовы, метки совпали. Проблема в `targetPort: 8080`: nginx слушает 80. kube-proxy честно шлёт пакеты на 8080 внутри пода, где никто не слушает, и соединение висит до таймаута.

**Лечение:** `kubectl -n demo patch svc api -p '{"spec":{"ports":[{"port":80,"targetPort":80}]}}'`. Диагностика по порядку: `get endpoints` (пусто → селектор/готовность), `get pods -o wide` (порт приложения), `kubectl exec` внутрь пода и `curl localhost:<port>`.

### Поломка 2: внешний домен резолвится 5 секунд

```bash
kubectl -n demo run dns --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'time nslookup api.github.com'
kubectl -n demo run dns2 --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'time nslookup api.github.com.'
```

**Симптом:** первый вариант 5+ секунд, второй — миллисекунды.

**Разбор:** `ndots:5` и два `search`-домена заставляют сначала попробовать `api.github.com.demo.svc.cluster.local`, потом `.svc.cluster.local`, потом `.cluster.local`. Эти запросы уходят в CoreDNS, а CoreDNS форвардит их наружу — и на каждый несуществующий домен ждёт ответа. Точка в конце сообщает резолверу, что имя абсолютное: поиск по `search` не выполняется.

**Лечение:** в поде — `dnsConfig: {options: [{name: ndots, value: "2"}]}`, в приложении — FQDN с точкой на конце. На уровне кластера `ndots` меняется в CoreDNS (`kubernetes` plugin), но это глобальное изменение: сначала проверьте, сколько запросов реально страдает.

---

## 7. Контрольные вопросы

<details><summary>1. Что такое ClusterIP физически?</summary>

Виртуальный IP, которого нет ни на одной ноде. kube-proxy создаёт правила iptables/IPVS, подменяющие адрес назначения на IP конкретного пода. Поэтому `ping` не работает, а TCP — работает.
</details>

<details><summary>2. Кто наполняет Endpoints?</summary>

Контроллер Endpoints в kube-controller-manager: берёт `selector` сервиса, находит поды, оставляет только `Ready` и пишет пары `IP:port` в EndpointSlice.
</details>

<details><summary>3. Под `Running`, но не `Ready`. Получит ли он трафик?</summary>

Нет. В Endpoints попадают только готовые поды, поэтому трафик на него не идёт. Это и есть механизм вывода инстанса из балансировки через readiness probe.
</details>

<details><summary>4. Чем `port` отличается от `targetPort`?</summary>

`port` — порт самого сервиса, на него идут клиенты. `targetPort` — порт контейнера, куда kube-proxy перенаправляет трафик. Путать их — самая частая ошибка в Service.
</details>

<details><summary>5. Зачем нужен headless Service?</summary>

Он не создаёт виртуальный IP: DNS возвращает A-записи всех готовых подов. Нужен, когда клиент должен адресовать конкретные экземпляры — StatefulSet, базы, собственные кластеры.
</details>

<details><summary>6. Какие DNS-имена пробует резолвер для `postgres` в namespace `demo`?</summary>

`postgres.demo.svc.cluster.local`, `postgres.svc.cluster.local`, `postgres.cluster.local`, затем `postgres.` — порядок задан `search` и `ndots` из `/etc/resolv.conf`.
</details>

<details><summary>7. Что делает `ndots:5`?</summary>

Если в имени меньше пяти точек, резолвер сначала пробует все `search`-домены и только потом считает имя абсолютным. Отсюда лишние запросы к внешним именам и таймауты.
</details>

<details><summary>8. Почему `curl` до ClusterIP работает, а `ping` — нет?</summary>

kube-proxy обрабатывает только TCP/UDP: правила DNAT есть для этих протоколов. ICMP не проксируется, поэтому пакет уходит в никуда.
</details>

<details><summary>9. Почему `LoadBalancer` в kind вечно в `<pending>`?</summary>

Нет облачного провайдера, который создаст балансировщик. Нужен MetalLB или ServiceLB из k3s; в локальном кластере проще NodePort или port-forward.
</details>

<details><summary>10. Как отличить «селектор не тот» от «поды не готовы»?</summary>

`kubectl get pods --show-labels` и сравнение с `spec.selector`; затем `kubectl get pod -o wide` и колонка `READY`. Первое даёт пустые Endpoints при готовых подах, второе — при непустых метках.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил, почему ClusterIP — виртуальный IP и почему `ping` не работает.
- [ ] Показал, кто и по какому признаку наполняет Endpoints.
- [ ] Довёл сервис до `200` из отладочного пода по короткому имени.
- [ ] Показал разницу `port` и `targetPort` на живой поломке.
- [ ] Сделал headless Service и увидел несколько A-записей.
- [ ] Объяснил, как `ndots` влияет на внешние запросы, и замерил разницу.
- [ ] Проверил доступ через NodePort и через `port-forward` и назвал разницу.
- [ ] Воспроизвёл пустые Endpoints двумя способами: метки и readiness.
- [ ] Записал в журнал порядок диагностики «сервис не отвечает».

**Дальше:** [9.4. Ingress и Gateway API](04-ingress-gateway.md).
