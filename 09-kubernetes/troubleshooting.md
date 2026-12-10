# М9. Troubleshooting: 12 проблем Kubernetes

Формат: **симптом → почему → что делать**. Все команды — для кластера внутри VM Ubuntu 24.04 (k3s или kind), namespace `demo`.

---

## 1. Под в `Pending`

**Симптом:** `kubectl get pods` показывает `Pending` минутами, в `kubectl get events` — `FailedScheduling`.

**Почему:** планировщик не нашёл ноду: не хватает CPU или памяти под `requests`, стоят taints, не совпадает `nodeSelector`/affinity, не готов PVC, нода в `SchedulingDisabled`.

**Что делать:**

```bash
kubectl -n demo describe pod <pod> | tail -20
kubectl describe node | grep -A5 "Allocated resources"
kubectl get nodes
kubectl -n demo get pvc
kubectl get pod <pod> -o jsonpath='{.spec.nodeSelector}'; echo
```

В событии написано точное число: `0/1 nodes are available: 1 Insufficient memory`. Дальше три пути: снизить `requests`, добавить ноду/снять taint (`kubectl taint node <n> <key>-`), починить PVC. `Pending` из-за `nodeSelector` лечится правкой манифеста, а не пересозданием пода.

---

## 2. `CrashLoopBackOff`

**Симптом:** под циклически перезапускается, `RESTARTS` растёт, пауза между попытками увеличивается до 5 минут.

**Почему:** контейнер стартует и завершается. Причины: ошибка в команде, отсутствует переменная или файл, не подключается БД, падает liveness-проба, приложение не ловит SIGTERM.

**Что делать:**

```bash
kubectl -n demo describe pod <pod> | grep -A5 "Last State"
kubectl -n demo logs <pod> --previous
kubectl -n demo logs <pod> --previous --tail=50
kubectl -n demo get pod <pod> -o jsonpath='{.status.containerStatuses[0].lastState.terminated.exitCode}'; echo
```

Код 1 — ошибка приложения (читайте стектрейс), 127 — команда не найдена, 137 — OOM или SIGKILL, 143 — SIGTERM. Если логи пусты, а `Last State` — `Error`, проверьте `command`/`args` и `env`. `CrashLoopBackOff` — состояние, а не причина: лечить надо то, что в логах.

---

## 3. `ImagePullBackOff` / `ErrImagePull`

**Симптом:** под висит в `ImagePullBackOff`, в событиях `Failed to pull image`.

**Почему:** неверный тег или имя образа, приватный registry без секрета, истёкший токен, лимит Docker Hub, образ под другую архитектуру.

**Что делать:**

```bash
kubectl -n demo describe pod <pod> | grep -A3 "Failed to pull"
kubectl -n demo get pod <pod> -o jsonpath='{.spec.containers[0].image}'; echo
kubectl -n demo create secret docker-registry regcred \
  --docker-server=<registry> --docker-username=<user> --docker-password=<token>
kubectl -n demo patch deploy <deploy> \
  -p '{"spec":{"template":{"spec":{"imagePullSecrets":[{"name":"regcred"}]}}}}'
```

`manifest unknown` — тег не существует; `unauthorized`/`401` — нет секрета или он не привязан к PodSpec; `toomanyrequests` — лимит registry; `no match for platform` — образ `arm64` на `amd64`. Проверять образ лучше отдельно: `docker pull <image>` внутри VM.

---

## 4. `OOMKilled`, код 137

**Симптом:** контейнер перезапускается, в `describe` — `Last State: Terminated, Reason: OOMKilled`, в логах пусто.

**Почему:** процесс превысил `limits.memory`, ядро убило его в cgroup. Частая причина — лимит меньше реального потребления приложения или утечка памяти.

**Что делать:**

```bash
kubectl -n demo describe pod <pod> | grep -E "OOMKilled|Limits|Requests"
kubectl -n demo top pod <pod> --containers
kubectl -n demo get pod <pod> -o jsonpath='{.status.qosClass}'; echo
free -h
```

Поднять `limits.memory` до измеренного потребления плюс запас 20–30%, либо снизить потребление (heap JVM, кэш, воркеры). Не путать с `Evicted`: там под выселен из-за давления на ноду, а не из-за своего лимита.

---

## 5. Service без Endpoints

**Симптом:** `kubectl get svc` показывает ClusterIP, но `curl` на него висит; `kubectl get endpoints <svc>` — `<none>`.

**Почему:** селектор сервиса не совпадает с метками подов, неверный `targetPort` или имя порта, поды не проходят readiness.

**Что делать:**

```bash
kubectl -n demo get endpoints <svc>
kubectl -n demo get pods --show-labels
kubectl -n demo describe svc <svc> | grep -i selector
kubectl -n demo get pod <pod> -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}'; echo
kubectl -n demo port-forward svc/<svc> 8080:80
```

Сравнить `selector` сервиса с `labels` подов и `targetPort` с `containerPort`. Если Endpoints появились, а `curl` не работает — смотреть NetworkPolicy и readiness. Пустые Endpoints при `Running` подах почти всегда означают несовпадение меток.

---

## 6. Ingress отдаёт 502 или 504

**Симптом:** снаружи `502 Bad Gateway` или `504 Gateway Time-out`, при этом поды `Running`.

**Почему:** контроллер не достучался до backend: пустые Endpoints, неверный порт, под упал, таймаут ответа приложения.

**Что делать:**

```bash
kubectl -n demo describe ingress <ing>
kubectl -n demo get endpoints <svc>
kubectl -n ingress-nginx logs deploy/ingress-nginx-controller --tail=30
kubectl -n demo port-forward svc/<svc> 8080:80
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/
```

502 — контроллер получил отказ или пустой backend: проверьте `targetPort` и Endpoints. 504 — backend не ответил за `proxy-read-timeout`: ищите долгие запросы и таймауты приложения. Ошибка в `ingressClassName` даёт 404, а не 502, — это другой диагноз.

---

## 7. PVC в `Pending`

**Симптом:** `kubectl get pvc` — `Pending`, под тоже `Pending` с событием `FailedMount` или `pod has unbound immediate PersistentVolumeClaims`.

**Почему:** нет StorageClass или provisioner, `storageClassName` указывает на несуществующий класс, несовместимый `accessModes`, не хватает места, `WaitForFirstConsumer` ждёт под.

**Что делать:**

```bash
kubectl get sc
kubectl -n demo describe pvc <pvc>
kubectl -n demo get pvc <pvc> -o yaml | grep -E "storageClassName|accessModes"
kubectl get pv
```

В kind нет StorageClass — поставить `local-path-provisioner` или использовать `hostPath`. В k3s класс `local-path` есть по умолчанию. `WaitForFirstConsumer` — норма: PV создастся после появления пода. Проверить, что запрошенный размер не больше доступного.

---

## 8. `kubectl` не видит контекст или кластер

**Симптом:** `The connection to the server 127.0.0.1:6443 was refused`, `error: current-context is not set` или kubectl смотрит в чужой кластер.

**Почему:** контекст указывает на удалённый кластер, `KUBECONFIG` переопределён, k3s-конфиг принадлежит root и не скопирован, API server не запущен.

**Что делать:**

```bash
kubectl config get-contexts
kubectl config current-context
echo "$KUBECONFIG"
ls -l /etc/rancher/k3s/k3s.yaml ~/.kube/config
sudo systemctl status k3s --no-pager
```

Переключиться: `kubectl config use-context kind-lab`. Если `KUBECONFIG` указывает на несуществующий файл — убрать переменную. Для k3s скопировать конфиг и сменить владельца: `sudo cp /etc/rancher/k3s/k3s.yaml ~/.kube/config && sudo chown $USER:$USER ~/.kube/config`.

---

## 9. `Unauthorized` и `Forbidden`

**Симптом:** `error: You must be logged in to the server (Unauthorized)` или `pods is forbidden: User ... cannot list resource "pods"`.

**Почему:** 401 — не прошла аутентификация: истёк токен, битый сертификат, не тот kubeconfig. 403 — аутентификация прошла, но RBAC не разрешает действие.

**Что делать:**

```bash
kubectl auth can-i list pods -n demo
kubectl auth can-i list pods -n demo --as=system:serviceaccount:demo:app
kubectl -n demo describe sa app
kubectl -n demo get role,rolebinding
kubectl config view --minify | grep -E "token|client-certificate"
```

Для 403 добавить Role/RoleBinding на нужный ресурс (`pods`, `pods/log` — разные ресурсы). Для 401 проверить срок сертификата (`kubeadm certs check-expiration`) и актуальность токена. `auth can-i --as` — единственная надёжная проверка прав.

---

## 10. `helm upgrade` падает на immutable field

**Симптом:** `Error: UPGRADE FAILED: cannot patch "app" with kind Deployment: ... spec.selector: Invalid value: ... field is immutable`.

**Почему:** изменились метки в `spec.selector` — обычно через `fullnameOverride`, `nameOverride` или правку `_helpers.tpl`. Selector у Deployment нельзя изменить на живом объекте.

**Что делать:**

```bash
helm history app -n demo
helm get manifest app -n demo | grep -A5 "selector:"
helm template app ./k8s-app -f values.yaml | grep -A5 "selector:"
helm uninstall app -n demo
helm install app ./k8s-app -n demo -f values.yaml
```

Не менять поля, участвующие в селекторе, при живом релизе. Правильный путь — новый релиз с другим именем, затем удаление старого. Альтернатива — `helm uninstall` + `helm install`, но это простой сервиса.

---

## 11. Нода `NotReady`

**Симптом:** `kubectl get nodes` — `NotReady`, поды на ноде не перезапускаются, новые туда не планируются.

**Почему:** kubelet не может достучаться до API, у ноды `DiskPressure`/`MemoryPressure`, не запущен CNI, разъехалось время, кончилось место в `/var/lib/kubelet`.

**Что делать:**

```bash
kubectl describe node <node> | grep -A10 Conditions
kubectl describe node <node> | grep -A5 "Allocated resources"
sudo systemctl status kubelet --no-pager
sudo journalctl -u kubelet -n 50
df -h /var/lib/kubelet
kubectl -n kube-system get pods -o wide | grep <node>
```

`DiskPressure` — чистить образы и логи (`crictl rmi --prune`). `MemoryPressure` — снять нагрузку. Если kubelet не стартует, смотреть `journalctl`: часты ошибки сертификата и недоступного API. CNI без агента на ноде даёт `NotReady` даже при живом kubelet.

---

## 12. DNS не резолвится в поде

**Симптом:** `nslookup: bad address`, `Could not resolve host`, приложение пишет `Name or service not known`, хотя по IP всё работает.

**Почему:** нет egress до CoreDNS (NetworkPolicy), CoreDNS не запущен, неверный `ndots`/`search`, сломан `/etc/resolv.conf`, несовпадение `dnsPolicy`.

**Что делать:**

```bash
kubectl -n demo exec <pod> -- cat /etc/resolv.conf
kubectl -n demo exec <pod> -- nslookup kubernetes.default
kubectl -n kube-system get pods -l k8s-app=kube-dns
kubectl -n kube-system logs deploy/coredns --tail=30
kubectl -n demo get networkpolicy
```

В `resolv.conf` должен быть `nameserver` с IP CoreDNS и `search <ns>.svc.cluster.local`. Если DNS не отвечает только из одного namespace — ищите egress-политику без разрешения на UDP/TCP 53. Для внешних имён проверьте `ndots`: пять точек заставляют резолвер сначала пробовать домены кластера.

---

## Если ничего не помогло

1. Собрать три вещи: `kubectl describe`, `kubectl get events --sort-by=.lastTimestamp`, логи предыдущего контейнера.
2. Проверить снизу вверх: нода `Ready` → системные поды `Running` → Endpoints непустые → `port-forward` работает → только потом Ingress.
3. Записать в журнал: симптом, три проверенные гипотезы, что помогло. Через месяц это сэкономит час.
