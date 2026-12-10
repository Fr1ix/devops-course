# 8.4. `count`, `for_each`, `lifecycle` и `moved`

**6 часов · как не пересоздавать инфраструктуру из-за одного удалённого элемента**

---

## 1. Зачем это

Почти каждый, кто начал писать Terraform, проходит один и тот же путь: сначала три одинаковых ресурса копипастой, потом `count`, потом боль — «я удалил один сервер из списка, и Terraform пересоздал двух соседей». Причина в адресах state: `count` нумерует экземпляры по индексу, и при сдвиге списка индекс указывает на другой объект.

`for_each` решает это, привязывая экземпляр к ключу. `lifecycle` даёт защиту от случайного удаления и от шума в плане. `moved` позволяет переименовать ресурс или перенести его в модуль, не пересоздавая. Это ровно те темы, на которых ломают прод в первый месяц: пересозданная база, удалённый диск, «план показывает 40 изменений из-за одной строки».

---

## 2. Теоретический базис

### Адрес в state — это ключ

Каждый экземпляр ресурса имеет адрес. Именно адрес связывает код с реальным объектом:

| Код | Адрес в state |
|---|---|
| `resource "docker_container" "web"` | `docker_container.web` |
| `count = 3` | `docker_container.web[0..2]` |
| `for_each = { dev = ..., qa = ... }` | `docker_container.web["dev"]`, `["qa"]` |
| вызов модуля | `module.web_dev.docker_container.web` |

Terraform сравнивает plan со state **по адресу**. Если адрес остался, а изменились атрибуты — обновление. Если адрес исчез — удаление. Если появился новый — создание.

### `count`: позиция вместо имени

```hcl
variable "names" {
  type    = list(string)
  default = ["a", "b", "c"]
}

resource "docker_container" "web" {
  count = length(var.names)
  name  = "web-${var.names[count.index]}"
  image = "nginx:1.27-alpine"

  ports {
    internal = 80
    external = 8082 + count.index
  }
}
```

Убираем `"b"` из списка — теперь `["a", "c"]`, `count` равен 2:

- `web[1]` был `"b"`, должен стать `"c"` → имя изменилось → `-/+` пересоздание;
- `web[2]` был `"c"` — адреса больше нет → удаление.

Итог: удалили один объект, пересоздали два. На контейнерах это минута, на базе — инцидент.

`count` уместен, когда экземпляры действительно однородны и порядок не важен: «0 или 1» (включить/выключить ресурс), `count = var.enabled ? 1 : 0`.

### `for_each`: ключ вместо индекса

```hcl
variable "stands" {
  type = map(object({ port = number, image = string }))
  default = {
    dev  = { port = 8090, image = "nginx:1.27-alpine" }
    qa   = { port = 8091, image = "nginx:1.27" }
    prod = { port = 8092, image = "nginx:1.27-alpine" }
  }
}

resource "docker_container" "web" {
  for_each = var.stands
  name     = "web-${each.key}"
  image    = each.value.image

  ports {
    internal = 80
    external = each.value.port
  }
}
```

Адреса — `docker_container.web["dev"]`, `["qa"]`, `["prod"]`. Удаление `qa` из map удаляет ровно `["qa"]`; остальные не трогаются, даже если поменялся порядок объявления.

`for_each` принимает **map** или **set строк**. Список нужно преобразовать: `for_each = toset(var.names)`.

### Сравнение

| Свойство | `count` | `for_each` |
|---|---|---|
| Ключ | индекс `[0]` | ключ map или значение set |
| Удаление среднего элемента | пересоздаёт соседей | удаляет только его |
| Внутри ресурса | `count.index` | `each.key`, `each.value` |
| Когда использовать | 0/1, однородные копии | именованные объекты |

Правило: если у объекта есть **имя** (окружение, зона, сервис) — `for_each`.

### `lifecycle`

```hcl
resource "docker_container" "app" {
  name  = "app-web"
  image = var.image

  lifecycle {
    ignore_changes        = [image]
    prevent_destroy       = true
    create_before_destroy = false
  }
}
```

- **`ignore_changes`** — атрибуты, которые Terraform не сравнивает с кодом. Классика: образ обновляет CI, и конфигурация не должна его «откатывать». Опасность: дрейф по этим атрибутам больше не виден.
- **`prevent_destroy`** — запрещает удаление. `plan` с удалением и `destroy` падают, и это **правильное** поведение для базы и диска с данными.
- **`create_before_destroy`** — сначала создать замену, потом удалить старую. Работает там, где имя и порт не уникальны; иначе старая копия держит имя, и операция падает.

Ещё два инструмента того же блока — `precondition`/`postcondition`: проверки, которые валят план при невыполненном условии.

### `moved` и `state mv`

Переименовали блок с `docker_container.web` на `docker_container.app` — для Terraform это «удалить и создать». Блок `moved` объясняет, что это тот же объект:

```hcl
moved {
  from = docker_container.web
  to   = docker_container.app
}
```

После `plan` появится `has moved to docker_container.app`, и изменений не будет. Тем же способом ресурс переносят в модуль: `from = docker_container.web`, `to = module.webapp.docker_container.web`.

Альтернатива без кода — `terraform state mv docker_container.web docker_container.app`. Она меняет state напрямую, не оставляя следа в истории; `moved` предпочтительнее, потому что живёт в Git и применяется у всех.

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `count = N` | создаёт N экземпляров, доступен `count.index` |
| `for_each = map/set` | создаёт экземпляр на каждый ключ, доступны `each.key` и `each.value` |
| `toset(var.list)` | превращает список в set для `for_each` |
| `lifecycle { ignore_changes = [...] }` | не сравнивать перечисленные атрибуты |
| `lifecycle { prevent_destroy = true }` | запретить удаление ресурса |
| `lifecycle { create_before_destroy = true }` | сначала создать замену, потом удалить старую |
| `moved { from, to }` | переименовать/перенести адрес без пересоздания |
| `terraform state mv <old> <new>` | то же вручную, без записи в код |
| `terraform state rm <addr>` | убрать объект из state (ресурс остаётся жить) |
| `terraform plan -replace=addr` | пересоздать один экземпляр осознанно |

---

## 4. Лабораторная работа

### Шаг 1. `count` и список имён

```bash
mkdir -p ~/lab/tf-count && cd ~/lab/tf-count
```

```hcl
variable "names" {
  type    = list(string)
  default = ["a", "b", "c"]
}

resource "docker_container" "web" {
  count = length(var.names)
  name  = "web-${var.names[count.index]}"
  image = "nginx:1.27-alpine"

  ports {
    internal = 80
    external = 8082 + count.index
  }
}
```

```bash
terraform init && terraform apply -auto-approve
terraform state list
docker ps --format '{{.Names}}' | grep web-
```

**Проверка:** три контейнера, три адреса `docker_container.web[0..2]`.

### Шаг 2. Удалить средний элемент

Поставьте `default = ["a", "c"]` и выполните `terraform plan`.

**Проверка:** в плане `-/+ docker_container.web[1]` (пересоздание) и `- docker_container.web[2]`. Один элемент списка убрали — затронули два объекта. Это и есть главный аргумент за `for_each`.

### Шаг 3. Переписать на `for_each`

```bash
terraform destroy -auto-approve
```

```hcl
variable "stands" {
  type = map(object({ port = number }))
  default = {
    a = { port = 8090 }
    c = { port = 8092 }
  }
}

resource "docker_container" "web" {
  for_each = var.stands
  name     = "web-${each.key}"
  image    = "nginx:1.27-alpine"

  ports {
    internal = 80
    external = each.value.port
  }
}
```

```bash
terraform apply -auto-approve
terraform state list
```

**Проверка:** адреса с ключами `["a"]` и `["c"]`. Теперь удаление любого ключа не затронет остальные.

### Шаг 4. `ignore_changes`

Добавьте в ресурс:

```hcl
lifecycle {
  ignore_changes = [image]
}
```

Поменяйте `image` на `nginx:1.27` и выполните `terraform plan`.

**Проверка:** `No changes` — Terraform не сравнивает образ. Уберите `ignore_changes` и повторите план: появится обновление или пересоздание. Так же работает и обратная ошибка: дрейф по игнорируемому атрибуту больше не виден.

### Шаг 5. `prevent_destroy`

```hcl
resource "docker_container" "web" {
  for_each = var.stands
  # ...
  lifecycle {
    prevent_destroy = true
  }
}
```

```bash
terraform destroy -auto-approve
```

**Проверка:** `Error: Instance cannot be destroyed` с объяснением, что `prevent_destroy` включён. Это защита базы, а не баг.

### Шаг 6. `moved` вместо пересоздания

Переименуйте блок в `docker_container.app` и добавьте в конфигурацию:

```hcl
moved {
  from = docker_container.web
  to   = docker_container.app
}
```

```bash
terraform plan
terraform state list | head -3
```

**Проверка:** `has moved to docker_container.app`, `Plan: 0 to add, 0 to change, 0 to destroy`. Контейнеры не пересозданы. В конце `terraform destroy -auto-approve` (сначала убрав `prevent_destroy`).

---

## 5. Частые ошибки новичков

1. **`count` там, где объекты именованные.** Удаление из середины списка пересоздаёт соседей.
2. **`for_each` по списку.** `The given "for_each" argument value is unsuitable` — нужен map или `toset`.
3. **Ожидание, что `for_each` сохранит порядок.** Порядок не гарантирован: ключ важнее позиции.
4. **`ignore_changes` «чтобы план был пустым».** Так прячут дрейф, который надо чинить.
5. **`prevent_destroy` и удивление при `destroy`.** Это защита; снимают отдельным коммитом.
6. **`create_before_destroy` на уникальном имени или порту.** Старая копия держит имя — ошибка.
7. **Переименование ресурса без `moved`.** План молча пересоздаёт объект.
8. **`-target` для обхода ошибки в другом ресурсе.** Остальные остаются в неизвестном состоянии.

---

## 6. Сломай и почини

### Поломка 1: `for_each` по списку

```hcl
resource "docker_container" "web" {
  for_each = var.names
  # ...
}
```

**Симптом:** `Error: Invalid for_each argument` — «The given "for_each" argument value is unsuitable: the "for_each" argument must be a map, or set of strings».

**Разбор:** `for_each` нужен ключ, а у списка ключи — индексы, то есть та же проблема, что у `count`. **Лечение:** `for_each = toset(var.names)` — каждый элемент становится ключом. Для разных значений по ключу — `for`-выражение в map:

```hcl
for_each = { for n in var.names : n => { port = 8090 } }
```

### Поломка 2: `destroy` не проходит

```bash
terraform destroy -auto-approve
```

**Симптом:** `Error: Instance cannot be destroyed` для `docker_container.web["a"]`, остальные удалились.

**Разбор:** `prevent_destroy = true` — это не ошибка конфигурации, а намеренный запрет. Terraform удалил всё, что разрешено, и остановился.

**Лечение:** убрать `prevent_destroy` отдельным коммитом, применить план (он снимет защиту), затем `destroy`. Нельзя «обойти» это через `state rm`: объект останется жить без управления.

---

## 7. Контрольные вопросы

<details><summary>1. Почему `for_each` безопаснее `count`?</summary>

Ключ экземпляра не меняется при изменении порядка, поэтому удаление одного элемента не сдвигает адреса остальных.
</details>

<details><summary>2. Что произойдёт при удалении среднего элемента из списка с `count`?</summary>

Индексы сдвинутся: часть экземпляров получит новые значения и будет пересоздана, последний — удалён.
</details>

<details><summary>3. Какие типы принимает `for_each`?</summary>

Map и set строк. Список нужно привести через `toset`, а сложные значения собрать `for`-выражением в map.
</details>

<details><summary>4. Когда `count` всё-таки уместен?</summary>

Для однородных копий без имён и для переключателя «0 или 1»: `count = var.enabled ? 1 : 0`.
</details>

<details><summary>5. Что делает `ignore_changes` и чем он опасен?</summary>

Исключает атрибуты из сравнения. Опасен тем, что дрейф по этим атрибутам перестаёт быть видимым.
</details>

<details><summary>6. Зачем `prevent_destroy`?</summary>

Защищает ресурсы с данными от случайного `destroy` или удаления из кода. Снимается осознанно.
</details>

<details><summary>7. Почему `create_before_destroy` может упасть?</summary>

Потому что новая копия создаётся при живой старой, а имя контейнера и порт уникальны. Нужны уникальные имена или другой ресурс.
</details>

<details><summary>8. Что делает блок `moved`?</summary>

Сообщает Terraform, что адрес изменился, и переносит состояние без удаления и создания объекта.
</details>

<details><summary>9. Чем `moved` лучше `state mv`?</summary>

`moved` живёт в коде и применяется у всех, включая CI. `state mv` меняет только локальный state и не оставляет истории.
</details>

<details><summary>10. Что будет, если сделать `state rm` у живого ресурса?</summary>

Terraform забудет о нём: объект останется существовать, но перестанет управляться. Повторный `apply` создаст дубликат с тем же именем и упадёт.
</details>

---

## 8. Критерий готовности

- [ ] Создал три контейнера через `count` и увидел адреса `[0..2]`.
- [ ] Удалил средний элемент списка и показал пересоздание соседей в плане.
- [ ] Переписал конфигурацию на `for_each` по map, адреса стали ключами.
- [ ] Показал `Error: Invalid for_each argument` и починил через `toset`.
- [ ] Проверил `ignore_changes` на образе и объяснил цену этого решения.
- [ ] Воспроизвёл отказ `destroy` из-за `prevent_destroy`.
- [ ] Переименовал ресурс через `moved` без пересоздания.
- [ ] Записал в `notes/08-iac/addressing.md` таблицу «адрес — что будет при удалении».

**Дальше:** [8.5. Импорт, дрейф и `state rm/mv`](05-import-drift.md).
