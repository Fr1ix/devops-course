# 11.3. Политики в кластере: Kyverno

**5 часов · кластер сам отклоняет плохой манифест, а не человек на ревью**

---

## 1. Зачем это

Правило «образ не `:latest`» в wiki не работает: через месяц кто-то деплоит `latest`, потому что «надо срочно». Admission-контроль делает правило обязательным: API-сервер спрашивает политику до записи в etcd, и плохой манифест просто не создаётся. Ошибку видит тот, кто деплоит, — сразу, а не через неделю на разборе.

Второй смысл — разгрузить ревью: отсутствие limits и root в `securityContext` должен ловить не человек, а машина. На собеседовании спрашивают: «чем Kyverno отличается от Gatekeeper», «что такое `validationFailureAction`», «почему сначала Audit», «как запретить образы из чужого registry».

---

## 2. Теоретический базис

### Куда встраивается политика

```
kubectl apply → аутентификация → авторизация (RBAC) → mutating admission → validating admission → etcd
```

Политика — это **validating admission webhook**: API-сервер отправляет объект на HTTP-эндпоинт, сервис отвечает `allowed` или `denied` с причиной. Отсюда две особенности: без работающего webhook кластер может перестать принимать объекты (если `failurePolicy: Fail`), а политика видит манифест, но не рантайм.

| | Kyverno | OPA Gatekeeper |
|---|---|---|
| Язык политик | YAML с `match`/`validate`/`mutate` | Rego |
| Порог входа | низкий: джун читает и правит | высокий |
| Мутации | нативно | отдельные шаблоны |
| Проверка образов | `verifyImages` из коробки | внешний провайдер |

В курсе — Kyverno: он ближе к вакансиям K8s-платформы и не требует Rego. Gatekeeper достаточно знать по названию и понимать, что его модель — «политика как код на Rego».

### Из чего состоит политика

- `ClusterPolicy` (весь кластер) или `Policy` (namespace);
- `match` / `exclude` — какие ресурсы проверяем и кого не трогаем (`kube-system`);
- `rules[].validate` — `pattern` (сравнение с шаблоном) или `deny` (условия запрета);
- `validationFailureAction: Audit | Enforce`;
- `mutate` (исправить), `generate` (создать объект рядом), `verifyImages` (проверить подпись).

### Audit и Enforce

`Audit` пишет нарушение в `PolicyReport`, объект создаётся. `Enforce` возвращает отказ. Рабочий порядок: **Audit на неделю → разобрать отчёты → починить манифесты → Enforce**. Обратный порядок — остановка деплоя в пятницу, включая ваши же системные компоненты.

```bash
kubectl get policyreport -A
kubectl get clusterpolicyreport -o wide
```

### Что проверяют в первую очередь

1. `image: ...:latest` или образ без тега — деплой невоспроизводим.
2. `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`.
3. `resources.requests` и `limits` — иначе под вытесняет соседей.
4. Registry allowlist и подпись (`verifyImages`).

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `helm install kyverno kyverno/kyverno -n kyverno --create-namespace` | контроллер и CRD |
| `kubectl get clusterpolicy` | список политик и `READY` |
| `kubectl describe clusterpolicy disallow-latest` | правила, `match`, статус |
| `kubectl get policyreport -A` | нарушения в режиме `Audit` |
| `kubectl get clusterpolicyreport -o wide` | кластерные нарушения |
| `kubectl apply -f pod.yaml` | при `Enforce` вернёт `admission webhook ... denied` |
| `kubectl patch clusterpolicy X -p '{"spec":{"validationFailureAction":"Enforce"}}' --type=merge` | переключить режим |
| `kyverno apply policy.yaml --resource pod.yaml` | офлайн-проверка манифеста |
| `kyverno test .` | прогон политик по тестовым манифестам в CI |
| `kubectl delete clusterpolicy <name>` | аварийное снятие, если webhook блокирует всё |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/m11/03-policy && cd ~/lab/m11/03-policy
kubectl create namespace secure --dry-run=client -o yaml | kubectl apply -f -
```

### Шаг 1. Установка Kyverno

```bash
helm repo add kyverno https://kyverno.github.io/kyverno/
helm install kyverno kyverno/kyverno -n kyverno --create-namespace \
  --set admissionController.replicas=1 --set backgroundController.replicas=1
kubectl -n kyverno rollout status deploy/kyverno-admission-controller
kubectl get crd | grep -c kyverno
```

**Проверка:** поды в `Running`, CRD на месте. Если под висит в `Pending` — не хватает памяти, уменьшите `resources` в values.

### Шаг 2. Запрет `:latest` в режиме Audit

```yaml
# disallow-latest.yaml
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata: {name: disallow-latest}
spec:
  validationFailureAction: Audit
  background: true
  rules:
    - name: require-tag
      match: {any: [{resources: {kinds: [Pod]}}]}
      exclude: {any: [{resources: {namespaces: [kube-system, kyverno]}}]}
      validate:
        message: "образ должен быть с тегом, отличным от latest"
        pattern:
          spec:
            containers:
              - image: "!*:latest"
```

```bash
kubectl apply -f disallow-latest.yaml
kubectl -n secure run bad --image=nginx:latest
kubectl get policyreport -n secure -o wide
```

**Проверка:** под создан (режим `Audit`), но в `PolicyReport` есть `FAIL` с сообщением политики. Это «мягкое» включение: видно, но не блокирует.

### Шаг 3. Переключить на Enforce

```bash
kubectl patch clusterpolicy disallow-latest --type=merge \
  -p '{"spec":{"validationFailureAction":"Enforce"}}'
kubectl -n secure run bad2 --image=nginx:latest; echo "код: $?"
kubectl -n secure run good --image=nginx:1.27-alpine
```

**Проверка:** второй под отклонён с текстом политики, третий создан, код возврата `kubectl` — `1`.

### Шаг 4. Non-root и обязательные limits

```yaml
# require-secure.yaml — фрагмент
spec:
  validationFailureAction: Enforce
  rules:
    - name: nonroot
      match: {any: [{resources: {kinds: [Pod]}}]}
      exclude: {any: [{resources: {namespaces: [kube-system]}}]}
      validate:
        message: "нужен runAsNonRoot=true и allowPrivilegeEscalation=false"
        pattern:
          spec:
            securityContext: {runAsNonRoot: true}
            containers:
              - securityContext: {allowPrivilegeEscalation: false}
    - name: limits
      match: {any: [{resources: {kinds: [Pod]}}]}
      validate:
        message: "нужны requests и limits для cpu и memory"
        pattern:
          spec:
            containers:
              - resources:
                  requests: {cpu: "?*", memory: "?*"}
                  limits: {cpu: "?*", memory: "?*"}
```

```bash
kubectl apply -f require-secure.yaml
kubectl -n secure run root-pod --image=nginx:1.27-alpine; echo "код: $?"
```

**Проверка:** отказ с сообщением `nonroot`. С правильным `securityContext` и resources под создастся — политика проверяет ровно то, что написано.

### Шаг 5. Подпись образа как условие допуска

Используйте `cosign.pub` и digest образа из урока 11.2:

```yaml
# verify-images.yaml — фрагмент
spec:
  validationFailureAction: Enforce
  rules:
    - name: check-signature
      match: {any: [{resources: {kinds: [Pod], namespaces: [secure]}}]}
      verifyImages:
        - imageReferences: ["registry.local/*"]
          attestors:
            - entries:
                - keys: {publicKeys: "<содержимое cosign.pub>"}
```

```bash
kubectl apply -f verify-images.yaml
kubectl -n secure run unsigned --image=registry.local/app:vuln; echo "код: $?"
kubectl -n secure run signed --image=registry.local/app@sha256:<подписанный digest>
```

**Проверка:** первый отклонён (`image verification failed`), второй создан. Подпись из 11.2 стала политикой: «собрали → подписали → допустили».

### Шаг 6. Тест политик до кластера

```bash
cat > tests/pod-latest.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata: {name: t1}
spec: {containers: [{name: c, image: "nginx:latest"}]}
EOF
kyverno apply disallow-latest.yaml --resource tests/pod-latest.yaml; echo "код: $?"
```

**Проверка:** `kyverno apply` вернул `1` и назвал сработавшее правило — это шаг CI без кластера и без риска сломать деплой.

---

## 5. Частые ошибки новичков

1. **Сразу `Enforce` на весь кластер.** Политика про limits отклоняет и системные компоненты; сначала Audit и `exclude`.
2. **Забыть `exclude` для `kube-system`.** Лечение — сносить webhook, потому что починить обычным `apply` нечем.
3. **Думать, что политика чинит старые объекты.** Она проверяет создание и обновление; существующие поды остаются.
4. **`failurePolicy: Fail` без запаса реплик.** Падение Kyverno = API-сервер не принимает объекты.
5. **Проверять только `Pod`, а деплоить `Deployment`.** Сработает на созданном поде, и сообщение будет про под, а не про ваш манифест.
6. **`pattern` с точным списком контейнеров.** Добавили сайдкар — политика сломалась; используйте `deny` с условиями.
7. **Опечатка `enforce` вместо `Enforce`.** Молча игнорируется, политика остаётся в Audit.
8. **Политика без теста.** `kyverno test` в CI ловит регрессию за секунды.
9. **`verifyImages` по тегу.** Тег перевешивается; проверять нужно digest.

---

## 6. Сломай и почини

### Поломка 1: Enforce сломал все деплои

**Симптом:** после включения `require-secure` пайплайн красный, `kubectl apply` возвращает `admission webhook "validate.kyverno.svc-fail" denied the request: нужны requests и limits`.

```bash
kubectl -n secure get policyreport -o wide
kubectl get clusterpolicy require-secure -o jsonpath='{.spec.validationFailureAction}'
kubectl -n secure get events --sort-by=.lastTimestamp | tail -5
```

**Разбор:** политика сработала верно, а манифесты не готовы: limits нет, `securityContext` не задан, и правило не исключило служебный namespace.

**Лечение:** вернуть Audit, починить манифесты, включить Enforce:

```bash
kubectl patch clusterpolicy require-secure --type=merge \
  -p '{"spec":{"validationFailureAction":"Audit"}}'
helm upgrade app ./chart -n secure --set resources.limits.cpu=200m
kubectl patch clusterpolicy require-secure --type=merge \
  -p '{"spec":{"validationFailureAction":"Enforce"}}'
```

**Проверка:** деплой зелёный, `PolicyReport` пуст по этому правилу. В журнал — какие поля добавили в шаблон чарта.

### Поломка 2: webhook блокирует всё, включая починку

**Симптом:** любой `kubectl apply` возвращает `failed calling webhook ... no endpoints available`; удалить политику тоже не получается.

```bash
kubectl -n kyverno get pods
kubectl get validatingwebhookconfiguration | grep kyverno
kubectl -n kyverno describe pod -l app.kubernetes.io/name=kyverno | tail -20
```

**Разбор:** поды Kyverno упали (OOM, мало ресурсов, битая политика с `failurePolicy: Fail`), а API-сервер продолжает требовать ответ. Иногда политика ломает сами поды Kyverno: они тоже `Pod`.

**Лечение:** восстановить поды, затем снять webhook, затем разобраться с политикой:

```bash
kubectl -n kyverno scale deploy/kyverno-admission-controller --replicas=1
kubectl delete validatingwebhookconfiguration kyverno-resource-validating-webhook-cfg
kubectl delete clusterpolicy require-secure
```

**Проверка:** `kubectl apply` работает, поды Kyverno `Running`. Профилактика: `kube-system` и `kyverno` в `exclude`, две реплики, `failurePolicy: Ignore` для необязательных правил.

---

## 7. Контрольные вопросы

<details><summary>1. Что такое admission-контроль?</summary>

Проверка объекта до записи в etcd: mutating-вебхуки меняют объект, validating — разрешают или отклоняют с причиной.
</details>

<details><summary>2. Чем Kyverno отличается от Gatekeeper?</summary>

Kyverno описывает политики на YAML, Gatekeeper — на Rego. Kyverno проще для джуна, Gatekeeper гибче и чаще встречается в зрелых платформах.
</details>

<details><summary>3. Что делает `validationFailureAction`?</summary>

`Audit` пишет нарушение в PolicyReport, объект создаётся; `Enforce` возвращает отказ.
</details>

<details><summary>4. Почему начинают с Audit?</summary>

Enforce сразу останавливает деплой и может задеть системные компоненты. Audit показывает реальную картину и список того, что чинить.
</details>

<details><summary>5. Как запретить `:latest`?</summary>

Правилом `pattern` с `image: "!*:latest"`. Проверять нужно `Pod`, потому что `Deployment` создаёт поды.
</details>

<details><summary>6. Почему `failurePolicy: Fail` опасен?</summary>

Если webhook недоступен, API-сервер отклоняет все объекты, включая те, которыми чинят кластер.
</details>

<details><summary>7. Политика проверяет существующие объекты?</summary>

Нет: только создание и обновление. Старые объекты правят или пересоздают отдельно.
</details>

<details><summary>8. Что такое `verifyImages`?</summary>

Правило Kyverno, проверяющее подпись cosign и/или attestation до допуска пода; проверка идёт по digest и по ключу из политики.
</details>

<details><summary>9. Как протестировать политику без кластера?</summary>

`kyverno apply policy.yaml --resource pod.yaml` или `kyverno test .` с набором манифестов — шаг CI, который ловит регрессии.
</details>

<details><summary>10. Что будет, если политика требует limits, а их нет?</summary>

При `Enforce` под не создастся, ошибка вернётся автору манифеста; при `Audit` под создастся, а нарушение попадёт в отчёт.
</details>

---

## 8. Критерий готовности

- [ ] Объясняю путь объекта через admission и роль validating webhook.
- [ ] Kyverno установлен, поды `Running`, CRD на месте.
- [ ] Политика `disallow-latest` в Audit показала нарушение в `PolicyReport`.
- [ ] После Enforce под с `:latest` отклонён, с тегом — создан.
- [ ] `require-secure` требует non-root, `allowPrivilegeEscalation: false` и limits.
- [ ] `verifyImages` пропускает подписанный образ и отклоняет неподписанный.
- [ ] `kyverno apply`/`kyverno test` проверяют политику без кластера.
- [ ] Разобрал поломку «Enforce сломал деплой» и вернул кластер в работу.

**Дальше:** [11.4. Безопасность Kubernetes](04-k8s-security.md) — RBAC, Pod Security Standards и default-deny NetworkPolicy.
