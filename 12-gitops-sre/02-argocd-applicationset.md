# 12.2. ApplicationSet, Projects и секреты

**5 часов · один шаблон на три окружения и почему пароль не лежит в Git открытым текстом**

---

## 1. Зачем это

Один Application — это один сервис в одном окружении. В реальности их минимум три: dev, stage, prod. Если копировать YAML, в stage окажется включён `prune`, в prod забыт `selfHeal`. ApplicationSet размножает одинаковые приложения по окружениям из одного шаблона, а AppProject ограничивает, куда каждая команда имеет право деплоить.

Третья задача — секреты. GitOps требует, чтобы в Git было всё, но пароль базы в Git — утечка. Значит, в Git лежит либо ссылка на секрет, либо зашифрованное значение. Отсюда Sealed Secrets, SOPS и External Secrets; выбор между ними — вопрос модели угроз.

Спрашивают: «как деплоить в три окружения без копипасты», «где секреты в GitOps», «зачем AppProject, если есть namespace». После урока у вас ApplicationSet, проект с RBAC и запечатанный секрет.

---

## 2. Теоретический базис

### Генераторы

ApplicationSet создаёт `Application` по шаблону и списку параметров. Параметры даёт генератор:

| Генератор | Что порождает | Применение |
|---|---|---|
| `list` | явный список | фиксированные окружения |
| `git` (directories) | элемент на каталог | `envs/dev`, `envs/stage`, `envs/prod` |
| `git` (files) | элемент на JSON/YAML | values-файлы |
| `cluster` | элемент на кластер | мультикластер |
| `matrix` | произведение генераторов | окружение × кластер |
| `merge` | слияние параметров | база + переопределения |

`goTemplate: true` включает Go-шаблоны; по умолчанию работает fasttemplate. Смешивать синтаксисы нельзя.

### Мультиокружения

Правило: **чарт один, values разные**. Манифесты живут в `charts/demo`, окружения — в `envs/<env>/values.yaml`. ApplicationSet находит каталоги и создаёт приложение на каждый.

```yaml
spec:
  goTemplate: true
  generators:
    - git:
        repoURL: https://github.com/<owner>/gitops-sre.git
        revision: main
        directories: [{path: envs/*}]
  template:
    metadata: {name: 'demo-{{.path.basename}}'}
    spec:
      project: demo
      sources:
        - {repoURL: https://github.com/<owner>/gitops-sre.git, targetRevision: main,
           path: charts/demo, helm: {valueFiles: ["$values/envs/{{.path.basename}}/values.yaml"]}}
        - {repoURL: https://github.com/<owner>/gitops-sre.git, targetRevision: main, ref: values}
      destination:
        {server: https://kubernetes.default.svc, namespace: 'demo-{{.path.basename}}'}
      syncPolicy:
        automated: {prune: true, selfHeal: true}
        syncOptions: [CreateNamespace=true]
```

`ref: values` — второй источник только для чтения values. Это надёжнее, чем `valueFiles: ../../envs/...`: путь не выходит за границы чарта.

### Projects и RBAC

`AppProject` — граница деплоя: разрешённые репозитории, namespace и кластеры, cluster-scoped ресурсы, окна sync.

```yaml
spec:
  sourceRepos: ["https://github.com/<owner>/gitops-sre.git"]
  destinations: [{server: https://kubernetes.default.svc, namespace: "demo-*"}]
  clusterResourceWhitelist: [{group: "", kind: Namespace}]
  syncWindows: [{kind: deny, schedule: "0 22 * * *", duration: 2h, namespaces: ["demo-prod"]}]
```

RBAC — в `argocd-rbac-cm`: `p` задаёт «роль → ресурс → действие → объект», `g` привязывает группу SSO к роли.

```yaml
policy.default: role:readonly
policy.csv: |
  p, role:dev, applications, get, demo/*, allow
  p, role:dev, applications, sync, demo/*, allow
  g, team-demo, role:dev
```

### Sync waves и hooks

Волна — аннотация `argocd.argoproj.io/sync-wave` с целым числом. Argo применяет волны по возрастанию и ждёт `Healthy` между ними.

| Волна | Что кладут |
|---|---|
| `-2` | namespace, CRD |
| `-1` | ConfigMap, Secret, ServiceAccount |
| `0` | Deployment/Rollout, Service |
| `1` | Job миграции |
| `2` | smoke-тест |

**Хуки** привязаны к фазе: `PreSync` (до применения), `PostSync` (после), `SyncFail` (при ошибке). Они не входят в состояние приложения и удаляются по `hook-delete-policy`. Аннотация ставится на `metadata` самого объекта, а не в `spec.template` — иначе порядок не работает.

### Секреты

| Подход | Где значение | Плюс | Минус |
|---|---|---|---|
| **Sealed Secrets** | зашифровано в Git | без внешнего хранилища | ключ контроллера = все секреты |
| **SOPS + age/KMS** | зашифровано в Git | гибко, аудит | нужен плагин или расшифровка |
| **External Secrets** | в Vault/облаке | ротация централизована | нужен внешний сервис и права |

Base64 — кодирование, а не шифрование: `base64 -d` показывает пароль. В учебном стенде используем Sealed Secrets: он показывает главную идею — в Git лежит объект, бесполезный без приватного ключа кластера.

---

## 3. Команды и синтаксис

| Команда / поле | Что делает |
|---|---|
| `kubectl apply -f applicationset.yaml` | создаёт набор, контроллер порождает Application |
| `kubectl -n argocd get applicationsets` | список наборов |
| `kubectl -n argocd get applications -l app.kubernetes.io/instance=demo-envs` | приложения набора |
| `argocd appset get demo-envs` | состояние генераторов |
| `spec.template.metadata.name` | имя Application, должно быть уникальным |
| `spec.template.spec.sources[].ref` | метка для `$values` |
| `kubectl -n argocd get appproject demo -o yaml` | границы проекта |
| `argocd account can-i sync applications demo/prod` | проверка права |
| `argocd.argoproj.io/sync-wave` | порядок применения |
| `argocd.argoproj.io/hook` | фаза хука |
| `kubeseal --format yaml < secret.yaml` | шифрует Secret публичным ключом |

---

## 4. Лабораторная работа

### Шаг 1. Чарт и окружения

```bash
cd ~/gitops-sre
kubectl -n argocd delete application demo --cascade=foreground 2>/dev/null || true
mkdir -p charts/demo/templates envs/{dev,stage,prod}
git mv apps/demo/*.yaml charts/demo/templates/ 2>/dev/null || true
printf 'apiVersion: v2\nname: demo\nversion: 0.1.0\n' > charts/demo/Chart.yaml
for e in dev stage prod; do
  n=$([ "$e" = prod ] && echo 3 || echo 1)
  printf 'replicaCount: %s\nimage: {tag: sha-<sha>}\n' "$n" > "envs/$e/values.yaml"
done
git add . && git commit -m "envs and chart" && git push
```

**Проверка:** `find charts envs -type f` — чарт и три values.

### Шаг 2. AppProject и ApplicationSet

```bash
kubectl apply -f - <<'EOF'
apiVersion: argoproj.io/v1alpha1
kind: AppProject
metadata: {name: demo, namespace: argocd}
spec:
  sourceRepos: ["https://github.com/<owner>/gitops-sre.git"]
  destinations: [{server: https://kubernetes.default.svc, namespace: "demo-*"}]
---
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata: {name: demo-envs, namespace: argocd}
spec:
  goTemplate: true
  generators:
    - git: {repoURL: "https://github.com/<owner>/gitops-sre.git", revision: main,
            directories: [{path: envs/*}]}
  template:
    metadata: {name: 'demo-{{.path.basename}}'}
    spec:
      project: demo
      sources:
        - {repoURL: "https://github.com/<owner>/gitops-sre.git", targetRevision: main,
           path: charts/demo, helm: {valueFiles: ["$values/envs/{{.path.basename}}/values.yaml"]}}
        - {repoURL: "https://github.com/<owner>/gitops-sre.git", targetRevision: main, ref: values}
      destination: {server: https://kubernetes.default.svc, namespace: 'demo-{{.path.basename}}'}
      syncPolicy: {automated: {prune: true, selfHeal: true}, syncOptions: [CreateNamespace=true]}
EOF
kubectl -n argocd get applications -l app.kubernetes.io/instance=demo-envs
```

**Проверка:** три Application, все `Synced`; в `demo-prod` три пода.

### Шаг 3. Sync wave

```bash
cat > charts/demo/templates/configmap.yaml <<'EOF'
apiVersion: v1
kind: ConfigMap
metadata:
  name: demo-config
  annotations: {argocd.argoproj.io/sync-wave: "-1"}
data: {LOG_LEVEL: info}
EOF
git add . && git commit -m "config wave -1" && git push
argocd app get demo-prod --refresh
```

**Проверка:** в UI `ConfigMap` применяется до `Deployment`; после sync конфиг существует раньше подов.

### Шаг 4. PreSync-хук

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: demo-migrate
  annotations:
    argocd.argoproj.io/hook: PreSync
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
spec:
  backoffLimit: 1
  template:
    spec:
      restartPolicy: Never
      containers:
        - {name: migrate, image: "ghcr.io/<owner>/demo:sha-<sha>",
           command: ["sh", "-c", "echo migrate && sleep 2"]}
```

**Проверка:** во время sync `kubectl -n demo-prod get jobs` показывает Job, `argocd app get` — фазу `PreSync`; после успеха Job удаляется.

### Шаг 5. Sealed Secret

```bash
helm repo add sealed-secrets https://bitnami-labs.github.io/sealed-secrets
helm install sealed-secrets sealed-secrets/sealed-secrets -n kube-system
kubectl -n demo-prod create secret generic db --from-literal=password='S3cret' --dry-run=client -o yaml > /tmp/db.yaml
kubeseal --format yaml < /tmp/db.yaml > charts/demo/templates/sealed-db.yaml
rm /tmp/db.yaml && git add charts/demo/templates/sealed-db.yaml && git commit -m "seal db" && git push
```

**Проверка:** `kubectl -n demo-prod get sealedsecret db` — `True`; `kubectl -n demo-prod get secret db -o jsonpath='{.data.password}' | base64 -d` даёт `S3cret`; в Git только `encryptedData`.

### Шаг 6. RBAC

```bash
kubectl -n argocd patch cm argocd-rbac-cm --type merge -p '{"data":{"policy.csv":"p, role:dev, applications, sync, demo/*, allow\ng, team-demo, role:dev\n","policy.default":"role:readonly"}}'
kubectl -n argocd rollout restart deploy/argocd-server
kubectl -n argocd get cm argocd-rbac-cm -o jsonpath='{.data.policy\.csv}'
```

**Проверка:** в policy есть `role:dev` и `demo/*`; полную проверку делают входом пользователя с этой ролью.

---

## 5. Частые ошибки новичков

1. **Копировать Application.** Файлы расходятся за месяц.
2. **Смешивать движки шаблонов.** Имена рендерятся пустыми.
3. **Неуникальное имя в шаблоне.** Два генератора дают `demo-dev`, контроллер ругается на duplicate.
4. **`valueFiles: ../../...`.** Путь за границы чарта ломает рендер.
5. **Волна на `spec.template`.** Аннотация должна быть на объекте верхнего уровня.
6. **Ждать, что `PreSync`-Job останется.** Он удаляется по политике.
7. **Считать base64 шифрованием.** Пароль декодируется одной командой.
8. **Переносить SealedSecret.** Другой ключ — секрет не расшифруется.
9. **RBAC по `*`.** `applications, *, *` разрешает всё.

---

## 6. Сломай и почини

### Поломка 1: ApplicationSet создал дубли

```bash
kubectl -n argocd get applications -l app.kubernetes.io/instance=demo-envs
kubectl -n argocd describe applicationset demo-envs | tail -20
```

**Симптом:** два `demo-dev` или ошибка `Application ... already exists and is not owned by ApplicationSet`.

**Разбор:** имя в шаблоне не уникально или Application с таким именем создан руками. ApplicationSet не усыновляет чужие объекты.

**Лечение:** уникальное имя (хеш пути), удалить осиротевший Application, дождаться пересоздания. Проверка: `argocd appset get demo-envs` — три приложения без ошибок.

### Поломка 2: sync wave не соблюдает порядок

```bash
kubectl -n demo-prod get deploy demo -o yaml | grep -n sync-wave
argocd app get demo-prod --refresh
```

**Симптом:** миграция стартует раньше Postgres или ConfigMap появляется после Deployment.

**Разбор:** аннотация стоит в `spec.template`, а не в `metadata`; либо у ресурсов одна волна; либо предыдущая волна не становится `Healthy`, и Argo ждёт её.

**Лечение:** перенести аннотацию на верхний объект, развести волны (`-1`, `0`, `1`), проверить здоровье предыдущей волны.

---

## 7. Контрольные вопросы

<details><summary>1. Зачем ApplicationSet, если можно создать три Application?</summary>

Шаблон и генератор держат окружения одинаковыми: меняется один values-файл, а не три YAML.
</details>

<details><summary>2. Что делает git-генератор с `directories`?</summary>

Находит каталоги по маске и создаёт элемент на каждый, передавая `path` и `path.basename`.
</details>

<details><summary>3. Зачем `ref: values`?</summary>

Чтобы брать values из другого каталога через `$values`, не выходя за границы чарта и не дублируя репозиторий.
</details>

<details><summary>4. Чем AppProject отличается от namespace?</summary>

Namespace изолирует объекты, AppProject задаёт границы деплоя в Argo: репозитории, namespace, cluster-scoped ресурсы и окна sync.
</details>

<details><summary>5. Что такое sync wave?</summary>

Аннотация с числом: ресурсы применяются от меньшей волны к большей, между волнами Argo ждёт здоровья. Внутри волны порядок не гарантирован.
</details>

<details><summary>6. Чем хук отличается от волны?</summary>

Волна упорядочивает постоянные ресурсы. Хук привязан к фазе синхронизации и может быть удалён после выполнения; в состояние приложения он не входит.
</details>

<details><summary>7. Почему base64 в Secret — не шифрование?</summary>

Любой с доступом к манифесту декодирует его одной командой. Secret в etcd без encryption at rest тоже не защищён.
</details>

<details><summary>8. Как Sealed Secrets защищает секрет?</summary>

Значение шифруется публичным ключом контроллера, расшифровать может только приватный ключ кластера. В Git — `encryptedData`.
</details>

<details><summary>9. Почему секрет, созданный kubectl, ломает GitOps?</summary>

Он не описан в Git: Argo о нём не знает, при `prune` или пересоздании namespace он исчезнет, а `selfHeal` может его затереть.
</details>

<details><summary>10. Что проверять, если ApplicationSet не создаёт приложения?</summary>

`argocd appset get`, события `describe applicationset`, доступность репозитория из repo-server, уникальность имён и права проекта на namespace.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил, зачем генератор и чем он лучше копии.
- [ ] Разложил чарт и values по трём окружениям без дублирования манифестов.
- [ ] Создал ApplicationSet и получил три Application.
- [ ] Настроил AppProject с ограничениями.
- [ ] Показал sync wave и PreSync-хук, объяснил разницу.
- [ ] Запечатал секрет и увидел расшифрованный Secret.
- [ ] Проверил RBAC через `argocd account can-i`.
- [ ] Разобрал обе поломки.

**Дальше:** [12.3. Progressive delivery: Argo Rollouts](03-progressive-delivery.md).
