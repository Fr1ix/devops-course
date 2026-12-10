# М9. Вопросы модуля — 40 вопросов с ответами

**Как проверять:** ответить вслух, потом открыть спойлер. Меньше 32 из 40 — модуль не закрыт.

---

## Архитектура (9.1)

1. Что происходит после `kubectl apply -f pod.yaml`?
2. Зачем нужен etcd и почему его называют единственным источником истины?
3. Что делает kubelet и чего он не делает?

## Pod и рабочие нагрузки (9.2)

4. Чем Deployment отличается от StatefulSet?
5. Что такое ReplicaSet и кто его создаёт?
6. Когда нужен Job, а когда CronJob?

## Service, Endpoints и DNS (9.3)

7. Чем ClusterIP отличается от NodePort и LoadBalancer?
8. Что такое headless Service и зачем он?
9. Почему `ndots:5` влияет на внешние запросы?

## Ingress и Gateway API (9.4)

10. Чем Ingress отличается от Ingress-контроллера?
11. Когда выбирать Gateway API вместо Ingress?

## ConfigMap и Secret (9.5)

12. Secret — это безопасное хранилище?
13. Чем `envFrom` хуже монтирования в volume?

## Probes и ресурсы (9.6)

14. Чем livenessProbe отличается от readinessProbe?
15. Почему `OOMKilled` и `Evicted` — разные вещи?
16. Зачем `preStop` и `terminationGracePeriodSeconds`?

## Планирование, HPA и PDB (9.7)

17. Как scheduler выбирает ноду для пода?
18. Что делает HPA и откуда берутся метрики?
19. Зачем нужен PodDisruptionBudget?

## Хранилище (9.8)

20. Чем PersistentVolume отличается от PersistentVolumeClaim?
21. Почему PVC висит в Pending?
22. Что даёт `reclaimPolicy: Retain`?

## RBAC и NetworkPolicy (9.9)

23. Чем Role отличается от ClusterRole?
24. Что такое default-deny?
25. Почему NetworkPolicy может не работать?

## Helm (9.10)

26. Что Helm добавляет к обычным манифестам?
27. Зачем `helm template` перед установкой?
28. Почему `helm upgrade` падает на immutable field?

## Отладка (9.11)

29. С чего начинать разбор пода в Pending?
30. Зачем `kubectl logs --previous`?
31. Как отличить проблему приложения от проблемы платформы?
32. Когда нужен `kubectl debug`?

## Жизненный цикл кластера (9.12)

33. В каком порядке обновляют кластер?
34. Что делает drain и почему он зависает?
35. Как восстановить etcd из снапшота?

## CNI и eBPF (9.13)

36. Что такое CNI?
37. Как пакет попадает на ClusterIP?
38. Почему Cilium может заменить kube-proxy?

## Локальный кластер (9.14)

39. Чем kind отличается от k3s?
40. Где хранится состояние локального кластера и как его снести?

---

## Ответы

<details><summary>1. Что происходит после `kubectl apply -f pod.yaml`?</summary>

API server аутентифицирует и авторизует запрос, прогоняет admission и валидацию, записывает объект в etcd. Scheduler выбирает ноду и пишет `nodeName`, kubelet через CRI запускает контейнеры и обновляет статус.
</details>

<details><summary>2. Зачем нужен etcd и почему его называют единственным источником истины?</summary>

Он хранит всё состояние кластера: объекты, `spec`, `status`. API server — фасад, кэши контроллеров — производные. Потеря etcd означает потерю кластера, поэтому бэкап обязателен.
</details>

<details><summary>3. Что делает kubelet и чего он не делает?</summary>

Следит за PodSpec своей ноды через API server, запускает и останавливает контейнеры через CRI, монтирует тома, сообщает статус. Он не планирует поды и не создаёт их — это работа scheduler и контроллеров.
</details>

<details><summary>4. Чем Deployment отличается от StatefulSet?</summary>

Deployment — stateless: поды взаимозаменяемы, имена случайны, обновление rolling. StatefulSet даёт стабильные имена (`db-0`), порядок запуска и свой PVC на каждый под.
</details>

<details><summary>5. Что такое ReplicaSet и кто его создаёт?</summary>

Контроллер, который держит заданное число одинаковых подов. Его создаёт Deployment на каждую ревизию шаблона; напрямую ReplicaSet почти не используют.
</details>

<details><summary>6. Когда нужен Job, а когда CronJob?</summary>

Job — задача до завершения: миграция, бэкап, пакетная обработка. CronJob — Job по расписанию с `concurrencyPolicy` и историей запусков.
</details>

<details><summary>7. Чем ClusterIP отличается от NodePort и LoadBalancer?</summary>

ClusterIP — виртуальный адрес только внутри кластера. NodePort открывает тот же сервис на порту каждой ноды (30000–32767). LoadBalancer просит внешний балансировщик у облака.
</details>

<details><summary>8. Что такое headless Service и зачем он?</summary>

Service с `clusterIP: None`: DNS возвращает IP всех подов, а не один виртуальный адрес. Нужен StatefulSet и клиентам, которым важна конкретная реплика.
</details>

<details><summary>9. Почему `ndots:5` влияет на внешние запросы?</summary>

Если в имени меньше пяти точек, резолвер сначала пробует search-домены кластера. Для `api.github.com` это лишние запросы и таймауты; лечится `ndots:2` или точкой в конце имени.
</details>

<details><summary>10. Чем Ingress отличается от Ingress-контроллера?</summary>

Ingress — объект с правилами маршрутизации, сам трафик он не обрабатывает. Контроллер (nginx, Traefik) читает правила и настраивает прокси. Без контроллера Ingress бесполезен.
</details>

<details><summary>11. Когда выбирать Gateway API вместо Ingress?</summary>

Когда нужны роли (платформа и разработчик), несколько протоколов кроме HTTP, более гибкая маршрутизация. Цена — сложнее и меньше готовых реализаций.
</details>

<details><summary>12. Secret — это безопасное хранилище?</summary>

Нет. Значение хранится в base64, а не в шифре. Защищают RBAC на чтение секретов и шифрование etcd at rest; base64 лишь кодирует.
</details>

<details><summary>13. Чем `envFrom` хуже монтирования в volume?</summary>

Переменные окружения не обновляются без перезапуска пода и попадают в `describe`, логи и дампы процесса. Смонтированный ConfigMap обновляется в файле сам.
</details>

<details><summary>14. Чем livenessProbe отличается от readinessProbe?</summary>

Провал liveness убивает контейнер и перезапускает его. Провал readiness убирает под из Endpoints, но контейнер продолжает жить и лечиться.
</details>

<details><summary>15. Почему `OOMKilled` и `Evicted` — разные вещи?</summary>

`OOMKilled` — контейнер превысил свой `limits.memory`, ядро убило процесс в cgroup. `Evicted` — kubeletу не хватило места на ноде, и он выселил под целиком.
</details>

<details><summary>16. Зачем `preStop` и `terminationGracePeriodSeconds`?</summary>

`preStop` даёт время завершить текущие запросы и компенсирует задержку обновления правил. `terminationGracePeriodSeconds` — сколько ждать между SIGTERM и SIGKILL.
</details>

<details><summary>17. Как scheduler выбирает ноду для пода?</summary>

Сначала фильтрует: хватает ли ресурсов, проходят ли taints и affinity, готов ли PVC. Потом оценивает оставшиеся ноды по score: баланс, topology spread, предпочтения.
</details>

<details><summary>18. Что делает HPA и откуда берутся метрики?</summary>

Меняет число реплик по метрикам. Ресурсные метрики даёт metrics-server через Metrics API, кастомные — Prometheus Adapter. Без metrics-server HPA показывает `<unknown>`.
</details>

<details><summary>19. Зачем нужен PodDisruptionBudget?</summary>

Ограничивает число подов, которые можно добровольно вывести (drain, обновление), через `minAvailable` или `maxUnavailable`. Drain обязан его соблюдать.
</details>

<details><summary>20. Чем PersistentVolume отличается от PersistentVolumeClaim?</summary>

PV — конкретный кусок хранилища, созданный админом или provisioner. PVC — заявка на размер и режим доступа; контроллер связывает их в `Bound`.
</details>

<details><summary>21. Почему PVC висит в Pending?</summary>

Нет StorageClass или provisioner, не подходит access mode, мало места, либо `WaitForFirstConsumer` ждёт под. Причина видна в `describe pvc`.
</details>

<details><summary>22. Что даёт `reclaimPolicy: Retain`?</summary>

После удаления PVC том остаётся в `Released`, данные целы. Переиспользовать его можно только вручную — зато `delete pvc` не стирает базу.
</details>

<details><summary>23. Чем Role отличается от ClusterRole?</summary>

Role действует в одном namespace, ClusterRole — на весь кластер. ClusterRole можно связать через RoleBinding, и тогда её правила ограничатся namespace.
</details>

<details><summary>24. Что такое default-deny?</summary>

Состояние, когда для пода есть хотя бы одна NetworkPolicy с `policyTypes: [Ingress]`. Весь входящий трафик, не разрешённый явно, блокируется.
</details>

<details><summary>25. Почему NetworkPolicy может не работать?</summary>

Её реализует CNI. Kindnet и чистый Flannel объект принимают, но трафик не фильтруют. Работают Calico и Cilium; в k3s политики обслуживает встроенный контроллер.
</details>

<details><summary>26. Что Helm добавляет к обычным манифестам?</summary>

Шаблонизацию и релизы: историю ревизий, откат, хуки, зависимости. Главное — управление релизом, а не подстановка значений.
</details>

<details><summary>27. Зачем `helm template` перед установкой?</summary>

Показывает ровно тот YAML, который уйдёт в кластер, с учётом всех `-f` и `--set`. Единственный способ поймать ошибку шаблона локально.
</details>

<details><summary>28. Почему `helm upgrade` падает на immutable field?</summary>

`spec.selector` у Deployment неизменяем. Если метки в селекторе поменялись, Helm не может пропатчить объект — нужен новый релиз или переустановка.
</details>

<details><summary>29. С чего начинать разбор пода в Pending?</summary>

С `kubectl describe pod` и блока Events. `FailedScheduling` называет причину: нехватка CPU/памяти, taints, affinity или неготовый PVC.
</details>

<details><summary>30. Зачем `kubectl logs --previous`?</summary>

Показывает логи прошлого запуска. Если контейнер уже перезапустился, текущий лог пуст, а причина падения осталась в предыдущем.
</details>

<details><summary>31. Как отличить проблему приложения от проблемы платформы?</summary>

Код выхода и события: 137/OOMKilled, `FailedScheduling`, `FailedMount` — платформа; код 1 и стектрейс в логах — приложение. Проверка через `port-forward` отделяет сеть от кода.
</details>

<details><summary>32. Когда нужен `kubectl debug`?</summary>

Когда в образе нет оболочки (distroless) или надо зайти на ноду. Он добавляет эфемерный контейнер в namespace пода или копию пода с инструментами.
</details>

<details><summary>33. В каком порядке обновляют кластер?</summary>

Сначала control plane (`kubeadm upgrade apply`), затем worker-ноды по одной (`kubeadm upgrade node`). На один minor за раз, с `kubeadm upgrade plan` до начала.
</details>

<details><summary>34. Что делает drain и почему он зависает?</summary>

Cordon плюс eviction подов с соблюдением PDB. Зависает, когда `ALLOWED DISRUPTIONS` равен нулю: drain ждёт, а не нарушает бюджет.
</details>

<details><summary>35. Как восстановить etcd из снапшота?</summary>

Остановить control plane, восстановить снапшот в новый `--data-dir`, запустить etcd с ним, затем остальные компоненты. Поверх работающего etcd нельзя.
</details>

<details><summary>36. Что такое CNI?</summary>

Спецификация плагина сети. Kubelet вызывает бинарник с `ADD`/`DEL`/`CHECK`, тот создаёт veth, выдаёт IP через IPAM и прописывает маршруты.
</details>

<details><summary>37. Как пакет попадает на ClusterIP?</summary>

Матчится в `KUBE-SERVICES`, затем `KUBE-SVC-<hash>` выбирает endpoint и делает DNAT в его IP:порт. Обратный трафик разворачивает conntrack.
</details>

<details><summary>38. Почему Cilium может заменить kube-proxy?</summary>

eBPF-программа решает DNAT на `connect()`, до выхода пакета. Цепочки iptables не нужны, а балансировка идёт на уровне сокета.
</details>

<details><summary>39. Чем kind отличается от k3s?</summary>

Kind запускает ноды как Docker-контейнеры и ставит upstream через kubeadm. K3s — один бинарник, заменяющий компоненты, с Traefik и storage из коробки.
</details>

<details><summary>40. Где хранится состояние локального кластера и как его снести?</summary>

У kind — в Docker-контейнерах `kind-*`, удаляется `kind delete cluster`. У k3s — в `/var/lib/rancher/k3s`, удаляется `/usr/local/bin/k3s-uninstall.sh`.
</details>
