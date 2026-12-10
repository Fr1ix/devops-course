# Гейт М8 — чек-лист

Модуль закрыт, когда каждый пункт проверен командой. «Помню, что умею» — не аргумент: Terraform прощает ошибки в конспекте и не прощает в `apply`.

---

## 1. Уроки и конспекты

- [ ] Все 8 уроков пройдены, лабораторные сделаны.
- [ ] В `notes/08-iac/` есть конспект по каждому уроку.
- [ ] Вопросы модуля — 32 из 40 минимум.
- [ ] Журнал ошибок: ≥ 8 записей, в каждой — «как не повторить».

---

## 2. Инструменты

```bash
terraform version || tofu version
~/.venv/ansible/bin/ansible --version | head -2
docker version --format '{{.Server.Version}}'
git --version
```

- [ ] Terraform 1.9+ (или OpenTofu 1.8+), `fmt`, `validate`, `plan`, `apply`, `destroy` работают.
- [ ] `ansible-core` 2.17+ в venv, не из apt.
- [ ] Docker работает без `sudo`, пользователь в группе `docker`.
- [ ] `terraform providers` показывает зафиксированные версии провайдеров.

---

## 3. Базовый цикл Terraform

```bash
cd ~/lab/tf-basics
terraform fmt -check -recursive; echo "fmt: $?"
terraform validate
terraform plan -out=tfplan
terraform apply tfplan
terraform state list
terraform output -raw web_url 2>/dev/null || terraform output
```

- [ ] Конфигурация содержит `terraform`, `provider`, `data`, `resource`, `variable`, `locals`, `output`.
- [ ] План прочитан построчно, `Plan: N to add` совпал с ожиданием.
- [ ] Применялся сохранённый план, а не «просто apply».
- [ ] State пуст после `destroy`.

---

## 4. Remote state и блокировка

```bash
docker exec tfstate-db psql -U tfstate -d tfstate -c 'select count(*) from terraform.states;'
terraform state pull | jq '.serial, .lineage'
terraform plan -lock-timeout=1s 2>&1 | sed -n '/Lock Info/,/^$/p'
terraform workspace list
```

- [ ] State живёт в backend (в лаборатории — `pg`), а не в локальном файле.
- [ ] Блокировка воспроизведена двумя параллельными запусками.
- [ ] `Lock Info` прочитан: ID, кто, когда, операция.
- [ ] `force-unlock` применён только к мёртвой сессии, и это объяснено.
- [ ] Знаю процедуру смены backend: `state pull` → правка → `-migrate-state` → `plan`.

---

## 5. Модули и окружения

```bash
cd ~/lab/tf-modules
terraform state list | grep -c '^module\.'
terraform output -json | jq 'keys'
terraform validate
```

- [ ] Модуль `modules/webapp` с входами и выходами, `README.md` внутри.
- [ ] Модуль подключён минимум дважды, адреса в state с префиксом `module.`.
- [ ] Провайдер объявлен в корне, не в модуле.
- [ ] Версии зафиксированы; для git-источника указан `ref`.

---

## 6. Адресация, `lifecycle`, `moved`

```bash
cd ~/lab/tf-count
terraform state list | head -5
terraform plan | grep -E 'forces replacement|has moved to' || true
terraform apply -replace=docker_container.web 2>&1 | tail -3
```

- [ ] Показано пересоздание соседей при удалении элемента из списка с `count`.
- [ ] То же на `for_each` не пересоздаёт соседей.
- [ ] `prevent_destroy` валит `destroy`, и это объяснено.
- [ ] Переименование ресурса сделано через `moved` без пересоздания.

---

## 7. Импорт и дрейф

```bash
cd ~/lab/tf-import
terraform state list
terraform plan -detailed-exitcode; echo "код: $?"
terraform import docker_container.legacy "$(docker inspect -f '{{.Id}}' legacy-web)"
```

- [ ] Импортирован объект, созданный руками, план доведён до `No changes`.
- [ ] Воспроизведён дрейф (`docker rename`/`docker update`) и объяснён план.
- [ ] Показана разница `apply` и `apply -refresh-only`.
- [ ] `state rm` и `state mv` применены осознанно, последствия объяснены.

---

## 8. `plan` в PR и `apply` после мёржа

```bash
cd ~/lab/tf-basics
git log --oneline -5
gh run list --limit 5 2>/dev/null || echo "смотрите Actions в браузере"
grep -n 'plan\|apply\|environment\|concurrency' .github/workflows/terraform.yaml
```

- [ ] Workflow: `fmt -check`, `init`, `validate`, `plan -out`, артефакт.
- [ ] План публикуется в PR, `apply` — только на `main` с подтверждением.
- [ ] `fmt -check` валит job при плохом форматировании (код 3).
- [ ] `Saved plan is stale` воспроизведён и объяснён.
- [ ] Секретов в логах и артефактах нет.

---

## 9. Ansible: инвентарь и playbook

```bash
cd ~/lab/ansible
~/.venv/ansible/bin/ansible-inventory -i inventory.ini --list
~/.venv/ansible/bin/ansible all -i inventory.ini -m ping
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml | tail -3
```

- [ ] `ping` возвращает `pong`, `changed=false`.
- [ ] Второй прогон: `changed=0`, `failed=0`.
- [ ] `--check --diff` показывает разницу содержимого файла.
- [ ] `become` работает; при отсутствии `NOPASSWD` используется `-K`.

---

## 10. Роли, шаблоны, handlers

```bash
find roles/web -maxdepth 1 -type d | sort
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site-role.yml --tags template
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site-role.yml --limit vm
sudo nginx -t
```

- [ ] Роль с `defaults`, `tasks`, `handlers`, `templates`.
- [ ] Jinja2-шаблон с `default` и `{% if %}`, применён на хосте.
- [ ] Handler с `listen`: проверка конфига перед reload, порядок соблюдён.
- [ ] `--tags` и `--limit` проверены, разница объяснена.

---

## 11. Vault и секреты

```bash
head -1 group_vars/web/vault.yml
~/.venv/ansible/bin/ansible-vault view group_vars/web/vault.yml --vault-password-file ~/.ansible-vault.pass
ls -l ~/.ansible-vault.pass
git ls-files | grep -E 'vault|tfvars' || echo "секретов в Git нет"
git log --all --oneline -- '*.tfstate*' | head -3
```

- [ ] Секрет зашифрован в репозитории (`$ANSIBLE_VAULT;1.1;AES256`).
- [ ] Пароль Vault вне Git, права файла `600`.
- [ ] State и `terraform.tfvars` не попадали в историю Git.
- [ ] Ошибка расшифровки воспроизведена и разобрана.

---

## 12. Проект и README

```bash
cd ~/infra-as-code
tree -L 2 2>/dev/null || find . -maxdepth 2 -type d | sort
test -f README.md && grep -c '^##' README.md
terraform fmt -check -recursive && terraform validate
```

- [ ] Структура проекта соответствует [project.md](project.md): модуль, два окружения, backend, CI, Ansible-роль.
- [ ] `README` содержит архитектуру, порядок применения, правила работы со state и секретами.
- [ ] Скриншот/лог зелёного пайплайна с планом в PR и применением после мёржа.
- [ ] Репозиторий публичный, история осмысленная, секретов нет.

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. Инструменты | ☐ | |
| 3. Базовый цикл Terraform | ☐ | |
| 4. Remote state и блокировка | ☐ | |
| 5. Модули и окружения | ☐ | |
| 6. Адресация, `lifecycle`, `moved` | ☐ | |
| 7. Импорт и дрейф | ☐ | |
| 8. `plan` в PR и `apply` | ☐ | |
| 9. Ansible: инвентарь и playbook | ☐ | |
| 10. Роли, шаблоны, handlers | ☐ | |
| 11. Vault и секреты | ☐ | |
| 12. Проект и README | ☐ | |

Все 12 — гейт М8 сдан. Отметить в трекере и переходить к М9 (Kubernetes): там Terraform понадобится, чтобы поднять managed-кластер, а Helm — чтобы доставить в него приложение.
