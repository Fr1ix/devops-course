# 8.1. Terraform с нуля: HCL и рабочий цикл

**8 часов · первый настоящий IaC: описываем инфраструктуру файлами, применяем без облака и умеем откатить**

---

## 1. Зачем это

До этого модуля инфраструктура появлялась руками: `docker run`, `apt install`, правка конфига через `vim`. Такой стенд нельзя повторить: через месяц вы не помните, какой флаг добавили и почему, а два инженера получают две разные машины.

Terraform меняет модель: инфраструктура — файлы в Git. Их ревьюят в PR, откатывают коммитом, применяют в двух окружениях одной командой и показывают разницу до того, как что-то произойдёт. Поэтому `Terraform` и `Ansible` есть в требованиях почти каждой junior-вакансии.

Облако в этом модуле не нужно: провайдеры `docker`, `random`, `local` и `null` создают настоящие ресурсы на вашей VM — контейнер, файл, пароль. Механика Terraform не меняется: та же HCL, тот же state, тот же `plan`. Облачные примеры даны отдельно как `validate`/`plan`; `apply` — по желанию и с бюджетом.

---

## 2. Теоретический базис

### Декларативность против императивности

Bash-скрипт отвечает на вопрос «что делать». HCL отвечает «что должно быть»: «есть контейнер `web` с образом nginx и портом 8080». Terraform сам решает, какие шаги нужны, и умеет не делать ничего, если состояние уже нужное. Отсюда два свойства, о которых спрашивают на интервью:

- **идемпотентность** — повторный `apply` ничего не меняет;
- **граф зависимостей** — строится по ссылкам между ресурсами, независимые ресурсы создаются параллельно.

### State — карта соответствия

State — JSON-файл, где для каждого адреса ресурса из кода записан идентификатор реального объекта: не «контейнер вообще», а `docker_container.web` = `a1b2c3`. Там же лежат атрибуты (для сравнения с фактом), зависимости (для порядка удаления) и значения `sensitive`-полей, то есть часто пароли.

Потеряли state — Terraform считает, что объектов нет, и создаст дубликаты. Объект удалили руками — `plan` покажет создание. Об этом подробно в 8.5.

Цикл работы: `init` скачивает провайдеры, `plan` обновляет state и печатает дифф, `apply` выполняет дифф и записывает новый state, `destroy` удаляет всё из state.

### Блоки HCL

Семь блоков: `terraform` (версии и backend), `provider` (как подключаться к платформе), `resource` (объект, которым Terraform управляет), `data` (только чтение существующего), `variable` (входные параметры), `output` (что вернуть наружу) и `locals` (вычисляемые значения). Разница `resource` и `data` — частая тема интервью: первый Terraform создаёт и удаляет, второй только читает.

### Типы и выражения

Типы: `string`, `number`, `bool`, `list(...)`, `set(...)`, `map(...)`, `object({...})`, `any`. Циклов в привычном виде нет — есть `for`-выражения и функции (`merge`, `lookup`, `try`, `can`). В блок `variable` можно добавить `validation`, а флаг `sensitive = true` скрывает значение в плане, но **не** убирает его из state. OpenTofu — совместимый форк с тем же HCL и командами (бинарник `tofu`); его отличие — state encryption (8.2).

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `terraform init` | скачивает провайдеры, создаёт `.terraform/`, настраивает backend |
| `terraform fmt -recursive` | канонический вид файлов (обязательно в CI) |
| `terraform validate` | синтаксис и типы локально, **без обращения к платформе** |
| `terraform plan` | refresh + дифф, печатает `Plan: 2 to add, 1 to change` |
| `terraform plan -out=tfplan` | сохраняет план: применится ровно он |
| `terraform apply tfplan` | применяет сохранённый план без подтверждения |
| `terraform apply -auto-approve` | без `yes` (CI и лаборатории) |
| `terraform destroy` | удаляет все ресурсы из state |
| `terraform state list` | адреса всех ресурсов в state |
| `terraform apply -replace=docker_container.web` | пересоздать ресурс (замена `taint`) |

---

## 4. Лабораторная работа

### Шаг 1. Установка

```bash
wget -O- https://apt.releases.hashicorp.com/gpg | sudo gpg --dearmor -o /usr/share/keyrings/hashicorp-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] https://apt.releases.hashicorp.com noble main" | sudo tee /etc/apt/sources.list.d/hashicorp.list
sudo apt update && sudo apt install -y terraform && terraform version
groups | grep docker || sudo usermod -aG docker "$USER"
```

Для OpenTofu: скачать `tofu_*_linux_amd64.deb` со страницы релизов и поставить `sudo dpkg -i`. Проверка: 1.9+ у `terraform`, 1.8+ у `tofu`. Провайдеру нужен сокет Docker, поэтому пользователь должен быть в группе `docker`.

### Шаг 2. Скелет и провайдеры

```bash
mkdir -p ~/lab/tf-basics/generated && cd ~/lab/tf-basics
```

`main.tf`:

```hcl
terraform {
  required_version = ">= 1.9.0"

  required_providers {
    docker = { source = "kreuzwerker/docker", version = "~> 3.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
    local  = { source = "hashicorp/local", version = "~> 2.5" }
  }
}

provider "docker" {
  host = "unix:///var/run/docker.sock"
}
```

Мажорную версию фиксируют обязательно: иначе `init` однажды поставит новый мажор и сломает схему.

### Шаг 3. Переменные, локальные значения, data

`variables.tf`:

```hcl
variable "web_port" {
  type    = number
  default = 8080
}

variable "app_name" {
  description = "Имя стенда, попадает в имена ресурсов"
  type        = string
  default     = "iac-demo"
}
```

`locals.tf` — здесь же читаем существующую сеть Docker:

```hcl
locals {
  image  = "nginx:1.27-alpine"
  prefix = var.app_name
}

data "docker_network" "bridge" {
  name = "bridge"
}
```

### Шаг 4. Ресурсы

```hcl
resource "docker_container" "web" {
  name  = "${local.prefix}-web"
  image = local.image

  ports {
    internal = 80
    external = var.web_port
  }

  networks_advanced {
    name = data.docker_network.bridge.name
  }
}

resource "random_password" "app_secret" {
  length  = 20
  special = false
}

resource "local_file" "env" {
  filename        = "${path.module}/generated/app.env"
  file_permission = "0600"
  content = join("\n", [
    "APP_SECRET=${random_password.app_secret.result}",
    "WEB_PORT=${var.web_port}",
    "",
  ])
}
```

`local_file` ссылается на `random_password.app_secret.result` — Terraform сам построит ребро графа и создаст пароль первым.

### Шаг 5. Выходы

`outputs.tf`:

```hcl
output "web_url" {
  description = "Адрес стенда"
  value       = "http://127.0.0.1:${var.web_port}/"
}

output "app_secret" {
  value     = random_password.app_secret.result
  sensitive = true
}
```

### Шаг 6. Цикл: init, validate, plan

```bash
terraform init
terraform fmt -recursive
terraform validate
terraform plan -out=tfplan
terraform show tfplan | head -40
```

**Проверка:** `validate` печатает `Success! The configuration is valid.`, план — `Plan: 3 to add, 0 to change, 0 to destroy`. Разберите по плану, какой ресурс от чего зависит.

### Шаг 7. Apply, проверка, снос

```bash
terraform apply tfplan
curl -s http://127.0.0.1:8080/ | head -3
docker ps --filter name=iac-demo-web --format 'table {{.Names}}\t{{.Image}}\t{{.Ports}}'
terraform state list
ls -l generated/app.env && cat generated/app.env
terraform destroy -auto-approve
```

**Проверка:** `curl` отдаёт заглушку nginx, `state list` показывает три адреса, в `generated/app.env` лежит пароль с правами `600`. После `destroy` контейнера нет, файл остался, `state list` пуст. Смена `secret_length` в коде даёт `~ update in-place`, а `-replace` — `-/+`.

---

## 5. Частые ошибки новичков

1. **Правки руками того, что создал Terraform.** Переименовали контейнер — `plan` захочет вернуть имя или пересоздать ресурс.
2. **`apply` без просмотра плана.** `0 to change` означает «ничего не произойдёт»; не глядя, легко удалить базу.
3. **State в Git.** Там пароли и ID: коммит state — утечка (8.2).
4. **Хардкод вместо переменных.** Порты и имена, вбитые в ресурсы, нельзя переиспользовать во втором окружении.
5. **Пропущенный `init` после смены провайдера.** `Error: Required plugins are not installed` лечится `init`, а не правкой кода.
6. **`-target` как рабочий режим.** Применение «по кусочкам» оставляет state в состоянии, которое никто не проектировал.
7. **Нет зависимости между ресурсами.** Ресурс, который «должен быть после», создаётся параллельно и падает.
8. **`sensitive` считают шифрованием.** Флаг только скрывает вывод: значение остаётся в state и в `app.env`.
9. **`latest` в образе и версия провайдера без ограничения.** План каждый раз показывает дрейф.
10. **`destroy` без снапшота VM.** В лаборатории дёшево, в жизни — восстановление руками.

---

## 6. Сломай и почини

### Поломка 1: контейнер удалили руками

```bash
docker rm -f iac-demo-web
terraform plan
```

**Симптом:** план показывает `+ create` для `docker_container.web`, хотя «мы ничего не меняли».

**Разбор:** state — карта, а не инфраструктура. Docker сообщил, что объекта с таким ID нет, и Terraform планирует создание: инструмент не угадывает, а спрашивает платформу.

**Лечение:** `terraform apply` — приводим реальность к коду. Если объект существует, но не в state, нужен `import` (8.5). Вывод: state и реальность расходятся постоянно, поэтому `plan` запускают до `apply`.

### Поломка 2: apply без init

```bash
rm -rf .terraform
terraform apply -auto-approve
```

**Симптом:** `Error: Required plugins are not installed` и подсказка «run: terraform init».

**Разбор:** `.terraform/` — кэш провайдеров. Без него Terraform не знает, что такое `docker_container`: это плагин, а не встроенный ресурс. Файл `.terraform.lock.hcl` при этом остаётся и фиксирует версии и контрольные суммы.

**Лечение:** `terraform init`, затем `terraform providers` (показывает `registry.terraform.io/kreuzwerker/docker v3.x`) и `terraform plan`.

**Вывод:** `init` — первый шаг в новом каталоге; `.terraform/` в Git не попадает, `.terraform.lock.hcl` — попадает.

---

## 7. Контрольные вопросы

<details><summary>1. Чем декларативный подход отличается от императивного?</summary>

Скрипт описывает шаги и выполняется по порядку. Декларативный описывает целевое состояние, а инструмент сам вычисляет разницу и умеет не делать ничего.
</details>

<details><summary>2. Что такое state и почему без него нельзя?</summary>

Файл соответствия «адрес ресурса → ID реального объекта» плюс атрибуты и зависимости. Без него Terraform не отличит «создать» от «обновить» и будет плодить дубликаты.
</details>

<details><summary>3. Чем `resource` отличается от `data`?</summary>

`resource` Terraform создаёт, обновляет и удаляет. `data` только читает существующий объект при каждом плане и никогда его не меняет.
</details>

<details><summary>4. Что делает `terraform init`?</summary>

Скачивает провайдеры в `.terraform/`, фиксирует версии в `.terraform.lock.hcl`, настраивает backend и кэш модулей.
</details>

<details><summary>5. Зачем `plan -out` и чем `apply tfplan` лучше `apply`?</summary>

Применяется ровно тот план, который вы смотрели. В CI это единственный корректный способ: между ревью и применением код не изменится.
</details>

<details><summary>6. Что означает `-/+` и `# forces replacement` в плане?</summary>

Ресурс будет уничтожен и создан заново, потому что атрибут нельзя изменить на месте. Для базы данных это потеря данных.
</details>

<details><summary>7. Почему `validate` не гарантирует успех `apply`?</summary>

`validate` проверяет только синтаксис и типы локально. Ошибки квот, прав, занятого имени и несовместимых аргументов видны лишь в `plan`/`apply`.
</details>

<details><summary>8. Что делает `sensitive = true` и чего не делает?</summary>

Скрывает значение в выводе и в плане. В state значение остаётся открытым текстом, поэтому state хранят в защищённом backend.
</details>

<details><summary>9. Зачем `.terraform.lock.hcl` в Git?</summary>

Фиксирует точные версии и контрольные суммы провайдеров: у коллеги и в CI встанут те же плагины, а не «последние подходящие».
</details>

<details><summary>10. Как Terraform понимает порядок создания?</summary>

По ссылкам: если ресурс A использует атрибут ресурса B, между ними есть ребро графа. Независимые ресурсы создаются параллельно, порядок строк в файле не важен.
</details>

---

## 8. Критерий готовности

- [ ] Поставил Terraform 1.9+ или OpenTofu 1.8+, `terraform version` работает.
- [ ] Написал конфигурацию с `terraform`, `provider`, `data`, тремя `resource`, `variable`, `locals`, `output`.
- [ ] Объяснил, зачем в блоке `terraform` зафиксирована версия провайдера.
- [ ] `fmt` и `validate` проходят без замечаний, план прочитан построчно.
- [ ] Применил план файлом (`-out`), проверил результат через `curl` и `docker ps`.
- [ ] Увидел `update in-place` и `forces replacement` и объяснил разницу.
- [ ] Разобрал обе поломки, записал вывод команд в журнал.
- [ ] Снёс стенд через `destroy`, state пуст.
- [ ] Записал в `notes/08-iac/terraform-cycle.md` последовательность команд с пояснениями.

**Дальше:** [8.2. State и remote backend](02-state-backend.md).
