# М9. Kubernetes

**90 часов = 84 часа уроков + 6 часов проект и гейт · 14 уроков · артефакт: Helm-чарт `k8s-app` в локальном кластере**

Kubernetes — самый объёмный модуль курса после Linux. И самый опасный для самоучки: он выглядит как набор YAML, которые копируют из интернета, пока не заработает. Через месяц такой «навык» рассыпается на первом же `CrashLoopBackOff`, потому что человек не понимает, кто именно в кластере принимает решения.

Модуль построен наоборот: сначала **кто и зачем** (control plane, reconciliation loop, декларативность), потом **что** (объекты), потом **как чинить**. Каждый урок заканчивается двумя поломками, которые вы воспроизводите руками, — потому что на собеседовании junior-инженера просят не «написать Deployment», а «объяснить, почему под в Pending».

К концу модуля вы умеете:

- объяснить путь запроса от `kubectl apply` до запущенного контейнера на ноде и назвать каждый компонент;
- развернуть приложение из М5 в локальном кластере (kind или k3s) внутри VM и открыть его через Ingress;
- довести Deployment до состояния, когда он переживает обновление, потерю ноды и пиковую нагрузку;
- написать Helm-чарт, из которого разворачивается всё приложение одной командой и откатывается одной командой;
- по `kubectl describe` и `get events` определить причину Pending, CrashLoopBackOff, OOMKilled, ImagePullBackOff и Service без Endpoints — без поиска в интернете;
- ответить, когда Kubernetes **не нужен**, и не притащить его туда, где хватит Docker Compose.

---

## Уроки

| Урок | Тема | Часы | Ключевое |
|---|---|---|---|
| 9.1 | Архитектура кластера: control plane, worker, reconciliation | 6 | API server, etcd, scheduler, controller-manager, kubelet, CRI, declarative |
| 9.2 | Pod и рабочие нагрузки: Deployment, StatefulSet, Job, CronJob | 6 | ReplicaSet, стратегии обновления, DaemonSet, Job/CronJob |
| 9.3 | Service, Endpoints и CoreDNS | 6 | ClusterIP, NodePort, LoadBalancer, ExternalName, headless, `ndots` |
| 9.4 | Ingress и Gateway API | 5 | ingress-nginx, host/path routing, TLS, Gateway API |
| 9.5 | ConfigMap и Secret | 5 | envFrom, volume mounts, immutability, base64 ≠ шифрование, ESO |
| 9.6 | Probes, requests/limits и graceful shutdown | 6 | liveness/readiness/startup, QoS, OOMKilled, eviction, `preStop` |
| 9.7 | Планирование, HPA и PDB | 7 | affinity, taints, topologySpread, HPA на metrics-server, PDB, VPA |
| 9.8 | Хранилище: PV, PVC, StorageClass | 6 | access modes, StatefulSet+PVC, local-path, «почему PVC в Pending» |
| 9.9 | RBAC, NetworkPolicy и Pod Security | 6 | ServiceAccount, Role/ClusterRole, `auth can-i`, default-deny, PSS |
| 9.10 | Helm: чарт, values, релизы | 7 | templates, `_helpers.tpl`, dependencies, upgrade/rollback, hooks, kustomize |
| 9.11 | Отладка: 12 сценариев | 8 | get/describe/logs/exec/events/top, Pending, CrashLoop, OOM, Evicted |
| 9.12 | Жизненный цикл кластера | 6 | kubeadm, etcd backup/restore, сертификаты, cordon/drain, upgrade, HA |
| 9.13 | CNI, kube-proxy и Cilium | 5 | как ходит пакет, iptables vs eBPF, Hubble |
| 9.14 | Локальный кластер: kind и k3s в VM | 5 | ресурсы VM, создание, сброс, ограничения |

**Итого уроков: 84 часа.** Плюс 6 часов на проект и сдачу гейта: **всего 90 часов.**

---

## Артефакт модуля

Репозиторий **`k8s-app`** в вашем `devops-journey` — Helm-чарт, из которого ваше приложение из М5 разворачивается в локальном кластере:

1. **`charts/k8s-app/`** — `Chart.yaml`, `values.yaml`, `templates/`: Deployment, Service, Ingress, HPA, PDB, ConfigMap, Secret, ServiceAccount, `_helpers.tpl`, `NOTES.txt`.
2. **`values-dev.yaml` и `values-prod.yaml`** — окружения отличаются значениями, а не копией манифестов.
3. **`README.md`** — схема (Mermaid), команды установки, таблица всех values, разбор трёх решений «почему так».
4. **`troubleshooting.md`** — 12 сценариев: симптом → почему → что делать, с реальными выводами команд из вашего кластера.
5. **`notes/09-kubernetes/`** — конспекты, таблица «объект — зачем — чем проверяю», журнал ошибок (≥ 8 записей).

Требования и критерии приёмки — в [project.md](project.md).

---

## Гейт модуля

- [ ] Все 14 уроков пройдены, лабораторные сделаны, вопросы — 32 из 40 минимум.
- [ ] Кластер поднимается в VM 8 ГБ (kind — одна нода или k3s), `kubectl get nodes` — `Ready`.
- [ ] Приложение доступно через Ingress по host-маршруту, TLS работает (самоподписанный сертификат).
- [ ] `helm install`, `helm upgrade`, `helm rollback` пройдены; `helm template` даёт валидный YAML.
- [ ] Probes настроены так, что сломанный readiness убирает под из Endpoints, а liveness перезапускает.
- [ ] HPA масштабирует по CPU под нагрузкой `hey`/`ab`, и вы объясняете, откуда берутся метрики.
- [ ] StatefulSet с PVC: данные PostgreSQL переживают удаление пода.
- [ ] NetworkPolicy default-deny: app→db работает, остальное — нет.
- [ ] `kubectl auth can-i` подтверждает, что ServiceAccount умеет только `get/list` подов в `demo`.
- [ ] Все 12 сценариев из [troubleshooting.md](troubleshooting.md) воспроизведены и починены.
- [ ] Умею без подсказок: объяснить путь запроса, найти причину Pending, откатить релиз, объяснить, зачем нужен PDB.

Полный чек-лист с командами проверки — [checklist.md](checklist.md). Банк вопросов — [questions.md](questions.md).

---

## Что важно не пропустить

1. **9.1 и 9.6.** Архитектура и probes — два места, где новичок экономит время и теряет всё остальное. Без понимания reconciliation loop `kubectl describe` читается как гадание; без probes кластер честно раздаёт трафик на мёртвые поды.
2. **9.11 (отладка).** Восемь часов, самый практический урок модуля. Именно он превращает «я прочитал про K8s» в «я могу дежурить».
3. **9.6 и 9.8 вместе.** `OOMKilled` — это про limits, а `Evicted` — про requests и давление на ноду. Путать их — классика, и на собеседовании это ловится первым вопросом.
4. **9.2 (стратегии обновления).** Rolling update с неверным `maxUnavailable` и без readiness — это недоступность сервиса на каждом релизе.

---

## Среда

Все лабораторные — **внутри VM Ubuntu Server 24.04** из М0, без облака. Гипервизор: VirtualBox/VMware/Hyper-V, VM 4 vCPU, **8 ГБ RAM**, 60 ГБ диска.

| Вариант | RAM на кластер | Когда выбирать |
|---|---|---|
| **k3s** одной командой | ~0.7–1 ГБ | основной путь: легче, уже есть Traefik, local-path, ServiceLB |
| **kind**, одна нода | ~1.5–2 ГБ | когда нужен «чистый» upstream-кластер и несколько нод для drain |
| kind, 3 ноды | ~4.5 ГБ | не влезает в 8 ГБ вместе с хостом — только если VM 12 ГБ |
| minikube | ~2–3 ГБ | не используем: лишний слой и свой драйвер |

Правило по памяти: **на VM 8 ГБ не запускайте больше одного кластера одновременно** и не держите рядом `docker compose up` из М5. Перед лабораторной: `free -h`, `docker system prune -f`, при нехватке — снапшот и откат.

Порты с хоста (проброс из М0): `127.0.0.1:8080 → 80` — на него смотрит Ingress; `127.0.0.1:8443 → 443` — TLS. `kubectl` 1.31+, kind 0.24+, k3s v1.31+, Kubernetes 1.31/1.32.

---

## Как проходить

| Шаг | Что делать | Время |
|---|---|---|
| 1 | Прочитать урок, сделать лабораторную целиком | ~60% времени урока |
| 2 | Сделать блок «Сломай и почини» и записать разбор в журнал | ~20% |
| 3 | Ответить на 10 вопросов вслух, потом открыть спойлеры | ~10% |
| 4 | Отметить чек-лист §8 | ~10% |

Порядок обязателен: 9.14 (кластер) стоит последним по номеру, но **кластер вы поднимаете на 9.1** — иначе лабораторные некуда применять. Урок 9.14 читайте сразу после 9.1, если поднимаете k3s впервые.

---

## Дальше

М10. Observability: Prometheus + Grafana + Loki, дашборд RED, 5 алертов с runbook, SLO 99.9%. Кластер из М9 станет стендом для мониторинга.
