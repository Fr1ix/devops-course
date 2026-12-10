# М8. Troubleshooting: 12 проблем Terraform и Ansible

Формат: **симптом → почему → что делать**. Все команды — для Ubuntu Server 24.04 внутри VM, без облака.

---

## 1. `state lock`: кто держит блокировку

**Симптом:** операция висит или падает, в выводе есть `Lock Info`, но непонятно, чей это процесс и жив ли он.

**Почему:** блокировка — объект в backend с метаданными: ID, путь, операция, пользователь, хост, время создания. Локально её может держать забытый терминал, в CI — джоба, которую отменили, но процесс не умер.

**Что делать:**

```bash
# 1. Посмотреть метаданные блокировки
terraform plan -lock-timeout=1s 2>&1 | sed -n '/Lock Info/,/^$/p'

# 2. Проверить локальные процессы
pgrep -af terraform

# 3. Для backend pg — активные сессии и advisory-локи
docker exec tfstate-db psql -U tfstate -d tfstate -c \
  "select pid, usename, application_name, state, query from pg_stat_activity where datname='tfstate';"
docker exec tfstate-db psql -U tfstate -d tfstate -c \
  "select pid, locktype, granted from pg_locks where locktype='advisory';"

# 4. В CI — статус job и запущенный runner
```

Живой процесс ждут (`-lock-timeout=5m`), мёртвый — снимают `terraform force-unlock <ID>`. Если блокировку оставил коллега, сначала спросите его: он может как раз применять изменения.

---

## 2. `Error acquiring the state lock`

**Симптом:** `Error: Error acquiring the state lock` при `plan` или `apply`, иногда сразу после отмены пайплайна.

**Почему:** три причины. Первая — параллельная операция действительно идёт. Вторая — блокировка осталась после убитого процесса (TTL у неё нет). Третья — backend не может записать объект блокировки: нет прав на бакет/таблицу или вы смотрите в другой backend.

**Что делать:**

```bash
terraform plan -lock-timeout=60s        # подождать, если идёт параллельный запуск
terraform force-unlock <ID>             # только если сессия мертва
terraform init -reconfigure             # если backend-конфиг разошёлся с реальностью
```

Если ошибка говорит `Unable to write lock` или `AccessDenied` — проблема в правах, а не в блокировке: force-unlock не поможет. Проверьте, что у кредов есть запись в backend, и что `key`/`bucket` указывают туда, где лежит state.

---

## 3. `Provider produced inconsistent result`

**Симптом:** `Error: Provider produced inconsistent result after apply` и имя атрибута, например `ports` или `labels`.

**Почему:** после применения платформа вернула не то значение, которое провайдер обещал в плане. Причины: сервер сам нормализовал значение (порт, регистр, дефолт), провайдер устарел или это его баг, а иногда — гонка с другим инструментом, который менял объект параллельно.

**Что делать:**

```bash
terraform apply -refresh-only        # зафиксировать фактическое состояние
TF_LOG=DEBUG terraform apply 2>&1 | grep -A5 inconsistent
terraform providers                  # версии провайдеров
terraform init -upgrade              # обновить провайдер в рамках ограничений
```

Если значение нормализуется платформой (например, `8080` → `"8080"`), в конфигурации пишут то, что возвращает API, либо применяют `lifecycle.ignore_changes` к этому атрибуту. Если не помогает — обновите провайдер или зафиксируйте рабочую версию и заведите issue.

---

## 4. `resource already exists` (импорт)

**Симптом:** `Error: creating Docker Container: Conflict. The container name "/web" is already in use` или `already exists` у облачного ресурса.

**Почему:** объект существует в реальности, но отсутствует в state: создан руками, state потерян или пересоздан в другом backend. Terraform не «усыновляет» чужое молча.

**Что делать:**

```bash
docker ps -a --filter name=web --format '{{.ID}}\t{{.Names}}'
terraform state list | grep web
terraform import docker_container.web "$(docker inspect -f '{{.Id}}' web)"
terraform plan
```

После импорта обязательно `plan`: несовпадение конфигурации покажет `~` или `-/+`. Приводите код к факту, а не наоборот. Если объект не нужен — удалите его руками (осознанно) или переименуйте, чтобы Terraform создал свой.

---

## 5. `plan` хочет пересоздать БД (`forces replacement`)

**Симптом:** в плане `-/+ destroy and then create replacement` и комментарий `# forces replacement` у ресурса с данными.

**Почему:** изменился атрибут, который платформа менять на месте не умеет: имя, версия движка, подсеть, тип диска. Для Terraform это «удалить и создать», то есть потеря данных.

**Что делать:**

```bash
terraform plan 2>&1 | grep -B3 -A8 'forces replacement'
terraform state show <адрес> | head -40
```

Дальше три варианта. Первый: не менять атрибут — найти обходной путь (новая версия через параметры, а не через имя). Второй: добавить `lifecycle { prevent_destroy = true }`, чтобы `apply` упал вместо удаления, и менять ресурс осознанно, по процедуре. Третий: если это переименование ресурса в коде — использовать `moved`, а не удаление. Проверку всегда делайте на dev-окружении.

---

## 6. Дрейф: изменили руками

**Симптом:** `plan` показывает изменения, которых вы не вносили: другой порт, лишняя метка, изменённый размер.

**Почему:** кто-то поправил объект в обход Terraform: консоль, `docker update`, другой скрипт, автоскейл платформы. State не знал об этом, refresh узнал.

**Что делать:**

```bash
terraform plan -refresh=false | head -20    # что было в state
terraform plan | head -40                  # что есть на самом деле
terraform apply -refresh-only -auto-approve
terraform state show <адрес> | head -40
```

`apply -refresh-only` фиксирует факт в state, ничего не меняя. Дальше решение: вернуть объект к коду (`apply`) или изменить код под новую реальность. Чтобы дрейф не копился, `plan -detailed-exitcode` запускают в CI по расписанию: код 2 означает, что кто-то менял инфраструктуру руками.

---

## 7. Backend не настроен или миграция state

**Симптом:** `Backend initialization required, please run "terraform init"`, либо `plan` неожиданно показывает создание всех ресурсов, либо `Error: Failed to get existing workspaces`.

**Почему:** блок `backend` добавлен или изменён без `init`; state остался в старом backend; использован `-reconfigure` вместо `-migrate-state`; креды к backend не переданы.

**Что делать:**

```bash
cp terraform.tfstate terraform.tfstate.backup 2>/dev/null || true
terraform state pull > backup.tfstate
terraform init -migrate-state
terraform plan
```

Если state уже «потерян» (`plan` хочет создать всё), восстановите его из `backup.tfstate`:

```bash
terraform state push backup.tfstate
terraform state list
```

`-reconfigure` применяют только когда state переносить не нужно (например, сменили `key` на тот же backend с тем же содержимым). Если сомневаетесь — сначала `state pull`, потом миграция.

---

## 8. Ansible: `unreachable`

**Симптом:** `fatal: [vm]: UNREACHABLE! => {"msg": "Failed to connect to the host via ssh: Permission denied (publickey)."}` или `Timeout`.

**Почему:** неверный адрес, порт или пользователь; ключ не подхвачен или имеет права шире `600`; sshd не слушает; инвентарь указывает `localhost` без `ansible_connection=local`, и Ansible идёт по SSH к себе.

**Что делать:**

```bash
ansible-inventory -i inventory.ini --list
ansible all -i inventory.ini -m ping -vvv
ssh -v -i ~/.ssh/id_ed25519 user@127.0.0.1 -p 2222
ss -tulpn | grep :22
ls -l ~/.ssh/id_ed25519
```

Для лаборатории на одной VM правильная строка инвентаря: `vm ansible_connection=local ansible_python_interpreter=/usr/bin/python3`. Если нужен SSH — проверьте `ansible_host`, `ansible_port`, `ansible_user` и что публичный ключ лежит в `~/.ssh/authorized_keys` целевого пользователя.

---

## 9. `changed` при повторном прогоне

**Симптом:** каждый прогон playbook даёт `changed>0` на одних и тех же задачах, хотя ничего не менялось.

**Почему:** задача неидемпотентна. Классика: `shell`/`command` без `creates`; `copy` с `content`, содержащим дату или случайность; шаблон с `{{ ansible_date_time }}`; `apt: state=latest`; сервис, который перезапускается из-за handler, привязанного к всегда изменяющейся задаче.

**Что делать:**

```bash
ansible-playbook -i inventory.ini site.yml -vv | grep -B2 -A6 'changed'
ansible-playbook -i inventory.ini site.yml --check --diff
grep -rn 'shell\|command' roles/
```

Найдите конкретную задачу в выводе — она названа в `changed: [vm] => (item=...)`. Замените `shell` на модуль с состоянием; если команда неизбежна, добавьте `args: creates:` или `changed_when: false`. Цель — `changed=0` на втором прогоне, иначе дрейф в CI теряется в шуме.

---

## 10. Vault: `Decryption failed`

**Симптом:** `ERROR! Attempting to decrypt but no vault secrets found` или `Decryption failed (no vault secrets were found that could decrypt)`.

**Почему:** Ansible не получил пароль (нет `--vault-password-file` и `ANSIBLE_VAULT_PASSWORD_FILE`), пароль неверный, файл перешифрован другим ключом или повреждён при ручной правке (пропал заголовок `$ANSIBLE_VAULT;1.1;AES256`).

**Что делать:**

```bash
head -1 group_vars/web/vault.yml
ansible-vault view group_vars/web/vault.yml --vault-password-file ~/.ansible-vault.pass
ansible-vault decrypt --output=/tmp/plain.yml group_vars/web/vault.yml \
  --vault-password-file ~/.ansible-vault.pass
```

Если файл открывается — проблема в передаче пароля в конкретном запуске (CI, другой пользователь). Если не открывается ни одним известным паролем — содержимое не восстановить: пересоздайте файл с новым паролем и перешифруйте (`ansible-vault create`). Пароль Vault храните вне репозитория и дублируйте в менеджере секретов.

---

## 11. `undefined variable` в Jinja2

**Симптом:** `AnsibleUndefinedVariable: 'vault_db_password' is undefined`, задача с шаблоном падает, остальные уже выполнены.

**Почему:** опечатка в имени, переменная объявлена в другой группе (`group_vars/web` против `group_vars/all`), файл не подключён, Vault не расшифрован, либо переменная обязательна, но не передана и нет `default`.

**Что делать:**

```bash
ansible-inventory -i inventory.ini --list | grep -A3 vault_
ansible vm -i inventory.ini -m debug -a "var=vault_db_password"
ansible vm -i inventory.ini -m debug -a "var=hostvars[inventory_hostname]"
```

`ansible-inventory --list` показывает итоговые переменные с учётом приоритетов — самый быстрый способ увидеть, «видит ли Ansible вообще это имя». Для необязательных значений добавьте `| default('...')`, для опечаток — исправьте имя. Проверяйте рендер через `--check --diff`, а не боевым прогоном.

---

## 12. `plan` в CI не видит секретов

**Симптом:** в CI `plan` падает с `No valid credential sources found`, либо план показывает изменения, будто переменные пустые, либо `-input=false` возвращает `No value for required variable`.

**Почему:** секрет не проброшен в job (не тот environment, не то имя), переменная называется не `TF_VAR_<имя>`, PR из форка не получает секреты по политике GitHub, а секрет, объявленный в настройках, не добавлен в `env:` шага.

**Что делать:**

```bash
# локально проверить, что переменная доходит
env | grep '^TF_VAR_'
terraform plan -input=false    # текст ошибки называет переменную

# в workflow — явная передача
# env:
#   TF_VAR_db_password: ${{ secrets.DB_PASSWORD }}
#   AWS_ACCESS_KEY_ID: ${{ secrets.YC_KEY_ID }}
```

Проверьте три вещи: имя секрета в `secrets.*` совпадает с настройками репозитория; секрет объявлен на уровне job или шага; для PR из форка секреты недоступны — это защита, и план там запускают без применения. Секреты не печатайте в лог, а в `run:` не подставляйте их прямо в командную строку — используйте переменные окружения.

---

## Если ничего не помогло

1. `TF_LOG=DEBUG` (Terraform) и `-vvv` (Ansible) — первый шаг почти всегда.
2. Сведите к минимальному воспроизведению: один ресурс, один хост, один playbook.
3. Запишите в журнал: симптом, три проверенные гипотезы, что помогло. Это же пригодится на собеседовании.
