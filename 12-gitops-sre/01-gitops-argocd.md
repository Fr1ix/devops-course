# 12.1. GitOps и Argo CD

**5 часов · как перестать деплоить руками и почему кластер сам забирает состояние из Git**

---

## 1. Зачем это

В М9 вы развернули Helm-чарт, в М6 собрали пайплайн с деплоем по SSH. Пока инженер один, это работает. В команде из пяти человек появляется другое: кто-то поправил `replicas` через `kubectl edit`, в проде крутится образ, которого нет в Git, откат — поиск коммита в логе CI, а на вопрос «что сейчас в проде» нет уверенного ответа.

Причина в модели: если кластер можно менять двумя путями, Git и руками, они разойдутся. GitOps оставляет один: Git — источник истины, кластер сам приводит себя к нему, каждый деплой — коммит с ревью, откат — `git revert`, дрейф виден и лечится.

Argo CD — самая распространённая реализация GitOps для Kubernetes. Спрашивают про pull и push, drift и self-heal, kubeconfig в CI, разницу OutOfSync и Degraded. После урока вы отвечаете на это с экрана кластера.

---

## 2. Теоретический базис

### Source of truth и дрейф

В декларативной системе есть желаемое состояние (манифесты) и наблюдаемое (API-сервер). GitOps добавляет третью точку: манифесты лежат в Git, и именно репозиторий объявлен истиной. Отсюда аудит и воспроизводимость: из любого коммита получается то же состояние.

Обратная сторона — **дрейф** (drift), расхождение Git и кластера. Он появляется не только от ошибок: HPA меняет `replicas`, вебхуки добавляют аннотации, операторы правят статусы. GitOps не запрещает дрейф, а делает его видимым и управляемым.

### Pull и push

| Аспект | Push (CI → кластер) | Pull (оператор в кластере) |
|---|---|---|
| Инициатор | пайплайн | контроллер |
| Доступ | kubeconfig/токен в CI | токен только на чтение Git |
| Сеть | кластер доступен из CI | достаточно исходящего HTTPS |
| Дрейф | не видит | видит и лечит |
| Отказ CI | деплой стоит | кластер живёт по последнему состоянию |

Push проще для VM и legacy, но в Kubernetes pull снимает главную проблему: конвейеру не нужны права на прод. CI отвечает за артефакт, GitOps — за доставку.

### Reconciliation loop

Application controller каждые три минуты (по умолчанию) и по webhook: читает `Application`, просит repo-server склонировать и отрендерить манифесты, сравнивает с API и применяет diff. Важно различать два статуса:

| Статус | Значения | Смысл |
|---|---|---|
| **Sync** | `Synced`, `OutOfSync`, `Unknown` | совпадают ли манифесты с кластером |
| **Health** | `Healthy`, `Progressing`, `Degraded`, `Suspended`, `Missing` | работают ли объекты |

`Synced + Degraded` — манифест применён, под падает. `OutOfSync + Healthy` — кто-то поправил кластер руками, сервис пока жив. Лечатся по-разному.

### Архитектура

`argocd-server` — API, UI и gRPC; `argocd-repo-server` клонирует Git и рендерит Helm/Kustomize; `argocd-application-controller` сравнивает и синхронизирует; `argocd-redis` кэширует манифесты; `argocd-applicationset-controller` создаёт Application по генераторам. Состояние — CRD `Application`, `AppProject`, `ApplicationSet` в etcd, а не SQL-база.

### Application

`Application` связывает репозиторий, путь и namespace: `source.repoURL`, `source.targetRevision`, `source.path`, `destination.server`, `destination.namespace`. `automated.prune` удаляет исчезнувшее из Git, `selfHeal` откатывает ручные правки, `CreateNamespace` создаёт namespace, `retry` повторяет при гонках.

### Diff и `ignoreDifferences`

Argo сравнивает нормализованные объекты: убирает default-поля, сортирует списки, игнорирует `status`. Некоторые поля меняет не Git, а контроллер: `replicas` под HPA, `data` секрета от External Secrets, `caBundle` вебхука. Для них:

```yaml
  ignoreDifferences:
    - group: apps
      kind: Deployment
      jsonPointers: [/spec/replicas]
```

Инструмент точечный. «Добавить всё, чтобы не было OutOfSync» отключает главную функцию GitOps.

### Drift, self-heal и prune

`selfHeal` возвращает только поля, описанные в Git; чего в манифесте нет, он не удаляет. Реакция — до трёх минут. `prune` опаснее: удаляет всё, что исчезло из Git. Защита — ревью, `PruneLast`, finalizer и бэкап.

Ту же pull-модель реализует Flux — другой набор контроллеров.

---

## 3. Команды и синтаксис

| Команда / поле | Что делает |
|---|---|
| `kubectl apply -n argocd -f install.yaml` | ставит компоненты Argo CD |
| `kubectl -n argocd get pods` | проверяет, что все поды `Running` |
| `kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' \| base64 -d` | начальный пароль admin |
| `kubectl port-forward -n argocd svc/argocd-server 8081:443` | открывает API локально |
| `argocd login localhost:8081 --username admin --password ... --insecure` | авторизует CLI |
| `argocd app list` | список приложений, sync и health |
| `argocd app diff demo` | расхождения Git и кластера |
| `argocd app sync demo` | применяет diff вручную |
| `argocd app history demo` | история синхронизаций |
| `argocd app rollback demo 3` | откат к ревизии истории (не Git) |
| `resources-finalizer.argocd.argoproj.io` | при удалении Application удаляет ресурсы |

---

## 4. Лабораторная работа

Стенд из М9: k3s в VirtualBox, ingress-nginx, образ приложения из М5–М6. Облако не нужно.

### Шаг 1. Репозиторий с манифестами

```bash
mkdir -p ~/gitops-sre/apps/demo && cd ~/gitops-sre
cat > apps/demo/deployment.yaml <<'EOF'
apiVersion: apps/v1
kind: Deployment
metadata: {name: demo}
spec:
  replicas: 2
  selector: {matchLabels: {app: demo}}
  template:
    metadata: {labels: {app: demo}}
    spec:
      containers:
        - name: app
          image: ghcr.io/<owner>/demo:sha-<sha>
          ports: [{containerPort: 8000}]
          readinessProbe:
            httpGet: {path: /health, port: 8000}
EOF
cat > apps/demo/service.yaml <<'EOF'
apiVersion: v1
kind: Service
metadata: {name: demo}
spec:
  selector: {app: demo}
  ports: [{port: 80, targetPort: 8000}]
EOF
git init -b main
git remote add origin https://github.com/<owner>/gitops-sre.git
git add . && git commit -m "demo: manifests" && git push -u origin main
```

**Проверка:** `git log --oneline` показывает коммит, репозиторий доступен по HTTPS.

### Шаг 2. Установка и вход

```bash
kubectl create namespace argocd
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/v2.12.3/manifests/install.yaml
kubectl -n argocd wait --for=condition=available deploy/argocd-server --timeout=300s
PASS=$(kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d)
kubectl port-forward -n argocd svc/argocd-server 8081:443 >/tmp/pf.log 2>&1 &
argocd login localhost:8081 --username admin --password "$PASS" --insecure
```

**Проверка:** пустой список без ошибки TLS.

### Шаг 3. Application и первый sync

```bash
mkdir -p argocd/applications
cat > argocd/applications/demo.yaml <<'EOF'
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: demo
  namespace: argocd
  finalizers: [resources-finalizer.argocd.argoproj.io]
spec:
  project: default
  source:
    repoURL: https://github.com/<owner>/gitops-sre.git
    targetRevision: main
    path: apps/demo
  destination: {server: https://kubernetes.default.svc, namespace: demo}
  syncPolicy:
    automated: {prune: true, selfHeal: true}
    syncOptions: [CreateNamespace=true]
EOF
kubectl apply -f argocd/applications/demo.yaml
argocd app get demo --refresh
```

**Проверка:** через 1–3 минуты `Synced`/`Healthy`, в `demo` два пода; `curl` на `/health` даёт `200`.

```bash
kubectl -n demo port-forward svc/demo 8082:80 >/tmp/demo-pf.log 2>&1 &
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8082/health
```

### Шаг 4. Изменение через Git

```bash
sed -i 's/replicas: 2/replicas: 3/' apps/demo/deployment.yaml
git commit -am "demo: scale to 3" && git push
argocd app diff demo
kubectl -n demo get pods -l app=demo
```

**Проверка:** diff показывает `replicas`, через несколько минут — три пода и `Synced`.

### Шаг 5. Дрейф и self-heal

```bash
kubectl -n demo scale deploy/demo --replicas=1
argocd app get demo --refresh | grep -E "Sync Status|Health Status"
sleep 180
kubectl -n demo get deploy demo -o jsonpath='{.spec.replicas}{"\n"}'
```

**Проверка:** сначала `OutOfSync`, затем `replicas: 3` и `Synced`; в истории — автосинхронизация.

### Шаг 6. Prune

```bash
git rm apps/demo/service.yaml && git commit -m "demo: remove service" && git push
kubectl -n demo get svc demo
```

**Проверка:** Service исчез, приложение `Synced`. Верните файл коммитом — Argo создаст Service снова.

---

## 5. Частые ошибки новичков

1. **Мутабельный тег.** `demo:latest` означает, что Git не описывает запущенное. Только `sha-<commit>` или digest.
2. **`automated` без понимания `prune`.** Argo удалит PVC и namespace, если они были под управлением.
3. **Ручные правки «на минуту».** selfHeal вернёт состояние посреди инцидента.
4. **`Synced` считают признаком работы.** Sync — про манифесты, health — про поды.
5. **Один Application на весь кластер.** Любой diff блокирует общий sync.
6. **Секреты открытым текстом в Git.** Утечка через клон, CI и историю.
7. **`ignoreDifferences` на всё.** Пропадает обнаружение дрейфа.
8. **Удаляют Application «посмотреть».** Finalizer удалит ресурсы приложения.
9. **Держат kubeconfig прода в CI.** Это push с максимальными правами.

---

## 6. Сломай и почини

### Поломка 1: Application в Unknown

```bash
kubectl -n argocd patch application demo --type merge \
  -p '{"spec":{"source":{"repoURL":"https://github.com/<owner>/wrong.git"}}}'
argocd app get demo --refresh
kubectl -n argocd logs deploy/argocd-repo-server --tail=20 | grep -iE "error|repository"
```

**Симптом:** `Unknown`, условие `ComparisonError`, в логах `repository not found` или `authentication required`.

**Разбор:** controller не получил манифесты. Причины: опечатка в URL, неверная ветка, приватный репозиторий без credentials, нет сети из repo-server.

**Лечение:** вернуть URL, проверить `argocd repo list`, при необходимости `argocd repo add`, затем `--refresh`. Проверка: `kubectl -n argocd exec deploy/argocd-repo-server -- git ls-remote <url>`.

### Поломка 2: self-heal не убирает ручную правку

```bash
kubectl -n demo set env deploy/demo EXTRA=1
argocd app get demo --refresh
sleep 240
kubectl -n demo get deploy demo -o jsonpath='{.spec.template.spec.containers[0].env}{"\n"}'
```

**Симптом:** `EXTRA` осталась при включённом selfHeal.

**Разбор:** либо selfHeal выключен (`spec.syncPolicy.automated.selfHeal`), либо поля нет в Git — Argo не знает, лишнее это или управляемое другим контроллером.

**Лечение:** описать `env` в Git целиком, включить `ServerSideApply=true` и `RespectIgnoreDifferences=true`. После коммита с `EXTRA` и удаления строки `argocd app diff` пуст, переменной нет.

---

## 7. Контрольные вопросы

<details><summary>1. Чем pull лучше push?</summary>

CI не имеет доступа к кластеру: обновляет Git, оператор внутри забирает изменение. Меньше прав у конвейера, работает при закрытом входящем доступе, кластер видит дрейф.
</details>

<details><summary>2. Что такое drift?</summary>

Расхождение Git и живого состояния. Появляется от ручных `kubectl`, HPA, вебхуков и операторов. Часть дрейфа легитимна, поэтому его делают видимым, а не запрещают.
</details>

<details><summary>3. Чем Sync отличается от Health?</summary>

Sync — совпадают ли манифесты (`Synced`/`OutOfSync`). Health — работают ли объекты (`Healthy`/`Progressing`/`Degraded`). Манифест может быть применён, а под — падать.
</details>

<details><summary>4. Что делает selfHeal?</summary>

Повторно применяет манифест из Git, возвращая описанные в нём поля. Поля, которых в Git нет, не удаляет. Реакция — до трёх минут.
</details>

<details><summary>5. Чем опасен prune?</summary>

Удаляет всё, что исчезло из Git. Ошибка в пути или ветке удаляет рабочие объекты, включая PVC. Защита — ревью, `PruneLast`, finalizer, бэкап.
</details>

<details><summary>6. Зачем finalizer на Application?</summary>

Каскадно удаляет ресурсы приложения при удалении Application. Без него остаётся мусор; с ним удаление приложения — опасная операция.
</details>

<details><summary>7. Почему CI не должен хранить kubeconfig прода?</summary>

Доступ к CI или запуск job (например, из форка на self-hosted раннере) даёт права на прод. В GitOps конвейеру достаточно писать в Git.
</details>

<details><summary>8. Почему diff пуст при OutOfSync?</summary>

Из-за `ignoreDifferences`, сравнения по другой ревизии/пути или расхождения в порядке применения. Смотреть `argocd app get -o yaml` и условия.
</details>

<details><summary>9. Как откатить деплой в GitOps?</summary>

`git revert`: Argo применит предыдущее состояние, история честная. `argocd app rollback` откатывает только кластер, Git остаётся новым — расхождение вернётся.
</details>

<details><summary>10. Когда `ignoreDifferences` оправдан?</summary>

Когда поле меняет другой контроллер: `replicas` под HPA, `data` от External Secrets, `caBundle` вебхука. Указывать конкретный ресурс и `jsonPointer`.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил pull и push и следствия для прав и сети.
- [ ] Различаю Sync и Health, привожу пример `Synced + Degraded`.
- [ ] Установил Argo CD v2.12+, зашёл в CLI и UI.
- [ ] Создал Application из Git и получил `Synced`/`Healthy`.
- [ ] Изменил Git и увидел автосинхронизацию без `kubectl apply`.
- [ ] Воспроизвёл drift через `kubectl scale` и возврат selfHeal.
- [ ] Показал prune на удалённом из Git ресурсе.
- [ ] Разобрал обе поломки и записал в журнал.

**Дальше:** [12.2. ApplicationSet, Projects и секреты](02-argocd-applicationset.md).
