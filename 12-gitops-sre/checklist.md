# Гейт М12 — чек-лист

Модуль закрыт, когда каждый пункт проверен командой на стенде. «Читал про Argo CD» не считается: гейт М12 — это работающий GitOps-контур, canary с автооткатом, SLO с бюджетом, два постмортема и пять runbooks.

---

## 1. Уроки и конспекты

```bash
ls ~/gitops-sre/notes/12-gitops-sre/
git -C ~/gitops-sre log --oneline -10
```

- [ ] Все 9 уроков пройдены, лабораторные сделаны.
- [ ] В `notes/12-gitops-sre/` есть конспект по каждому уроку.
- [ ] Вопросы модуля — 32 из 40 минимум.
- [ ] Журнал ошибок: ≥ 6 записей, в каждой «как не повторить».

---

## 2. Кластер и Argo CD

```bash
kubectl get nodes
kubectl -n argocd get pods
argocd version --client
argocd app list
```

- [ ] k3s (или kind) в VM, нода `Ready`, ресурсов хватает.
- [ ] Argo CD v2.12+, все поды `Running`.
- [ ] CLI залогинен, `argocd app list` отвечает.
- [ ] Пароль admin сменён, начальный секрет удалён.

---

## 3. Application и синхронизация

```bash
argocd app get demo -o json | jq '{sync:.status.sync.status, health:.status.health.status}'
kubectl -n demo-prod get deploy,svc,pods
argocd app history demo
```

- [ ] Application создан из Git, `Synced`/`Healthy`.
- [ ] Приложение доступно через ingress, `/health` — `200`.
- [ ] Изменение в Git применилось без `kubectl apply`.
- [ ] В истории видны автоматические синхронизации.

---

## 4. Drift и self-heal

```bash
kubectl -n demo-prod scale deploy/demo --replicas=1
argocd app get demo --refresh | grep -E "Sync Status|Health Status"
sleep 180
kubectl -n demo-prod get deploy demo -o jsonpath='{.spec.replicas}{"\n"}'
```

- [ ] Ручное изменение показывает `OutOfSync`.
- [ ] selfHeal вернул состояние из Git.
- [ ] Объяснил, какие поля Argo не откатывает и почему.
- [ ] Проверил prune на удалённом из Git ресурсе.

---

## 5. ApplicationSet, Projects, RBAC

```bash
kubectl -n argocd get applicationsets
kubectl -n argocd get applications -l app.kubernetes.io/instance=demo-envs
kubectl -n argocd get appproject demo -o yaml
argocd account can-i sync applications demo/prod
```

- [ ] ApplicationSet создаёт три окружения из одного шаблона.
- [ ] Окружения отличаются values, а не копией манифестов.
- [ ] AppProject ограничивает репозиторий и namespace.
- [ ] RBAC проверен: `can-i` даёт `yes` только там, где нужно.
- [ ] Дублей Application нет.

---

## 6. Sync waves и hooks

```bash
kubectl -n demo-prod get configmap demo-config -o yaml | grep sync-wave
kubectl -n demo-prod get jobs
argocd app get demo-prod --refresh
```

- [ ] Аннотация волны стоит на объекте, а не в `spec.template`.
- [ ] ConfigMap применяется раньше Deployment.
- [ ] PreSync-хук выполняется до применения ресурсов.
- [ ] Объяснил разницу волны и хука.

---

## 7. Секреты в GitOps

```bash
kubectl -n demo-prod get sealedsecret
kubectl -n demo-prod get secret db -o jsonpath='{.data.password}' | base64 -d; echo
git -C ~/gitops-sre grep -nE "password|token" -- '*.yaml' | grep -v sealed || true
gitleaks detect --source ~/gitops-sre --log-opts="--all"
```

- [ ] В Git нет открытых секретов, только зашифрованные объекты.
- [ ] SealedSecret расшифровывается в кластере.
- [ ] gitleaks не находит утечек.
- [ ] Объяснил разницу Sealed Secrets, SOPS и External Secrets.

---

## 8. Argo Rollouts и автооткат

```bash
kubectl argo rollouts get rollout demo -n demo-prod
kubectl -n demo-prod get analysisrun
kubectl -n demo-prod get rollout demo -o yaml | grep -A10 steps
```

- [ ] Rollout заменил Deployment, два Service на месте.
- [ ] AnalysisTemplate с Prometheus возвращает число.
- [ ] Релиз прошёл шаги 20 → 50 → 100%.
- [ ] Плохой релиз откатился автоматически.
- [ ] После автоотката сделан `git revert`.

---

## 9. SLO и error budget

```bash
cat ~/gitops-sre/slo.md
kubectl -n monitoring get prometheusrule
curl -s localhost:9090/api/v1/query --data-urlencode 'query=slo:availability:ratio'
amtool alert query
```

- [ ] В `slo.md` есть SLI, цель, окно, бюджет, владелец, политика.
- [ ] SLI считается PromQL и проверен в Prometheus.
- [ ] Burn-rate алерт с `for` и `runbook_url` загружен.
- [ ] Бюджет искусственно сожжён, алерт сработал.
- [ ] Посчитано, сколько бюджета съел инцидент.

---

## 10. Инциденты и постмортемы

```bash
ls ~/gitops-sre/incidents/ ~/gitops-sre/postmortems/
grep -L "Action items" ~/gitops-sre/postmortems/*.md || true
grep -c "|" ~/gitops-sre/postmortems/*.md
```

- [ ] Проведены два инцидента с ролями и таймлайном.
- [ ] Посчитаны MTTD, MTTA, MTTR.
- [ ] Два постмортема по шаблону.
- [ ] В каждом есть root cause, contributing factors и action items.
- [ ] У action items есть владельцы, сроки и проверка.

---

## 11. Runbooks и chaos

```bash
ls ~/gitops-sre/runbooks/*.md | wc -l
grep -L "runbook_url" ~/gitops-sre/prometheus/rules/*.yaml || true
markdown-link-check ~/gitops-sre/runbooks/*.md
kubectl -n chaos-mesh get podchaos,networkchaos
```

- [ ] Пять runbooks с владельцем и датой проверки.
- [ ] Каждый алерт ссылается на runbook.
- [ ] Команды из runbook проверены на стенде.
- [ ] Проведён game day: pod-kill, delay, отказ ноды/БД.
- [ ] SLO измерен во время эксперимента, вывод записан.

---

## 12. Проект, FinOps и README

```bash
cd ~/gitops-sre
test -f README.md && test -f slo.md && test -f costs.md
git status --short
git log --oneline -5
cat costs.md
```

- [ ] `README.md` описывает стенд, запуск и демо.
- [ ] `costs.md` содержит расчёт и три способа сэкономить.
- [ ] Репозиторий публичный, история осмысленная.
- [ ] Артефакт соответствует [project.md](project.md).
- [ ] Стенд воспроизводится с нуля по README.

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. Кластер и Argo CD | ☐ | |
| 3. Application и sync | ☐ | |
| 4. Drift и self-heal | ☐ | |
| 5. ApplicationSet и RBAC | ☐ | |
| 6. Sync waves и hooks | ☐ | |
| 7. Секреты в GitOps | ☐ | |
| 8. Rollouts и автооткат | ☐ | |
| 9. SLO и error budget | ☐ | |
| 10. Инциденты и постмортемы | ☐ | |
| 11. Runbooks и chaos | ☐ | |
| 12. Проект и README | ☐ | |

Все 12 групп — гейт М12 сдан. Дальше капстоун: соберите всё в один стенд и запишите демо на 5 минут.
