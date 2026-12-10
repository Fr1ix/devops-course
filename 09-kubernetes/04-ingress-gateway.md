# 9.4. Ingress и Gateway API

**5 часов · один вход в кластер: маршруты по хостам, путям и TLS**

---

## 1. Зачем это

NodePort даёт порт на каждой ноде и номер вида 30080. Для десяти сервисов это не работает: клиенты не должны знать номера портов, а сертификат не выпишешь на «IP:30080». Нужен один вход на 80/443, который по `Host` и пути решает, в какой Service отправить запрос. Это Ingress.

Вторая причина — TLS в одном месте. Сертификат живёт в Secret, контроллер его подхватывает, редирект на HTTPS включается аннотацией. Приложение продолжает слушать обычный HTTP.

Спрашивают: «чем Ingress отличается от Service», «почему Ingress без контроллера не работает», «как отличить 404 от 503 на ingress», «зачем придумали Gateway API».

---

## 2. Теоретический базис

### Ingress — это описание, а не реализация

Объект `Ingress` — только набор правил, трафик он не обрабатывает. Работает связка: **Ingress-контроллер** (Deployment или DaemonSet) читает объекты через API и превращает их в конфиг nginx/Traefik/Envoy. Отсюда диагностика: `ADDRESS` заполнен, а `curl` даёт `404` — контроллер жив, но правила не нашёл; `curl` не соединяется вовсе — контроллера нет или он не слушает порт.

`ingressClassName` указывает, какой контроллер обязан взять объект. Если контроллер в кластере один и помечен default, поле можно опустить — но лучше писать всегда, иначе второй контроллер начнёт драку за ваши правила.

### Маршрутизация

Правило состоит из `host` и списка `http.paths`, каждый с `path`, `pathType` и `backend` (имя сервиса и порт). Порядок правил не гарантирован: контроллер сам сортирует пути по длине, поэтому нельзя рассчитывать, что `/` перехватит запрос раньше `/api`.

`pathType` — не формальность. `Exact` совпадает только целиком, `Prefix` — по сегментам пути (`/api` покрывает `/api` и `/api/v1`, но не `/apix`), `ImplementationSpecific` оставляет решение контроллеру. Ошибка в `pathType` даёт ровно тот же симптом, что и неверный `host`: 404 от default backend.

### TLS на Ingress

Блок `spec.tls` ссылается на Secret типа `kubernetes.io/tls` с ключами `tls.crt` и `tls.key`, **в том же namespace, что и Ingress**. Контроллер подставляет его в конфиг и перечитывает при изменении; редирект HTTP → HTTPS включается аннотацией `nginx.ingress.kubernetes.io/ssl-redirect`. Для локальной лабы сертификат самоподписанный, для прода — cert-manager.

### Gateway API

Ingress не описывает таймауты, ретраи, веса канареек и mTLS — всё это уходит в аннотации, а они у каждого контроллера свои. Gateway API делит задачу на три объекта с разными владельцами: **GatewayClass** (какой контроллер реализует шлюз — аналог `ingressClassName`), **Gateway** (слушатели: порт, протокол, TLS, hostname) и **HTTPRoute** (правила: `hostnames`, `matches`, `backendRefs`, веса).

Выигрыш: команда добавляет маршрут, не трогая слушатели и сертификаты, и это проверяется RBAC. Цена — нужен отдельный контроллер (Envoy Gateway, Cilium, nginx-gateway-fabric), часть возможностей различается по реализациям.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl get ingressclass` | какие контроллеры зарегистрированы и какой из них default |
| `kubectl -n demo get ingress` | список правил; `ADDRESS` пуст — контроллер не подхватил |
| `kubectl -n demo describe ingress app` | правила и события контроллера |
| `spec.ingressClassName` | какой контроллер обязан взять этот Ingress |
| `spec.rules[].host` | `Host`-заголовок, по которому выбирается правило |
| `spec.rules[].http.paths[].pathType` | `Prefix`, `Exact` или `ImplementationSpecific` |
| `spec.tls[].secretName` | Secret с `tls.crt`/`tls.key` в том же namespace |
| `nginx.ingress.kubernetes.io/ssl-redirect` | редирект 80 → 443 для хоста |
| `kubectl -n ingress-nginx logs deploy/ingress-nginx-controller` | настоящая причина 404/503/502 |
| `kubectl get gatewayclass,gateway,httproute -A` | объекты Gateway API, если контроллер установлен |

---

## 4. Лабораторная работа

### Шаг 1. Установка ingress-nginx

Для kind — сначала кластер с пробросом портов (см. 9.14), затем:

```bash
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
helm install ingress-nginx ingress-nginx/ingress-nginx \
  -n ingress-nginx --create-namespace \
  --set controller.kind=DaemonSet \
  --set controller.hostPort.enabled=true \
  --set controller.nodeSelector."ingress-ready"=true
kubectl -n ingress-nginx get pods
kubectl get ingressclass
```

**Проверка:** под контроллера `Running`, `ingressclass` с именем `nginx` помечен `(default)`.

> В k3s уже стоит Traefik на портах 80/443. Если хотите ingress-nginx, сначала отключите его: добавьте `disable: traefik` в `/etc/rancher/k3s/config.yaml`, `sudo systemctl restart k3s`. Либо оставьте Traefik и используйте `ingressClassName: traefik` — правила те же.

### Шаг 2. Два приложения

```bash
kubectl create namespace demo
kubectl -n demo create deploy web --image=nginx:1.27-alpine --replicas=2
kubectl -n demo expose deploy/web --port=80 --target-port=80
kubectl -n demo create deploy api --image=hashicorp/http-echo:1.0 --replicas=1 \
  -- /http-echo -listen=:8000 -text="api ok"
kubectl -n demo expose deploy/api --port=8000 --target-port=8000
kubectl -n demo get svc,endpoints
```

**Проверка:** у обоих сервисов непустые `ENDPOINTS`.

### Шаг 3. Ingress с маршрутами по путям

```bash
cat > ~/ing.yaml <<'EOF'
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: app
  namespace: demo
spec:
  ingressClassName: nginx
  rules:
    - host: app.local
      http:
        paths:
          - path: /api
            pathType: Prefix
            backend:
              service:
                name: api
                port:
                  number: 8000
          - path: /
            pathType: Prefix
            backend:
              service:
                name: web
                port:
                  number: 80
EOF
kubectl apply -f ~/ing.yaml
kubectl -n demo get ingress app
curl -s -H 'Host: app.local' http://127.0.0.1:8080/api
curl -s -o /dev/null -w "root=%{http_code}\n" -H 'Host: app.local' http://127.0.0.1:8080/
```

**Проверка:** `/api` вернул `api ok`, `/` — `200` от nginx. Порт 8080 — проброс из М0, внутри VM контроллер слушает 80.

### Шаг 4. TLS

```bash
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout ~/tls.key -out ~/tls.crt -subj "/CN=app.local" \
  -addext "subjectAltName=DNS:app.local"
kubectl -n demo create secret tls app-tls --cert=~/tls.crt --key=~/tls.key
kubectl -n demo patch ingress app --type=merge -p \
  '{"spec":{"tls":[{"hosts":["app.local"],"secretName":"app-tls"}]}}'
kubectl -n demo describe ingress app | grep -A2 TLS
curl -sk -o /dev/null -w "https=%{http_code}\n" \
  --resolve app.local:8443:127.0.0.1 https://app.local:8443/api
```

**Проверка:** `https=200`; `curl` без `-k` падает на самоподписанном сертификате — это ожидаемо.

### Шаг 5. Второй хост и неизвестный хост

```bash
kubectl -n demo create ingress second --class=nginx \
  --rule="second.local/*=web:80" --dry-run=client -o yaml | kubectl apply -f -
curl -s -o /dev/null -w "second=%{http_code}\n" -H 'Host: second.local' http://127.0.0.1:8080/
curl -s -o /dev/null -w "unknown=%{http_code}\n" -H 'Host: nope.local' http://127.0.0.1:8080/
```

**Проверка:** `second=200`, `unknown=404` — сработал default backend контроллера.

### Шаг 6. Уборка

```bash
kubectl delete namespace demo --wait=false
```

---

## 5. Частые ошибки новичков

1. **Создать Ingress без контроллера.** Объект есть, `ADDRESS` пуст, трафика нет: Ingress сам ничего не делает.
2. **`ingressClassName` не совпадает с классом контроллера.** В k3s стоит Traefik, а в манифесте `nginx` — правила никто не возьмёт.
3. **Забыть `host` и ждать маршрут по IP.** Правило с `host` не сработает для запроса без `Host`-заголовка.
4. **`pathType: Exact` для `/api`.** `/api/v1` даст 404, хотя кажется, что префикс.
5. **Secret TLS в другом namespace.** Контроллер читает только свой namespace: `describe ingress` покажет ошибку.
6. **Secret не типа `kubernetes.io/tls`.** Создан через `kubectl create secret generic` — ключей нет.
7. **`backend.service.port` числом, а сервис с именованным портом.** Работает, только если имя и номер согласованы; лучше указывать то, что реально в Service.
8. **Ingress указывает на сервис без Endpoints.** Ответ `503` от контроллера, а не от приложения.
9. **`proxy-body-size` по умолчанию 1 МБ.** Загрузка файла даёт `413` — лечится аннотацией.

---

## 6. Сломай и почини

### Поломка 1: 404 от default backend

```bash
kubectl -n demo patch ingress app --type=json \
  -p '[{"op":"replace","path":"/spec/rules/0/host","value":"other.local"}]'
curl -s -o /dev/null -w "%{http_code}\n" -H 'Host: app.local' http://127.0.0.1:8080/api
kubectl -n ingress-nginx logs deploy/ingress-nginx-controller --tail=5
```

**Симптом:** `404`, хотя приложение живо и Service отвечает изнутри пода.

**Разбор:** `404` здесь отдаёт **сам контроллер**, а не приложение: в его конфиге нет правила для `Host: app.local`. Ошибка в `host` и ошибка в `pathType` дают одинаковый код, поэтому первым делом сверяем `describe ingress` с реальным запросом.

**Лечение:** вернуть правильный `host` (`kubectl apply -f ~/ing.yaml`), проверить `curl -H 'Host: ...'` и, если нужно, добавить правило без `host` для отладки по IP.

### Поломка 2: 503 на все пути

```bash
kubectl -n demo scale deploy/api --replicas=0
kubectl -n demo get endpoints api
curl -s -o /dev/null -w "%{http_code}\n" -H 'Host: app.local' http://127.0.0.1:8080/api
kubectl -n ingress-nginx logs deploy/ingress-nginx-controller --tail=5
```

**Симптом:** `/api` отвечает `503 Service Temporarily Unavailable`, `/` продолжает работать.

**Разбор:** контроллер нашёл правило и попытался проксировать, но у сервиса нет готовых адресов: `Endpoints` пуст. Nginx в этом случае возвращает 503, а не 502, потому что соединение не устанавливалось вовсе. 502 был бы, если бы под был в Endpoints, но отказал в соединении.

**Лечение:** вернуть реплики (`scale --replicas=1`), проверить `get endpoints` и readiness. Порядок диагностики на ingress: код → `describe ingress` (правило есть?) → `get endpoints` (есть адреса?) → логи приложения.

---

## 7. Контрольные вопросы

<details><summary>1. Чем Ingress отличается от Service?</summary>

Service даёт стабильный IP и балансировку на L4 внутри кластера. Ingress — правила L7: маршрутизация по хосту и пути, TLS-терминация. Service — это бэкенд, Ingress — вход.
</details>

<details><summary>2. Почему Ingress без контроллера не работает?</summary>

Ingress — только описание. Контроллер читает объекты и превращает их в конфиг nginx/Envoy/Traefik. Нет контроллера — нет ни процесса, слушающего порт, ни правил.
</details>

<details><summary>3. Кто отдаёт 404 при неверном `host`?</summary>

Сам контроллер (его default backend). Приложение этого запроса не видит. В логах контроллера видно, какой `Host` пришёл и какие правила были загружены.
</details>

<details><summary>4. Чем 502 отличается от 503 на ingress?</summary>

503 — у сервиса нет готовых Endpoints (соединение не устанавливалось). 502 — адрес есть, но под отказал в соединении или ответил некорректно.
</details>

<details><summary>5. Зачем `pathType`?</summary>

Он определяет семантику совпадения: `Exact` — только целый путь, `Prefix` — по сегментам, `ImplementationSpecific` — на усмотрение контроллера. Ошибка в нём даёт 404.
</details>

<details><summary>6. Где должен лежать TLS Secret?</summary>

В том же namespace, что и Ingress. Контроллер не читает секреты из других namespace, даже если у него есть права.
</details>

<details><summary>7. Какие ключи обязательны в TLS Secret?</summary>

`tls.crt` (сертификат, при необходимости с цепочкой) и `tls.key` (приватный ключ). Тип — `kubernetes.io/tls`; при создании через `kubectl create secret tls` тип ставится сам.
</details>

<details><summary>8. Зачем придумали Gateway API?</summary>

Ingress не описывает таймауты, ретраи, веса канареек и mTLS — это уходит в аннотации, разные у каждого контроллера. Gateway API делит конфигурацию на роли (GatewayClass, Gateway, HTTPRoute) и делает возможности стандартными.
</details>

<details><summary>9. Что такое `Gateway` и чем он отличается от `HTTPRoute`?</summary>

`Gateway` описывает слушателей: порт, протокол, TLS, hostname — им владеет платформа. `HTTPRoute` описывает правила и бэкенды — им владеет команда приложения.
</details>

<details><summary>10. Почему `curl` с `-k` работает, а без него нет?</summary>

Сертификат самоподписанный, его нет в доверенных корневых. `-k` отключает проверку. Для локальной лабы это нормально; для прода — сертификат от CA и `curl` без флагов.
</details>

---

## 8. Критерий готовности

- [ ] Установил Ingress-контроллер и показал `ingressclass` с флагом default.
- [ ] Объяснил, почему Ingress-объект без контроллера бесполезен.
- [ ] Настроил маршруты по путям к двум разным сервисам.
- [ ] Добавил второй хост и увидел 404 для неизвестного.
- [ ] Сделал TLS с самоподписанным сертификатом и проверил `curl -k`.
- [ ] Воспроизвёл 404 и 503 и различил их по `describe` и логам контроллера.
- [ ] Объяснил разницу 502 и 503.
- [ ] Рассказал, зачем Gateway API и из каких объектов он состоит.

**Дальше:** [9.5. ConfigMap и Secret](05-config-secrets.md).
