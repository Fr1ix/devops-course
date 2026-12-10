# 8.3. Модули: структура, входы, выходы и версии

**6 часов · как перестать копировать конфигурацию между окружениями и не утонуть в абстракциях**

---

## 1. Зачем это

Первое, что делает новичок, получив рабочий стенд, — копирует каталог `dev` в `prod` и меняет три строчки. Через месяц правки расходятся: в dev порт 8080, в prod 8081, в dev есть healthcheck, в prod про него забыли. Дальше появляется третий стенд, и поддерживать это дороже, чем писать заново.

Модуль — это функция из мира программирования: один раз описанная инфраструктура с параметрами. Входы (`variable`) — аргументы, выходы (`output`) — возвращаемое значение, версия — контракт. Правильно сделанный модуль позволяет поднять второй стенд одной строкой.

Вторая половина урока — про обратную крайность: модуль, который «умеет всё», с сорока переменными хуже копипасты, потому что его никто не читает. На собеседовании спрашивают именно критерий: когда выделять модуль, а когда оставить плоский код.

---

## 2. Теоретический базис

### Модуль — это каталог

Технически модуль — любой каталог с `.tf`-файлами. Корневой модуль (root) — тот, где вы запускаете команды; дочерние (child) подключаются блоком `module`. Никакой магии: те же `resource`, `variable`, `output`, только с явной границей.

```text
infra/
  main.tf              # корневой модуль: вызывает модули
  variables.tf
  outputs.tf
  modules/
    webapp/
      main.tf          # ресурсы
      variables.tf     # входы: name, port, image
      outputs.tf       # выходы: container_name, url
      versions.tf      # required_providers
      README.md        # как вызывать и что получится
```

`README.md` внутри модуля — не формальность: без него коллега читает `variables.tf` и угадывает смысл. Хороший README отвечает на три вопроса: что создаёт модуль, какие входы обязательны, что вернёт.

### Входы и выходы — контракт

```hcl
# modules/webapp/variables.tf
variable "name" {
  description = "Имя стенда, используется в именах ресурсов"
  type        = string
}

variable "port" {
  description = "Порт на хосте"
  type        = number
  default     = 8080
}

variable "image" {
  description = "Образ с тегом"
  type        = string
  default     = "nginx:1.27-alpine"
}
```

```hcl
# modules/webapp/outputs.tf
output "container_name" {
  value = docker_container.web.name
}

output "url" {
  value = "http://127.0.0.1:${var.port}/"
}
```

Вызов:

```hcl
module "web_dev" {
  source = "./modules/webapp"
  name   = "dev"
  port   = 8080
}

module "web_prod" {
  source = "./modules/webapp"
  name   = "prod"
  port   = 8081
  image  = "nginx:1.27"
}
```

Два вызова — два набора ресурсов с адресами `module.web_dev.docker_container.web` и `module.web_prod.docker_container.web`. Это видно в `terraform state list`, и это главное, что нужно понять про модули: они не «шаблонизируют текст», а создают отдельные объекты в state.

### Версии: локально, git, реестр

| Источник | Пример `source` | Версия |
|---|---|---|
| локальный каталог | `./modules/webapp` | нет, всегда текущий код |
| git | `git::https://github.com/org/repo//modules/webapp?ref=v1.2.0` | через `ref`, лучше тег |
| реестр | `hashicorp/consul/aws` | `version = "~> 0.11"` |

Локальный модуль версии не имеет — и это нормально для одного репозитория: изменение модуля сразу видно вызывающему, но и ломает его сразу. Для git и реестра версия обязательна, иначе `init` притянет другую версию и `plan` покажет сюрприз.

`~> 1.2` означает «1.2 и выше, но ниже 2.0». Для модулей правило жёстче, чем для провайдеров: фиксируйте точную версию в проде и обновляйте осознанно.

Приватный модуль проще всего держать в git-репозитории с тегами: `source = "git::ssh://git@github.com/org/infra-modules//webapp?ref=v1.2.0"`. Реестр Terraform Cloud в курсе не используем.

### Когда модуль — зло

1. **Одно использование.** Модуль для единственного стенда добавляет уровень косвенности, не давая ничего.
2. **Модуль-обёртка на два ресурса** с теми же именами переменных, что у ресурсов: это копия API провайдера.
3. **Преждевременная параметризация.** Пятнадцать переменных «на будущее», из которых используется три, и модуль, который сам выбирает CIDR и придумывает имена за вас.

Практическое правило: выделяйте модуль, когда появилось **второе** использование или когда группа ресурсов имеет смысл как единица (сеть, кластер, приложение). Не раньше.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `terraform init` | скачивает модули (локальные не скачивает, а подключает) |
| `terraform init -upgrade` | обновляет версии модулей и провайдеров |
| `terraform get -update` | только загрузка/обновление модулей |
| `terraform providers` | дерево провайдеров, включая подключённые модулями |
| `terraform state list` | показывает адреса с префиксом `module.<имя>` |
| `terraform output -json` | все выходы корневого модуля в JSON |
| `terraform validate` | проверяет и контракты модулей (типы входов) |
| `terraform plan -target=module.web_dev` | только один экземпляр модуля (диагностика) |
| `terraform graph` | граф зависимостей, включая модули |

---

## 4. Лабораторная работа

### Шаг 1. Скелет модуля

```bash
mkdir -p ~/lab/tf-modules/modules/webapp && cd ~/lab/tf-modules
```

`modules/webapp/main.tf`:

```hcl
terraform {
  required_providers {
    docker = { source = "kreuzwerker/docker", version = "~> 3.0" }
  }
}

resource "docker_container" "web" {
  name  = "${var.name}-web"
  image = var.image

  ports {
    internal = 80
    external = var.port
  }

  labels {
    label = "stand"
    value = var.name
  }
}
```

`modules/webapp/variables.tf` — три входа из §2 (обязательный `name`, дефолты для `port` и `image`), `modules/webapp/outputs.tf` — два выхода. Файл `versions.tf` здесь не нужен: блок `terraform` уже в `main.tf`.

### Шаг 2. Подключить модуль дважды

`main.tf` в корне:

```hcl
terraform {
  required_providers {
    docker = { source = "kreuzwerker/docker", version = "~> 3.0" }
  }
}

provider "docker" {
  host = "unix:///var/run/docker.sock"
}

module "web_dev" {
  source = "./modules/webapp"
  name   = "dev"
  port   = 8080
}

module "web_prod" {
  source = "./modules/webapp"
  name   = "prod"
  port   = 8081
  image  = "nginx:1.27"
}

output "dev_url" {
  value = module.web_dev.url
}
```

```bash
terraform init
terraform validate
terraform plan
```

**Проверка:** план — `Plan: 2 to add`, адреса вида `module.web_dev.docker_container.web`. `terraform init` печатает, что модуль подключён (локальный — без скачивания).

### Шаг 3. Применить и посмотреть адреса

```bash
terraform apply -auto-approve
terraform state list
terraform output -json
curl -s http://127.0.0.1:8080/ | head -2
curl -s http://127.0.0.1:8081/ | head -2
```

**Проверка:** два контейнера `dev-web` и `prod-web`, два адреса `module.web_dev.*` и `module.web_prod.*` в `state list`, `output -json` отдаёт `dev_url`.

### Шаг 4. Изменить контракт

Добавьте в модуль вход `label_extra` с дефолтом `""` и используйте его во втором блоке `labels`. Затем `terraform plan`.

**Проверка:** план хочет обновить оба контейнера — изменение модуля затрагивает всех вызывающих. Это цена общего кода; в PR видно сразу.

### Шаг 5. Сломать контракт и починить

Уберите `port` из вызова `web_prod` — план подставит дефолт 8080 и упрётся в занятый порт. Верните значение. Затем попробуйте передать в модуль `stand = "dev"` (несуществующий вход):

```bash
terraform plan
```

**Проверка:** `Error: Unsupported argument` с текстом «An argument named "stand" is not expected here». Контракт модуля строгий: лишнее не пройдёт.

### Шаг 6. Убрать за собой

```bash
terraform destroy -auto-approve
```

**Проверка:** оба модуля удалены, `docker ps -a` пуст по этим именам. Запишите в конспект, чем `module.web_dev` отличается от `resource` в state.

---

## 5. Частые ошибки новичков

1. **Модуль с сорока переменными.** Никто не помнит, что обязательно, а что нет; README не спасает.
2. **`source` из git без `ref`.** Завтра `init` притянет другую версию, и план покажет пересоздание.
3. **Модуль обращается к `var.project` из корня.** Ошибка `Reference to undeclared input variable`; все входы должны быть объявлены.
4. **`provider` с кредами внутри модуля.** Модуль нельзя переиспользовать, а креды размножаются по файлам.
5. **Нет `outputs` — нечем связать модули.** Сеть создана, но её ID не передать в модуль VM.
6. **`path.root` внутри модуля.** Путь зависит от каталога запуска: из другого места файл уедет не туда.
7. **Забыть `terraform init` после добавления модуля.** `Module not installed` — лечится `init`, не правкой кода.
8. **`-target=module.x` как способ «обновить только это».** Остальные ресурсы остаются в неизвестном состоянии.

---

## 6. Сломай и почини

### Поломка 1: модуль не установлен

```bash
rm -rf .terraform
terraform plan
```

**Симптом:** `Error: Module not installed` и подсказка «run: terraform init».

**Разбор:** локальные модули Terraform всё равно регистрирует в `.terraform/modules/modules.json` при `init`. Без этого файла ссылка `module.web_dev` не разрешается.

**Лечение:** `terraform init`, затем `terraform plan`. **Вывод:** после любого изменения `source` или добавления модуля — `init`.

### Поломка 2: опечатка во входе

```hcl
module "web_dev" {
  source = "./modules/webapp"
  name   = "dev"
  ports  = 8080
}
```

**Симптом:** `Error: Unsupported argument` — «An argument named "ports" is not expected here. Did you mean "port"?»

**Разбор:** у модуля нет входа `ports`, есть `port`. Terraform проверяет контракт на `validate`/`plan`, до обращения к Docker.

**Лечение:** исправить имя. Держите `variables.tf` модуля открытым при вызове и запускайте `terraform validate` после каждой правки.

---

## 7. Контрольные вопросы

<details><summary>1. Что такое модуль технически?</summary>

Каталог с `.tf`-файлами. Корневой модуль — где запускают команды, дочерние подключаются блоком `module` с указанием `source`.
</details>

<details><summary>2. Как модуль связан со state?</summary>

Каждый вызов модуля даёт отдельные адреса с префиксом `module.<имя>`, то есть отдельные объекты в state. Модуль не копирует ресурсы, а создаёт их экземпляры.
</details>

<details><summary>3. Чем `variable` модуля отличается от `variable` корня?</summary>

Ничем по синтаксису; разница в роли: входы модуля — его публичный контракт, и внутри модуля доступны только они.
</details>

<details><summary>4. Зачем модулю `outputs`?</summary>

Чтобы вернуть наружу значения для связывания: ID сети, имя контейнера, адрес. Без выходов модуль нельзя скомпоновать с другими.
</details>

<details><summary>5. Почему `source` из git требует `ref`?</summary>

Без `ref` берётся ветка по умолчанию, и её содержимое меняется. `ref` на тег фиксирует версию, как `version` в реестре.
</details>

<details><summary>6. Что означает `~> 1.2`?</summary>

Любая версия от 1.2 до 2.0 (не включая 2.0). Мажорные обновления не приедут автоматически.
</details>

<details><summary>7. Почему `provider` объявляют в корне?</summary>

Креды и endpoint относятся к окружению, а не к модулю. Модуль должен работать в любом окружении с тем же кодом.
</details>

<details><summary>8. Чем `path.module` отличается от `path.root`?</summary>

`path.module` — каталог самого модуля (стабилен при переиспользовании), `path.root` — каталог запуска. Внутри модуля нужен первый.
</details>

<details><summary>9. Когда модуль не нужен?</summary>

Когда использование одно, когда он повторяет API провайдера и когда параметров больше, чем ресурсов. Абстракция должна окупаться.
</details>

<details><summary>10. Как обновить модуль из реестра?</summary>

Поменять `version` в вызове и выполнить `terraform init -upgrade`, затем прочитать план: обновление модуля может менять ресурсы.
</details>

---

## 8. Критерий готовности

- [ ] Вынес контейнер в модуль `modules/webapp` с тремя входами и двумя выходами.
- [ ] Подключил модуль дважды и увидел два набора ресурсов в state.
- [ ] Объяснил разницу между `module.web_dev` и `resource` в `state list`.
- [ ] Показал `Unsupported argument` и `Module not installed`, починил обе.
- [ ] Добавил вход в модуль и увидел, что план затрагивает всех вызывающих.
- [ ] Написал `README.md` модуля: что создаёт, обязательные входы, что возвращает.
- [ ] Объяснил, почему провайдер объявлен в корне, а не в модуле.
- [ ] Записал структуру модуля в `notes/08-iac/module-layout.md`.

**Дальше:** [8.4. `count`, `for_each`, `lifecycle` и `moved`](04-count-foreach-lifecycle.md).
