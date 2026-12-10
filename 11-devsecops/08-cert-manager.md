# 11.8. cert-manager и TLS в Kubernetes

**5 часов · сертификат продлевается сам, а алерт приходит за 21 день до истечения**

---

## 1. Зачем это

Истёкший сертификат — частый «внезапный» инцидент: сайт открывается, браузер пишет «не защищено», люди уходят. Причина одна — продление было ручным.

Здесь вы поднимаете cert-manager в локальном кластере, выпускаете сертификат от собственного CA, проверяете TLS через ingress и настраиваете алерты на 21 и 7 дней. Let's Encrypt разбирается на уровне механизма (HTTP-01/DNS-01), а лаба идёт на локальном CA — потому что ACME требует публичного домена, которого у VM нет.

---

## 2. Теоретический базис

### Устройство

cert-manager — набор контроллеров (`controller`, `webhook`, `cainjector`) и CRD: `Issuer`/`ClusterIssuer` (кто выпускает: ACME, CA, SelfSigned), `Certificate` (домены, `secretName`, `duration`, `renewBefore`), служебные `CertificateRequest`/`Order`/`Challenge` и результат — `Secret` типа `kubernetes.io/tls` с `tls.crt`, `tls.key`, `ca.crt`.

`Certificate` создаёт `CertificateRequest`, тот порождает `Order`, а `Order` — `Challenge` для ACME. Диагностика идёт по этой цепочке: если `Certificate` не `Ready`, смотрите `describe` на `Order` и `Challenge`, а не на ingress.

### ACME: HTTP-01 и DNS-01

ACME доказывает, что домен ваш. **HTTP-01** — CA запрашивает `http://домен/.well-known/acme-challenge/<token>`, нужен публичный 80 и не работает для wildcard. **DNS-01** — TXT-запись `_acme-challenge.домен`, работает для wildcard и при закрытом 80, требует API DNS-провайдера. **TLS-ALPN-01** — проверка по TLS на 443.

Для `app.local` или приватного IP Let's Encrypt сертификат не выпустит: домен не ваш и не резолвится наружу. Поэтому в лабе локальный CA, а механизм тот же: `Certificate → Secret → ingress`.

### Локальный CA вместо Let's Encrypt

Схема: `SelfSigned` issuer подписывает CA-сертификат → из него создаётся `ClusterIssuer` типа `CA` с секретом `ca` → этот issuer выпускает сертификаты приложениям. Клиенты должны доверять CA: `ca.crt` из секрета кладётся в `curl --cacert` или в trust store. Цепочка доверия та же, что у публичного CA, только корень ваш.

### Продление и мониторинг

cert-manager продлевает сертификат, когда прошло около 2/3 срока (или за `renewBefore` до конца). Продление меняет `Secret`; поды, монтирующие его файлом, и ingress-контроллер подхватят новое значение сами. Если продление не удалось, старый сертификат работает до истечения — и это самый опасный режим: «работает, пока не перестанет».

Метрика: `certmanager_certificate_expiration_timestamp_seconds` минус `time()` — секунды до истечения. Алерты — за 21 день (warning) и за 7 (critical), плюс отдельный на `Certificate` в состоянии `False` дольше часа.

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `helm install cert-manager jetstack/cert-manager -n cert-manager --set crds.enabled=true` | ставит контроллеры и CRD |
| `kubectl get certificate,clusterissuer -A` | состояние заявок и издателей |
| `kubectl describe certificate app-tls -n secure` | события и причина `NotReady` |
| `kubectl get order,challenge -A` | цепочка ACME при выпуске |
| `openssl x509 -in cert.pem -noout -subject -issuer -dates -ext subjectAltName` | поля сертификата |
| `curl --cacert ca.crt https://app.secure.local:30443` | проверка с доверием к своему CA |
| `kubectl get certificate app-tls -o jsonpath='{.status.renewalTime}'` | когда планируется продление |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/m11/08-certs && cd ~/lab/m11/08-certs
kubectl create namespace secure --dry-run=client -o yaml | kubectl apply -f -
```

### Шаг 1. Установка cert-manager

```bash
helm repo add jetstack https://charts.jetstack.io
helm install cert-manager jetstack/cert-manager -n cert-manager --create-namespace \
  --version v1.15.3 --set crds.enabled=true \
  --set webhook.replicaCount=1 --set cainjector.replicaCount=1
kubectl -n cert-manager rollout status deploy/cert-manager-webhook
kubectl get crd | grep -c cert-manager.io
```

**Проверка:** три deployment в `Running`, CRD на месте. В VM на 8 ГБ ставьте по одной реплике — иначе поды будут `Pending`.

### Шаг 2. Локальный CA и ClusterIssuer

```yaml
# ca.yaml
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata: {name: selfsigned}
spec: {selfSigned: {}}
---
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: {name: secure-ca, namespace: cert-manager}
spec:
  isCA: true
  commonName: secure-local-ca
  secretName: secure-ca
  issuerRef: {name: selfsigned, kind: ClusterIssuer}
---
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata: {name: secure-ca}
spec:
  ca: {secretName: secure-ca}
```

```bash
kubectl apply -f ca.yaml
kubectl get certificate -n cert-manager secure-ca
kubectl get clusterissuer secure-ca -o jsonpath='{.status.conditions[0].type}{"\n"}'
kubectl -n cert-manager get secret secure-ca -o jsonpath='{.data.ca\.crt}' | base64 -d > ca.crt
```

**Проверка:** `Certificate` в `Ready`, `ClusterIssuer` — `Ready=True`, файл `ca.crt` не пуст. Это ваш корень доверия для всех сертификатов лабы.

### Шаг 3. Сертификат и ingress

```bash
kubectl -n secure create deploy app --image=nginxinc/nginx-unprivileged:1.27-alpine --port=8080
kubectl -n secure set resources deploy/app --requests=cpu=50m,memory=64Mi --limits=cpu=200m,memory=128Mi
```

```yaml
# app-tls.yaml
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: {name: app-tls, namespace: secure}
spec:
  secretName: app-tls
  dnsNames: [app.secure.local]
  issuerRef: {name: secure-ca, kind: ClusterIssuer}
  duration: 2160h
  renewBefore: 720h
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: app
  namespace: secure
  annotations: {nginx.ingress.kubernetes.io/ssl-redirect: "true"}
spec:
  ingressClassName: traefik
  tls: [{hosts: [app.secure.local], secretName: app-tls}]
  rules:
    - host: app.secure.local
      http: {paths: [{path: /, pathType: Prefix, backend: {service: {name: app, port: {number: 8080}}}}]}
```

```bash
kubectl apply -f app-tls.yaml
kubectl -n secure get certificate app-tls
kubectl -n secure get secret app-tls
```

**Проверка:** `Certificate` `Ready`, `Secret` типа `kubernetes.io/tls` создан. Если в кластере нет traefik — замените `ingressClassName` на свой и поднимите ingress-контроллер отдельно.

### Шаг 4. Проверить TLS снаружи

```bash
kubectl -n secure expose deploy app --port=80 --target-port=8080
echo "127.0.0.1 app.secure.local" | sudo tee -a /etc/hosts
curl -s --cacert ca.crt -o /dev/null -w "%{http_code}\n" https://app.secure.local/
openssl s_client -connect app.secure.local:443 -servername app.secure.local < /dev/null 2>/dev/null \
  | openssl x509 -noout -subject -issuer -dates
```

**Проверка:** `curl` вернул `200` без `-k`, `openssl` показывает issuer `secure-local-ca` и SAN `app.secure.local`. Если `curl` ругается — используется системный набор CA вместо вашего `ca.crt`.

### Шаг 5. Продление и алерты 21/7

```yaml
# renewal-check.yaml — «короткий» сертификат для проверки механики
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: {name: short-tls, namespace: secure}
spec:
  secretName: short-tls
  dnsNames: [short.secure.local]
  issuerRef: {name: secure-ca, kind: ClusterIssuer}
  duration: 2h
  renewBefore: 1h
```

```bash
kubectl apply -f renewal-check.yaml
kubectl -n secure get certificate short-tls -o jsonpath='{.status.renewalTime}{"\n"}'
kubectl -n secure get secret short-tls -o jsonpath='{.data.tls\.crt}' | base64 -d \
  | openssl x509 -noout -serial -enddate
sleep 3600
kubectl -n secure get secret short-tls -o jsonpath='{.data.tls\.crt}' | base64 -d \
  | openssl x509 -noout -serial -enddate
```

**Проверка:** через час серийный номер другой, `enddate` сдвинулся — продление прошло автоматически. Так же настраивается `PrometheusRule` с `certmanager_certificate_expiration_timestamp_seconds - time() < 21*86400` и `< 7*86400`.

---

## 5. Частые ошибки новичков

1. **Сертификат выпущен, но ingress ссылается на другой `secretName`.** TLS работает на дефолтном сертификате контроллера, и никто не замечает подмены.
2. **`kubectl get certificate` зелёный, а цепочка неполная.** Клиенты без intermediate падают; проверять надо `openssl s_client`.
3. **HTTP-01 на приватном домене.** ACME не дотянется до `app.local`; нужен DNS-01 и публичная зона.
4. **`renewBefore` больше `duration`.** Продление запускается сразу и циклически; значения должны быть согласованы.
5. **Нет алерта.** Автопродление ломается молча: сертификат живёт, пока не истечёт.
6. **`Certificate` в `False`, а деплой зелёный.** Поды не проверяют TLS, поэтому ошибка видна только клиентам.
7. **Кладут `ca.crt` в Git с приватным ключом CA.** Ключ CA — самый ценный секрет стенда, ему место в Vault.
8. **`duration: 90d` и надежда на 90 дней.** Сроки сокращаются; проверяйте, что автопродление реально отработало.

---

## 6. Сломай и почини

### Поломка 1: Challenge висит в pending

**Симптом:** `Certificate` `Ready=False`, `Order` в `pending`, `Challenge` — `pending`; в событиях «Waiting for HTTP-01 challenge propagation» или таймаут.

```bash
kubectl -n secure describe certificate app-tls | tail -12
kubectl get order,challenge -A
kubectl describe challenge -n secure | tail -20
```

**Разбор:** ACME не может пройти проверку: домен не резолвится в кластер, 80 закрыт security group или firewall, ingress отвечает не тем сервисом либо DNS-01 ждёт TXT-запись.

**Лечение:** для лабы — локальный CA (никакого ACME); для реального домена — открыть 80 или настроить DNS-01:

```bash
dig +short app.example.com            # смотрит ли домен на LB
curl -I http://app.example.com/.well-known/acme-challenge/test
kubectl -n secure delete challenge --all   # повторная попытка после правок
```

**Проверка:** `Challenge` `valid`, `Certificate` `Ready=True`.

### Поломка 2: сертификат истёк, хотя cert-manager стоит

**Симптом:** браузер и `curl` сообщают об истёкшем сертификате; `Certificate` в `Ready=False` уже неделю, `Secret` содержит старый `tls.crt`.

```bash
kubectl -n secure get certificate app-tls -o jsonpath='{.status.conditions}'
kubectl -n secure get secret app-tls -o jsonpath='{.data.tls\.crt}' | base64 -d \
  | openssl x509 -noout -enddate -issuer
kubectl -n cert-manager logs deploy/cert-manager --tail=30 | grep -i renew
```

**Разбор:** продление не удалось (issuer недоступен, DNS сломан, CA-секрет удалён), а алертов не было. Старый сертификат работал до истечения — типичный «тихий» отказ.

**Лечение:** восстановить issuer, форсировать перевыпуск, добавить алерт:

```bash
kubectl -n secure delete certificaterequest --all
kubectl -n secure get certificate app-tls -w
```

**Проверка:** новый `tls.crt` с будущей датой, `curl --cacert ca.crt` — `200`. Алерт на 21/7 дней добавлен, иначе инцидент повторится.

---

## 7. Контрольные вопросы

<details><summary>1. Из каких объектов состоит выпуск сертификата?</summary>

`Certificate` → `CertificateRequest` → (`Order` → `Challenge` для ACME) → `Secret` типа `kubernetes.io/tls`.
</details>

<details><summary>2. Чем Issuer отличается от ClusterIssuer?</summary>

Issuer работает в своём namespace, ClusterIssuer — на весь кластер, поэтому его можно использовать из любого namespace.
</details>

<details><summary>3. Чем HTTP-01 отличается от DNS-01?</summary>

HTTP-01 требует файл на порту 80 вашего домена; DNS-01 — TXT-запись `_acme-challenge`, работает для wildcard и при закрытом 80.
</details>

<details><summary>4. Почему Let's Encrypt не выпустит сертификат для `app.local`?</summary>

ACME требует доказать контроль над публичным доменом. `app.local` не принадлежит вам и не резолвится наружу — нужен локальный CA.
</details>

<details><summary>5. Как cert-manager продлевает сертификат?</summary>

Когда прошло около 2/3 срока или наступил `renewBefore`, он выпускает новый и обновляет `Secret`; ingress-контроллер подхватывает его сам.
</details>

<details><summary>6. Почему сертификат может истечь при работающем cert-manager?</summary>

Продление не удалось (issuer, DNS, CA-секрет), а алертов не было. Старый сертификат работает до конца срока и скрывает проблему.
</details>

<details><summary>7. Как проверить, что TLS настроен правильно?</summary>

`curl --cacert ca.crt` без `-k` и `openssl s_client` с `-servername`: issuer, SAN, даты и полная цепочка.
</details>

<details><summary>8. Где хранить приватный ключ CA?</summary>

В секрет-хранилище (Vault/ESO) с ограниченным доступом и ротацией. В Git — только `ca.crt`, без ключа.
</details>

<details><summary>9. Как настроить алерт за 21 и 7 дней?</summary>

По метрике `certmanager_certificate_expiration_timestamp_seconds - time()`: warning при `< 21*86400`, critical при `< 7*86400`, плюс алерт на `Ready=False`.
</details>

<details><summary>10. Что делать, если Challenge висит в pending?</summary>

Проверить цепочку `Certificate → Order → Challenge`, резолв домена, доступность 80/443 и TXT-запись для DNS-01; после правок удалить challenge и дождаться повтора.
</details>

---

## 8. Критерий готовности

- [ ] cert-manager установлен, три контроллера в `Running`, CRD на месте.
- [ ] Создан локальный CA, `ClusterIssuer` типа `CA` в `Ready=True`.
- [ ] Выпущен сертификат для `app.secure.local`, `Secret` типа `kubernetes.io/tls` создан.
- [ ] `curl --cacert ca.crt` возвращает `200` без `-k`.
- [ ] `openssl s_client` показывает issuer вашего CA и правильный SAN.
- [ ] Продление проверено на коротком сертификате: серийный номер изменился сам.
- [ ] Настроены алерты на 21 и 7 дней и на `Ready=False`.
- [ ] Приватный ключ CA не лежит в Git и доступен только через секрет-хранилище.

**Дальше:** [11.9. Проект модуля `secure-delivery`](project.md) — собрать всё: сканеры, секреты, политики, бэкап и TLS в один артефакт.
