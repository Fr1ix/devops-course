# 8.2. State: что внутри, где хранить и как блокировать

**7 часов · самый недооценённый урок модуля: почти все катастрофы Terraform — это state**

---

## 1. Зачем это

Terraform выглядит как «файлы и команды», но вся его память — один JSON. Пока вы работаете один на своей VM, он лежит рядом с конфигурацией, и проблемы незаметны. Как только появляется второй инженер, CI и два окружения, начинается то, из-за чего инфраструктуру теряют: у каждого свой state, одновременные `apply` затирают друг друга, а в репозиторий уезжает файл с паролями от базы.

На собеседовании это проверяют почти всегда: «где у вас хранится state», «что будет, если два пайплайна запустятся одновременно», «почему state нельзя коммитить». Ответ «в Git» закрывает вакансию в обратную сторону.

В этом уроке вы посмотрите внутрь state, найдёте там секреты, перенесёте его в backend с блокировкой (PostgreSQL в Docker) и руками поймаете `Error acquiring the state lock`.

---

## 2. Теоретический базис

### Что лежит в state

State — JSON фиксированной структуры: `version` (сейчас 4), `terraform_version`, `serial`, `lineage`, `outputs`, `resources`.

```json
{
  "version": 4,
  "serial": 12,
  "lineage": "6f1a...",
  "outputs": { "app_secret": { "value": "s3cr3t", "type": "string" } },
  "resources": [
    { "mode": "managed", "type": "docker_container", "name": "web",
      "instances": [ { "attributes": { "id": "a1b2c3" } } ] }
  ]
}
```

Важны три вещи: **`resources`** — адрес и все атрибуты объекта, включая `sensitive`; **`serial`** — защита от перезаписи (backend отклоняет запись со старым номером); **`lineage`** — привязка к цепочке, чтобы state другого проекта не «приклеился» молча.

### Почему state — секрет

`random_password.result`, пароль БД, приватный ключ TLS, `user_data` — всё лежит в state открытым текстом. `sensitive = true` скрывает значение только в выводе команд. Три правила: state не коммитится; доступ к backend — по правам (кто читает state, тот читает секреты); шифрование — SSE в хранилище, а в OpenTofu ещё и **клиентское шифрование state** блоком `encryption`. В Terraform такого нет — аргумент за OpenTofu.

### Backend: local и remote

Backend — место, где живёт state и где происходит блокировка.

| Backend | Где state | Блокировка |
|---|---|---|
| `local` | файл рядом с кодом | нет |
| `pg` | таблица в PostgreSQL | advisory lock |
| `s3` | бакет S3 | `use_lockfile` или DynamoDB |

Remote backend даёт то, чего нет у файла: одно общее состояние для команды и CI, блокировку на время операции и историю версий.

### Блокировка: как это работает

Перед `plan`/`apply` Terraform пишет в backend объект блокировки: ID, путь, операция, пользователь, версия, время. Пока он есть, вторая операция ждёт (`-lock-timeout=60s`) или падает с `Error acquiring the state lock` и печатает `Lock Info` — кто, где и что держит. Полный текст вы увидите в лабораторной.

`terraform force-unlock <ID>` снимает блокировку принудительно — **только** если процесс действительно мёртв. Иначе два `apply` пойдут одновременно, и один затрёт результаты другого.

### Workspaces и отдельные state

`terraform workspace` — несколько state в одном backend по одному конфигу. Удобно для одинаковых dev/staging-стендов. Опасность — соблазн держать так прод, где другие права, креды и размер. Правило курса: **разные окружения с разными правами — разные каталоги и разные backend-ключи**.

### S3-backend для Yandex Object Storage

```hcl
terraform {
  backend "s3" {
    bucket                      = "tfstate-<id>"
    key                         = "dev/network/terraform.tfstate"
    region                      = "ru-central1"
    endpoints                   = { s3 = "https://storage.yandexcloud.net" }
    skip_region_validation      = true
    skip_credentials_validation = true
    skip_requesting_account_id  = true
    skip_s3_checksum            = true
    use_lockfile                = true
  }
}
```

`use_lockfile = true` (Terraform 1.10+, OpenTofu 1.10+) включает блокировку через условную запись объекта, без DynamoDB. Если хранилище условные записи не поддерживает, остаётся внешняя сериализация: `concurrency` в CI и запрет локальных `apply` в прод.

Параметры backend можно передавать при инициализации, а не хранить в коде: `terraform init -backend-config=conn_str=$PG_CONN_STR` — креды приходят из секретов CI.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `terraform init -migrate-state` | переносит state в новый backend после правки блока `backend` |
| `terraform init -reconfigure` | перечитывает backend **без** переноса state |
| `terraform init -backend-config=path.hcl` | подставляет параметры backend из файла или строки |
| `terraform state list` | адреса всех ресурсов |
| `terraform state show docker_container.web` | атрибуты одного ресурса |
| `terraform state pull` | печатает state целиком (бэкап, `jq`) |
| `terraform force-unlock <ID>` | снимает чужую блокировку |
| `terraform plan -lock-timeout=60s` | ждёт блокировку вместо ошибки |
| `terraform plan -lock=false` | не берёт блокировку (рискованно) |
| `terraform workspace list` / `new dev` | список и создание workspace |
| `terraform workspace select prod` | переключение workspace |
| `terraform apply -refresh-only` | обновить state фактами без изменений |

---

## 4. Лабораторная работа

### Шаг 1. Посмотреть в state

```bash
cd ~/lab/tf-basics
terraform apply -auto-approve
terraform state pull | jq '.serial, .lineage'
terraform state pull | jq -r '.resources[] | select(.type=="random_password") | .instances[0].attributes.result'
terraform state pull | jq -r '.outputs.app_secret.value'
```

**Проверка:** пароль из `random_password` виден открытым текстом; `serial` и `lineage` защищают от перезаписи и подмены state.

### Шаг 2. Поднять PostgreSQL для backend

```bash
docker run -d --name tfstate-db \
  -e POSTGRES_USER=tfstate -e POSTGRES_PASSWORD=tfstate -e POSTGRES_DB=tfstate \
  -p 55432:5432 postgres:16
sleep 5 && docker exec tfstate-db pg_isready -U tfstate
```

### Шаг 3. Перевести state в remote backend

```hcl
terraform {
  backend "pg" {
    conn_str    = "postgres://tfstate:tfstate@127.0.0.1:55432/tfstate?sslmode=disable"
    schema_name = "terraform"
  }
}
```

```bash
terraform init -migrate-state
```

На вопрос о копировании state ответьте `yes`. **Проверка:** `terraform plan` показывает `No changes` — state переехал вместе с ресурсами, а в базе появилась таблица:

```bash
docker exec tfstate-db psql -U tfstate -d tfstate -c 'select * from terraform.states \gx' | head -20
```

### Шаг 4. Поймать блокировку

Добавьте провайдер `time = { source = "hashicorp/time", version = "~> 0.12" }` в `required_providers` и ресурс-«задержку» (после правки — `terraform init`):

```hcl
resource "time_sleep" "hold" {
  create_duration = "60s"
}
```

```bash
# терминал 1
terraform apply -auto-approve
# терминал 2, пока идёт первый
terraform plan
```

**Проверка:** второй терминал падает с `Error: Error acquiring the state lock` и печатает `Lock Info` — кто, где и что держит. Ровно этот текст вы увидите в CI.

### Шаг 5. Снять зависшую блокировку

```bash
pgrep -af terraform
cd ~/lab/tf-basics && terraform force-unlock <ID из Lock Info>
terraform plan
```

**Проверка:** `force-unlock` просит подтверждение и печатает `State lock has been released`. При живом `apply` снятие дало бы две одновременные записи.

### Шаг 6. Workspaces: два стенда из одного кода

```bash
terraform workspace new dev
terraform workspace new prod
terraform workspace select dev && terraform apply -auto-approve
terraform workspace select prod && terraform plan
```

**Проверка:** в `dev` ресурсы есть, в `prod` план пустой — состояние у workspace своё. Запишите в конспект, почему для прода так делать не стоит.

### Шаг 7. Убрать за собой

```bash
terraform workspace select dev && terraform destroy -auto-approve
docker rm -f tfstate-db
```

Удаление базы вместе со state — учебная катастрофа: ресурсы останутся, а Terraform о них забудет. Перед этим делают `terraform state pull > backup.tfstate`.

---

## 5. Частые ошибки новичков

1. **State в Git.** Пароли уезжают в историю, и «удалить коммитом» их уже нельзя.
2. **Local state у каждого свой.** У вас три контейнера, у коллеги ноль, у CI четвёртый набор.
3. **`force-unlock` при живой сессии.** Два `apply` одновременно — дубликаты и потерянные изменения.
4. **`-lock=false` в CI «чтобы не ждать».** Ровно то, от чего блокировка защищает.
5. **Паника из-за `.terraform/terraform.tfstate`.** Это кэш конфигурации backend, а не state.
6. **`state push` без бэкапа.** Одна ошибка — и state не совпадает с реальностью.
7. **Миграция backend без `state pull` до неё.** Откатывать нечем.
8. **Бакет без версионирования.** Нет истории — нет отката к состоянию до инцидента.
9. **Креды backend в открытом блоке.** Попадают в Git и в логи `init`.

---

## 6. Сломай и почини

### Поломка 1: блокировка после падения CI

```bash
kill -9 "$(pgrep -f 'terraform apply')"
terraform plan
```

**Симптом:** `Error acquiring the state lock`, хотя процессов Terraform нет. В `Lock Info` — `Who: ci@runner-7`, время создания в прошлом.

**Разбор:** блокировка — запись в backend, а не файл на диске. Процесс убили, снять её он не успел; TTL у блокировки нет, ждать бессмысленно.

**Лечение:** убедиться, что сессия мертва (`pgrep -af terraform`, статус джобы в CI), затем `terraform force-unlock <ID>`. Если блокировку оставил коллега — сначала спросить его.

### Поломка 2: миграция backend без переноса state

```bash
# правим conn_str на другой порт и делаем
terraform init -reconfigure
terraform plan
```

**Симптом:** `init` проходит, а `plan` показывает создание **всех** ресурсов: `Plan: 3 to add`. State в новой базе пуст.

**Разбор:** `-reconfigure` говорит «перечитай конфиг и не трогай state». Terraform начинает с пустого места, объекты остаются в старой базе.

**Лечение:** `terraform init -migrate-state`, на вопрос о копировании — `yes`, затем `terraform plan` (ожидается `No changes`). Если state уже потерян, спасает только бэкап: `state pull` до миграции и `state push` после.

---

## 7. Контрольные вопросы

<details><summary>1. Почему state нельзя хранить в Git?</summary>

В нём открытым текстом лежат все атрибуты, включая пароли и ключи. История Git не стирается удобно, поэтому утечка становится постоянной.
</details>

<details><summary>2. Что записано в state кроме ID ресурсов?</summary>

Атрибуты каждого объекта, зависимости, outputs и служебные поля `serial` и `lineage`.
</details>

<details><summary>3. Зачем нужны `serial` и `lineage`?</summary>

`serial` защищает от записи устаревшего state поверх нового, `lineage` не даёт склеить state из другого проекта.
</details>

<details><summary>4. Что даёт remote backend?</summary>

Общее состояние для команды и CI, блокировку на время операции и историю версий, если хранилище её поддерживает.
</details>

<details><summary>5. Как работает блокировка?</summary>

Перед операцией Terraform пишет в backend объект с ID и метаданными. Пока он есть, вторая операция ждёт или падает с `Error acquiring the state lock`.
</details>

<details><summary>6. Когда можно делать `force-unlock`?</summary>

Только когда процесс, взявший блокировку, точно мёртв: упавший CI, убитая сессия. При живой сессии это даст две одновременные записи.
</details>

<details><summary>7. Чем `-migrate-state` отличается от `-reconfigure`?</summary>

`-migrate-state` переносит существующий state в новый backend, `-reconfigure` только перечитывает конфигурацию и оставляет state на месте.
</details>

<details><summary>8. Workspaces или отдельные каталоги?</summary>

Workspaces — для одинаковых стендов с общими правами. Для окружений с разными правами и кредами — отдельные каталоги и backend-ключи.
</details>

<details><summary>9. Что делает `use_lockfile` и чего требует?</summary>

Включает блокировку в S3 через условную запись объекта. Требует поддержки условных записей хранилищем, иначе нужен DynamoDB или внешняя сериализация.
</details>

<details><summary>10. Чем шифрование state в OpenTofu отличается от SSE?</summary>

SSE шифрует данные в хранилище, но тот, у кого есть доступ к бакету, читает их. OpenTofu шифрует state клиентом до отправки, ключ остаётся у вас.
</details>

---

## 8. Критерий готовности

- [ ] Показал пароль из state через `state pull | jq` и объяснил, почему это утечка.
- [ ] Перевёл state в backend `pg` через `init -migrate-state`, ресурсы остались управляемыми.
- [ ] Воспроизвёл `Error acquiring the state lock` двумя параллельными запусками.
- [ ] Прочитал `Lock Info` и объяснил каждое поле.
- [ ] Снял блокировку `force-unlock` и обосновал, когда так делать нельзя.
- [ ] Сделал два workspace и объяснил, почему прод так не делают.
- [ ] Знаю процедуру смены backend: бэкап → правка → `-migrate-state` → проверка плана.
- [ ] Знаю, где хранится state в Yandex Object Storage и как включается блокировка.

**Дальше:** [8.3. Модули: структура, входы, версии](03-modules.md).
