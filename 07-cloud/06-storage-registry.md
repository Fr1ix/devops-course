# 7.6. Object Storage, Container Registry и секреты

**7 часов · где живут файлы, образы и пароли — и почему не в git**

---

## 1. Зачем это

Приложению нужно три вещи помимо вычислений: хранить файлы, откуда-то брать образы и где-то держать секреты. В облаке это три отдельных сервиса, и каждый из них имеет свою модель доступа — обычно через сервисный аккаунт и роль, а не через логин и пароль.

Object Storage — S3-совместимое хранилище: бакеты, объекты, политики, версии, жизненный цикл. Сюда кладут статику, бэкапы, артефакты и логи. Container Registry — приватный склад образов, из которого их тянет Kubernetes. Lockbox — хранилище секретов, из которого приложение берёт пароль базы, не храня его в переменной в git.

Общая ошибка одна: «сделаю бакет публичным, чтобы работало» и «положу ключ в переменную окружения в CI». Оба решения экономят десять минут и стоят утечки данных.

---

## 2. Теоретический базис

### Object Storage

Бакет — контейнер для объектов; имя глобально уникально в зоне S3, поэтому `test` и `app` уже заняты. Внутри — ключи (пути) и значения; папок нет, есть префиксы.

| Понятие | Смысл |
|---|---|
| Класс хранения | standard, cold, ice: чем холоднее, тем дешевле хранение и дороже доступ |
| Версионирование | хранит все версии объекта, защищает от перезаписи и удаления |
| Жизненный цикл | правила «удалить через N дней», «перевести в cold» |
| Политика бакета | кто и что может: публичное чтение, доступ для SA |
| Presigned URL | временная ссылка на объект без выдачи ключей |

Доступ — двумя способами: IAM-роль SA (`storage.viewer`, `storage.editor`, `storage.admin`) для своих сервисов и bucket policy для внешних. Публичный бакет — это политика `public-read`, а не «галочка»; включайте её только осознанно.

S3 API работает по endpoint `https://storage.yandexcloud.net`, регион `ru-central1`. Забыть endpoint — классика: AWS CLI уходит в настоящий AWS и получает `AccessDenied`.

Статический ключ доступа (`yc iam access-key create`) — единственный способ авторизовать S3-клиент; IAM-токен здесь не работает.

### Container Registry

Registry — приватное хранилище Docker-образов. Путь образа: `cr.yandex/<registry-id>/<image>:<tag>`. Аутентификация — `yc container registry configure-docker`, который прописывает в `~/.docker/config.json` помощник, берущий IAM-токен.

Права: `container-registry.images.pusher` — пушить, `container-registry.images.puller` — тянуть. Для CI нужен pusher, для узлов Kubernetes — puller. Тег `latest` в деплое не используют: по нему нельзя сказать, что именно запущено.

### Lockbox

Секрет — набор версий, версия — набор пар ключ-значение. Значения шифруются KMS. Доступ — через IAM-роль `lockbox.payloadViewer` на секрет или каталог.

Приложение получает секрет либо через API/SDK, либо через переменную окружения, которую подставляет CI. В Kubernetes секреты из Lockbox принято синхронизировать через External Secrets Operator — это будет в М11.

Ротация: создаёте новую версию, приложение перечитывает, старая остаётся для отката. Удаление версии необратимо.

---

## 3. Команды и синтаксис

| Команда / флаг | Что делает | Зачем |
|---|---|---|
| `yc storage bucket create --name <n>` | создать бакет | хранилище объектов |
| `yc iam access-key create --service-account-name <sa>` | статический ключ S3 | авторизация aws cli |
| `aws s3 cp <file> s3://<bucket>/ --endpoint-url https://storage.yandexcloud.net` | загрузить объект | проверить доступ |
| `aws s3 presign s3://<bucket>/<key> --expires-in 3600 --endpoint-url ...` | временная ссылка | отдать файл без публичного бакета |
| `aws s3api put-bucket-versioning --bucket <b> --versioning-configuration Status=Enabled` | версии объектов | защита от перезаписи |
| `aws s3api put-bucket-lifecycle-configuration --bucket <b> --lifecycle-configuration file://lc.json` | жизненный цикл | не платить за старьё |
| `yc container registry create --name <n>` | создать registry | приватные образы |
| `yc container registry configure-docker` | включить аутентификацию docker | push/pull |
| `docker push cr.yandex/<id>/<image>:<tag>` | загрузить образ | доставка в K8s |
| `yc container image list` | образы и теги | проверить, что загрузилось |
| `yc lockbox secret create --name <n> --payload <json>` | создать секрет | пароли вне git |
| `yc lockbox payload get --secret-name <n> --key <k>` | получить значение | отдать приложению |

---

## 4. Лабораторная работа

> **Перед лабораторной.** Object Storage тарифицируется за хранение и операции, registry — за объём, Lockbox — за версии и запросы. Суммы небольшие, но бакет и registry живут, пока их не удалят. Грант/free tier покрывает лабу; уборка обязательна. Если облака нет: `terraform validate` и `terraform plan`, а S3-команды отработайте на локальном MinIO.

### Шаг 1. Сервисный аккаунт и ключ S3

```bash
yc iam service-account create --name sa-storage
yc resource-manager folder add-access-binding cloud-stand \
  --role storage.editor --service-account-name sa-storage
yc iam access-key create --service-account-name sa-storage
```

**Проверка:** в выводе `access_key` и `secret_key`. Ключ сохраните в менеджер паролей, не в git.

### Шаг 2. Бакет

```bash
yc storage bucket create --name cloud-stand-<уникальный-суффикс>
yc storage bucket list
```

**Проверка:** бакет в списке, класс хранения `standard`.

### Шаг 3. Загрузка через aws cli

```bash
aws configure set aws_access_key_id <access_key> --profile yc
aws configure set aws_secret_access_key <secret_key> --profile yc
echo "hello storage" > hello.txt
aws --profile yc --endpoint-url https://storage.yandexcloud.net \
  s3 cp hello.txt s3://cloud-stand-<суффикс>/hello.txt
aws --profile yc --endpoint-url https://storage.yandexcloud.net \
  s3 ls s3://cloud-stand-<суффикс>/
```

**Проверка:** объект в списке. Если `AccessDenied` — проверьте роль SA и endpoint.

### Шаг 4. Версии и временная ссылка

```bash
aws --profile yc --endpoint-url https://storage.yandexcloud.net \
  s3api put-bucket-versioning --bucket cloud-stand-<суффикс> \
  --versioning-configuration Status=Enabled
aws --profile yc --endpoint-url https://storage.yandexcloud.net \
  s3 presign s3://cloud-stand-<суффикс>/hello.txt --expires-in 600
curl -s "<presigned-url>"
```

**Проверка:** `curl` отдаёт `hello storage` без авторизации; ссылка живёт 10 минут. Прямой доступ к объекту без подписи — `403`.

### Шаг 5. Жизненный цикл

```bash
cat > lc.json <<'EOF'
{"Rules":[{"ID":"expire-tmp","Filter":{"Prefix":"tmp/"},"Status":"Enabled",
"Expiration":{"Days":7}}]}
EOF
aws --profile yc --endpoint-url https://storage.yandexcloud.net \
  s3api put-bucket-lifecycle-configuration \
  --bucket cloud-stand-<суффикс> --lifecycle-configuration file://lc.json
aws --profile yc --endpoint-url https://storage.yandexcloud.net \
  s3api get-bucket-lifecycle-configuration --bucket cloud-stand-<суффикс>
```

**Проверка:** правило `expire-tmp` видно в конфигурации.

### Шаг 6. Registry и образ

```bash
yc container registry create --name cloud-stand-reg
yc container registry configure-docker
docker pull nginx:1.27-alpine
docker tag nginx:1.27-alpine cr.yandex/<registry-id>/hello:v1
docker push cr.yandex/<registry-id>/hello:v1
yc container image list
```

**Проверка:** образ `hello:v1` в списке. Если `denied` — у вас нет роли pusher.

### Шаг 7. Секрет и уборка

```bash
yc lockbox secret create --name pg-password \
  --payload '[{"key":"password","text_value":"<пароль>"}]'
yc lockbox payload get --secret-name pg-password --key password | head -c 8; echo
yc container image delete --id <image-id>
yc container registry delete --name cloud-stand-reg
yc iam access-key delete --id <key-id>
```

**Проверка:** `payload get` отдаёт значение; registry и ключ удалены. Бакет удалите после очистки: `aws s3 rm s3://... --recursive`, затем `yc storage bucket delete --name ...`.

---

## 5. Частые ошибки новичков

1. **Имя бакета занято.** Оно глобально уникальное; добавьте суффикс из проекта или случайных символов.
2. **Забыт `--endpoint-url`.** AWS CLI уходит в AWS и получает `AccessDenied` или `NoSuchBucket`.
3. **Неверный регион.** Клиент подписывает запрос под другой регион — `SignatureDoesNotMatch`.
4. **Нет роли у SA.** `AccessDenied` при живом ключе: ключ даёт идентичность, роль — права.
5. **Публичный бакет «чтобы отдать файл».** Данные видны всем; для одного файла есть presigned URL.
6. **Ключ S3 в репозитории.** Сканеры находят его за сутки; ключ живёт до отзыва.
7. **Просроченный presigned URL.** Ссылка живёт минуты-часы; для постоянной отдачи — CDN или публичная политика.
8. **`docker push` без роли pusher.** `denied: requested access to the resource is denied`.
9. **Не выполнен `configure-docker`.** Docker не знает, как авторизоваться в `cr.yandex`.
10. **Удалили версию секрета.** Значение не восстановить; храните предыдущую версию до ротации.

---

## 6. Сломай и почини

### Поломка 1: `aws s3 ls` не видит бакет

```bash
aws --profile yc s3 ls s3://cloud-stand-<суффикс>/
```

**Симптом:** `An error occurred (AccessDenied)` или `NoSuchBucket`, хотя бакет точно есть.

**Разбор:** команда ушла в AWS, потому что не указан `--endpoint-url`. Ключи Yandex Cloud там не действуют.

**Лечение:** добавить endpoint (и регион в конфиг профиля).

```bash
aws --profile yc --endpoint-url https://storage.yandexcloud.net \
  s3 ls s3://cloud-stand-<суффикс>/
```

**Вывод:** любой S3-клиент требует endpoint; без него вы работаете с чужим облаком.

### Поломка 2: `docker push` отклонён

**Симптом:** `denied: requested access to the resource is denied` при пуше в `cr.yandex`.

**Разбор:** либо не выполнен `configure-docker`, либо у пользователя/SA нет роли `container-registry.images.pusher`, либо неверный registry-id в теге.

**Лечение:**

```bash
yc container registry configure-docker
yc resource-manager folder add-access-binding cloud-stand \
  --role container-registry.images.pusher --service-account-name sa-ci
docker push cr.yandex/<registry-id>/hello:v1
```

**Вывод:** `denied` — это права или аутентификация, а не «сломался Docker».

---

## 7. Контрольные вопросы

<details><summary>1. Чем бакет отличается от папки?</summary>

Папок в S3 нет: есть плоское пространство ключей с префиксами. «Папка» — это префикс в имени объекта.
</details>

<details><summary>2. Почему имя бакета должно быть уникальным?</summary>

Пространство имён S3 общее; имя входит в URL и DNS-имя, поэтому занято глобально.
</details>

<details><summary>3. Зачем нужен `--endpoint-url`?</summary>

S3-клиент по умолчанию идёт в AWS. Endpoint указывает на Yandex Cloud, иначе ключи и бакеты «не находятся».
</details>

<details><summary>4. Чем IAM-роль отличается от статического ключа?</summary>

Роль выдаёт права, ключ подтверждает личность. Ключ без роли даёт `AccessDenied`, роль без ключа не авторизует.
</details>

<details><summary>5. Что такое presigned URL?</summary>

Временная подписанная ссылка на объект. Даёт доступ, не делая бакет публичным, и истекает.
</details>

<details><summary>6. Зачем версионирование?</summary>

Сохраняет предыдущие версии объекта: защищает от случайной перезаписи и удаления. Стоит денег за хранение.
</details>

<details><summary>7. Что делает жизненный цикл?</summary>

Автоматически удаляет или переводит в холодный класс объекты по возрасту и префиксу.
</details>

<details><summary>8. Какие роли нужны для registry?</summary>

`container-registry.images.pusher` для пуша, `puller` для pull. Узлам K8s — только puller.
</details>

<details><summary>9. Как Lockbox защищает секрет?</summary>

Значения шифруются KMS, доступ — по IAM-роли, версии хранятся отдельно и ротируются.
</details>

<details><summary>10. Почему `latest` не используют в деплое?</summary>

По тегу нельзя определить версию, а образ под ним меняется. Деплой по digest или по тегу с SHA.
</details>

---

## 8. Критерий готовности

- [ ] Создал SA с ролью на storage и статический ключ, ключ вне git.
- [ ] Создал бакет с уникальным именем и загрузил объект.
- [ ] Объяснил, что будет без `--endpoint-url`, и проверил.
- [ ] Включил версионирование и получил presigned URL, проверил `curl`.
- [ ] Применил жизненный цикл и увидел правило в конфигурации.
- [ ] Создал registry, запушил образ и увидел его в списке.
- [ ] Создал секрет в Lockbox и получил значение по ключу.
- [ ] Объяснил разницу ролей pusher и puller.
- [ ] Удалил объекты, бакет, registry, ключ и секрет.

### Погасить ресурсы

Платные: хранение и операции Object Storage, объём registry, версии Lockbox. Удаляйте в порядке: очистить бакет (`aws s3 rm --recursive`), удалить бакет, удалить образы и registry, удалить секрет и ключ доступа. Проверка: `yc storage bucket list`, `yc container registry list` пусты. Бакет с объектами не удаляется — сначала очистка.

**Дальше:** [7.7. Балансировщик, домен и TLS](07-lb-domain-tls.md).
