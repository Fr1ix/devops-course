# М9. Проект модуля: `k8s-app`

**Артефакт: Helm-чарт с probes, HPA и PDB, развёрнутый в локальном кластере, плюс README и 12 разборов падений**

---

## Что сдаётся

Репозиторий `k8s-app` в вашем `devops-journey`:

```text
k8s-app/
  charts/k8s-app/
    Chart.yaml
    values.yaml
    values-dev.yaml
    values-prod.yaml
    templates/
      _helpers.tpl
      deployment.yaml
      service.yaml
      ingress.yaml
      hpa.yaml
      pdb.yaml
      configmap.yaml
      secret.yaml
      serviceaccount.yaml
      NOTES.txt
  README.md
  troubleshooting.md
  notes/
    09-kubernetes/
      objects.md
      incidents.md
```

Приложение — то же, что в М5: HTTP-сервис, который считает запросы в Redis и пишет события в PostgreSQL. В кластер оно приходит одним `helm install`, а не десятком `kubectl apply`.

| Маршрут | Что делает |
|---|---|
| `GET /` | инкремент счётчика, ответ с числом |
| `GET /health` | `200`, если процесс жив |
| `GET /ready` | `200`, если доступны Redis и PostgreSQL |
| `GET /metrics` | метрики для HPA и М10 |

---

## 1. Чарт: требования

| # | Требование | Как проверяется |
|---|---|---|
| 1 | `Chart.yaml`: `version` и `appVersion` заполнены, `appVersion` = тег образа | `helm show chart charts/k8s-app` |
| 2 | `_helpers.tpl`: имя, метки, `selectorLabels`; используются во всех шаблонах | `grep -l selectorLabels templates/*.yaml` |
| 3 | Deployment: `replicas` из values, `strategy` RollingUpdate | `helm template` |
| 4 | Три probes: startup, readiness, liveness — на разные эндпоинты | `kubectl get deploy -o yaml` |
| 5 | `resources.requests` и `limits` для CPU и памяти | `kubectl describe pod` |
| 6 | `securityContext`: `runAsNonRoot`, `allowPrivilegeEscalation: false`, сброс capabilities | `kubectl get pod -o yaml` |
| 7 | `terminationGracePeriodSeconds` и `preStop` | `kubectl get deploy -o yaml` |
| 8 | Service: ClusterIP, порт 80, `targetPort` — имя порта контейнера | `kubectl get endpoints` непустые |
| 9 | Ingress: host из values, TLS, класс контроллера своего кластера | `kubectl get ingress` |
| 10 | HPA `autoscaling/v2`: min 2, max 6, CPU 70% | `kubectl get hpa` |
| 11 | PDB: `minAvailable: 1` | `kubectl get pdb` |
| 12 | ConfigMap: env и volume, без секретов | `helm get manifest` |
| 13 | Secret: не в git, создаётся из `--set` или `existingSecret` | `git log -p \| grep -i password` |
| 14 | ServiceAccount с минимальными правами | `kubectl auth can-i --as=...` |
| 15 | `NOTES.txt` печатает URL и команды проверки | `helm install` |
| 16 | `helm lint` и `helm template` без ошибок и предупреждений | `helm lint charts/k8s-app` |

**Проверка рендера до установки:**

```bash
helm lint charts/k8s-app
helm template app charts/k8s-app -f values-dev.yaml >/dev/null && echo "рендер ок"
helm template app charts/k8s-app -f values-dev.yaml | grep -E "kind:|host:" | sort | uniq -c
```

Шестнадцать пунктов — это не «чем больше, тем лучше», а минимум, который отличает учебный чарт от `helm create`. Если пункт не проходит, чарт не принимается: на собеседовании спросят именно про probes, HPA и PDB.

---

## 2. Значения и окружения

| Ключ | dev | prod |
|---|---|---|
| `replicaCount` | 2 | 3 |
| `image.tag` | `sha-<7>` | `sha-<7>` |
| `ingress.host` | `dev.app.local` | `app.local` |
| `ingress.tls.enabled` | false | true |
| `resources.requests.cpu` | `50m` | `100m` |
| `resources.limits.memory` | `256Mi` | `512Mi` |
| `hpa.maxReplicas` | 4 | 6 |

Обязательные условия:

- [ ] Окружения отличаются **только** values, шаблоны одни.
- [ ] `values.yaml` содержит рабочие значения по умолчанию, без секретов.
- [ ] Тег образа фиксирован, `latest` не используется.
- [ ] В `prod` включён TLS и `replicaCount` ≥ 3.
- [ ] Пароли БД приходят из `--set` или `existingSecret`, не из файла в git.

---

## 3. Развёртывание в локальном кластере

Кластер — k3s или kind из 9.14, внутри VM 8 ГБ. Облака нет, `LoadBalancer` может отсутствовать.

```bash
kubectl create namespace demo
helm install app charts/k8s-app -n demo -f values-dev.yaml \
  --set secret.postgresPassword=devpass
kubectl -n demo rollout status deploy/k8s-app --timeout=180s
kubectl -n demo get deploy,svc,ingress,hpa,pdb
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: dev.app.local" http://127.0.0.1:8080/
```

Требования к развёртыванию:

- [ ] Установка одной командой, без ручных `kubectl apply` после неё.
- [ ] `rollout status` завершается успехом.
- [ ] Приложение доступно через Ingress по host-маршруту.
- [ ] HPA показывает метрики, а не `<unknown>`.
- [ ] PDB показывает `ALLOWED DISRUPTIONS` больше нуля.
- [ ] `kubectl drain` любой ноды не роняет приложение (в kind с двумя worker).

**Проверка отказоустойчивости:**

```bash
kubectl -n demo get pods -o wide
kubectl drain <worker> --ignore-daemonsets --delete-emptydir-data --timeout=90s
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: dev.app.local" http://127.0.0.1:8080/
kubectl uncordon <worker>
```

Код должен остаться `200`. Если приложение недоступно — либо одна реплика, либо PDB и probes настроены неверно.

---

## 4. README: что обязательно

```markdown
# k8s-app

Одна фраза: что это и где развёрнуто.

## Архитектура
Mermaid-схема: Ingress → Service → Deployment → PostgreSQL/Redis

## Установка
helm install ... одной командой

## Значения
таблица всех values с описанием и значениями dev/prod

## Проверка
rollout status, curl, HPA, PDB

## Почему так
три решения и альтернативы

## Ограничения
чего не делает, что не проверено
```

### Раздел «Почему так» — три разбора

1. **Почему readiness и liveness на разные эндпоинты.** Readiness проверяет зависимости, liveness — только процесс; иначе недоступная БД вызывает лавину рестартов.
2. **Почему HPA по CPU, а не по RPS.** CPU есть в metrics-server из коробки, RPS требует adapter; для учебного стенда CPU достаточно, ограничение записано.
3. **Почему PDB `minAvailable: 1`, а не 2.** При двух репликах бюджет 2 заблокировал бы drain; выбран компромисс между доступностью и ремонтом.

Без раздела «Почему так» проект не принимается: именно он показывает, что вы выбирали, а не копировали.

---

## 5. `troubleshooting.md`: 12 сценариев

Файл в корне репозитория, формат **симптом → почему → что делать**, с реальными выводами команд из вашего кластера.

| # | Сценарий | Обязательный артефакт |
|---|---|---|
| 1 | Pending | событие `FailedScheduling` |
| 2 | CrashLoopBackOff | `logs --previous` и код выхода |
| 3 | ImagePullBackOff | `Failed to pull image` |
| 4 | OOMKilled | `Last State` и `top pod` |
| 5 | Service без Endpoints | `get endpoints` = `<none>` |
| 6 | Ingress 502/504 | логи контроллера |
| 7 | PVC Pending | `describe pvc` |
| 8 | kubectl не видит контекст | `config get-contexts` |
| 9 | Unauthorized/RBAC | `auth can-i` |
| 10 | Helm upgrade: immutable field | `helm history` |
| 11 | Нода NotReady | `describe node` |
| 12 | DNS не резолвится в поде | `resolv.conf` и `nslookup` |

Требования:

- [ ] Все 12 воспроизведены на своём кластере, а не переписаны из курса.
- [ ] В каждом есть команда, которой нашли причину.
- [ ] В каждом есть «как не повторить».
- [ ] Есть хотя бы один случай, где первая гипотеза оказалась неверной.

---

## 6. Критерии приёмки

```bash
cd ~/devops-journey/k8s-app

# 1. чарт
helm lint charts/k8s-app
helm template app charts/k8s-app -f values-dev.yaml >/dev/null && echo "рендер ок"

# 2. установка
kubectl create namespace demo
helm install app charts/k8s-app -n demo -f values-dev.yaml --set secret.postgresPassword=devpass
kubectl -n demo rollout status deploy/k8s-app --timeout=180s

# 3. доступ
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: dev.app.local" http://127.0.0.1:8080/

# 4. объекты
kubectl -n demo get deploy,svc,ingress,hpa,pdb
kubectl -n demo get endpoints k8s-app
kubectl -n demo get hpa k8s-app -o jsonpath='{.status.currentReplicas}'; echo

# 5. безопасность
kubectl auth can-i list pods -n demo --as=system:serviceaccount:demo:k8s-app
kubectl -n demo get pod -o jsonpath='{.items[0].spec.securityContext.runAsNonRoot}'; echo

# 6. релизы
helm upgrade app charts/k8s-app -n demo -f values-prod.yaml --set secret.postgresPassword=devpass
helm history app -n demo
helm rollback app 1 -n demo
```

- [ ] Все 16 требований к чарту выполнены.
- [ ] Приложение доступно через Ingress, TLS работает (если включён).
- [ ] HPA и PDB существуют и показывают живые данные.
- [ ] `helm upgrade` и `helm rollback` пройдены, история ≥ 3 ревизий.
- [ ] Drain ноды не роняет сервис.
- [ ] `README` и `troubleshooting.md` соответствуют требованиям выше.
- [ ] Секретов в git нет: `git log -p | grep -iE "password|token"` пуст.
- [ ] `notes/09-kubernetes/incidents.md` — ≥ 8 записей из лабораторных.

---

## 7. Как это звучит на собеседовании

**Вопрос:** «Расскажи про свой Kubernetes-проект».

**Плохо:** «Написал Helm-чарт, задеплоил в kind, всё работает».

**Хорошо:** «Приложение из Docker-модуля упаковано в Helm-чарт: Deployment с тремя probes на разные эндпоинты, requests и limits, non-root, `preStop` и graceful shutdown на 30 секунд. Service с именованным портом, Ingress с TLS, HPA на 2–6 реплик по CPU и PDB `minAvailable: 1`. Окружения dev и prod отличаются только `values`, шаблон один, `helm template` проверяю до установки. Развернул в kind внутри VM на 8 ГБ: проверил, что `drain` ноды не роняет сервис, `helm rollback` возвращает предыдущую ревизию, а при неверном `targetPort` Ingress отдаёт 502. В `troubleshooting.md` разобрал 12 падений с реальными выводами: от Pending из-за requests до зависшего Terminating с финализатором. Отдельно объясню, почему liveness не проверяет базу и почему PDB с `minAvailable: 2` заблокировал бы drain».

Такой ответ закрывает Kubernetes, Helm, диагностику и понимание компромиссов — четыре пункта, которые спрашивают у junior и middle.
