# 11.1. Секреты: Vault, External Secrets и SOPS

**7 часов · закоммиченный пароль остаётся в истории навсегда: секрет живёт вне Git, вне env и вне логов**

---

## 1. Зачем это

Секрет — единственный вид данных, утечка которого не лечится откатом: образ пересобирается, манифест правится, под перезапускается, а пароль из коммита остаётся в истории у всех, кто сделал `clone`, в форках и кэше CI — и скомпрометирован с той секунды, когда ушёл за пределы хранилища.

Переменная окружения — тоже не хранилище: `env` виден в `docker inspect`, `kubectl describe`, `/proc/1/environ` и в логах. Поэтому задача не «спрятать», а «сделать так, чтобы постоянного секрета не было»: хранилище и TTL, дальше — короткоживущий токен вместо пароля.

---

## 2. Теоретический базис

### Vault: устройство

`hashicorp/vault:1.17`; форк **OpenBao** — тот же API и команды.

- **Storage и barrier** — данные в `file`/`raft` (в dev — в памяти), зашифрованы master-ключом, который запечатан unseal-ключами по схеме Шамира (3 из 5): без ключей копия диска бесполезна.
- **Auth, engines, policy** — `token`/`kubernetes`/`oidc` для доступа, `kv`/`database`/`pki` для выдачи, HCL-политика с `capabilities` по путям, TTL у токена и секрета, audit — журнал запросов без значений.

**KV v2** версионирует значения и меняет пути: CLI обращается к `secret/db`, политика и API — к `secret/data/db` и `secret/metadata/db`. Половина ошибок «политика выдана, доступа нет» — про это.

### External Secrets Operator

ESO — контроллер, который цепочкой `ClusterSecretStore` (адрес, auth, mount) → `ExternalSecret` (key, `refreshInterval`) → `Secret` делает хранилище обычным секретом. ESO **не перезапускает поды**: он обновляет `Secret`, а приложение читает его при старте (нужен рестарт) или из файла.

### SOPS + age

SOPS шифрует файл, а не выдаёт доступ: ключ age есть только у деплоящего, манифест лежит в Git целиком, а `git diff` показывает шифротекст. Плюс — сервер не нужен, работает в GitOps и офлайне; минусы — нет ротации и динамических кредов, приватный ключ и есть секрет. В облаке аналог — **Lockbox**.

### Ротация и OIDC

Ротация — это выпустить новый секрет (в БД — второй пользователь или пароль, действующий одновременно), обновить хранилище, дождаться, пока потребители перечитают, проверить и только потом отозвать старый. «Дождаться» и есть авария: `Deployment` читает `env` один раз, поэтому под живёт со старым значением до рестарта — лечится хешем секрета в аннотации или `reloader`.

Верхняя ступень — доказать, кто ты, а не передать секрет: под предъявляет ServiceAccount-токен, Vault проверяет его через `TokenReview` и выдаёт токен по роли с TTL; в облаке то же через OIDC, и украденный токен живёт минуты.

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `vault status` | `Sealed`, версия, storage: можно ли читать данные |
| `vault operator unseal <key>` / `seal` | снимает печать (нужно `threshold` ключей) / печатает обратно |
| `vault kv put secret/db username=app password=fake` | новая версия в KV v2 |
| `vault kv get -field=password secret/db` | одно поле текущей версии |
| `vault policy write db-reader db-reader.hcl` | загружает политику (путь внутри — `secret/data/db`) |
| `vault token create -policy=db-reader -ttl=15m` | токен с политикой и сроком |
| `kubectl get secret app-db -o jsonpath='{.data.password}' \| base64 -d` | доказывает, что base64 защитой не является |
| `kubectl describe externalsecret app-db -n secure` | причина в `Events`: права, путь, токен |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/m11/01-secrets && cd ~/lab/m11/01-secrets
```

### Шаг 1. Vault в dev-режиме

```yaml
# compose.yaml
services:
  vault:
    image: hashicorp/vault:1.17
    ports: ["8200:8200"]
    environment:
      VAULT_DEV_ROOT_TOKEN_ID: root
      VAULT_DEV_LISTEN_ADDRESS: 0.0.0.0:8200
    command: server -dev
```

```bash
docker compose up -d
export VAULT_ADDR=http://127.0.0.1:8200 VAULT_TOKEN=root
vault status
```

**Проверка:** `Sealed false`, `Storage type inmem`: в dev-режиме всё в памяти, перезапуск контейнера уничтожает секреты.

### Шаг 2. KV v2, политика и TTL

```bash
vault kv put secret/db username=app password=fake-pg-pass
cat > db-reader.hcl <<'EOF'
path "secret/data/db" { capabilities = ["read"] }
path "secret/metadata/db" { capabilities = ["read", "list"] }
EOF
vault policy write db-reader db-reader.hcl
vault token create -policy=db-reader -ttl=15m

export VAULT_TOKEN=<новый токен>
vault kv get -field=password secret/db          # работает
vault kv put secret/db username=app password=x  # permission denied
vault secrets list                              # permission denied
```

**Проверка:** чтение прошло, запись и листинг запрещены — это минимальные права в действии.

### Шаг 3. ESO: Vault → Secret в кластере

```bash
helm repo add external-secrets https://charts.external-secrets.io
helm install external-secrets external-secrets/external-secrets -n external-secrets \
  --create-namespace --set installCRDs=true
kubectl create namespace secure
kubectl -n secure create secret generic vault-token --from-literal=token=root

VM_IP=$(hostname -I | awk '{print $1}')
sudo ufw allow from 10.42.0.0/16 to any port 8200 proto tcp
sed "s|VAULT_URL|http://$VM_IP:8200|" store.yaml | kubectl apply -f -
```

```yaml
# store.yaml — фрагмент
apiVersion: external-secrets.io/v1beta1
kind: ClusterSecretStore
metadata: {name: vault-backend}
spec:
  provider:
    vault:
      server: VAULT_URL
      path: secret
      version: v2
      auth: {tokenSecretRef: {name: vault-token, namespace: secure, key: token}}
---
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata: {name: app-db, namespace: secure}
spec:
  refreshInterval: 1m
  secretStoreRef: {name: vault-backend, kind: ClusterSecretStore}
  target: {name: app-db}
  data:
    - secretKey: password
      remoteRef: {key: db, property: password}
```

```bash
kubectl -n secure get externalsecret app-db
kubectl -n secure get secret app-db -o jsonpath='{.data.password}' | base64 -d; echo
```

**Проверка:** `SecretSynced`, значение равно `fake-pg-pass`. Root-токен — только для лабы: в 11.4 вы замените его на kubernetes-auth.

### Шаг 4. Ротация и закэшированный env

```bash
kubectl -n secure create deploy app --image=busybox:1.36 -- sh -c 'sleep 3600'
kubectl -n secure set env deploy/app --from=secret/app-db
kubectl -n secure rollout status deploy/app

vault kv put secret/db username=app password=fake-pg-pass-v2
sleep 70
kubectl -n secure get secret app-db -o jsonpath='{.data.password}' | base64 -d; echo
kubectl -n secure exec deploy/app -- printenv DB_PASS
```

**Проверка:** в `Secret` новое значение, в поде — старое. Это не баг ESO, а устройство `env`. Лечение — рестарт после ротации.

### Шаг 5. SOPS + age и проверка на утечку

```bash
age-keygen -o key.txt 2>/dev/null; PUB=$(grep -o 'age1[0-9a-z]*' key.txt)
cat > db-secret.yaml <<'EOF'
apiVersion: v1
kind: Secret
metadata: {name: legacy-db, namespace: secure}
stringData: {password: fake-legacy-pass}
EOF
sops -e --age "$PUB" db-secret.yaml > db-secret.enc.yaml
git init -q . && printf 'key.txt\n' > .gitignore
git add .gitignore db-secret.enc.yaml && git commit -qm "sops secret"
git show HEAD:db-secret.enc.yaml | head -6
sops -d db-secret.enc.yaml | grep -c fake-legacy-pass
git grep -n "fake-pg-pass" $(git rev-list --all); echo "код: $?"
docker compose logs vault | grep -c "fake-pg-pass"
```

**Проверка:** в коммите `ENC[AES256_GCM,...]` и публичный ключ, `fake-legacy-pass` находится только после расшифровки, `git grep` по истории пуст, в логах Vault значений нет. `key.txt` — в `.gitignore`.

---

## 5. Частые ошибки новичков

1. **«Secret в K8s зашифрован base64».** Это кодирование: значение читает любой с правом `get secrets`.
2. **Секрет в `env`, а не в файле.** Виден в `describe`, `/proc/1/environ`, дампах; после ротации живёт до рестарта.
3. **Сначала чистка Git, потом ротация.** Пока пароль жив, `git filter-repo` создаёт иллюзию. Сначала перевыпуск.
4. **Vault dev-режим «пока для теста» навсегда.** In-memory storage, root-токен без TTL, TLS выключен; перезапуск — и ESO в ошибке.
5. **Политика на `secret/*` с `read`.** В KV v2 путь данных — `secret/data/...`, поэтому политика молча не срабатывает.
6. **Root-токен в CI и на ноутбуке.** Один токен = весь Vault. Нужны токены с политикой и TTL, подам — kubernetes-auth.
7. **Ротация без потребителя.** Пароль в БД новый, в поде старый — при рестарте `password authentication failed`.
9. **Приватный ключ age рядом с шифротекстом.** `key.txt` в репозитории обнуляет защиту, как и `-o yaml` секрета в логах CI.

## 6. Сломай и почини

### Поломка 1: ESO не синхронизирует секрет

**Симптом:** `STATUS SecretSyncedError`, в `Events` — `permission denied` или `no matching secret found`; под в `CreateContainerConfigError`.

```bash
kubectl -n secure describe externalsecret app-db | tail -12
vault token lookup        # TTL и политики
```

**Разбор:** три причины по частоте: политика выдана на `secret/db`, а v2 читает `secret/data/db`; `ClusterSecretStore` смотрит не на тот mount; токен истёк по TTL.

**Лечение:** политика на `secret/data/db` и `secret/metadata/db`, новый токен, принудительная синхронизация:

```bash
vault token create -policy=db-reader -ttl=720h -field=token
kubectl -n secure create secret generic vault-token \
  --from-literal=token=<токен> --dry-run=client -o yaml | kubectl apply -f -
kubectl -n secure annotate externalsecret app-db force-sync="$(date +%s)" --overwrite
```

**Проверка:** `SecretSynced`, `Secret` появился, под в `Running`.

### Поломка 2: ротировали пароль — приложение осталось со старым

**Симптом:** в Vault и в `Secret` новый пароль, приложение отдаёт `500`, в логах `password authentication failed for user "app"`.

```bash
vault kv put secret/db username=app password=fake-pg-pass-v3
sleep 70
kubectl -n secure exec deploy/app -- printenv DB_PASS   # старое
```

**Разбор:** ESO обновил `Secret`, но контейнер получил переменную при создании; плюс старый пароль уже отозван, а новый ещё не подхвачен — классическая ротация «в один шаг».

**Лечение:** новый пароль должен действовать до переключения, а потребитель — перезапуститься:

```bash
kubectl -n secure rollout restart deploy/app
kubectl -n secure exec deploy/app -- printenv DB_PASS   # совпало
```

---

## 7. Контрольные вопросы

<details><summary>1. Почему секрет в Git нельзя «удалить»?</summary>

История неизменяема и реплицируется: клоны, форки, кэши CI. `git filter-repo` не отменяет того, что значение уже видели.
</details>

<details><summary>2. Чем base64 в Secret отличается от шифрования?</summary>

Ничем не защищает: обратимое кодирование без ключа. Любой с `get secrets` или доступом к etcd читает значение одной командой.
</details>

<details><summary>3. Почему env — плохое место для секрета?</summary>

Виден в `inspect`, `describe`, `/proc/1/environ`, дампах и логах, а после ротации остаётся в контейнере до перезапуска.
</details>

<details><summary>4. Зачем Vault запечатан и что такое unseal?</summary>

Данные зашифрованы master-ключом, он — unseal-ключами по схеме Шамира. После старта Vault не читает данные, пока операторы не соберут нужное число ключей.
</details>

<details><summary>5. Почему политика на `secret/db` не даёт доступа в KV v2?</summary>

В v2 данные на `secret/data/db`, метаданные на `secret/metadata/db`. `secret/db` — путь CLI, а не API.
</details>

<details><summary>6. Что делает ESO и чего он не делает?</summary>

Синхронизирует `Secret` из хранилища по `refreshInterval`. Не перезапускает поды и не меняет прочитанные переменные — это задача потребителя.
</details>

<details><summary>7. Когда SOPS+age лучше Vault?</summary>

Когда нет сервера и нужен GitOps/офлайн: файл шифруется целиком и лежит в Git. Минусы — нет динамических кредов и ротации, ключ надо раздавать.
</details>

<details><summary>8. Что общего у kubernetes-auth и облачного OIDC?</summary>

Оба меняют подписанный платформой JWT на короткоживущие креды. Постоянного секрета нет, украденный токен живёт минуты и привязан к нагрузке.
</details>

<details><summary>9. Как ротировать пароль БД без простоя?</summary>

Выпустить новый (второй пользователь или пароль, действующий одновременно), обновить хранилище, перечитать потребителей, проверить, отозвать старый.
</details>

<details><summary>10. Порядок действий при утечке секрета?</summary>

Перевыпустить и отозвать, проверить логи на использование, почистить историю и логи, добавить детект (gitleaks), разобрать причину. Ротация первая, чистка последняя.
</details>

---

## 8. Критерий готовности

- [ ] Объясняю, почему Git, env, base64-Secret и логи — четыре разных канала утечки.
- [ ] Vault поднят, `vault status` прочитан, разница dev-режима и файлового бэкенда сформулирована.
- [ ] Секрет в KV v2 прочитан по политике с TTL; запись и листинг запрещены.
- [ ] ESO установлен, `ExternalSecret` в `SecretSynced`, значение в поде совпадает с Vault.
- [ ] Воспроизвёл «ротировали, а под со старым env» и починил перезапуском.
- [ ] SOPS+age: шифротекст в Git, `git show` без plaintext, `sops -d` работает.
- [ ] Проверил `git grep` по истории и логи Vault на отсутствие plaintext.
- [ ] Объясняю, как kubernetes-auth заменяет root-токен и что даёт OIDC.

**Дальше:** [11.2. Сканирование и SBOM](02-scanning-sbom.md) — откуда берётся `CRITICAL` в образе и почему подпись без проверки бесполезна.
