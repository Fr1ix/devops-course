# 11.4. Безопасность Kubernetes

**5 часов · минимум прав, минимум сетевого доступа, шифрование секретов и журнал, по которому видно, кто что сделал**

---

## 1. Зачем это

Кластер по умолчанию гостеприимен: поды видят друг друга по сети, ServiceAccount смонтирован в каждый под, `Secret` лежит в etcd в base64, а `kubectl get pods` доступен всем, кому выдали «посмотреть». По отдельности это не уязвимости — вместе они превращают одну скомпрометированную нагрузку в доступ ко всему namespace.

В М9 вы делали так, чтобы приложение работало. Здесь вы уменьшаете то, что получит атакующий, если оно сломается: права, сетевые правила, security context, шифрование и аудит. Спрашивают так: «что такое Pod Security Standards», «зачем default-deny NetworkPolicy», «как узнать, кто удалил deployment».

---

## 2. Теоретический базис

### RBAC: кто и что может

**Role** — права в namespace, **ClusterRole** — на кластерные ресурсы, **Binding** — связка субъекта и роли. Проверка идёт по тройке `verb` + `resource` + `namespace`.

Опасные грабли: `*` в `resources`/`verbs`, `create pods` (запуск своего кода), `get secrets` (все пароли namespace), `pods/exec`, `escalate`.

```bash
kubectl auth can-i --list --as=system:serviceaccount:secure:deployer
```

### Pod Security Standards

Три профиля, включаемых метками namespace (встроенный admission, без внешних вебхуков):

| Профиль | Что разрешает |
|---|---|
| `privileged` | всё |
| `baseline` | запрещает `hostNetwork`, `hostPID`, `privileged`, опасные capabilities |
| `restricted` | плюс `runAsNonRoot`, `seccompProfile`, `allowPrivilegeEscalation: false`, `drop: [ALL]` |

Режимы: `enforce` (отклонять), `audit` (писать в журнал), `warn` (предупреждать в `kubectl`); рабочая схема — `baseline` для всех и `restricted` для прикладных namespace.

### NetworkPolicy

По умолчанию сеть **плоская**: любой под видит любой. NetworkPolicy — единственный встроенный способ это изменить, и она работает только при поддержке CNI (Calico, Cilium, k3s по умолчанию). Default-deny — это `podSelector: {}` без `ingress`/`egress`. Дальше открываем точечно: DNS, ingress-controller, конкретный сервис. Политика ограничивает, кто с кем говорит, но не шифрует трафик.

### Секреты в etcd

`Secret` в API — base64, в etcd — тоже base64, если не включено шифрование at rest (`EncryptionConfiguration`; в k3s — `--secrets-encryption` и `k3s secrets-encrypt`). Второй слой — доступ: `get secrets` в RBAC, `automountServiceAccountToken: false` там, где токен не нужен, и внешнее хранилище (11.1) вместо статичных `Secret` в Git.

### Аудит и проверка конфигурации

**Audit log** пишет `user.username`, `verb`, `objectRef`, `responseStatus` — без него разбор инцидента превращается в догадки. **kube-bench** проверяет узлы и control plane по CIS Benchmark, **kubescape** — кластер по фреймворкам NSA/MITRE. Оба дают отчёт с FAIL-пунктами, а не лечение.

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `kubectl create serviceaccount deployer -n secure` | создаёт SA |
| `kubectl create role pod-reader --verb=get,list --resource=pods -n secure` | роль только на чтение подов |
| `kubectl create rolebinding ... --role=pod-reader --serviceaccount=secure:deployer` | связывает роль и SA |
| `kubectl auth can-i get secrets --as=system:serviceaccount:secure:deployer` | проверка от имени SA |
| `kubectl label ns secure pod-security.kubernetes.io/enforce=restricted` | включает PSS |
| `kubectl apply -f netpol.yaml` | default-deny и разрешения |
| `kubectl exec ... -- wget -qO- --timeout=2 http://server` | проверка сетевого доступа |
| `k3s secrets-encrypt status` | включено ли шифрование secrets |
| `kubectl get secret X -o jsonpath='{.data.p}' \| base64 -d` | доказывает, что base64 не шифрование |
| `sudo grep '"verb":"delete"' /var/lib/rancher/k3s/audit.log` | записи аудита k3s |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/m11/04-k8ssec && cd ~/lab/m11/04-k8ssec
kubectl create namespace secure --dry-run=client -o yaml | kubectl apply -f -
```

### Шаг 1. RBAC-минимум

```bash
kubectl -n secure create serviceaccount deployer
kubectl -n secure create role pod-reader --verb=get,list --resource=pods
kubectl -n secure create rolebinding deployer-pods \
  --role=pod-reader --serviceaccount=secure:deployer

SA=system:serviceaccount:secure:deployer
kubectl auth can-i list pods -n secure --as=$SA        # yes
kubectl auth can-i get secrets -n secure --as=$SA      # no
kubectl auth can-i create pods -n secure --as=$SA      # no
kubectl auth can-i '*' '*' --as=$SA                    # no
```

**Проверка:** четыре ответа `yes/no/no/no`. Если третьим оказалось `yes` — роли где-то выдали `create pods`, а это фактически root в namespace.

### Шаг 2. PSS restricted

```bash
kubectl label ns secure pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/warn=restricted --overwrite
kubectl -n secure run plain --image=nginx:1.27-alpine; echo "код: $?"
```

```yaml
# pod-ok.yaml
apiVersion: v1
kind: Pod
metadata: {name: secured}
spec:
  securityContext: {runAsNonRoot: true, runAsUser: 10001, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: c
      image: nginx:1.27-alpine
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
      resources: {requests: {cpu: 50m, memory: 64Mi}, limits: {cpu: 200m, memory: 128Mi}}
```

```bash
kubectl apply -f pod-ok.yaml && kubectl -n secure get pod secured
```

**Проверка:** первый под отклонён с перечнем нарушений `restricted`, второй создан. Это разница между «политика есть» и «политика работает».

### Шаг 3. Default-deny NetworkPolicy

```yaml
# netpol.yaml — два документа
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: default-deny, namespace: secure}
spec: {podSelector: {}, policyTypes: [Ingress, Egress]}
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: allow-dns, namespace: secure}
spec:
  podSelector: {}
  policyTypes: [Egress]
  egress:
    - to: [{namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: kube-system}}}]
      ports: [{protocol: UDP, port: 53}, {protocol: TCP, port: 53}]
```

```bash
kubectl apply -f netpol.yaml
kubectl -n secure run client --image=busybox:1.36 --restart=Never -- sleep 3600
kubectl -n secure run server --image=nginx:1.27-alpine --labels=app=server --restart=Never
kubectl -n secure exec client -- wget -qO- --timeout=2 http://server; echo "код: $?"
```

**Проверка:** запрос завершается таймаутом — трафик закрыт, DNS работает. Затем откройте точечно:

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: allow-client-to-server, namespace: secure}
spec:
  podSelector: {matchLabels: {app: server}}
  policyTypes: [Ingress]
  ingress: [{from: [{podSelector: {matchLabels: {run: client}}}], ports: [{protocol: TCP, port: 80}]}]
```

После `apply` тот же `wget` возвращает `200`, а другие поды до `server` по-прежнему не доходят.

### Шаг 4. Секреты в etcd и токен SA

```bash
kubectl -n secure create secret generic demo --from-literal=password=fake-pass
kubectl -n secure get secret demo -o jsonpath='{.data.password}' | base64 -d; echo
k3s secrets-encrypt status 2>/dev/null || echo "не k3s: смотрите EncryptionConfiguration"
kubectl -n secure get sa default -o jsonpath='{.automountServiceAccountToken}'
```

**Проверка:** base64 читается одной командой — защита только в RBAC и шифровании диска. Теперь под без токена:

```bash
kubectl -n secure run notoken --image=busybox:1.36 --overrides \
  '{"spec":{"automountServiceAccountToken":false,"containers":[{"name":"c","image":"busybox:1.36","command":["sleep","3600"]}]}}'
kubectl -n secure exec notoken -- ls /var/run/secrets/kubernetes.io/serviceaccount 2>&1 | head -2
```

**Проверка:** каталога с токеном нет. Если есть — токен пришёл не от `automount`, ищите причину.

### Шаг 5. Аудит: кто удалил

```bash
sudo sed -i 's|^ExecStart=.*|& --audit-log-path=/var/lib/rancher/k3s/audit.log --audit-policy-file=/etc/rancher/k3s/audit.yaml|' \
  /etc/systemd/system/k3s.service
sudo systemctl daemon-reload && sudo systemctl restart k3s
kubectl -n secure create deploy tmp --image=nginx:1.27-alpine
kubectl -n secure delete deploy tmp
sudo grep -E '"verb":"delete"' /var/lib/rancher/k3s/audit.log | tail -2 | jq -c '{u:.user.username,v:.verb,o:.objectRef}'
```

**Проверка:** в журнале есть `delete` с вашим пользователем и `deployments/tmp`. Это ответ на вопрос «кто это сделал», которого без аудита не существует. Отдельно прогоните kube-bench (`job.yaml` из репозитория aquasecurity) и выберите 2–3 применимых `FAIL`.

---

## 5. Частые ошибки новичков

1. **`ClusterRole` с `*`.** Доступ ко всему, включая `secrets` и `escalate`; нужен список ресурсов и глаголов.
2. **`get secrets` «для отладки».** Любой под с этой ролью читает все пароли namespace.
3. **PSS только через Kyverno.** PSS встроен и работает без вебхуков, но `restricted` ломает половину чартов с первого раза.
4. **NetworkPolicy без поддержки CNI.** YAML применяется, трафик не блокируется — защита есть только на бумаге.
5. **`default-deny` без DNS.** Всё падает по таймауту; DNS — отдельное правило в `kube-system:53`.
6. **`automountServiceAccountToken` по умолчанию.** Токен в поде — готовый доступ к API от имени SA.
7. **Считать base64 в Secret шифрованием.** В etcd без encryption at rest лежит base64.
8. **kube-bench «починить всё».** Половина FAIL неприменима к k3s/managed; важнее 2–3 реальных пункта в `hardening.md`.

---

## 6. Сломай и почини

### Поломка 1: под не стартует из-за PSS restricted

**Симптом:** `kubectl apply` возвращает `violates PodSecurity "restricted:latest": allowPrivilegeEscalation != false`; чарт чужой, править его не хочется.

```bash
kubectl -n secure get events --sort-by=.lastTimestamp | tail -3
kubectl get ns secure -o jsonpath='{.metadata.labels}'
```

**Разбор:** namespace помечен `restricted`, а манифест не задаёт `securityContext`. Это работа политики, а не поломка кластера.

**Лечение:** добавить поля в values чарта, а не снимать метку:

```yaml
securityContext: {runAsNonRoot: true, runAsUser: 10001, seccompProfile: {type: RuntimeDefault}}
containerSecurityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
```

```bash
helm upgrade app ./chart -n secure -f values.yaml
```

**Проверка:** под `Running`, в событиях нет Warning от PodSecurity. В журнал — какие поля чарта переопределили.

### Поломка 2: NetworkPolicy отрезала приложение от базы

**Симптом:** после `default-deny` приложение отвечает `500`, в логах `dial tcp 10.43.x.x:5432: i/o timeout`; DNS при этом работает.

```bash
kubectl -n secure get networkpolicy
kubectl -n secure get pod -l app=db -o wide
kubectl -n secure exec deploy/app -- nc -zv -w2 db 5432
```

**Разбор:** `default-deny` закрывает egress всем, кроме DNS, а правила на ingress к базе нет. Ошибка «таймаут», а не «connection refused», — типичный признак drop в NetworkPolicy.

**Лечение:** разрешить точечно, по меткам:

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: allow-app-to-db, namespace: secure}
spec:
  podSelector: {matchLabels: {app: db}}
  policyTypes: [Ingress]
  ingress: [{from: [{podSelector: {matchLabels: {app: app}}}], ports: [{protocol: TCP, port: 5432}]}]
```

**Проверка:** приложение снова отвечает `200`, а `client` до базы не доходит — правило узкое, а не «разрешить всё».

---

## 7. Контрольные вопросы

<details><summary>1. Чем Role отличается от ClusterRole?</summary>

Role действует в namespace, ClusterRole — на кластерные ресурсы и на все namespace при ClusterRoleBinding.
</details>

<details><summary>2. Почему право `create pods` опасно?</summary>

Под запускает ваш код с доступом к томам, сети и ServiceAccount; из него легко получить права namespace.
</details>

<details><summary>3. Что такое Pod Security Standards?</summary>

Встроенные профили `privileged`/`baseline`/`restricted`, включаемые метками namespace и проверяемые admission-контролем Kubernetes.
</details>

<details><summary>4. Чем `enforce` отличается от `audit` у PSS?</summary>

`enforce` отклоняет под, `audit` пишет событие в журнал аудита, `warn` показывает предупреждение в `kubectl`.
</details>

<details><summary>5. Зачем default-deny NetworkPolicy?</summary>

По умолчанию сеть плоская. Default-deny меняет модель на «запрещено всё, разрешено перечисленное».
</details>

<details><summary>6. Что нужно не забыть при default-deny?</summary>

Разрешить DNS (UDP/TCP 53 в `kube-system`) и трафик от ingress-контроллера, иначе приложение «падает по таймауту».
</details>

<details><summary>7. Секреты в etcd зашифрованы?</summary>

Только при включённом encryption at rest. Иначе это base64, а защита — RBAC и шифрование диска.
</details>

<details><summary>8. Что проверяет kube-bench?</summary>

Конфигурацию узлов и control plane по CIS Benchmark: права на файлы, флаги API-сервера, доступ kubelet.
</details>

<details><summary>9. Как узнать, кто удалил deployment?</summary>

По audit-журналу: `verb: delete`, `objectRef`, `user.username`. Без включённого аудита ответа нет.
</details>

<details><summary>10. Что даёт `automountServiceAccountToken: false`?</summary>

В под не монтируется токен SA, и украденный код не может обращаться к API от имени этого ServiceAccount.
</details>

---

## 8. Критерий готовности

- [ ] Показал матрицу `auth can-i`: SA читает поды, но не секреты и не создаёт поды.
- [ ] Включил PSS `restricted` и увидел отказ «голому» поду.
- [ ] Собрал `securityContext` и resources, при которых под проходит `restricted`.
- [ ] Default-deny работает: трафик между подами закрыт, DNS открыт.
- [ ] Точечная политика открывает доступ к базе только приложению.
- [ ] Показал base64 секрета и объяснил, где включается шифрование at rest.
- [ ] Проверил отсутствие токена внутри пода с `automountServiceAccountToken: false`.
- [ ] Прогнал kube-bench и выбрал 2–3 применимых FAIL в `hardening.md`.
- [ ] Нашёл в audit-журнале запись об удалении и назвал пользователя.

**Дальше:** [11.5. PostgreSQL: SQL и доступ](05-postgres-sql.md) — роли, права, индексы и «почему кончились connections».
