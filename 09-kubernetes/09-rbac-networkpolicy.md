# 9.9. RBAC, NetworkPolicy и Pod Security

**6 часов · кто что может в кластере и кто с кем может говорить**

---

## 1. Зачем это

Кластер по умолчанию — общий на всех. Под, запущенный чужой командой, может читать секреты соседей, если у него есть ServiceAccount с широкими правами. Приложение, скомпрометированное через RCE, может ходить в базу другого сервиса, потому что сеть в Kubernetes плоская. Оба сценария закрываются на уровне платформы, а не кода.

RBAC отвечает на вопрос «кто может вызывать API». NetworkPolicy — «кто может соединяться с подом по сети». Pod Security Standards — «что вообще разрешено запускать»: привилегированные контейнеры, `hostPath`, `hostNetwork`. Три уровня, три разных механизма, и на собеседовании их часто смешивают в один вопрос.

Спрашивают: «чем Role отличается от ClusterRole», «работает ли NetworkPolicy без CNI», «что такое default-deny», «как проверить права ServiceAccount».

---

## 2. Теоретический базис

### ServiceAccount и RBAC

| Объект | Область | Смысл |
|---|---|---|
| **ServiceAccount** | namespace | идентичность для подов; токен монтируется в под |
| **Role** | namespace | набор правил: `verbs` над `resources` |
| **RoleBinding** | namespace | связывает Role (или ClusterRole) с субъектом в namespace |
| **ClusterRole** | кластер | правила для кластерных ресурсов (`nodes`, `pv`) или переиспользование |
| **ClusterRoleBinding** | кластер | даёт права на весь кластер |

Правило простое: **Role + RoleBinding — в одном namespace, ClusterRole + ClusterRoleBinding — на весь кластер**. ClusterRole можно связать через RoleBinding — тогда права ограничатся namespace, хотя сам набор правил кластерный. Это частый и правильный приём.

Субъекты: `User`, `Group`, `ServiceAccount` (в RBAC указывается как `system:serviceaccount:<ns>:<name>`).

RBAC аддитивен: запрещающих правил нет. Если право есть в любом биндинге — субъект его имеет. Поэтому «дать на время» значит убрать лишние биндинги, а не добавить запрет.

### NetworkPolicy

Объект описывает ingress и egress для группы подов по `podSelector`. Ключевое свойство: **как только для пода существует хотя бы одна NetworkPolicy с `policyTypes: [Ingress]`, весь входящий трафик, не разрешённый явно, блокируется**. Это и есть default-deny.

Важно: NetworkPolicy — только спецификация. Работает она, если её реализует CNI или отдельный контроллер политик. Calico, Cilium, Weave — умеют сами. Чистый Flannel — нет, но в **k3s** поверх Flannel работает контроллер сетевых политик (kube-router), поэтому политики действуют. Проверять надо не «создался ли объект», а «блокируется ли трафик»: `nc -zv` до и после.

DNS — отдельная история: при `default-deny` на egress надо явно разрешить UDP/TCP 53 до CoreDNS, иначе приложение не резолвит имена и падает самым загадочным образом.

### Pod Security Standards

Три профиля, применяемые через метки namespace:

| Профиль | Что запрещает |
|---|---|
| **privileged** | ничего, без ограничений |
| **baseline** | `privileged: true`, `hostNetwork`, `hostPID`, `hostPath`, опасные capabilities |
| **restricted** | плюс обязательный non-root, `allowPrivilegeEscalation: false`, `seccompProfile`, сброс capabilities |

```bash
kubectl label ns demo pod-security.kubernetes.io/enforce=restricted
```

Режимы: `enforce` (отклонить), `audit` (записать в аудит), `warn` (предупредить в `kubectl`). Начинают с `warn` + `audit`, включают `enforce`, когда манифесты приведены в порядок.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl auth can-i get pods` | проверка прав для текущего пользователя |
| `kubectl auth can-i list pods --as=system:serviceaccount:demo:sa` | проверка прав другого субъекта |
| `kubectl auth can-i --list --as=...` | полный список разрешений |
| `rules[].verbs` | `get`, `list`, `watch`, `create`, `patch`, `delete` |
| `rules[].resources` | `pods`, `pods/log`, `deployments`, `secrets` |
| `roleRef.kind: ClusterRole` в RoleBinding | кластерный набор правил в пределах namespace |
| `spec.policyTypes: [Ingress, Egress]` | какие направления политика контролирует |
| `spec.ingress[].from[].podSelector` | разрешить трафик только от подов с метками |
| `spec.egress[].ports[].port: 53` | явно разрешить DNS при default-deny |
| `pod-security.kubernetes.io/enforce` | метка namespace с профилем PSS |
| `kubectl -n demo get sa,role,rolebinding` | что реально создано |

---

## 4. Лабораторная работа

### Шаг 1. ServiceAccount с минимальными правами

```bash
kubectl create namespace demo
kubectl -n demo create serviceaccount reader
cat > ~/rbac.yaml <<'EOF'
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: pod-reader
  namespace: demo
rules:
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["get", "list"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: pod-reader
  namespace: demo
subjects:
  - kind: ServiceAccount
    name: reader
    namespace: demo
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: Role
  name: pod-reader
EOF
kubectl apply -f ~/rbac.yaml
kubectl auth can-i list pods -n demo --as=system:serviceaccount:demo:reader
kubectl auth can-i delete pods -n demo --as=system:serviceaccount:demo:reader
kubectl auth can-i list pods -n default --as=system:serviceaccount:demo:reader
```

**Проверка:** `yes`, `no`, `no` — права ограничены `get/list` в одном namespace.

### Шаг 2. Проверка изнутри пода

```bash
kubectl -n demo run api --image=bitnami/kubectl:1.31 --restart=Never \
  --overrides='{"spec":{"serviceAccountName":"reader","containers":[{"name":"api","image":"bitnami/kubectl:1.31","command":["sleep","3600"]}]}}'
kubectl -n demo wait --for=condition=Ready pod/api --timeout=60s
kubectl -n demo exec api -- kubectl get pods
kubectl -n demo exec api -- kubectl delete pod api
```

**Проверка:** `get pods` работает, `delete` возвращает `Forbidden`.

### Шаг 3. NetworkPolicy: default-deny

```bash
kubectl -n demo create deploy web --image=nginx:1.27-alpine
kubectl -n demo expose deploy/web --port=80 --target-port=80
cat > ~/deny.yaml <<'EOF'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny
  namespace: demo
spec:
  podSelector: {}
  policyTypes: [Ingress]
EOF
kubectl apply -f ~/deny.yaml
kubectl -n demo run probe --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'wget -qO- --timeout=3 http://web; echo "rc=$?"'
```

**Проверка:** `rc=1` — трафик заблокирован, политика работает. Если `rc=0`, значит политику никто не реализует: это бывает в кластере с CNI без поддержки политик (например, чистый Flannel без контроллера). В k3s с её дефолтами политика должна сработать.

### Шаг 4. Разрешаем только нужное

```bash
cat > ~/allow.yaml <<'EOF'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-probe
  namespace: demo
spec:
  podSelector:
    matchLabels:
      app: web
  policyTypes: [Ingress]
  ingress:
    - from:
        - podSelector:
            matchLabels:
              access: allowed
      ports:
        - protocol: TCP
          port: 80
EOF
kubectl apply -f ~/allow.yaml
kubectl -n demo run allowed --rm -it --image=busybox:1.36 --restart=Never \
  --labels=access=allowed -- sh -c 'wget -qO- --timeout=3 http://web | head -2; echo "rc=$?"'
kubectl -n demo run denied --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'wget -qO- --timeout=3 http://web; echo "rc=$?"'
```

**Проверка:** под с меткой `access=allowed` получает `200`, под без метки — `rc=1`.

### Шаг 5. Pod Security Standards

```bash
kubectl label ns demo pod-security.kubernetes.io/warn=restricted --overwrite
kubectl -n demo run priv --image=nginx:1.27-alpine --dry-run=server -o yaml \
  --overrides='{"spec":{"containers":[{"name":"priv","image":"nginx:1.27-alpine","securityContext":{"privileged":true}}]}}' \
  >/dev/null; echo "rc=$?"
kubectl label ns demo pod-security.kubernetes.io/enforce=baseline --overwrite
kubectl -n demo run priv2 --image=nginx:1.27-alpine --dry-run=server \
  --overrides='{"spec":{"containers":[{"name":"priv2","image":"nginx:1.27-alpine","securityContext":{"privileged":true}}]}}' \
  >/dev/null; echo "rc=$?"
```

**Проверка:** в режиме `warn` печатается предупреждение (`rc=0`), в режиме `enforce=baseline` объект отклоняется (`rc≠0`).

### Шаг 6. Уборка

```bash
kubectl label ns demo pod-security.kubernetes.io/enforce- pod-security.kubernetes.io/warn- 2>/dev/null
kubectl delete namespace demo --wait=false
```

---

## 5. Частые ошибки новичков

1. **`ClusterRoleBinding` для приложения.** Даёт права на весь кластер; для подов почти всегда хватает RoleBinding.
2. **`verbs: ["*"]` и `resources: ["*"]`.** Это админ, а не «удобно для отладки».
3. **Дать `get` на `secrets`.** Читает все пароли namespace, включая чужие.
4. **Ждать, что NetworkPolicy заработает на CNI без поддержки политик** (чистый Flannel без контроллера). Объект создаётся, трафик идёт; нужен CNI или контроллер с поддержкой.
5. **Default-deny без разрешения DNS.** Приложение не резолвит имена, ошибки выглядят как «сервис недоступен».
6. **Политика с пустым `podSelector`.** Применяется ко всем подам namespace, включая те, о которых вы не думали.
7. **Забыть про трафик от ingress-контроллера.** default-deny режет и его: сайт отвечает 503, хотя поды живы.
8. **Включить `enforce=restricted` сразу.** Половина манифестов перестаёт применяться; начинать с `warn`.
9. **Проверять RBAC глазами по YAML.** Использовать `kubectl auth can-i --as`.

---

## 6. Сломай и почини

### Поломка 1: приложение перестало ходить в базу

```bash
kubectl create namespace demo
kubectl -n demo create deploy web --image=nginx:1.27-alpine
cat > ~/egress.yaml <<'EOF'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: deny-egress
  namespace: demo
spec:
  podSelector: {}
  policyTypes: [Egress]
EOF
kubectl apply -f ~/egress.yaml
kubectl -n demo run t --rm -it --image=busybox:1.36 --restart=Never -- \
  sh -c 'nslookup web; wget -qO- --timeout=3 http://web; echo "rc=$?"'
```

**Симптом:** `nslookup` не отвечает, `wget` падает по таймауту. Под жив, сервис существует.

**Разбор:** `policyTypes: [Egress]` с пустым `egress` блокирует **весь** исходящий трафик, включая DNS-запросы к CoreDNS и соединения к сервису. Это самая частая ловушка default-deny: про ingress помнят, про egress и DNS — нет.

**Лечение:** добавить правило egress до CoreDNS (namespace `kube-system`, порт 53 UDP/TCP) и до нужного сервиса по `podSelector`/`namespaceSelector`. Проверка: `kubectl -n demo exec t -- nslookup kubernetes.default`.

### Поломка 2: ServiceAccount не может прочитать логи

```bash
kubectl create namespace demo
kubectl -n demo create serviceaccount app
kubectl -n demo create role logreader --verb=get --resource=pods
kubectl -n demo create rolebinding logreader --role=logreader --serviceaccount=demo:app
kubectl auth can-i get pods/log -n demo --as=system:serviceaccount:demo:app
```

**Симптом:** `no`, хотя «права на поды дали».

**Разбор:** `pods` и `pods/log` — разные ресурсы в RBAC. `get` на `pods` даёт метаданные и статус, но не логи. То же с `pods/exec`, `pods/portforward`.

**Лечение:** добавить ресурс `pods/log` в правило: `--resource=pods,pods/log`. Проверять всегда через `auth can-i --as`, а не по YAML.

---

## 7. Контрольные вопросы

<details><summary>1. Чем Role отличается от ClusterRole?</summary>

Role действует в одном namespace, ClusterRole — на весь кластер. ClusterRole можно связать через RoleBinding, и тогда её правила ограничатся namespace.
</details>

<details><summary>2. Что делает `kubectl auth can-i --as`?</summary>

Проверяет права другого субъекта, не переключая контекст. Это единственный надёжный способ проверить RBAC: манифест читается глазами, а права — командой.
</details>

<details><summary>3. Можно ли запретить действие в RBAC?</summary>

Нет. RBAC аддитивен: запрещающих правил не существует. Чтобы убрать право, надо удалить биндинг, который его даёт.
</details>

<details><summary>4. Как связаны ServiceAccount и под?</summary>

Под указывает `serviceAccountName`; токен монтируется в `/var/run/secrets/kubernetes.io/serviceaccount`. Без указания используется `default` — с ним и надо быть осторожным.
</details>

<details><summary>5. Что такое default-deny?</summary>

Состояние, когда для пода есть хотя бы одна NetworkPolicy с `policyTypes: [Ingress]`, и весь входящий трафик, не разрешённый явно, блокируется. Для egress то же с `Egress`.
</details>

<details><summary>6. Почему NetworkPolicy может не работать?</summary>

Её реализует CNI или отдельный контроллер политик. Чистый Flannel политики не поддерживает: объект
создаётся, трафик идёт. В k3s поверх Flannel работает kube-router, поэтому политики действуют;
Calico и Cilium умеют сами.
</details>

<details><summary>7. Что нужно разрешить при egress default-deny?</summary>

DNS до CoreDNS (UDP/TCP 53) и трафик до нужных сервисов. Без DNS приложение падает на резолве, и это выглядит как сетевая проблема.
</details>

<details><summary>8. Чем `baseline` отличается от `restricted`?</summary>

`baseline` запрещает явно опасное: `privileged`, `hostNetwork`, `hostPath`. `restricted` добавляет non-root, `allowPrivilegeEscalation: false`, `seccompProfile` и сброс capabilities.
</details>

<details><summary>9. Зачем режимы `warn` и `audit`?</summary>

Они показывают, что сломается, но не блокируют. Начинать включение PSS надо с них, иначе половина манифестов перестанет применяться.
</details>

<details><summary>10. Почему `pods/log` — отдельный ресурс?</summary>

Логи не являются метаданными пода и могут содержать секреты. RBAC разделяет `pods`, `pods/log`, `pods/exec`, `pods/portforward`, чтобы права выдавались точечно.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил разницу Role, ClusterRole и их биндингов.
- [ ] Дал ServiceAccount только `get/list` подов в одном namespace.
- [ ] Проверил права через `auth can-i --as` и изнутри пода.
- [ ] Включил default-deny и убедился, что трафик заблокирован.
- [ ] Разрешил доступ только поду с нужной меткой.
- [ ] Воспроизвёл поломку egress без DNS и починил.
- [ ] Показал разницу `pods` и `pods/log` на живом примере.
- [ ] Включил PSS в режиме `warn`, затем `enforce=baseline`.
- [ ] Знаю, поддерживает ли мой CNI NetworkPolicy.

**Дальше:** [9.10. Helm: чарт, values, релизы](10-helm.md).
