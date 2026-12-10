# М12. Проект модуля: `gitops-sre`

**Артефакт: GitOps-контур на три окружения, canary с автооткатом, SLO с бюджетом, два постмортема и пять runbooks**

---

## Что сдаётся

Репозиторий `gitops-sre` в вашем `devops-journey`. Это не учебные файлы, а стенд, который можно показать на собеседовании и воспроизвести по README.

```text
gitops-sre/
  charts/
    demo/
      Chart.yaml
      values.yaml
      templates/
        rollout.yaml
        service-stable.yaml
        service-canary.yaml
        ingress.yaml
        configmap.yaml
        analysis-template.yaml
  envs/
    dev/values.yaml
    stage/values.yaml
    prod/values.yaml
  argocd/
    projects/demo.yaml
    applicationsets/demo-envs.yaml
    applications/demo-prod.yaml
    rbac-cm.yaml
  prometheus/
    rules/slo.yaml
    rules/burn-rate.yaml
    servicemonitor.yaml
  runbooks/
    high-error-rate.md
    service-down.md
    disk-pressure.md
    canary-aborted.md
    postgres-down.md
  postmortems/
    2026-11-24-bad-release.md
    2026-11-25-disk-pressure.md
  slo.md
  costs.md
  docs/
    architecture.md
    decisions.md
  README.md
```

Обязательный минимум — всё перечисленное; лишние файлы допустимы.

---

## 1. GitOps-контур

| # | Требование | Как проверяется |
|---|---|---|
| 1 | Argo CD v2.12+, установлен в namespace `argocd` | `argocd version`, `kubectl -n argocd get pods` |
| 2 | ApplicationSet создаёт `demo-dev`, `demo-stage`, `demo-prod` из одного чарта | `argocd appset get demo-envs` |
| 3 | Окружения отличаются только values-файлами | в `envs/*/values.yaml` нет копий манифестов |
| 4 | `automated` sync с `prune` и `selfHeal` | `argocd app get demo-prod -o yaml` |
| 5 | AppProject ограничивает репозиторий и namespace | `kubectl -n argocd get appproject demo -o yaml` |
| 6 | RBAC: роль `dev` не может синхронизировать чужой проект | `argocd account can-i sync applications default/other` → `no` |
| 7 | Sync wave: ConfigMap/Secret раньше Rollout, миграция — хук `PreSync` | `kubectl get ... -o yaml \| grep sync-wave` |
| 8 | Секреты только в зашифрованном виде (SealedSecret или ESO) | `gitleaks detect --all`; `git grep -i password` |
| 9 | Ни одного `kubectl apply` в процессе деплоя | история Git и README |
| 10 | Приложение доступно через ingress по host-маршруту | `curl -H "Host: demo.local" http://<vm-ip>/health` |

**Запрещено:** `image: latest`, `kubeconfig` в репозитории, секреты в открытом виде, `kubectl apply` для деплоя приложения, ручные правки в прод-кластере как штатный процесс.

**Разрешено:** Helm для инфраструктурных операторов (Argo CD, Prometheus, Chaos Mesh) — они не входят в GitOps-контур приложения и ставятся отдельно.

---

## 2. Canary с автооткатом

| # | Требование | Как проверяется |
|---|---|---|
| 1 | `Rollout` вместо Deployment, `replicas: 3` | `kubectl get rollout demo -n demo-prod` |
| 2 | Два Service: `demo-stable` и `demo-canary` | `kubectl get svc -n demo-prod` |
| 3 | `trafficRouting.nginx` и canary Ingress | `kubectl get ingress -n demo-prod` |
| 4 | Шаги 20% → пауза → анализ → 50% → 100% | `kubectl get rollout -o yaml \| grep -A12 steps` |
| 5 | `AnalysisTemplate` с Prometheus: success rate и latency | `kubectl -n demo-prod get analysistemplate` |
| 6 | `failureLimit: 1`, `count: 5`, `interval: 30s` | `kubectl get analysistemplate -o yaml` |
| 7 | Плохой релиз откатывается автоматически | воспроизведение: `failRate: "0.5"` в values |
| 8 | После автоотката сделан `git revert` | `git log --oneline` |
| 9 | В `docs/decisions.md` объяснены пороги и окна | текстовый разбор |
| 10 | Автооткат воспроизводится по README за < 10 минут | прогон с нуля |

**Сценарий приёмки:** коммит с `failRate: "0.5"` → Argo sync → Rollout доходит до анализа → `AnalysisRun` `Failed` → Rollout `Degraded`, canary = 0, stable отвечает `200` → `git revert` → `Healthy`.

Важно: автооткат Rollout возвращает кластер, но не Git. Если после отката в Git остался плохой коммит, следующий sync снова попытается его применить. Поэтому `git revert` — часть сценария, а не «по желанию».

---

## 3. SLO и error budget

Метрики приложения: `http_requests_total{status,method,handler}` и `http_request_duration_seconds_bucket`. Метка `handler` позволяет исключить `/health` из SLI. Эндпоинт `/fail` возвращает `500` для учебных drills.

`slo.md` содержит:

```markdown
# SLO сервиса demo
SLI: доля HTTP-запросов без 5xx, исключая /health
SLO: 99,9% за 28 дней
Error budget: 40 мин 19 с
Окно: 28 дней, скользящее
Владелец: команда demo
Политика:
  - 50% бюджета — усиленный контроль релизов
  - 100% — заморозка функциональных релизов
  - исключение — письменное решение владельца и продукта
```

| # | Требование | Как проверяется |
|---|---|---|
| 1 | SLI выражен отношением good/valid | формула в `slo.md` и в PromQL |
| 2 | Health-check исключены из знаменателя | `handler!="/health"` в запросе |
| 3 | SLO 99,9% на 28 дней, бюджет посчитан | 40 мин 19 с |
| 4 | Recording rules для SLI | `slo:availability:ratio` в Prometheus |
| 5 | Burn-rate алерты 14,4 / 6 / 1 | `prometheus/rules/burn-rate.yaml` |
| 6 | У каждого алерта `for` и `runbook_url` | `grep runbook_url` |
| 7 | Политика бюджета описывает действия | `slo.md` |
| 8 | Бюджет искусственно сожжён и посчитан | запись в `notes/` с цифрами |
| 9 | SLI измеряется на входе, а не только в приложении | ingress/ServiceMonitor |
| 10 | SLO не 100% и не на все метрики сразу | один главный пользовательский путь |

---

## 4. Постмортемы

Сдаются два документа по инцидентам из 12.5: плохой релиз и диск на ноде. Каждый содержит:

| Раздел | Требование |
|---|---|
| Summary | 3–5 предложений, без обвинений |
| Impact | числа: запросы, пользователи, минуты, бюджет SLO |
| Timeline | UTC, события и решения, кто принял |
| Detection | как и когда заметили, что не сработало |
| Root cause | механизм, а не «человек ошибся» |
| Contributing factors | минимум три условия |
| Action items | 3–5, владелец, срок, тип, проверка |
| Lessons | что меняем в процессе |

**Запрещено:** имена виновных, «человеческий фактор» как root cause, действия «быть внимательнее», impact без чисел, таймлайн по памяти.

**Проверка:** второй человек читает документ и может объяснить, что случилось и что будет сделано, не задавая вопросов.

---

## 5. Runbooks

Пять документов, каждый привязан к алерту через `runbook_url`:

| Runbook | Алерт | Первые шаги |
|---|---|---|
| `high-error-rate.md` | `HighErrorRate`, `ErrorBudgetBurnFast` | проверить 5xx, последние релизы, откат |
| `service-down.md` | `ServiceDown` | поды, Endpoints, ingress, DNS |
| `disk-pressure.md` | `DiskPressure`, `DiskWillFill` | `df`, `du`, `lsof +L1`, очистка |
| `canary-aborted.md` | `RolloutDegraded` | анализ, метрика, `abort`, `undo` |
| `postgres-down.md` | `PostgresDown` | под, PVC, логи, restore |

Каждый runbook содержит: владельца, `Last verified`, что означает, влияние, первые 5 минут с командами, диагностику, восстановление, эскалацию, проверку и ссылки. Опасные команды (`delete pvc`, `drain`) — в отдельном блоке с предупреждением и требованием бэкапа.

**Проверка:** `grep -L runbook_url prometheus/rules/*.yaml` пуст; `markdown-link-check runbooks/*.md` — 0 ошибок; хотя бы один runbook пройден вслепую другим человеком.

---

## 6. README и демо

`README.md` содержит:

1. **Что это** — одно предложение.
2. **Архитектура** — Mermaid-схема: Git → Argo CD → кластер, Rollout, Prometheus, SLO.
3. **Состав** — три окружения, чарт, ApplicationSet, Rollout.
4. **Запуск с нуля** — команды от пустой VM до работающего стенда.
5. **Демо** — сценарий на 5 минут: показать Git, sync, drift, canary, автооткат, SLO, runbook.
6. **Ограничения** — что не сделано и почему (одна нода, нет managed-БД, нет Vault).
7. **Ссылки** — `slo.md`, постмортемы, runbooks, `costs.md`.

Демо-сценарий:

```text
1. Показать Git: один коммит меняет values и запускает релиз.
2. Показать Argo: Synced/Healthy, diff, история.
3. Показать drift: kubectl scale → OutOfSync → selfHeal.
4. Показать canary: вес 20%, AnalysisRun, метрики.
5. Показать плохой релиз: автооткат, Degraded, git revert.
6. Показать SLO: бюджет, burn-rate, алерт.
7. Показать runbook: ссылка из алерта, первые шаги.
```

---

## 7. Критерии приёмки

```bash
cd ~/gitops-sre

# 1. GitOps
argocd app list
argocd app get demo-prod -o json | jq -e '.status.sync.status=="Synced" and .status.health.status=="Healthy"'
kubectl -n argocd get applicationset demo-envs

# 2. Rollout
kubectl -n demo-prod get rollout demo
kubectl -n demo-prod get svc demo-stable demo-canary
kubectl -n demo-prod get analysistemplate

# 3. SLO
test -f slo.md && grep -q "99,9" slo.md
kubectl -n monitoring get prometheusrule
curl -s localhost:9090/api/v1/query --data-urlencode 'query=slo:availability:ratio'

# 4. Документы
test "$(ls postmortems/*.md | wc -l)" -ge 2
test "$(ls runbooks/*.md | wc -l)" -ge 5
grep -L runbook_url prometheus/rules/*.yaml || true
gitleaks detect --source . --log-opts="--all"

# 5. Воспроизводимость
git status --short
docker --version >/dev/null 2>&1 || true
```

Чек-лист:

- [ ] Стенд разворачивается по README с нуля.
- [ ] Деплой только через Git, без `kubectl apply` приложения.
- [ ] ApplicationSet даёт три окружения без копий манифестов.
- [ ] Drift обнаруживается, selfHeal возвращает состояние.
- [ ] Секреты не лежат в Git открытым текстом.
- [ ] Canary проходит шаги и анализируется по метрикам.
- [ ] Плохой релиз откатывается автоматически, затем `git revert`.
- [ ] SLO 99,9% с бюджетом, burn-rate алертами и политикой.
- [ ] Два постмортема с action items и владельцами.
- [ ] Пять runbooks, привязанных к алертам.
- [ ] README с Mermaid и демо на 5 минут.
- [ ] `costs.md` с расчётом и тремя способами сэкономить.

---

## 8. Как это звучит на собеседовании

**Вопрос:** «Расскажи про свой GitOps-проект».

**Плохо:** «Поставил Argo CD, сделал Application, настроил canary по статье».

**Хорошо:** «Приложение живёт в Git: ApplicationSet создаёт три окружения из одного Helm-чарта, отличается только values. Argo CD в pull-модели, selfHeal и prune; drift воспроизводил через `kubectl scale` — Argo вернул состояние. Секреты в SealedSecret, в Git только шифротекст. Релиз идёт через Argo Rollouts: 20% трафика, AnalysisTemplate считает success rate и p99 в Prometheus; при `failRate: 0.5` анализ падает, canary уходит в ноль, stable остаётся, после этого я делаю `git revert`. SLO 99,9% за 28 дней — бюджет 40 минут, алерты на burn rate 14,4/6/1, политика заморозки при 100%. По двум инцидентам написал blameless-постмортемы с таймлайном и action items, на каждый алерт — runbook со ссылкой из аннотации. В README — схема и демо на пять минут».

Такой ответ закрывает GitOps, Kubernetes, надёжность и документацию — четыре темы, которые спрашивают у junior-инженера.

---

## 9. Что дальше

Капстоун: [`../capstone/README.md`](../capstone/README.md). Возьмите `gitops-sre` как основу, добавьте Terraform-модуль, managed-БД или локальный PostgreSQL с бэкапом, ESO/Vault, NetworkPolicy default-deny и демо-видео на 5 минут. Критерий капстоуна «убить worker-ноду — сервис жив, SLO удержан» проверяется тем же Chaos Mesh, который вы освоили в 12.8.
