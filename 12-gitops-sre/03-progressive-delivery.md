# 12.3. Progressive delivery: Argo Rollouts

**5 часов · canary, который откатывается сам, потому что метрика хуже порога**

---

## 1. Зачем это

Обычный Deployment обновляет поды по одному и ждёт readiness. Это защищает от «под не поднялся», но не от «под поднялся и отдаёт 500». Rolling update докатит плохую версию до всех реплик за минуты, и остановить его некому: Kubernetes не смотрит на ошибки и latency.

Progressive delivery добавляет между «выкатить» и «выкатить всем» проверяемый шаг: 5–20% трафика на новую версию, анализ метрик, и только потом остальное. Если ошибки растут — автоматический откат, без дежурного и без `kubectl rollout undo`. Argo Rollouts делает это объектом `Rollout`, который заменяет Deployment и управляет двумя ReplicaSet и двумя Service.

Спрашивают: «чем canary отличается от blue-green», «как автоматизировать откат по метрикам», «почему canary не продвигается». После урока вы проводите релиз с автооткатом и объясняете, какая метрика его остановила.

---

## 2. Теоретический базис

### Deployment и его предел

`Deployment` умеет `RollingUpdate` с `maxSurge`/`maxUnavailable` и ждёт readiness. Readiness отвечает «процесс готов принимать трафик», а не «ответы правильные». Плохой релиз с `500` или latency 3 секунды для Deployment выглядит здоровым.

### Canary и blue-green

| | Canary | Blue-green |
|---|---|---|
| Трафик | постепенно, 5→20→50→100% | сразу 100% на новую версию |
| Ресурсы | обе версии в малом объёме | две полные среды |
| Откат | уменьшить вес до 0 | переключить Service назад |
| Риск | ошибку видит часть пользователей | ошибку видят все сразу |
| Анализ | по метрикам на доле трафика | по smoke-тестам до переключения |

Canary сложнее в настройке, но безопаснее. Blue-green проще и быстрее откатывается, но требует двойных ресурсов и хорошего pre-promotion теста.

### Объект Rollout

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata: {name: demo}
spec:
  replicas: 3
  selector: {matchLabels: {app: demo}}
  template:
    metadata: {labels: {app: demo}}
    spec:
      containers:
        - {name: app, image: "ghcr.io/<owner>/demo:sha-<sha>", ports: [{containerPort: 8000}]}
  strategy:
    canary:
      stableService: demo-stable
      canaryService: demo-canary
      trafficRouting:
        nginx: {stableIngress: demo}
      steps:
        - setWeight: 20
        - pause: {duration: 2m}
        - analysis: {templates: [{templateName: success-rate}]}
        - setWeight: 50
        - pause: {duration: 2m}
        - setWeight: 100
```

Rollout создаёт ReplicaSet'ы stable и canary, а `demo-stable`/`demo-canary` направляют на них трафик. Без `trafficRouting` `setWeight` меняет только пропорцию реплик; с `nginx` контроллер правит аннотацию `canary-weight` на canary-Ingress, и трафик действительно делится.

### Шаги

- `setWeight: 20` — 20% трафика на canary (или 20% реплик без роутера).
- `pause: {duration: 2m}` — пауза; `pause: {}` — бессрочная, до `promote`.
- `analysis` — запускает `AnalysisRun`; при провале Rollout автоматически откатывается.

Порядок шагов — это и есть политика релиза, хранящаяся в Git.

### AnalysisTemplate и AnalysisRun

`AnalysisTemplate` описывает, что измерять; `AnalysisRun` — конкретный запуск с результатами.

```yaml
apiVersion: argoproj.io/v1alpha1
kind: AnalysisTemplate
metadata: {name: success-rate}
spec:
  metrics:
    - name: success-rate
      interval: 30s
      count: 5
      failureLimit: 1
      successCondition: result[0] >= 0.95
      failureCondition: result[0] < 0.95
      provider:
        prometheus:
          address: http://kube-prom-kube-prometheus-prometheus.monitoring:9090
          query: |
            sum(rate(http_requests_total{job="demo",status!~"5.."}[2m]))
            / sum(rate(http_requests_total{job="demo"}[2m]))
```

`count: 5` и `interval: 30s` — пять измерений за 2,5 минуты. `failureLimit: 1` — первое нарушение останавливает анализ. `successCondition` и `failureCondition` взаимоисключающие.

### Автооткат

Если `AnalysisRun` провалился, Rollout получает `Degraded`, canary масштабируется в ноль, трафик возвращается на stable. Это происходит без человека. Но **Rollout откатывает кластер, а не Git**: коммит с плохим тегом остаётся, поэтому нужен `git revert`.

---

## 3. Команды и синтаксис

| Команда / поле | Что делает |
|---|---|
| `kubectl argo rollouts get rollout demo -n demo-prod --watch` | состояние, шаг, вес, ReplicaSet'ы |
| `kubectl argo rollouts promote demo -n demo-prod` | снимает паузу |
| `kubectl argo rollouts abort demo -n demo-prod` | немедленный откат на stable |
| `kubectl argo rollouts undo demo -n demo-prod` | возврат к предыдущей ревизии |
| `kubectl get analysisrun -n demo-prod` | запуски анализов |
| `kubectl describe analysisrun <name> -n demo-prod` | значения метрик и ошибки |
| `spec.strategy.canary.steps[].setWeight` | вес canary |
| `spec.strategy.canary.steps[].pause` | пауза, `{}` — до promote |
| `spec.strategy.canary.trafficRouting.nginx.stableIngress` | Ingress, которым управляет Rollout |
| `spec.strategy.blueGreen.activeService` | Service активной версии |

---

## 4. Лабораторная работа

Нужны k3s, ingress-nginx (М9) и Prometheus. Всё локально.

### Шаг 1. Prometheus и ServiceMonitor

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install kube-prom prometheus-community/kube-prometheus-stack -n monitoring --create-namespace \
  --set grafana.enabled=false --set alertmanager.enabled=false \
  --set prometheus.prometheusSpec.serviceMonitorSelectorNilUsesHelmValues=false
kubectl -n monitoring get pods
```

**Проверка:** `prometheus-kube-prometheus-prometheus-0` — `2/2 Running`.

### Шаг 2. Установка Rollouts

```bash
kubectl create namespace argo-rollouts
kubectl apply -n argo-rollouts -f https://github.com/argoproj/argo-rollouts/releases/download/v1.7.2/install.yaml
curl -sSLo /tmp/kubectl-argo-rollouts https://github.com/argoproj/argo-rollouts/releases/download/v1.7.2/kubectl-argo-rollouts-linux-amd64
sudo install -m 755 /tmp/kubectl-argo-rollouts /usr/local/bin/kubectl-argo-rollouts
kubectl argo rollouts version
```

**Проверка:** версия `v1.7.2`, поды контроллера `Running`.

### Шаг 3. Два Service и Rollout

```yaml
apiVersion: v1
kind: Service
metadata: {name: demo-stable}
spec: {selector: {app: demo}, ports: [{name: http, port: 80, targetPort: 8000}]}
---
apiVersion: v1
kind: Service
metadata: {name: demo-canary}
spec: {selector: {app: demo}, ports: [{name: http, port: 80, targetPort: 8000}]}
```

Замените Deployment в чарте на Rollout и AnalysisTemplate из §2, добавьте `env: [{name: FAIL_RATE, value: "{{ .Values.failRate | default \"0\" }}"}]`, создайте Ingress `demo` с бэкендом `demo-stable`, закоммитьте и дождитесь sync.

**Проверка:** `kubectl -n demo-prod get rollout,svc` — Rollout `Healthy`, два Service.

### Шаг 4. ServiceMonitor и AnalysisTemplate

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata: {name: demo, namespace: monitoring, labels: {release: kube-prom}}
spec:
  jobLabel: app
  namespaceSelector: {matchNames: [demo-prod]}
  selector: {matchLabels: {app: demo}}
  endpoints: [{port: http, path: /metrics, interval: 15s}]
```

**Проверка:** в Prometheus UI запрос `http_requests_total{job="demo"}` возвращает данные. Если пусто — дальше анализ не заработает.

### Шаг 5. Релиз с анализом

```bash
kubectl -n demo-prod get ingress
kubectl argo rollouts get rollout demo -n demo-prod --watch
# в другом терминале: обновить тег в values и запушить
```

**Проверка:** Rollout проходит шаги 20% → пауза → анализ → 50% → 100%, в `get rollout` видно вес и `AnalysisRun`.

### Шаг 6. Плохой релиз и автооткат

```bash
sed -i 's/failRate: "0"/failRate: "0.5"/' envs/prod/values.yaml
git commit -am "release with errors" && git push
# дождаться sync Argo
kubectl argo rollouts get rollout demo -n demo-prod --watch
kubectl -n demo-prod get analysisrun
```

**Проверка:** `AnalysisRun` — `Failed`, Rollout — `Degraded`, canary-подов нет, stable отвечает `200`. Затем `git revert HEAD && git push`, дождаться возврата `Healthy`.

---

## 5. Частые ошибки новичков

1. **Оставить Deployment рядом с Rollout.** Два контроллера дерутся за поды и Service; Deployment надо удалить.
2. **AnalysisTemplate без данных.** Пустой запрос — не ноль ошибок; проверяют метрику.
3. **Порог по абсолютному числу ошибок.** `errors > 10` при малом трафике не сработает; нужна доля.
4. **`failureLimit: 0`.** Любая случайная точка откатывает релиз; для шумных метрик нужен запас.
5. **Canary без `trafficRouting`.** Вес меняет только число реплик, пользователи видят новую версию целиком.
6. **Анализ после 100%.** Проверять поздно; ставят на 5–20%.
7. **Забыть `git revert` после автоотката.** Git остаётся плохим, следующий sync повторит попытку.
8. **Пауза `{}` без владельца.** Релиз висит сутками, потому что `promote` никто не нажал.
9. **Один Service на две версии.** Rollout не разделит трафик.

---

## 6. Сломай и почини

### Поломка 1: canary не продвигается, метрика пустая

```bash
kubectl -n demo-prod get analysisrun
kubectl -n demo-prod describe analysisrun $(kubectl -n demo-prod get analysisrun -o name | head -1)
kubectl -n monitoring get servicemonitor demo -o yaml
```

**Симптом:** Rollout стоит на шаге `analysis`, `AnalysisRun` в `Running`, в `describe` — `no results` или пустой `result`.

**Разбор:** в Prometheus нет серии с меткой `job="demo"`. Причины: ServiceMonitor не создан, `port` в ServiceMonitor не совпадает с именем порта Service, приложение не отдаёт `/metrics`, scrape не проходит из-за NetworkPolicy, либо запрос фильтрует несуществующую метку. Пустой результат — не «ноль ошибок», а «нет данных», и `result[0]` падает.

**Лечение:** проверить `http_requests_total{job="demo"}` в Prometheus UI, `kubectl -n monitoring get endpoints`, `curl pod:8000/metrics`, метки ServiceMonitor. Исправить `port`/`path`, перезапустить анализ (`abort` + повторный релиз). Правило: **анализ начинают с проверенной метрики, а не с шаблона из документации.**

### Поломка 2: canary получает весь трафик

```bash
kubectl -n demo-prod get ingress
kubectl -n demo-prod get ingress demo-canary -o yaml | grep -E "canary|weight"
kubectl -n demo-prod get svc demo-stable demo-canary -o wide
```

**Симптом:** при `setWeight: 20` все ответы приходят от canary.

**Разбор:** Ingress-контроллер не понимает аннотации (установлен Traefik, а `trafficRouting` настроен на `nginx`), canary-Ingress не создан из-за ошибки в `stableIngress`, либо Service `demo-canary` селектит все поды.

**Лечение:** привести `trafficRouting` в соответствие с контроллером (`nginx` для ingress-nginx, `traefik` для Traefik), проверить `kubectl -n demo-prod describe ingress`, убедиться, что canary-Ingress существует и содержит `canary-weight`. Проверка трафика — серия запросов с `Host` и подсчёт ответов.

---

## 7. Контрольные вопросы

<details><summary>1. Чем canary отличается от blue-green?</summary>

Canary отправляет на новую версию долю трафика и постепенно увеличивает её; blue-green переключает весь трафик сразу, но держит две полные среды.
</details>

<details><summary>2. Почему Deployment не заменяет Rollout?</summary>

Deployment проверяет readiness, а не качество ответов. Плохая версия с `500` или высокой latency для него выглядит здоровой и докатывается до всех реплик.
</details>

<details><summary>3. Зачем stableService и canaryService?</summary>

Они дают Rollout две точки входа: на стабильные поды и на canary. Роутер распределяет трафик между ними, а откат — это перевод веса на stable.
</details>

<details><summary>4. Что делает `setWeight` без trafficRouting?</summary>

Меняет пропорцию реплик, а не распределение трафика. Пользователи могут попадать на canary в любой пропорции, зависящей от балансировщика.
</details>

<details><summary>5. Что такое AnalysisRun?</summary>

Конкретный запуск AnalysisTemplate с результатами измерений, статусом и сообщением. Rollout создаёт его на шаге `analysis`.
</details>

<details><summary>6. Чем `successCondition` отличается от `failureCondition`?</summary>

`successCondition` завершает анализ успехом, `failureCondition` — провалом. Они не должны противоречить друг другу, иначе результат зависит от порядка проверки.
</details>

<details><summary>7. Что происходит при провале анализа?</summary>

Rollout получает `Degraded`, canary масштабируется в ноль, трафик возвращается на stable. Это автооткат, но Git не меняется.
</details>

<details><summary>8. Почему после автоотката нужен `git revert`?</summary>

Argo видит в Git плохой тег и при следующей синхронизации снова попытается его применить. Откат в кластере и откат в Git — разные операции.
</details>

<details><summary>9. Почему пустая метрика останавливает canary?</summary>

Анализ не получает число, `result[0]` не существует, измерение считается ошибочным. Это защита от анализа без данных, но выглядит как зависание.
</details>

<details><summary>10. Как прервать релиз вручную?</summary>

`kubectl argo rollouts abort demo` — немедленный возврат на stable. `promote` снимает паузу, `undo` возвращает предыдущую ревизию Rollout.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил разницу canary и blue-green и цену каждого.
- [ ] Заменил Deployment на Rollout, сохранив два Service.
- [ ] Настроил ServiceMonitor и увидел метрику в Prometheus.
- [ ] Написал AnalysisTemplate с `count`, `interval`, `failureLimit`.
- [ ] Провёл релиз по шагам 20 → 50 → 100%.
- [ ] Воспроизвёл плохой релиз и увидел автоматический откат.
- [ ] Сделал `git revert` после автоотката.
- [ ] Разобрал обе поломки и записал в журнал.

**Дальше:** [12.4. SLI, SLO, SLA и error budget](04-sli-slo-sla.md).
