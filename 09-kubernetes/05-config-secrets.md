# 9.5. ConfigMap и Secret

**5 часов · где живёт конфигурация и почему base64 — не шифрование**

---

## 1. Зачем это

Конфигурация не должна быть внутри образа: один и тот же образ едет в dev, stage и prod, отличаются только значения. Если конфиг вшит, вы собираете три образа и теряете «build once, deploy many».

ConfigMap решает это для обычных данных, Secret — для паролей и ключей. Разница не в безопасности, а в намерении: у Secret отдельные права RBAC и он не выводится в `describe`. Но **в etcd он лежит в base64**, то есть читается любым, у кого есть доступ к etcd.

Спрашивают: «чем ConfigMap отличается от Secret», «шифрует ли base64», «что лучше — env или volume», «почему под не перезапустился после изменения ConfigMap».

---

## 2. Теоретический базис

### ConfigMap

Объект с набором пар ключ-значение: `data` (UTF-8 строки) и `binaryData` (base64 для бинарных файлов). Ограничение — 1 МБ. ConfigMap живёт в namespace, и под может ссылаться только на ConfigMap своего namespace.

Три способа использовать: `env` (одна переменная из ключа), `envFrom` (все ключи как переменные), volume (каждый ключ — файл). В 95% случаев хватает первых трёх.

### Secret

Технически тот же объект: `data` (значения в base64) или `stringData` (обычные строки, кодируются при записи). Типы: `Opaque`, `kubernetes.io/tls`, `kubernetes.io/dockerconfigjson`.

**base64 — это кодирование, а не шифрование.** Оно обратимо командой `echo <value> | base64 -d` и не требует ключа. Нужно оно только затем, чтобы бинарные данные помещались в текстовый YAML.

Что реально защищает Secret: **RBAC** (отдельные права на чтение), **шифрование at rest** в etcd (настройка API server, в managed-кластерах обычно включена) и **внешние хранилища** (Vault + ESO). В локальном кластере шифрования нет — считайте значения открытыми.

### env против volume

| | env / envFrom | volume |
|---|---|---|
| обновление без рестарта | нет, значения фиксируются при старте | да, файл в поде обновляется (kubelet, до минуты) |
| секреты в `ps`/`env` | видны в окружении и в `/proc` | видны как файл с правами `0400` |
| удобство | одно поле | нужен `volumeMounts` |

Правило: **секреты — в volume, если приложение читает файл**; параметры, которые не меняются на лету, — в env. Если приложение читает только env, перезапуск при изменении неизбежен — и это надо автоматизировать (аннотация с хэшем, см. §6).

### immutability

`immutable: true` запрещает изменение объекта: только создать заново или удалить. Плюс — kubelet не опрашивает API на каждый под, меньше нагрузка на control plane. Минус — обновление конфига требует новой версии объекта и правки ссылок. В проде это часто правильный выбор: конфиг меняется вместе с релизом.

### External Secrets Operator (обзор)

ESO — контроллер, который читает секреты из внешнего хранилища (Vault, AWS Secrets Manager, Yandex Lockbox) и создаёт из них обычные Secret. Вы описываете `ExternalSecret` со ссылкой на путь в Vault, ESO синхронизирует значение и обновляет Secret при ротации. Исходных данных в кластере нет, но результат всё равно лежит в etcd — encryption at rest остаётся нужным.

---

## 3. Команды и синтаксис

| Команда / поле | Что механически происходит |
|---|---|
| `kubectl create configmap app --from-literal=K=V` | создаёт ConfigMap с одной парой |
| `--from-file=nginx.conf` | ключ = имя файла, значение = содержимое |
| `--from-env-file=.env` | каждая строка `K=V` становится ключом |
| `data` / `binaryData` | строки UTF-8 / base64-бинарные значения |
| `stringData` (только Secret) | пишете открытым текстом, API кодирует сам |
| `env[].valueFrom.configMapKeyRef` | одна переменная из конкретного ключа |
| `envFrom[].configMapRef` | все ключи объекта как переменные окружения |
| `volumes[].configMap` / `.secret` | монтирует ключи файлами в каталог |
| `kubectl get secret app -o jsonpath='{.data.PASS}' \| base64 -d` | прочитать значение |
| `kubectl -n demo describe pod <p>` | значения Secret не показывает, только имена |

---

## 4. Лабораторная работа

### Шаг 1. ConfigMap тремя способами

```bash
kubectl create namespace demo
printf 'user=app\nlog_level=info\n' > ~/app.env
kubectl -n demo create configmap app-env --from-env-file=~/app.env
kubectl -n demo create configmap app-lit --from-literal=GREETING='привет'
printf 'server { listen 80; }\n' > ~/site.conf
kubectl -n demo create configmap app-file --from-file=site.conf=~/site.conf
kubectl -n demo get cm
kubectl -n demo get cm app-env -o yaml
```

**Проверка:** три ConfigMap, у `app-env` два ключа, у `app-file` ключ `site.conf`.

### Шаг 2. Secret и его «защита»

```bash
kubectl -n demo create secret generic db --from-literal=password='s3cr3t'
kubectl -n demo get secret db -o jsonpath='{.data.password}' | base64 -d; echo
kubectl -n demo get secret db -o yaml | grep password
```

**Проверка:** первая команда печатает `s3cr3t` — то есть любой с правом чтения секрета получает пароль.

### Шаг 3. envFrom и точечная ссылка

```bash
cat > ~/cm-pod.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: cfg
  namespace: demo
spec:
  containers:
    - name: app
      image: busybox:1.36
      command: ["sh", "-c", "env | sort; sleep 3600"]
      envFrom:
        - configMapRef:
            name: app-env
      env:
        - name: GREETING
          valueFrom:
            configMapKeyRef:
              name: app-lit
              key: GREETING
        - name: DB_PASSWORD
          valueFrom:
            secretKeyRef:
              name: db
              key: password
EOF
kubectl apply -f ~/cm-pod.yaml
kubectl -n demo logs cfg | grep -E 'user|log_level|GREETING'
kubectl -n demo exec cfg -- printenv DB_PASSWORD
```

**Проверка:** в окружении есть `user`, `log_level`, `GREETING`, `DB_PASSWORD`.

### Шаг 4. Volume и обновление файла

```bash
cat > ~/vol-pod.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: vol
  namespace: demo
spec:
  containers:
    - name: app
      image: nginx:1.27-alpine
      volumeMounts:
        - name: cfg
          mountPath: /etc/nginx/conf.d
        - name: secret
          mountPath: /etc/secret
          readOnly: true
  volumes:
    - name: cfg
      configMap:
        name: app-file
    - name: secret
      secret:
        secretName: db
EOF
kubectl apply -f ~/vol-pod.yaml
kubectl -n demo exec vol -- ls -l /etc/nginx/conf.d /etc/secret
kubectl -n demo exec vol -- cat /etc/secret/password; echo
```

**Проверка:** в `/etc/nginx/conf.d` лежит `site.conf`, в `/etc/secret` — ключ `password` с правами `0400` и значением `s3cr3t`.

### Шаг 5. Изменение конфига и поведение пода

```bash
kubectl -n demo patch configmap app-file --type=merge \
  -p '{"data":{"site.conf":"server { listen 8080; }\n"}}'
sleep 60
kubectl -n demo exec vol -- cat /etc/nginx/conf.d/site.conf
kubectl -n demo exec cfg -- printenv user
```

**Проверка:** в файле уже `listen 8080`, а переменная `user` в `cfg` осталась прежней — env не обновляется.

### Шаг 6. immutable и уборка

```bash
kubectl -n demo create configmap locked --from-literal=A=1
kubectl -n demo patch configmap locked --type=merge -p '{"immutable":true}'
kubectl -n demo patch configmap locked --type=merge -p '{"data":{"A":"2"}}'
kubectl delete namespace demo --wait=false
```

**Проверка:** последний патч отклонён с `Forbidden: field is immutable`.

---

## 5. Частые ошибки новичков

1. **Коммитить Secret в git «потому что он закодирован».** Это тот же пароль открытым текстом: `base64 -d` не требует ключа.
2. **Ждать, что под перезапустится после правки ConfigMap.** env фиксируется при старте, файл обновится, но приложение может его не перечитать.
4. **`envFrom` с ключами, которые не являются валидными именами переменных.** Ключ `my.key` пропускается молча — переменной не будет.
5. **Ссылка на несуществующий ключ без `optional: true`.** Под в `CreateContainerConfigError`, в событиях `couldn't find key`.
6. **Секрет в env большого приложения.** Виден в `docker inspect`, в `/proc/1/environ` и в дампах процесса.
7. **Монтирование ConfigMap поверх каталога с файлами образа.** Каталог перекрывается целиком, остальные файлы исчезают — монтируйте через `subPath` точечно.
8. **`immutable: true` и попытка обновить.** Только новый объект и правка ссылок.
9. **ConfigMap из другого namespace.** Под видит только свой: `configmap "x" not found`, хотя `get cm -A` его показывает.

---

## 6. Сломай и почини

### Поломка 1: под в `CreateContainerConfigError`

```bash
kubectl create namespace demo
kubectl -n demo create secret generic db --from-literal=password='s3cr3t'
cat > ~/bad.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: bad
  namespace: demo
spec:
  containers:
    - name: app
      image: busybox:1.36
      command: ["sh", "-c", "sleep 3600"]
      env:
        - name: DB_PASSWORD
          valueFrom:
            secretKeyRef:
              name: db
              key: pass
EOF
kubectl apply -f ~/bad.yaml
kubectl -n demo get pod bad
kubectl -n demo describe pod bad | tail -6
```

**Симптом:** статус `CreateContainerConfigError`, контейнер даже не пытался стартовать.

**Разбор:** в манифесте ключ `pass`, а в Secret — `password`. kubelet не может собрать окружение и не создаёт контейнер. Это не ошибка образа и не ошибка приложения: `kubectl logs` будет пуст, потому что контейнера нет.

**Лечение:** `kubectl get secret db -o jsonpath='{.data}'` — увидеть реальные ключи; исправить манифест. Если ключ может отсутствовать, ставить `optional: true` и обрабатывать отсутствие в коде — но лучше не делать конфиг необязательным.

### Поломка 2: конфиг обновили, приложение работает по-старому

```bash
kubectl -n demo create configmap web-cfg --from-literal=mode=old
kubectl -n demo create deploy web --image=nginx:1.27-alpine
kubectl -n demo set env deploy/web MODE=old
kubectl -n demo patch configmap web-cfg --type=merge -p '{"data":{"mode":"new"}}'
kubectl -n demo exec deploy/web -- printenv MODE
```

**Симптом:** в ConfigMap `mode=new`, а приложение видит `old`.

**Разбор:** Deployment не знает о ConfigMap: в `spec.template` нет поля, которое изменилось бы. Контроллер видит тот же шаблон и не делает новый ReplicaSet. Даже при монтировании томом приложение читает файл только при старте.

**Лечение:** аннотация с хэшем конфига в `spec.template.metadata.annotations` — хэш меняется, PodTemplate меняется, rollout идёт сам. В Helm это `checksum/config`. Ручной вариант: `kubectl rollout restart`.

---

## 7. Контрольные вопросы

<details><summary>1. Чем ConfigMap отличается от Secret технически?</summary>

Почти ничем: то же хранилище ключ-значение, разница в типе, поле `stringData` и правах RBAC. «Secret безопаснее» верно только при настроенном шифровании etcd.
</details>

<details><summary>2. Шифрует ли base64?</summary>

Нет. Это обратимое кодирование без ключа: `base64 -d` восстанавливает значение. Оно нужно, чтобы бинарные данные помещались в текстовый YAML.
</details>

<details><summary>3. Что реально защищает Secret?</summary>

RBAC, encryption at rest в etcd, отсутствие значений в `describe`, внешние хранилища через ESO. Сам объект защиты не даёт.
</details>

<details><summary>4. Чем `envFrom` отличается от `env.valueFrom`?</summary>

`envFrom` подставляет все ключи объекта как переменные, `valueFrom` — один ключ в одну переменную. `envFrom` удобнее, но имена переменных задаёт ConfigMap.
</details>

<details><summary>5. Обновляется ли конфиг в поде без рестарта?</summary>

Из тома — да, kubelet перезаписывает файл в течение минуты. Через env — нет никогда: значения фиксируются при создании контейнера.
</details>

<details><summary>6. Что делает `immutable: true`?</summary>

Запрещает изменения `data`: обновление только через новый объект. Плюс — kubelet не опрашивает API на каждый под.
</details>

<details><summary>7. Почему под в `CreateContainerConfigError`?</summary>

Не удалось собрать окружение: нет ConfigMap/Secret, нет ключа или объект в другом namespace. Контейнер не создаётся, поэтому логов нет.
</details>

<details><summary>8. Почему под не перезапустился после `apply` ConfigMap?</summary>

Deployment не следит за ConfigMap. Нужна аннотация с хэшем конфига в шаблоне пода или `rollout restart`.
</details>

<details><summary>9. Что делает External Secrets Operator?</summary>

Синхронизирует секреты из внешнего хранилища в обычные Secret по описанию `ExternalSecret`. В git лежит ссылка на путь в Vault, а не значение.
</details>

<details><summary>10. Почему секреты лучше монтировать томом?</summary>

Файл с правами `0400` не попадает в `docker inspect` и в дампы окружения, а значение ротируется без пересоздания контейнера. Минус — приложение должно читать файл.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил, почему base64 — не шифрование, и показал `base64 -d`.
- [ ] Создал ConfigMap тремя способами и назвал поля.
- [ ] Подключил конфиг через `envFrom`, `valueFrom` и томом.
- [ ] Показал разницу: файл обновился, env — нет.
- [ ] Воспроизвёл `CreateContainerConfigError` и нашёл причину в событиях.
- [ ] Сделал `immutable: true` и увидел отказ на патч.
- [ ] Объяснил, как заставить Deployment перезапуститься при изменении конфига.
- [ ] Рассказал, зачем ESO и что остаётся в etcd после синхронизации.

**Дальше:** [9.6. Probes, requests/limits и graceful shutdown](06-probes-resources.md).
