# 9.10. Helm: чарт, values и релизы

**7 часов · из десяти YAML в один `helm install` и обратно одной командой**

---

## 1. Зачем это

К девятому уроку у вас два десятка манифестов, и они отличаются для dev и prod тремя значениями. Держать две копии — гарантированная рассинхронизация. Helm превращает набор манифестов в **параметризованный пакет**: шаблоны плюс `values.yaml`, где меняются только отличия.

Второе, что даёт Helm и что важнее шаблонов, — **релизы**. Каждый `install`/`upgrade` создаёт ревизию с полным снимком сгенерированных манифестов. `helm rollback` возвращает предыдущую ревизию одной командой, и это работает даже если вы уже не помните, что там было. `kubectl apply` такого не умеет.

Спрашивают: «чем Helm отличается от kustomize», «что такое `_helpers.tpl` и зачем он», «как откатить релиз», «почему `helm upgrade` падает на immutable field». Ответы — ниже, с практикой в локальном кластере.

---

## 2. Теоретический базис

### Структура чарта

```text
k8s-app/
  Chart.yaml            # имя, версия чарта, appVersion, зависимости
  values.yaml           # значения по умолчанию
  values-dev.yaml       # оверрайды окружения
  templates/
    _helpers.tpl        # именованные шаблоны: имена, метки, селекторы
    deployment.yaml  service.yaml  ingress.yaml
    hpa.yaml  pdb.yaml  configmap.yaml  secret.yaml
    NOTES.txt           # что печатать после установки
```

`Chart.yaml` содержит `version` (версия чарта, semver) и `appVersion` (версия приложения). Это разные вещи: чарт может обновиться без смены приложения и наоборот. `dependencies` описывает подчарты (`postgresql`, `redis`), они скачиваются в `charts/` через `helm dependency update`.

### Шаблоны и values

Шаблоны — Go templates с функциями Sprig. Значения доступны как `.Values`, метаданные релиза — `.Release` (`.Name`, `.Namespace`, `.Revision`), чарт — `.Chart`. Встроенные объекты кластера — `.Capabilities` (`.KubeVersion`, `.APIVersions`).

`{{ .Values.image.repository }}:{{ .Values.image.tag }}` подставляет значение. `{{ .Values.replicas | default 2 }}` — значение по умолчанию, если ключ пуст. `{{ include "k8s-app.labels" . | nindent 4 }}` вставляет именованный шаблон с отступом в 4 пробела — `nindent` это `indent` с переводом строки.

Главная ошибка новичка — `toYaml` без `nindent`: YAML получается с нулевым отступом и ломается.

### _helpers.tpl

Это не файл «для красоты», а способ не дублировать три вещи: имя ресурса, метки и селектор. Селектор обязан совпадать у Deployment и Service, иначе сервис не найдёт поды; `include` гарантирует совпадение, ручное копирование — нет. Внутри — `define` с именем шаблона, снаружи — `include "имя" . | nindent N`.

Дефис в `{{-` и `-}}` съедает пробелы и переводы строк вокруг блока — без него в YAML появляются пустые строки в неожиданных местах.

### Релизы, ревизии, хуки

Релиз — это экземпляр чарта в namespace с именем. Состояние релиза Helm хранит в Secret (`sh.helm.release.v1.<name>.v<revision>`), поэтому `helm list` не требует отдельной БД. `helm history` показывает ревизии, `helm rollback <name> <revision>` возвращает одну из них, `helm get manifest` — что именно было применено.

Хуки (`pre-install`, `post-install`, `pre-upgrade`, `pre-delete`, `test`) — Job или Pod с аннотацией `helm.sh/hook`, который выполняется в нужный момент: миграции БД перед обновлением, smoke-тест после установки. `helm.sh/hook-delete-policy` решает, удалять ли объект хука после успеха.

### Helm или kustomize

Helm — шаблоны с логикой, релизы, хуки, зависимости; хорош для многих окружений и публикации чарта. Kustomize — наложение оверрайдов без логики, встроен в `kubectl -k`; хорош для правки чужого YAML, но не даёт хуков и версионирования.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `helm create k8s-app` | генерирует скелет чарта с примерами шаблонов |
| `helm template . -f values-dev.yaml` | рендерит YAML локально, ничего не устанавливая |
| `helm lint .` | проверяет структуру чарта и значения |
| `helm install app ./k8s-app -n demo --create-namespace` | создаёт релиз и объекты, печатает NOTES |
| `helm upgrade app ./k8s-app -f values-prod.yaml --install` | обновляет или ставит, если релиза нет |
| `helm upgrade --dry-run --debug` | показывает рендер и diff без применения |
| `helm rollback app 1` | возвращает ревизию 1 и создаёт новую ревизию |
| `helm history app` | список ревизий с описанием и статусом |
| `helm get manifest app` | что реально применено в текущей ревизии |
| `helm get values app` | значения, с которыми установлен релиз |
| `helm dependency update` | скачивает подчарты в `charts/` по `Chart.yaml` |
| `helm.sh/hook: pre-upgrade` | объект выполняется перед обновлением |
| `helm uninstall app` | удаляет объекты релиза (историю — с `--keep-history`) |

---

## 4. Лабораторная работа

### Шаг 1. Скелет и первый рендер

```bash
kubectl create namespace demo
mkdir -p ~/k8s-app && cd ~/k8s-app
helm create k8s-app && cd k8s-app
rm -rf templates/*.yaml templates/tests
helm template app . --set image.repository=nginx --set image.tag=1.27-alpine | head -20
```

**Проверка:** `helm template` печатает YAML без ошибок — пока только `NOTES.txt` и `_helpers.tpl` остались.

### Шаг 2. values, helpers, Deployment

```bash
cat > values.yaml <<'EOF'
replicaCount: 2
image:
  repository: nginx
  tag: "1.27-alpine"
  pullPolicy: IfNotPresent
service:
  port: 80
resources:
  requests: {cpu: 50m, memory: 64Mi}
  limits: {memory: 128Mi}
env: dev
EOF
cat > templates/_helpers.tpl <<'EOF'
{{- define "k8s-app.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- define "k8s-app.labels" -}}
app.kubernetes.io/name: {{ include "k8s-app.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}
{{- define "k8s-app.selectorLabels" -}}
app.kubernetes.io/name: {{ include "k8s-app.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}
EOF
cat > templates/deployment.yaml <<'EOF'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ include "k8s-app.name" . }}
  labels:
    {{- include "k8s-app.labels" . | nindent 4 }}
spec:
  replicas: {{ .Values.replicaCount }}
  selector:
    matchLabels:
      {{- include "k8s-app.selectorLabels" . | nindent 6 }}
  template:
    metadata:
      labels:
        {{- include "k8s-app.selectorLabels" . | nindent 8 }}
    spec:
      containers:
        - name: {{ .Chart.Name }}
          image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
EOF
helm template app . -f values.yaml | grep -E 'image:|replicas:'
```

**Проверка:** в рендере `replicas: 2` и `image: "nginx:1.27-alpine"`.

### Шаг 3. Service и Ingress

```bash
cat > templates/service.yaml <<'EOF'
apiVersion: v1
kind: Service
metadata:
  name: {{ include "k8s-app.name" . }}
  labels:
    {{- include "k8s-app.labels" . | nindent 4 }}
spec:
  type: ClusterIP
  ports:
    - port: {{ .Values.service.port }}
      targetPort: 80
  selector:
    {{- include "k8s-app.selectorLabels" . | nindent 4 }}
EOF
cat > templates/ingress.yaml <<'EOF'
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: {{ include "k8s-app.name" . }}
spec:
  ingressClassName: nginx
  rules:
    - host: {{ .Values.env }}.app.local
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: {{ include "k8s-app.name" . }}
                port:
                  number: {{ .Values.service.port }}
EOF
helm template app . | grep -E 'host:|kind:'
```

**Проверка:** в рендере видны `Ingress`, `Service`, `Deployment`; хост — `dev.app.local`.

### Шаг 4. Установка и оверрайд окружения

```bash
printf 'env: prod\nreplicaCount: 3\n' > values-prod.yaml
helm install app . -n demo
kubectl -n demo get deploy,svc,ingress
helm list -n demo
```

**Проверка:** ресурсы созданы, `helm list` показывает `app` со статусом `deployed`, `REVISION 1`.

### Шаг 5. Upgrade и rollback

```bash
helm upgrade app . -n demo -f values-prod.yaml
kubectl -n demo get deploy k8s-app -o jsonpath='{.spec.replicas} {.spec.template.spec.containers[0].image}'; echo
helm history app -n demo
helm rollback app 1 -n demo
kubectl -n demo get deploy k8s-app -o jsonpath='{.spec.replicas} {.spec.template.spec.containers[0].image}'; echo
```

**Проверка:** после upgrade — `3` реплики; после rollback — снова `2`, и `helm history` показывает ревизию 3 с пометкой `rollback`.

### Шаг 6. Хук миграции

```bash
cat > templates/migrate-hook.yaml <<'EOF'
apiVersion: batch/v1
kind: Job
metadata:
  name: {{ include "k8s-app.name" . }}-migrate
  annotations:
    helm.sh/hook: pre-upgrade
    helm.sh/hook-delete-policy: before-hook-creation
spec:
  backoffLimit: 0
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: migrate
          image: busybox:1.36
          command: ["sh", "-c", "echo migrate; sleep 2"]
EOF
helm upgrade app . -n demo -f values-prod.yaml --set image.tag=1.27-alpine
kubectl -n demo get jobs
```

**Проверка:** перед обновлением отработал Job, `helm history` показывает успешную ревизию.

### Шаг 7. Уборка

```bash
helm uninstall app -n demo
kubectl delete namespace demo --wait=false
```

---

## 5. Частые ошибки новичков

1. **`helm upgrade` без `--install`.** Первый деплой в чистое окружение падает: релиза нет.
2. **Менять `selector` в Deployment через values.** Поле неизменяемо: `upgrade` падает, лечится переустановкой или миграцией.
3. **`toYaml` без `nindent`.** YAML с нулевым отступом: `helm template` печатает мусор и падает на парсинге.
4. **Дублировать метки руками в Deployment и Service.** Селектор разъезжается, сервис без Endpoints.
5. **`image.tag` без кавычек при `1.27`.** YAML прочитает как число `1.27`, и тег станет другим.
6. **Хранить секреты в `values.yaml` в git.** Используйте `--set` из CI-переменных, `sops` или ESO.
7. **`helm delete` без `--keep-history`.** История ревизий пропадает, откатиться некуда.
8. **Хук без `hook-delete-policy`.** Job остаётся и мешает следующему `upgrade`.
9. **`helm template` без `-f`.** Проверили дефолтные значения, а в кластер ушли прод-оверрайды.
10. **`helm upgrade --force`.** Пересоздаёт объекты там, где это ломает состояние.

---

## 6. Сломай и почини

### Поломка 1: `helm upgrade` падает на immutable field

```bash
kubectl create namespace demo
helm install app ./k8s-app -n demo
helm upgrade app ./k8s-app -n demo \
  --set fullnameOverride=other --set image.tag=1.26
```

**Симптом:** `Error: UPGRADE FAILED: cannot patch "k8s-app" with kind Deployment: Deployment.apps "k8s-app" is invalid: spec.selector: Invalid value: ... field is immutable`.

**Разбор:** смена имени чарта через `fullnameOverride` поменяла `app.kubernetes.io/name` в селекторе. `spec.selector` у Deployment неизменяем — это защита от «подов, которые никто не найдёт». Helm пытается патчить существующий объект и получает отказ.

**Лечение:** не менять поля, участвующие в селекторе, при живом релизе. Правильный путь — новый релиз с другим именем (`helm install app2`), затем `helm uninstall app`. Если менять нечего, `helm uninstall` + `helm install` (с потерей пода, но это осознанно). Проверять заранее: `helm template` и `helm diff upgrade`, если плагин установлен.

### Поломка 2: обновили values, а кластер не изменился

```bash
kubectl create namespace demo 2>/dev/null
helm install app ./k8s-app -n demo
helm upgrade app ./k8s-app -n demo --set image.tag=1.28
kubectl -n demo get deploy k8s-app -o jsonpath='{.spec.template.spec.containers[0].image}'; echo
helm get values app -n demo
```

**Симптом:** образ остался прежним, хотя `upgrade` прошёл без ошибок.

**Разбор:** в шаблоне тег подставляется не из `.Values.image.tag`, а из `.Chart.AppVersion`, либо в `values.yaml` ключ называется иначе (`image.tagName`). Helm применил то, что отрендерил, и не заметил расхождения. Проверяется только `helm template` с теми же `-f` и `--set`.

**Лечение:** `helm template app ./k8s-app -f values.yaml --set image.tag=1.28 | grep image:` — увидеть реальный рендер. Исправлять шаблон, а не values. Правило: **любое изменение проверять `helm template` до `upgrade`**, это секунда работы.

---

## 7. Контрольные вопросы

<details><summary>1. Что Helm добавляет к обычным манифестам?</summary>

Шаблонизацию (одни манифесты на много окружений) и релизы с историей ревизий, откатом и хуками. Шаблоны вторичны: главное — управление релизом.
</details>

<details><summary>2. Чем `version` отличается от `appVersion` в Chart.yaml?</summary>

`version` — версия чарта (semver), `appVersion` — версия приложения внутри. Они могут меняться независимо.
</details>

<details><summary>3. Зачем `_helpers.tpl`?</summary>

Чтобы имя и метки определялись в одном месте: селектор Deployment и Service обязан совпадать, а `include` гарантирует это лучше копирования.
</details>

<details><summary>4. Что делает `nindent 4`?</summary>

Добавляет перевод строки и отступ в 4 пробела. Нужен, чтобы вставленный блок YAML оказался на правильном уровне вложенности.
</details>

<details><summary>5. Где Helm хранит состояние релиза?</summary>

В Secret с именем `sh.helm.release.v1.<release>.v<revision>` в namespace релиза. Поэтому `helm list` работает без внешней БД.
</details>

<details><summary>6. Как откатиться на предыдущую версию?</summary>

`helm rollback <release> <revision>` или `helm rollback <release>` (предыдущая). Откат создаёт новую ревизию с содержимым указанной.
</details>

<details><summary>7. Чем `helm template` полезен до установки?</summary>

Показывает ровно тот YAML, который уйдёт в кластер, с учётом всех `-f` и `--set`. Это единственный способ поймать ошибку шаблона локально.
</details>

<details><summary>8. Что такое хук и когда он нужен?</summary>

Объект с аннотацией `helm.sh/hook`, выполняемый в заданной точке релиза. Типичный пример — Job миграции БД в `pre-upgrade`.
</details>

<details><summary>9. Почему `helm upgrade` падает на `spec.selector`?</summary>

Поле неизменяемо: поды со старыми метками остались бы без владельца. Лечится не патчем, а новой установкой или удалением релиза.
</details>

<details><summary>10. Когда kustomize лучше Helm?</summary>

Когда нужны оверрайды чужого YAML без шаблонной логики и зависимостей. Kustomize читается проще, встроен в `kubectl -k`, но не даёт хуков и версионирования.
</details>

---

## 8. Критерий готовности

- [ ] Создал чарт и объяснил назначение каждого каталога.
- [ ] Написал `_helpers.tpl` и использовал `include` в трёх шаблонах.
- [ ] Проверил рендер через `helm template` до установки.
- [ ] Установил чарт и показал `helm list` со статусом `deployed`.
- [ ] Сделал `upgrade` с другим `-f` и увидел изменения в кластере.
- [ ] Сделал `rollback` и объяснил, что физически произошло.
- [ ] Добавил хук `pre-upgrade` и увидел его выполнение.
- [ ] Воспроизвёл ошибку immutable field и объяснил причину.
- [ ] Объяснил, чем Helm отличается от kustomize, и выбрал бы инструмент для своего проекта.

**Дальше:** [9.11. Отладка: 12 сценариев](11-debugging.md).
