# Гейт М9 — чек-лист

Модуль закрыт, когда каждый пункт проверен командой. «Помню, что умею» — не аргумент: Kubernetes прощает ошибки в конспекте и не прощает в `describe`.

---

## 1. Уроки и конспекты

```bash
ls ~/devops-journey/notes/09-kubernetes/
grep -c "^## " ~/devops-journey/notes/09-kubernetes/*.md
```

- [ ] Все 14 уроков пройдены, лабораторные сделаны.
- [ ] В `notes/09-kubernetes/` конспект по каждому уроку.
- [ ] Вопросы модуля — 32 из 40 минимум.
- [ ] Журнал ошибок: ≥ 8 записей, в каждой «как не повторить».

---

## 2. Кластер и контекст

```bash
kubectl config current-context
kubectl get nodes -o wide
kubectl -n kube-system get pods
free -h
```

- [ ] Контекст указывает на ваш локальный кластер, а не на чужой.
- [ ] Все ноды `Ready`, версия kubelet совпадает с API.
- [ ] Системные поды `Running`, без `CrashLoopBackOff`.
- [ ] Свободной RAM хватает: приложение и база не в свопе.

---

## 3. Pod и рабочие нагрузки

```bash
kubectl -n demo get deploy,rs,pods
kubectl -n demo rollout status deploy/web
kubectl -n demo get pods -o jsonpath='{.items[0].metadata.ownerReferences[0].kind}'; echo
```

- [ ] Объяснил цепочку Deployment → ReplicaSet → Pod.
- [ ] `rollout status` завершается успехом, ревизии видны в `rollout history`.
- [ ] StatefulSet: поды запускаются по порядку, у каждого свой PVC.
- [ ] Job завершается `Completed`, CronJob создаёт новые Job по расписанию.

---

## 4. Service, Endpoints и DNS

```bash
kubectl -n demo get svc,endpoints
kubectl -n demo run dns --rm -it --image=busybox:1.36 --restart=Never -- \
  nslookup web
kubectl -n demo exec <pod> -- cat /etc/resolv.conf
```

- [ ] У каждого сервиса непустые Endpoints.
- [ ] Имя `web` резолвится в ClusterIP, `web.demo.svc.cluster.local` — тоже.
- [ ] Объяснил `ndots:5` и почему внешние имена резолвятся дольше.
- [ ] Проверил доступ через NodePort и `port-forward`, назвал разницу.

---

## 5. Ingress и TLS

```bash
kubectl -n demo get ingress
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: app.local" http://127.0.0.1:8080/
curl -sk --resolve app.local:8443:127.0.0.1 https://app.local:8443/ -o /dev/null -w "%{http_code}\n"
kubectl -n demo describe ingress web | grep -A5 Rules
```

- [ ] Приложение открывается по host-маршруту, а не только по IP.
- [ ] TLS работает с самоподписанным сертификатом, `curl -k` отдаёт `200`.
- [ ] Объяснил разницу Ingress и ingress-контроллера.
- [ ] Ошибка 502/504 диагностируется по цепочке Ingress → Service → Endpoints.

---

## 6. ConfigMap и Secret

```bash
kubectl -n demo get cm,secret
kubectl -n demo exec <pod> -- env | grep APP_
kubectl -n demo get secret app-secret -o jsonpath='{.data.password}' | base64 -d; echo
```

- [ ] Конфиг приходит и через `envFrom`, и через volume.
- [ ] Объяснил, что base64 — не шифрование.
- [ ] Секреты не лежат в git, доступ к ним ограничен RBAC.
- [ ] Изменение ConfigMap в volume видно в поде без перезапуска.

---

## 7. Probes и ресурсы

```bash
kubectl -n demo get pod <pod> -o jsonpath='{.spec.containers[0].readinessProbe}'; echo
kubectl -n demo get pod <pod> -o jsonpath='{.status.qosClass}'; echo
kubectl -n demo top pod
```

- [ ] `requests` и `limits` заданы для CPU и памяти.
- [ ] Сломанный readiness убирает под из Endpoints, liveness перезапускает.
- [ ] Воспроизвёл `OOMKilled` и объяснил отличие от `Evicted`.
- [ ] Объяснил QoS-класс своего пода.

---

## 8. Планирование, HPA и PDB

```bash
kubectl -n demo get hpa
kubectl -n demo get pdb
kubectl -n demo get pods -o wide
kubectl describe node | grep -A3 Taints
```

- [ ] HPA показывает метрики, а не `<unknown>`, и масштабирует под нагрузкой.
- [ ] PDB показывает `ALLOWED DISRUPTIONS` больше нуля.
- [ ] Под с `nodeSelector`/affinity попал на нужную ноду.
- [ ] Объяснил, как taint и toleration влияют на планирование.

---

## 9. Хранилище

```bash
kubectl get sc
kubectl -n demo get pvc
kubectl -n demo get pv
kubectl -n demo delete pod db-0 && kubectl -n demo get pod db-0 -w
```

- [ ] PVC в `Bound`, StorageClass существует и помечен `(default)`.
- [ ] Данные PostgreSQL переживают удаление пода.
- [ ] Объяснил разницу RWO и RWX и почему локальный диск не даёт RWX.
- [ ] Воспроизвёл PVC в `Pending` и назвал четыре причины.

---

## 10. RBAC и NetworkPolicy

```bash
kubectl auth can-i list pods -n demo --as=system:serviceaccount:demo:app
kubectl auth can-i delete pods -n demo --as=system:serviceaccount:demo:app
kubectl -n demo get networkpolicy
kubectl -n demo run blocked --rm -it --image=busybox:1.36 --restart=Never -- \
  wget -qO- --timeout=3 http://web; echo "rc=$?"
```

- [ ] ServiceAccount умеет только `get/list` подов в `demo`.
- [ ] `auth can-i` для `delete` возвращает `no`.
- [ ] default-deny блокирует трафик, разрешённый — проходит.
- [ ] Объяснил, поддерживает ли ваш CNI NetworkPolicy.

---

## 11. Helm

```bash
helm list -n demo
helm history app -n demo
helm template app ./k8s-app -f values.yaml >/dev/null && echo "рендер ок"
helm get values app -n demo
```

- [ ] `helm list` показывает `deployed`, ревизия ≥ 2.
- [ ] `upgrade` и `rollback` пройдены, `history` отражает обе операции.
- [ ] `helm template` даёт валидный YAML до установки.
- [ ] Воспроизвёл ошибку immutable field и объяснил причину.

---

## 12. Отладка: 12 сценариев

```bash
grep -c "^## " ~/devops-journey/k8s-app/troubleshooting.md
kubectl -n demo get events --sort-by=.lastTimestamp | tail -5
kubectl -n demo describe pod <pod> | tail -15
```

- [ ] Все 12 сценариев из [troubleshooting.md](troubleshooting.md) воспроизведены.
- [ ] Для каждого записан симптом, гипотеза и лечение.
- [ ] `describe` и `events` читаются без подсказок.
- [ ] Умею отличить проблему приложения от проблемы платформы.

---

## 13. Жизненный цикл и CNI

```bash
kubectl cordon <node> && kubectl get nodes
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data --timeout=60s
kubectl uncordon <node>
sudo kubeadm certs check-expiration
sudo k3s etcd-snapshot ls
kubectl -n kube-system get ds
```

- [ ] Drain прошёл, поды переехали, нода возвращена в строй.
- [ ] Сертификаты проверены, дата истечения известна.
- [ ] Снапшот etcd/k3s снят и найден на диске.
- [ ] Назвал CNI кластера и его агенты в `kube-system`.

---

## 14. Артефакт `k8s-app`

```bash
cd ~/devops-journey/k8s-app
helm lint charts/k8s-app
helm install app charts/k8s-app -n demo --create-namespace
kubectl -n demo get deploy,svc,ingress,hpa,pdb
test -f README.md && test -f troubleshooting.md && echo "документы ок"
```

- [ ] `helm lint` без ошибок, установка одной командой.
- [ ] В чарте есть Deployment с probes и resources, Service, Ingress, HPA, PDB, ConfigMap, Secret.
- [ ] `README` содержит схему, команды и таблицу values.
- [ ] Артефакт соответствует [project.md](project.md).

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. Кластер и контекст | ☐ | |
| 3. Pod и рабочие нагрузки | ☐ | |
| 4. Service, Endpoints и DNS | ☐ | |
| 5. Ingress и TLS | ☐ | |
| 6. ConfigMap и Secret | ☐ | |
| 7. Probes и ресурсы | ☐ | |
| 8. Планирование, HPA и PDB | ☐ | |
| 9. Хранилище | ☐ | |
| 10. RBAC и NetworkPolicy | ☐ | |
| 11. Helm | ☐ | |
| 12. Отладка: 12 сценариев | ☐ | |
| 13. Жизненный цикл и CNI | ☐ | |
| 14. Артефакт `k8s-app` | ☐ | |

Все 14 — гейт М9 сдан. Отметить в трекере и переходить к М10 (Observability), где этот кластер станет стендом для Prometheus и Grafana.
