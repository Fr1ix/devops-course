# 7.4. Managed Kubernetes

**8 часов · кластер за 15 минут, и вся ответственность за то, что внутри**

---

## 1. Зачем это

Managed Kubernetes — это когда control plane (API server, etcd, scheduler, controller-manager) живёт у провайдера, а вы получаете кластер, узлы в своей сети и `kubectl`. Всё, что делает K8s кластером, уже настроено и обновляется; всё, что делает его вашим — workloads, node group, аддоны — на вас.

Это главный практический вопрос модуля: **когда managed, а когда нет**. Managed убирает обслуживание control plane и даёт интеграцию с IAM, балансировщиком и логами, но вы не зайдёте на мастер и платите за него по часам даже без нагрузки.

---

## 2. Теоретический базис

### Что даёт managed

| Слой | Managed K8s | Самостоятельный K8s |
|---|---|---|
| Control plane | провайдер: HA, обновления, etcd | вы: etcd, сертификаты, обновления |
| Узлы | ваши VM в node group | ваши VM или железо |
| Сеть, CNI | провайдер + ваши настройки | полностью ваша |
| Доступ | IAM + kubeconfig | сертификаты, RBAC вручную |
| Цена | плата за мастер + узлы | только узлы (и ваше время) |

Кластер бывает **зональным** (один мастер в зоне) и **региональным** (мастера в трёх зонах, дороже). Для учёбы — зональный: региональный нужен, когда простой API дольше минуты недопустим.

### Node group

Node group — группа одинаковых узлов в одной зоне: платформа, vCPU, память, диск, число узлов. Узлы — обычные VM, но управляются кластером: вы не ходите на них по SSH «поправить», вы меняете node group.

- `--fixed-size N` — ровно N узлов.
- `--auto-scale min=X,max=Y` — автомасштабирование по ресурсам.
- `--preemptible` — дешевле, но узел могут забрать; для прода нет.
- Отдельная node group на каждую зону — отказоустойчивость.

Узлы создаются в **вашей** подсети и с **вашей** группой безопасности. Если подсеть в другой зоне, чем node group, кластер не соберётся.

### Доступ: два разных механизма

1. **Доступ к API кластера** — `yc managed-kubernetes cluster get-credentials --external` (публичный endpoint) или `--internal` (только из VPC). Команда пишет kubeconfig и подменяет контекст.
2. **Права внутри кластера** — IAM-роли Yandex Cloud (`k8s.cluster-api.*` — доступ к API, `k8s.viewer`/`k8s.editor`/`k8s.admin` — права на объекты) синхронизируются с RBAC. Плюс обычные `ClusterRoleBinding`, если нужен тонкий контроль.

Это две разные двери: можно иметь kubeconfig, но получать `Forbidden` на `kubectl get pods`, потому что роли на объекты нет.

### Сервисные аккаунты кластера

Кластеру и узлам нужны SA:

- **SA кластера** — управлять узлами и сетью: `k8s.clusters.agent`, `vpc.publicAdmin`, `iam.serviceAccounts.user`.
- **SA узлов** — тянуть образы и писать метрики: `container-registry.images.puller`, `monitoring.editor`, `logging.writer`.

Если у SA узлов нет прав на registry, поды уходят в `ImagePullBackOff` — и это не «сломался K8s».

### Когда managed, а когда нет

Managed выбирают, когда команда небольшая, нужен прод быстро и нет своего SRE на K8s. Свой кластер (kubeadm, k3s, RKE2) — когда нужен контроль над control plane, специфичный CNI/CSI, on-prem или air-gapped, либо когда мастер-плата становится больше стоимости вашего времени.

Правило для собеседования: **managed — это про операционную нагрузку, а не про функциональность**. Kubernetes внутри один и тот же; отличается то, кто чинит etcd в три часа ночи.

### Маппинг на AWS

| Yandex Cloud | AWS |
|---|---|
| Managed Kubernetes | EKS |
| Node group | Managed node group |
| `get-credentials --external` | `aws eks update-kubeconfig` |
| SA кластера и узлов | IAM role для кластера и узлов, IRSA |
| Сервис типа LoadBalancer | Service type LoadBalancer + NLB/ALB |

---

## 3. Команды и синтаксис

| Команда / флаг | Что делает | Зачем |
|---|---|---|
| `yc managed-kubernetes cluster create --name <n>` | создать кластер | control plane у провайдера |
| `--network-name`, `--subnet-name`, `--zone` | разместить в вашей сети | узлы в вашей подсети |
| `--service-account-id`, `--node-service-account-id` | SA кластера и узлов | права на сеть, registry, логи |
| `--release-channel regular` | канал обновлений | предсказуемые версии |
| `yc managed-kubernetes node-group create --cluster-name <c>` | группа узлов | вычисления |
| `--fixed-size`, `--auto-scale`, `--preemptible` | размер и тип узлов | цена и устойчивость |
| `yc managed-kubernetes cluster get-credentials --external` | kubeconfig | доступ к API снаружи |
| `yc managed-kubernetes cluster list-access-bindings` | кто имеет доступ | аудит |
| `kubectl get nodes` | узлы и статусы | проверка, что кластер жив |
| `kubectl get pods -A` | поды всех namespace | диагностика |
| `kubectl describe pod`, `kubectl logs` | события и логи | разбор падений |
| `yc managed-kubernetes cluster delete --name <c>` | удалить кластер | уборка (сначала node group) |

---

## 4. Лабораторная работа

> **Перед лабораторной.** Платные: мастер кластера (по часам), узлы, балансировщик для `Service type=LoadBalancer`. Грант/free tier покроет пару часов, но кластер — самый дорогой ресурс модуля: создали, проверили, удалили. Если облака нет: `terraform validate` и `terraform plan` для кластера и node group, плюс разбор `kubectl`-команд по документации и манифестам.

### Шаг 1. Сервисные аккаунты и роли

```bash
yc iam service-account create --name sa-k8s-cluster
yc iam service-account create --name sa-k8s-nodes

for role in k8s.clusters.agent vpc.publicAdmin iam.serviceAccounts.user; do
  yc resource-manager folder add-access-binding cloud-stand \
    --role "$role" --service-account-name sa-k8s-cluster
done

for role in container-registry.images.puller monitoring.editor logging.writer; do
  yc resource-manager folder add-access-binding cloud-stand \
    --role "$role" --service-account-name sa-k8s-nodes
done
```

**Проверка:** `yc resource-manager folder list-access-bindings cloud-stand` показывает шесть привязок.

### Шаг 2. Кластер

```bash
yc managed-kubernetes cluster create --name k8s-stand \
  --network-name cloud-net --subnet-name app-a --zone ru-central1-a \
  --service-account-id <id-sa-k8s-cluster> \
  --node-service-account-id <id-sa-k8s-nodes> \
  --release-channel regular
yc managed-kubernetes cluster list
```

**Проверка:** статус `RUNNING`. Создание занимает 5–10 минут.

### Шаг 3. Node group

```bash
yc managed-kubernetes node-group create --cluster-name k8s-stand --name ng-a \
  --zone ru-central1-a --platform standard-v3 --cores 2 --memory 4 \
  --core-fraction 50 --disk-size 64 --disk-type network-ssd \
  --fixed-size 2 --preemptible
```

**Проверка:** `yc managed-kubernetes node-group list` — группа `RUNNING`, два узла.

### Шаг 4. Подключение

```bash
yc managed-kubernetes cluster get-credentials --name k8s-stand --external --force
kubectl get nodes
kubectl cluster-info
```

**Проверка:** две строки `Ready`; `cluster-info` показывает адрес API.

### Шаг 5. hello-world

```bash
kubectl create deployment hello --image=nginx:1.27-alpine --replicas=2
kubectl get pods -o wide
kubectl expose deployment hello --type=LoadBalancer --port=80
kubectl get svc hello -w
```

**Симптом:** поды `Running`, у сервиса появился внешний IP (1–2 минуты). `curl http://<external-ip>` отдаёт страницу nginx.

### Шаг 6. Увидеть, что внутри пода

```bash
kubectl get pods -o wide
kubectl describe pod -l app=hello | tail -15
kubectl exec -it deploy/hello -- hostname
```

**Проверка:** понимаете, на каком узле под, какие у него события и как зайти внутрь.

### Шаг 7. Уборка в правильном порядке

```bash
kubectl delete service hello
kubectl delete deployment hello
yc managed-kubernetes node-group delete --name ng-a
yc managed-kubernetes cluster delete --name k8s-stand
```

**Проверка:** `yc managed-kubernetes cluster list` пуст. Балансировщик, созданный сервисом, удаляется вместе с ним — проверьте это в консоли.

---

## 5. Частые ошибки новичков

1. **Кластер в одной зоне, node group в другой.** Узлы не создаются: подсеть другой зоны.
2. **SA узлов без `container-registry.images.puller`.** Поды висят в `ImagePullBackOff`, а кластер «зелёный».
3. **Забыли `--node-service-account-id`.** Узлы создаются, но не могут тянуть образы и писать логи.
4. **Kubeconfig от другого кластера.** `kubectl` смотрит не туда; проверяйте `kubectl config current-context`.
5. **`--external` в приватной сети.** API недоступен снаружи; нужен `--internal` и доступ из VPC.
6. **`Forbidden` при живом kubeconfig.** Не хватает роли на объекты (`k8s.viewer`), kubeconfig — только дверь.
7. **`preemptible` для прода.** Узлы забирают, поды переезжают, capacity плавает.
8. **Забыть про плату за мастер.** Кластер живёт сутками «на всякий случай» и съедает грант.
9. **`Service type=LoadBalancer` без нужды.** Каждый такой сервис — платный балансировщик.
10. **Удаление кластера с работающими узлами.** Сначала node group, потом кластер; иначе ресурсы остаются.

---

## 6. Сломай и почини

### Поломка 1: kubeconfig есть, а `kubectl` отвечает `Forbidden`

```bash
kubectl get pods
# Error from server (Forbidden): pods is forbidden: User "..." cannot list resource "pods"
```

**Симптом:** `kubectl get nodes` работает, `kubectl get pods` — `Forbidden`.

**Разбор:** доступ к API есть, прав на объекты нет. IAM-роль и RBAC — разные слои; kubeconfig не даёт прав на чтение подов.

**Лечение:** выдать роль на каталог и переподключиться.

```bash
yc resource-manager folder add-access-binding cloud-stand \
  --role k8s.viewer --user-account
yc managed-kubernetes cluster get-credentials --name k8s-stand --external --force
```

**Вывод:** `Forbidden` — это RBAC, `Unauthorized` — kubeconfig. Различайте по тексту ошибки.

### Поломка 2: поды в `ImagePullBackOff`

```bash
kubectl create deployment bad --image=cr.yandex/<registry-id>/no-such-image:v1
kubectl get pods
kubectl describe pod -l app=bad | tail -15
```

**Симптом:** `ErrImagePull` / `ImagePullBackOff`, в событиях `failed to authorize` или `not found`.

**Разбор:** либо образа нет, либо у SA узлов нет прав на registry. Сначала проверьте имя и тег, потом права.

**Лечение:** дать роль и пересоздать поды.

```bash
yc resource-manager folder add-access-binding cloud-stand \
  --role container-registry.images.puller --service-account-name sa-k8s-nodes
kubectl rollout restart deployment/bad
```

**Вывод:** `ImagePullBackOff` почти всегда «нет образа» или «нет прав», а не «сломался K8s».

---

## 7. Контрольные вопросы

<details><summary>1. Что в managed K8s делает провайдер, а что вы?</summary>

Провайдер — control plane, etcd, обновления, HA. Вы — узлы, workloads, аддоны, сеть и доступы.
</details>

<details><summary>2. За что платите в managed-кластере?</summary>

За мастер по часам, за узлы, за балансировщики сервисов и трафик. Мастер платный даже без нагрузки.
</details>

<details><summary>3. Чем зональный кластер отличается от регионального?</summary>

Зональный — один мастер в зоне, дешевле. Региональный — мастера в трёх зонах, переживает потерю зоны, дороже.
</details>

<details><summary>4. Зачем кластеру и узлам разные SA?</summary>

Разные права: кластеру — сеть и управление узлами, узлам — pull образов и метрики. Один SA на всё — лишние права.
</details>

<details><summary>5. Чем `--external` отличается от `--internal`?</summary>

`--external` пишет kubeconfig на публичный endpoint, `--internal` — на адрес внутри VPC. Второй безопаснее.
</details>

<details><summary>6. Почему `kubectl` может вернуть `Forbidden`?</summary>

Нет роли на объекты в кластере. kubeconfig даёт доступ к API, но не права на ресурсы.
</details>

<details><summary>7. Что такое node group?</summary>

Группа одинаковых узлов в одной зоне с общими параметрами. Масштабируется целиком, а не по одному.
</details>

<details><summary>8. Почему под в `ImagePullBackOff`?</summary>

Образ не найден или у SA узлов нет прав на registry. Смотрите `kubectl describe` и события.
</details>

<details><summary>9. Когда managed K8s не подходит?</summary>

Когда нужен контроль над control plane, свой CNI/CSI, on-prem или air-gapped, либо мастер-плата больше вашей экономии.
</details>

<details><summary>10. В каком порядке удалять кластер?</summary>

Сначала сервисы и node group, потом кластер. Иначе останутся узлы и балансировщики.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил разницу managed и своего K8s, назвал три случая «не managed».
- [ ] Создал SA кластера и узлов с разными ролями.
- [ ] Создал кластер и node group через `yc`, дождался `RUNNING`.
- [ ] Подключился `get-credentials --external`, увидел узлы в `Ready`.
- [ ] Задеплоил hello-world и открыл его через `Service type=LoadBalancer`.
- [ ] Показал, где живёт под (`-o wide`), и вошёл в него через `kubectl exec`.
- [ ] Воспроизвёл `Forbidden` и `ImagePullBackOff`, объяснил лечение.
- [ ] Объяснил, из чего складывается счёт за кластер.
- [ ] Удалил сервис, node group и кластер, проверил список.

### Погасить ресурсы

Платные: мастер, узлы, балансировщик сервиса. Порядок: `kubectl delete service` → `node-group delete` → `cluster delete`. Проверка: `yc managed-kubernetes cluster list` пуст, в консоли нет балансировщиков от сервиса. Мастер продолжает тарифицироваться, пока кластер существует, даже если узлов нет.

**Дальше:** [7.5. Managed PostgreSQL](05-managed-postgres.md).
