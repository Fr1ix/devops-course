# М12. Troubleshooting: 12 проблем GitOps и SRE

Формат: **симптом → почему → что делать**. Все кейсы — на локальном стенде k3s + Argo CD + Rollouts + Prometheus. Команды выполняются из VM.

---

## 1. Argo CD показывает OutOfSync и не синхронизируется

**Симптом:** `argocd app get` показывает `OutOfSync`, кнопка Sync не помогает или завершается ошибкой; в `Conditions` — `ComparisonError` или `SyncError`. Webhook из GitHub не приходит, но и ручной sync не запускается.

**Почему:** четыре частые причины. Первая — приложение в ручном режиме (`syncPolicy.automated` отсутствует), и sync просто никто не запускал. Вторая — у repo-server нет доступа к репозиторию: приватный URL без credentials, истёкший токен, неверная ветка. Третья — права: пользователь или ServiceAccount не может `sync` в этот проект/namespace. Четвёртая — манифест невалиден или ссылается на отсутствующий CRD, поэтому применение падает. Webhook влияет только на скорость, а не на возможность sync: без него Argo опрашивает Git раз в три минуты.

**Что делать:**

```bash
argocd app get demo --refresh
argocd app diff demo
argocd repo list
kubectl -n argocd logs deploy/argocd-application-controller --tail=50 | grep -iE "error|forbidden"
kubectl -n argocd logs deploy/argocd-repo-server --tail=50 | grep -iE "error|auth"
argocd account can-i sync applications demo/prod
kubectl auth can-i create deployments -n demo-prod --as=system:serviceaccount:argocd:argocd-application-controller
```

Проверьте `spec.syncPolicy.automated` и `spec.project`. Для приватного репозитория добавьте credentials (`argocd repo add ... --username --password` или SSH-ключ) и проверьте доступ изнутри: `kubectl -n argocd exec deploy/argocd-repo-server -- git ls-remote <url>`. Для прав — выдайте роль в `argocd-rbac-cm` и проверьте `can-i`. Ошибку манифеста читайте в `argocd app sync demo` и `kubectl -n argocd logs`.

---

## 2. Application застрял в Progressing

**Симптом:** `Sync Status: Synced`, `Health Status: Progressing` висит часами; `argocd app wait` истекает по таймауту. Поды могут быть `Running`, но не `Ready`.

**Почему:** Argo считает здоровье по ресурсам. Deployment в процессе rollout, PVC в `Pending`, Job не завершён, Rollout стоит на бессрочной паузе, Ingress ждёт адрес, а кастомный ресурс не имеет health-проверки. Иногда причина в readinessProbe, который никогда не проходит, или в `imagePullBackOff`.

**Что делать:**

```bash
argocd app get demo -o yaml | yq '.status.resources[] | select(.health.status!="Healthy")'
kubectl -n demo-prod get pods,pvc,jobs
kubectl -n demo-prod describe pod <pod> | tail -30
kubectl -n demo-prod rollout status deploy/demo --timeout=60s
kubectl -n demo-prod get events --sort-by=.lastTimestamp | tail -20
kubectl argo rollouts get rollout demo -n demo-prod
```

Начните с ресурса, у которого health не `Healthy`: `describe` покажет `ImagePullBackOff`, `Pending` из-за нехватки ресурсов, `CrashLoopBackOff` или зависший PVC. Если это Rollout с `pause: {}` — нужен `kubectl argo rollouts promote demo -n demo-prod`. Если Job никогда не завершается — проверьте `backoffLimit` и команду. Для CRD без health-проверки добавьте `resource.customizations.health` в `argocd-cm`.

---

## 3. Sync wave ломает порядок

**Симптом:** миграция запускается раньше базы, ConfigMap появляется после Deployment, namespace создаётся позже ресурсов. В логах sync — `one or more objects failed to apply`.

**Почему:** аннотация `argocd.argoproj.io/sync-wave` стоит не на объекте, а внутри `spec.template` (у Deployment/Pod) — Argo её не видит. Либо у ресурсов одна волна, и они применяются параллельно. Либо ресурс предыдущей волны не становится `Healthy`, и Argo ждёт его, не переходя дальше. Отдельная причина — CRD: dry-run падает, пока CRD не установлен.

**Что делать:**

```bash
kubectl -n demo-prod get deploy demo -o yaml | grep -n sync-wave
kubectl -n demo-prod get configmap demo-config -o yaml | grep -n sync-wave
argocd app get demo --refresh
kubectl -n demo-prod get events --sort-by=.lastTimestamp | tail
```

Перенесите аннотацию в `metadata.annotations` верхнего объекта. Разведите волны: `-2` namespace/CRD, `-1` ConfigMap/Secret, `0` Deployment/Service, `1` Job миграции, `2` smoke-тест. Для CRD добавьте `argocd.argoproj.io/sync-options: SkipDryRunOnMissingResource=true`. Проверьте, что предыдущая волна действительно `Healthy`, а не `Progressing`: Argo ждёт её, и порядок «ломается» именно ожиданием.

---

## 4. Canary не продвигается: метрика пустая

**Симптом:** Rollout стоит на шаге `analysis`, `AnalysisRun` в `Running` или `Failed`, в `describe` — `no results` или пустой `result`. Вес не растёт, релиз висит.

**Почему:** Prometheus не отдаёт серию по запросу. Частые причины: ServiceMonitor не создан или не совпадает `port` с именем порта Service; приложение не отдаёт `/metrics`; NetworkPolicy блокирует scrape; в запросе метка `job="demo"`, а ServiceMonitor создаёт `job="demo-app"`; трафика нет, и `rate` пуст; `prometheusAddress` указывает не на тот Service.

**Что делать:**

```bash
kubectl argo rollouts get rollout demo -n demo-prod
kubectl -n demo-prod get analysisrun
kubectl -n demo-prod describe analysisrun <name> | tail -30
kubectl -n monitoring get servicemonitor demo -o yaml
kubectl -n monitoring get endpoints
kubectl -n demo-prod exec deploy/demo -- wget -qO- localhost:8000/metrics | head
```

Проверьте запрос вручную в Prometheus UI: `http_requests_total{job="demo"}`. Если пусто — исправьте `ServiceMonitor` (метки `release`, `port`, `path`), проверьте `kubectl -n monitoring get targets`. Если данные есть, но анализ пуст — сравните запрос в `AnalysisTemplate` с реальными метками. После исправления сделайте `kubectl argo rollouts abort demo -n demo-prod` и запустите релиз заново: анализ не перезапускается сам.

---

## 5. Алерт SLO не срабатывает

**Симптом:** ошибки явно есть, график 5xx растёт, но `ErrorBudgetBurnFast` остаётся `inactive`. Или алерт был `pending` и исчез, не дойдя до `firing`.

**Почему:** нет событий — `rate` по счётчику пуст, потому что трафика нет или метрика не scrape'ится. Окно не то: `for: 30m` при инциденте в 10 минут никогда не сработает. `PrometheusRule` не загружен: не совпала метка `release`, rules selector или namespace. Неверный порог: сравнивают долю ошибок с `0.001`, хотя SLO 99,9% требует `0.0144` для burn rate. Наконец, алерт может быть подавлен silence или inhibition.

**Что делать:**

```bash
kubectl -n monitoring get prometheusrule
kubectl -n monitoring get prometheus kube-prom-kube-prometheus-prometheus -o yaml | grep -A20 ruleSelector
kubectl -n monitoring port-forward svc/kube-prom-kube-prometheus-prometheus 9090:9090 &
curl -s localhost:9090/api/v1/rules | jq '.data.groups[].rules[] | select(.name=="ErrorBudgetBurnFast")'
curl -s localhost:9090/api/v1/query --data-urlencode 'query=(1 - slo:availability:ratio) / 0.001'
amtool alert query
amtool silence query
```

Убедитесь, что запрос возвращает число: если `result` пуст, алерт не сможет сработать. Проверьте `for` и окно `rate` — они должны быть короче инцидента. Для быстрого алерта используйте 1 час и 5 минут, для медленного — 6 часов и 30 минут. Проверьте, что правило реально загружено (`/api/v1/rules`), а не только применено в Git.

---

## 6. Постмортем без action items

**Симптом:** документ написан, таймлайн есть, а в таблице действий — «улучшить мониторинг», «провести беседу», «быть внимательнее». Владельцев и сроков нет.

**Почему:** разбор остановился на уровне «нужно лучше работать», а не на условиях, которые пропустили ошибку. Часто это следствие поиска виноватого: как только найден «виновный», анализ прекращается. Второй вариант — действия записали, но не назначили людей и не добавили проверку.

**Что делать:**

```bash
grep -A10 "Action items" ~/gitops-sre/postmortems/*.md
grep -nE "быть внимательнее|усилить контроль|провести беседу" ~/gitops-sre/postmortems/*.md
```

Перепишите каждое действие в проверяемое: «добавить в AnalysisTemplate проверку `http_requests_total` до релиза», «включить `failureLimit: 1` для canary», «добавить шаг проверки анализа в чек-лист релиза». У каждого — владелец-человек, срок, тип (prevent/detect/mitigate/process) и способ проверки. Заведите задачи в трекере и проверяйте их на ревью через месяц. Если действие нельзя проверить — это не действие.

---

## 7. Runbook устарел

**Симптом:** дежурный открывает runbook, выполняет команду — `NotFound` или команда меняет не тот namespace. Ссылка на дашборд ведёт в 404. В документе нет даты проверки.

**Почему:** изменились namespace, имя ресурса, версия CLI или адрес дашборда, а runbook остался. Никто не проверяет команды после рефакторинга. Дата `Last verified` отсутствует, поэтому старый документ выглядит актуальным.

**Что делать:**

```bash
grep -nE "kubectl|argocd|http" ~/gitops-sre/runbooks/*.md
kubectl config current-context
argocd app list
markdown-link-check ~/gitops-sre/runbooks/*.md
```

Выполните каждую команду на текущем стенде и исправьте её. Добавьте в начало namespace и контекст, полные имена ресурсов и ожидаемый результат. Поставьте `Last verified` и владельца. Настройте проверку ссылок в CI и прохождение runbook вслепую на game day. Устаревший runbook помечайте, а не удаляйте молча.

---

## 8. Chaos «убил» не то

**Симптом:** вместе с `demo-prod` перезапустились поды в `demo-dev` и `demo-stage`; в худшем случае — компоненты мониторинга. Эксперимент затронул больше, чем планировали.

**Почему:** в `selector` не указан `namespaces`, и Chaos Mesh выбрал все namespace с меткой `app: demo`. `mode: all` вместо `one` расширил область. Эксперимент с `scheduler` остался после окончания окна и продолжил убивать поды.

**Что делать:**

```bash
kubectl -n chaos-mesh get podchaos,networkchaos,stresschaos
kubectl -n chaos-mesh get podchaos demo-pod-kill -o yaml | grep -A10 selector
kubectl get pods -A -l app=demo
kubectl delete podchaos,networkchaos,stresschaos --all -n chaos-mesh
```

Остановите все эксперименты, затем сузьте `selector`: `namespaces: [demo-prod]`, `labelSelectors` с уникальной меткой, `mode: one`. Начинайте с малого радиуса и короткой длительности. Проверьте, что в кластере нет оставшихся CRD с `scheduler`. На будущее — отдельная метка для chaos-цели и ревью манифеста перед apply.

---

## 9. FinOps: счёт вырос в два раза

**Симптом:** сумма за месяц выросла, а количество подов и запросов почти не изменилось. Владелец не может объяснить, какая статья дала прирост.

**Почему:** типичные статьи — NAT/egress (новый внешний вызов), логи (включили debug, выросла кардинальность, увеличили retention), забытые диски и снапшоты, дубли окружений, LB без бэкенда, межзонный трафик, автоскейл, который не вернулся.

**Что делать:**

```bash
kubectl get pvc,pv -A
kubectl get svc -A
kubectl get pods -A -L owner,env,service
kubectl top pods -A --sort-by=memory | head
# в облаке: расход по сервисам за текущий и прошлый месяц, группировка по тегам
```

Сравните расход по категориям и тегам, найдите аномалию. Проверьте unattached-диски, старые снапшоты, зарезервированные IP, LB без бэкенда, retention логов и кардинальность метрик. Отключите debug, удалите лишнее, сузьте retention. Проверка: расход по категории вернулся к baseline, SLO не упал.

---

## 10. ApplicationSet создал дубли

**Симптом:** в списке два `demo-dev`; `argocd appset get` показывает ошибку `Application ... already exists and is not owned by ApplicationSet` или `duplicate application`.

**Почему:** имя в шаблоне не уникально (генератор отдаёт два каталога с одинаковым `path.basename`), либо Application с таким именем уже создан руками или другим набором. ApplicationSet не усыновляет чужие объекты и не умеет работать с конфликтом имён.

**Что делать:**

```bash
kubectl -n argocd get applications -l app.kubernetes.io/instance=demo-envs
kubectl -n argocd describe applicationset demo-envs | tail -30
kubectl -n argocd get applications -o json | jq -r '.items[] | [.metadata.name,.metadata.labels."app.kubernetes.io/instance"] | @tsv'
```

Удалите осиротевший Application (`kubectl -n argocd delete application demo-dev`) и дождитесь пересоздания. Сделайте имя уникальным: добавьте хеш пути или полный путь, а не только `basename`. Проверьте, что маски генератора не пересекаются (`envs/*` и `envs/*/overlay`). Проверка: `argocd appset get demo-envs` — ровно три приложения без ошибок.

---

## 11. Секрет попал в Git

**Симптом:** в истории репозитория найден пароль, токен или kubeconfig; gitleaks в CI падает; секрет виден в `git log -p`.

**Почему:** секрет закоммитили до настройки pre-commit, положили в values.yaml или в манифест Secret в base64. Удаление файла новым коммитом не убирает его из истории и клонов.

**Что делать:**

```bash
gitleaks detect --source . --log-opts="--all"
git log -S "password" --oneline --all
git filter-repo --path envs/prod/secret.yaml --invert-paths
git push --force-with-lease --all
```

Порядок: **сначала ротация**, потом чистка. Считайте секрет скомпрометированным: отзовите токен, смените пароль, проверьте логи доступа. Затем удалите из истории (`git filter-repo`), запушьте force, попросите коллег переклонировать. Переведите секрет на Sealed Secrets/ESO, добавьте gitleaks в pre-commit и CI. Base64 — не защита.

---

## 12. Self-heal затирает ручные правки

**Симптом:** вы поправили ConfigMap или Deployment через `kubectl edit`, через несколько минут изменение исчезло. В середине инцидента Argo вернул старое состояние.

**Почему:** `syncPolicy.automated.selfHeal: true` — это и есть его работа: приводить кластер к Git. Ручная правка для Argo — дрейф, который надо устранить. Если поле не описано в Git, поведение зависит от типа поля и настроек сравнения.

**Что делать:**

```bash
argocd app get demo --refresh | grep -A3 "Sync Policy"
kubectl -n argocd get application demo -o jsonpath='{.spec.syncPolicy.automated}{"\n"}'
# временно отключить selfHeal на время инцидента
argocd app set demo --sync-policy none
```

Правильный путь — коммит в Git и sync. Если правка нужна срочно, временно отключите automated sync, зафиксируйте это в таймлайне инцидента, внесите изменение в Git и включите обратно. Не используйте `ignoreDifferences` «на всё»: это скрывает настоящий дрейф. Для полей, которыми управляет HPA или ESO, `ignoreDifferences` точечный и обоснованный.
