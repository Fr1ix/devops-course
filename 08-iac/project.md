# М8. Проект модуля: `infra-as-code`

**Артефакт: модуль с remote state и блокировкой, два окружения, `plan` в PR, Ansible-роль настройки сервера**

---

## Что сдаётся

Репозиторий `infra-as-code` в вашем `devops-journey`:

```text
infra-as-code/
  README.md
  .gitignore
  infra/
    modules/
      webapp/
        main.tf
        variables.tf
        outputs.tf
        README.md
    envs/
      dev/
        main.tf
        backend.tf
        terraform.tfvars
      prod/
        main.tf
        backend.tf
        terraform.tfvars
  ansible/
    ansible.cfg
    requirements.yml
    inventory.ini
    site.yml
    roles/
      web-server/
        defaults/main.yml
        tasks/main.yml
        handlers/main.yml
        templates/site.conf.j2
  .github/workflows/
    terraform.yaml
    ansible.yaml
  notes/
    state-rules.md
    incidents.md
```

Есть два допустимых варианта стенда. Выберите тот, который реально можете выполнить: облако может быть недоступно, и это нормально.

| Вариант | Когда | Что создаётся |
|---|---|---|
| **А. Локальный** (основной) | всегда | сеть и «VM» моделируются провайдерами `docker`/`local`/`null`: контейнер-приложение, сеть Docker, файл-артефакт |
| **Б. Облачный** (по желанию) | есть доступ и бюджет в Yandex Cloud | VPC, подсеть, security group, VM, bucket — как в М7 |

Требования ниже одинаковы для обоих: меняется только набор ресурсов, не механика. Если выбрали Б — обязательно `prevent_destroy` на всём, что хранит данные, и смета в README.

---

## 1. Terraform: требования

| # | Требование | Как проверяется |
|---|---|---|
| 1 | Модуль `webapp` с входами `name`, `port`, `image` и выходами `container_name`, `url` | `terraform validate` в `envs/dev` |
| 2 | Модуль используется **двумя** окружениями (dev и prod) с разными параметрами | `terraform state list \| grep module` в каждом env |
| 3 | Провайдеры и версии зафиксированы (`required_providers`, `.terraform.lock.hcl` в Git) | `terraform providers` |
| 4 | Переменные типизированы, у необязательных есть `default` | чтение `variables.tf` |
| 5 | `outputs` окружения выводят адрес и имя стенда | `terraform output` |
| 6 | `lifecycle` хотя бы на одном ресурсе с данными: `prevent_destroy` | `terraform destroy` падает с понятной ошибкой |
| 7 | Никаких секретов в коде и `tfvars` | `grep -rE 'password\|secret\|token' infra/` |
| 8 | `terraform fmt -check -recursive` проходит | код возврата 0 |
| 9 | Ресурсы удаляются полностью (`destroy` в dev) | `docker ps -a` пуст по именам стенда |

Два окружения — это **два каталога и два state**, а не два workspace. Причина в 8.2: у prod другие права, другие креды и другой backend-ключ.

---

## 2. Backend: remote state с блокировкой

| # | Требование | Как проверяется |
|---|---|---|
| 1 | State в remote backend, не в локальном файле | в каталоге env нет `terraform.tfstate` |
| 2 | Блокировка работает | параллельный `plan` даёт `Error acquiring the state lock` |
| 3 | Ключи state для окружений разные | `dev/terraform.tfstate` и `prod/terraform.tfstate` |
| 4 | Параметры backend не содержат паролей в открытом виде | креды через `-backend-config` или переменные окружения |
| 5 | Процедура смены backend описана в README | раздел «Миграция state» |

Для лаборатории — backend `pg` из 8.2 (PostgreSQL в Docker). Для облачного варианта — `backend "s3"` с `endpoints` Yandex Object Storage и `use_lockfile` либо внешней сериализацией через `concurrency` в CI.

```hcl
# infra/envs/dev/backend.tf
terraform {
  backend "pg" {
    conn_str    = "postgres://tfstate:tfstate@127.0.0.1:55432/tfstate?sslmode=disable"
    schema_name = "dev"
  }
}
```

Два окружения в одной базе разводятся **схемами** (`schema_name`) или разными базами. И то и другое лучше, чем «один state на всё».

---

## 3. CI: `plan` в PR, `apply` после мёржа

| # | Требование | Как проверяется |
|---|---|---|
| 1 | `plan` запускается на `pull_request` | лог Actions: job `plan` |
| 2 | План публикуется в PR (комментарий или артефакт) | ссылка в README на пример PR |
| 3 | `apply` только на `push` в `main` и только после подтверждения | настройка `environment: production` |
| 4 | `concurrency` не даёт двум запускам идти одновременно | `grep -n concurrency .github/workflows/terraform.yaml` |
| 5 | `fmt -check` и `validate` — обязательные шаги | испорченное форматирование валит job |
| 6 | Секреты не попадают в логи и артефакты | `grep -ri 'password' plan.txt` пусто |
| 7 | Ansible-прогон в CI после `apply` (или ручной шаг с `--check`) | job `ansible` в workflow |

Минимальный набор шагов плана:

```yaml
- run: terraform fmt -check -recursive
- run: terraform init -input=false
- run: terraform validate
- run: terraform plan -input=false -no-color -out=tfplan
- run: terraform show -no-color tfplan > plan.txt
```

---

## 4. Ansible-роль `web-server`

| # | Требование | Как проверяется |
|---|---|---|
| 1 | Роль с `defaults`, `tasks`, `handlers`, `templates` | `find ansible/roles/web-server -type f` |
| 2 | Ставит nginx, кладёт конфиг из Jinja2-шаблона, включает сервис | `curl -I http://127.0.0.1:8089/` |
| 3 | Handler `reload` срабатывает только при изменении конфига | второй прогон: `changed=0`, handler не запускался |
| 4 | Есть задача, зависящая от `community.docker` (контейнер приложения) | `ansible-galaxy collection install -r requirements.yml` |
| 5 | Пароль/секрет берётся из Vault | в репозитории `$ANSIBLE_VAULT`, в конфиге значение |
| 6 | Инвентарь с группой, `--limit` проверен | `ansible-playbook ... --limit vm` |
| 7 | `ansible-playbook --syntax-check` проходит | код возврата 0 |
| 8 | Повторный прогон идемпотентен | `changed=0` во втором `PLAY RECAP` |

Роль не должна содержать `provider`-логики Terraform и не должна создавать инфраструктуру: её задача — привести хост к нужному состоянию.

---

## 5. README: что обязательно

```markdown
# infra-as-code

Одна фраза: что описывает этот репозиторий.

## Архитектура
схема (Mermaid): модуль webapp, два окружения, backend, CI

## Как применить
порядок: backend → init → plan → apply; чем отличаются dev и prod

## State
где живёт, какая блокировка, как менять backend, как восстанавливать

## Правила работы
plan в PR обязателен, apply только из CI, руками в прод нельзя

## Секреты
где хранятся (CI secrets, Vault), что не попадает в Git

## Ограничения
чего не делает, что не проверено, сколько стоит (для облачного варианта)
```

Раздел «Правила работы» — не формальность: именно он показывает, что вы понимаете процесс, а не только синтаксис HCL.

---

## 6. Критерии приёмки

```bash
cd ~/infra-as-code/infra/envs/dev

# 1. цикл и форматирование
terraform fmt -check -recursive && terraform init -input=false && terraform validate
terraform plan -out=tfplan && terraform apply tfplan

# 2. state в backend, а не в файле
test ! -f terraform.tfstate && echo "state не локальный"
terraform state list | grep -c '^module\.'

# 3. блокировка
# во втором терминале, пока идёт apply с длинным ресурсом:
terraform plan 2>&1 | grep -q 'Error acquiring the state lock' && echo "lock работает"

# 4. защита данных
terraform destroy -auto-approve 2>&1 | grep -q 'cannot be destroyed' && echo "prevent_destroy работает"

# 5. секретов нет
git ls-files | xargs grep -lE '(password|secret|token)\s*=' 2>/dev/null; echo "проверка секретов: $?"

# 6. ansible
cd ~/infra-as-code/ansible
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml --syntax-check
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml | tail -3
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml | grep 'changed=0'
```

- [ ] Модуль используется двумя окружениями, state раздельный.
- [ ] Remote backend с блокировкой; `destroy` защищён на данных.
- [ ] `plan` в PR с публикацией диффа, `apply` только после мёржа и подтверждения.
- [ ] Ansible-роль идемпотентна: второй прогон `changed=0`.
- [ ] Секрет в Vault, ключ вне Git; state и `tfvars` в Git не попадали.
- [ ] README содержит архитектуру, порядок применения и правила работы.
- [ ] В `notes/incidents.md` — два разбора: «план хотел пересоздать» и «дрейф после ручной правки».

---

## 7. Как это звучит на собеседовании

**Вопрос:** «Расскажи про свой IaC-проект».

**Плохо:** «Написал Terraform и Ansible по курсу, поднял контейнер».

**Хорошо:** «Репозиторий с модулем `webapp`: входы — имя, порт, образ, выходы — имя контейнера и URL. Модуль подключён двумя окружениями, dev и prod, у каждого свой state в PostgreSQL-backend с advisory-локом; проверял блокировку параллельным планом — получил `Error acquiring the state lock` с метаданными, снимал только после того, как убедился, что процесс мёртв. На данных стоит `prevent_destroy`, поэтому `destroy` в prod падает — это ожидаемо. Пайплайн: в PR `fmt -check`, `validate`, `plan -out` и комментарий с диффом; `apply` только на `main` после подтверждения environment, `concurrency` исключает параллельные запуски. Конфигурацию сервера делает Ansible-роль: nginx из Jinja2-шаблона, handler с `listen` — сначала `nginx -t`, потом reload; второй прогон даёт `changed=0`. Пароль БД в Vault, ключ в секрете CI. В README — правила: plan в PR обязателен, руками в прод нельзя».

Такой ответ закрывает Terraform, state, CI и Ansible — четыре пункта, которые чаще всего звучат в описаниях вакансий.
