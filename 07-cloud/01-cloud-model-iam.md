# 7.1. Модели облака, регионы, зоны и IAM

**7 часов · почему «дал editor» — это не настройка доступа, а его отсутствие**

---

## 1. Зачем это

Облако — чужие компьютеры, которые вы арендуете по API. Отсюда три следствия: ресурс создаётся вызовом API, а не установкой; за него списывают деньги по часам; доступ выдаётся ролью в IAM, а не паролем на сервер. Первый рабочий день в облаке — это не `apt install`, а разбор `Permission denied`, хотя «в консоли всё нажато».

Второй навык — понимать, что именно вы арендуете: в IaaS отвечаете за ОС и всё выше, в PaaS — за данные и параметры сервиса, в SaaS — только за пользователей. На собеседовании эту границу проверяют вопросом «кто чинит ОС в вашем managed PostgreSQL».

Третий — least privilege. Утечка ключа стоит не «переустановить сервер», а «счёт за майнинг» и «удалённый прод». SA с одной ролью нужен, чтобы ошибка в скрипте не снесла каталог.

---

## 2. Теоретический базис

### Модели и граница ответственности

| Модель | Что арендуете | Отвечаете вы | Пример |
|---|---|---|---|
| IaaS | виртуальное железо | ОС, патчи, приложение, бэкапы | VM, диск, сеть |
| PaaS | сервис с API | схема, данные, доступы, параметры | managed PostgreSQL, K8s |
| SaaS | приложение | пользователи и данные | почта, трекер |

### Регион, зона и отказоустойчивость

- **Регион** — площадка `ru-central1`; между регионами трафик идёт через интернет, платно и с задержкой.
- **Зона (AZ)** — независимый дата-центр: `ru-central1-a`, `ru-central1-b`, `ru-central1-d`.
- **Отказоустойчивость по AZ** — две VM за балансировщиком, реплика БД в другой зоне. Одна VM — единая точка отказа при любом числе ядер.

Подсеть в Yandex Cloud **зональная**: одна подсеть — одна зона и один CIDR. Для двух зон нужны две подсети; в AWS так же.

### IAM: субъект, роль, ресурс

Доступ — тройка «кому → что → где»: субъект (аккаунт, федеративный пользователь, SA, группа), роль (`viewer`, `editor`, `admin` или сервисная) и ресурс. Привязка наследуется вниз, **запрещающих правил нет** — права только складываются.

| Роль | Что даёт | Почему плохо в проде |
|---|---|---|
| `viewer` | читать всё | видит конфиги и метаданные, где бывают секреты |
| `editor` | менять всё, кроме прав | может удалить базу и сеть; шире любой задачи |
| `admin` | всё, включая выдачу прав | утечка ключа = потеря облака |

Сервисные роли точнее: `vpc.admin`, `compute.instances.create`, `storage.editor`. Их и берите.

### Сервисные аккаунты и ключи

SA — техническая учётная запись без пароля и без входа в консоль: CI, Terraform, VM, кластер, бэкап.

| Способ | Живёт | Где применять |
|---|---|---|
| IAM-токен | 12 часов | короткие сессии, SDK, метаданные VM |
| Авторизованный ключ SA (RSA) | до удаления | получение токена в CI |
| Статический ключ доступа | до удаления | только S3-совместимый API |
| Федерация / OIDC | сессия | CI без хранения секретов |

Ключ SA даёт все его права, поэтому хранится как пароль от прода: в секретах CI, с ротацией, вне git. Внутри VM ключ не нужен — у неё есть привязанный SA: `curl -H 'Metadata-Flavor: Google' http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token` возвращает токен, `404` — SA не привязан.

### Маппинг на AWS

| Yandex Cloud | AWS |
|---|---|
| Облако + каталог | Аккаунт + аккаунты окружений |
| IAM, роли, SA | IAM, роли, instance profile |
| Ключ SA | Access key ID + secret |
| Федерация | IAM Identity Center, OIDC |
| Зона `ru-central1-a` | `eu-central-1a` |

---

## 3. Команды и синтаксис

| Команда / флаг | Что делает | Зачем |
|---|---|---|
| `yc init` | вход, выбор облака и каталога, профиль | первая команда на новой машине |
| `yc config list` | текущий профиль: cloud-id, folder-id, zone | проверить, куда смотрит CLI |
| `yc config profile create <name>` | отдельный профиль для SA | не смешивать личные и технические права |
| `yc resource-manager folder create --name <name>` | создать каталог | граница ресурсов и прав |
| `yc iam service-account create --name <name>` | создать SA | учётка для автоматизации |
| `yc iam key create --service-account-name <sa> --output key.json` | выпустить ключ SA | вход из CI и скриптов |
| `yc iam access-key create --service-account-name <sa>` | статический ключ S3 | только Object Storage |
| `yc resource-manager folder add-access-binding <folder> --role <r> --service-account-name <sa>` | выдать роль | least privilege |
| `yc resource-manager folder list-access-bindings <folder>` | кто что имеет | аудит доступов |
| `yc iam create-token` | IAM-токен профиля | проверить, что ключ живой |
| `yc iam key list --service-account-name <sa>` | ключи SA | найти ключ для отзыва |

---

## 4. Лабораторная работа

> **Перед лабораторной.** Всё — в гранте/free tier: проверьте срок гранта и квоты. Платных ресурсов здесь нет, но квота на SA и ключи конечная. После лабы удалите ключ и профиль. Если облака нет: `terraform validate` и `terraform plan` на тестовом тенанте (план не создаёт ресурсы), `yc <группа> <команда> --help` и разбор документации.

### Шаг 1. Вход и контекст

```bash
yc init
yc config list
yc resource-manager folder list
```

**Проверка:** в `yc config list` есть `cloud-id`, `folder-id`, `zone`; каталог виден.

### Шаг 2. Отдельный каталог стенда

```bash
yc resource-manager folder create --name cloud-stand
yc config set folder-id <id-нового-каталога>
yc compute instance list
```

**Проверка:** `yc config get folder-id` — новый id, список VM пуст.

### Шаг 3. Сервисный аккаунт без ключей

```bash
yc iam service-account create --name sa-deploy --description "stand deployer"
yc iam key list --service-account-name sa-deploy
```

**Проверка:** SA есть, ключей нет.

### Шаг 4. Роль `viewer`, а не `editor`

```bash
yc resource-manager folder add-access-binding cloud-stand \
  --role viewer --service-account-name sa-deploy
yc resource-manager folder list-access-bindings cloud-stand
```

**Проверка:** ровно одна привязка `viewer` для `sa-deploy`.

### Шаг 5. Ключ и профиль SA

```bash
yc iam key create --service-account-name sa-deploy --output ~/sa-key.json
chmod 600 ~/sa-key.json
yc config profile create sa-deploy
yc config set service-account-key ~/sa-key.json
yc config profile activate sa-deploy
yc iam create-token | head -c 40; echo
```

**Проверка:** вместо ошибки — начало токена.

### Шаг 6. Прав ровно столько, сколько дали

```bash
yc resource-manager folder list                 # работает: viewer
yc vpc network create --name denied-net         # Permission denied
yc resource-manager folder add-access-binding cloud-stand \
  --role vpc.admin --service-account-name sa-deploy
yc vpc network create --name allowed-net
yc compute instance list                        # снова отказ
```

**Проверка:** сеть создана, VM по-прежнему недоступны — SA умеет сеть и чтение, но не вычисления.

### Шаг 7. Аудит и уборка

```bash
yc iam key delete --id <id-ключа>
yc config profile delete sa-deploy
yc vpc network delete --name allowed-net
rm -f ~/sa-key.json
```

**Проверка:** ключей у SA нет, профиль удалён, файла на диске нет. Каталог `cloud-stand` оставьте для следующих уроков.

---

## 5. Частые ошибки новичков

1. **Ключ живого пользователя вместо SA.** OAuth-токен человека даёт доступ ко всему, что он видит, и не отзывается без смены пароля.
2. **`editor` на облако.** Ошибка в скрипте стирает соседний проект; начинайте с `viewer` и добавляйте по одной роли.
3. **Ключ в git.** `key.json` находят сканеры за сутки; после утечки нужен отзыв, а не удаление коммита.
4. **Один SA на всё.** Деплой, бакет и кластер под одним аккаунтом: одна утечка отдаёт весь набор.
5. **Роль на облако вместо каталога.** Права расползаются на проекты; проверка — `list-access-bindings`.
6. **`yc` без `--folder-id`.** После смены профиля ресурсы «пропадают»; в скриптах указывайте каталог явно.
7. **Статический ключ вместо IAM-токена.** Ключ S3 не работает с `yc compute`, и наоборот.
8. **Нет роли `iam.serviceAccounts.user`.** Тот, кто привязывает SA к VM, должен уметь это делать.
9. **Ключ без `--output`.** Он печатается в терминал и остаётся в истории shell.
10. **Ожидание запретов.** IAM не умеет «запретить»: роли складываются. Изоляция — каталогами.

---

## 6. Сломай и почини

### Поломка 1: «работает у меня, а в CI — Permission denied»

```bash
yc config profile activate sa-deploy
yc vpc network create --name ci-net
```

**Симптом:** `Permission denied`, хотя в консоли «всё есть».

**Разбор:** в консоли вы работаете своим аккаунтом, в CI — сервисным. `viewer` даёт чтение, не запись.

**Лечение:**

```bash
yc config profile activate default
yc resource-manager folder add-access-binding cloud-stand \
  --role vpc.admin --service-account-name sa-deploy
yc config profile activate sa-deploy
yc vpc network create --name ci-net
```

**Вывод:** читайте текст ошибки и сверяйте с `list-access-bindings`; перевыпуск ключа не помогает.

### Поломка 2: ресурсы создаются не в том каталоге

```bash
yc resource-manager folder create --name sandbox
yc config set folder-id <id-sandbox>
yc vpc network create --name lost-net
yc config set folder-id <id-cloud-stand>
yc vpc network list
```

**Симптом:** сеть «исчезла»: в `cloud-stand` её нет, хотя команда прошла успешно.

**Разбор:** `yc` подставил `folder-id` из профиля. Ресурс создан в `sandbox`, смотрите вы в другом каталоге.

**Лечение:**

```bash
yc vpc network list --folder-id <id-sandbox>
yc vpc network delete --name lost-net --folder-id <id-sandbox>
yc resource-manager folder delete sandbox
```

**Вывод:** перед созданием — `yc config get folder-id`; в скриптах — явный `--folder-id`.

---

## 7. Контрольные вопросы

<details><summary>1. Чем IaaS отличается от PaaS по границе ответственности?</summary>

В IaaS вы отвечаете за ОС, патчи и бэкапы; в PaaS провайдер закрывает ОС и репликацию, вы — данные и доступы.
</details>

<details><summary>2. Зачем нужны зоны доступности?</summary>

Зона — независимый дата-центр. Две зоны переживают потерю одной; плата — двойной запас и трафик между зонами.
</details>

<details><summary>3. Почему подсеть нельзя растянуть на две зоны?</summary>

Подсеть зональная: одна зона и один CIDR. Для двух зон создают две подсети с разными диапазонами.
</details>

<details><summary>4. Чем SA отличается от пользователя?</summary>

SA не входит в консоль, не имеет пароля и существует только для программ. Его ключ даёт все права SA.
</details>

<details><summary>5. Чем IAM-токен отличается от авторизованного ключа?</summary>

Токен живёт 12 часов и не хранится; ключ постоянный и нужен, чтобы получать токены.
</details>

<details><summary>6. Почему `editor` — плохая роль по умолчанию?</summary>

Она позволяет менять и удалять почти всё в каталоге и не ограничивает радиус поражения.
</details>

<details><summary>7. Наследуются ли роли вниз?</summary>

Да: роль на облако действует во всех каталогах, на каталог — на все его ресурсы. Вверх наследования нет.
</details>

<details><summary>8. Что делать, если ключ SA попал в git?</summary>

Отозвать ключ, выпустить новый, положить в секреты CI. Удаление коммита не помогает: ключ уже в форках.
</details>

<details><summary>9. Как VM получает права без ключа?</summary>

Через привязанный SA и метаданные: запрос к `169.254.169.254` возвращает IAM-токен на 12 часов.
</details>

<details><summary>10. Почему `viewer` тоже опасен?</summary>

Он даёт чтение конфигов и метаданных, где встречаются строки подключения и внутренние адреса.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил IaaS/PaaS/SaaS и кто чинит ОС в managed-сервисе.
- [ ] Назвал регион, три зоны и объяснил, зачем вторая.
- [ ] Показал `cloud-id`, `folder-id`, `zone`; объяснил `yc init`.
- [ ] Создал каталог, SA, ключ с правами `600` вне git.
- [ ] Получил `Permission denied`, выдал `vpc.admin` — команда прошла.
- [ ] Объяснил, почему ключ человека в CI плох и чем его заменить.
- [ ] Перечислил способы доступа программы и срок жизни каждого.
- [ ] Разобрал `list-access-bindings` и объяснил привязки.
- [ ] Удалил ключ и профиль, секрета на диске нет.

### Погасить ресурсы

Платных ресурсов урок не создаёт. Удалите ключ SA, профиль `sa-deploy`, файл `~/sa-key.json` и тестовые сети. Проверка: `yc iam key list --service-account-name sa-deploy` пуст, `yc vpc network list` без `denied-net` и `allowed-net`.

**Дальше:** [7.2. VPC, подсети и CIDR](02-vpc-subnets.md).
