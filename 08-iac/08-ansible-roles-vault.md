# 8.8. Роли, шаблоны, handlers и Vault

**7 часов · как превратить playbook в переиспользуемую роль и не хранить пароли открытым текстом**

---

## 1. Зачем это

Playbook на десять задач читается. Playbook на двести, где nginx, docker, пользователи, firewall и логи лежат в одном файле, — уже нет: его нельзя переиспользовать, чтобы поднять второй сервер, приходится копировать куски и надеяться, что ничего не забыли.

Роль — это упаковка: задачи, шаблоны, файлы, обработчики и значения по умолчанию в известной структуре. `ansible-galaxy` умеет создавать скелет и ставить готовые роли, а `requirements.yml` фиксирует версии — как `required_providers` в Terraform.

Вторая тема — секреты. Пароль от базы нельзя держать в `group_vars` открытым текстом, но и выкидывать его из Git неудобно: конфигурация должна быть воспроизводимой. `ansible-vault` шифрует файл в репозитории, а ключ остаётся вне его. На собеседовании спрашивают именно это: где живёт ключ и почему шифрование файла в Git — не то же самое, что секрет-хранилище.

---

## 2. Теоретический базис

### Структура роли

Роль — каталог с известными подкаталогами: `defaults/main.yml` (значения по умолчанию), `vars/main.yml` (внутренние переменные с высоким приоритетом), `tasks/main.yml` (точка входа), `handlers/main.yml`, `templates/`, `files/`, `meta/main.yml`. Скелет создаёт команда `ansible-galaxy role init roles/web`. Подключается роль одной строкой:

```yaml
---
- name: Веб-сервер
  hosts: web
  become: true
  roles:
    - role: web
      vars:
        http_port: 8088
```

`defaults` переопределяются чем угодно (переменные play, инвентаря, `-e`), `vars` — только `-e` и выше. Практика: всё, что может отличаться между окружениями, кладут в `defaults`.

### Jinja2-шаблоны

Модуль `template` рендерит файл с подстановками и копирует на хост:

```jinja
server {
    listen {{ http_port }};
    server_name {{ server_name | default('localhost') }};

    location /api/ {
        proxy_pass http://{{ api_upstream }};
        proxy_set_header Host $host;
    }
}
```

- `{{ ... }}` — подстановка значения, `{% ... %}` — логика (`if`, `for`);
- фильтры: `default`, `upper`, `lower`, `join`, `length`, `int`;
- циклы: `{% for host in upstreams %}server {{ host }};{% endfor %}`;
- `loop.index` (с 1) и `loop.index0` (с 0) внутри `for`.

Два правила, которые ловят большинство проблем: всегда давать `default` для необязательных переменных и проверять результат `ansible-playbook --check --diff` перед боевым прогоном.

### Handlers

```yaml
# tasks/main.yml
- name: Конфиг сайта
  ansible.builtin.template:
    src: site.conf.j2
    dest: /etc/nginx/sites-available/site.conf
    mode: "0644"
  notify: Перезагрузить nginx
```

```yaml
# handlers/main.yml
- name: Проверить конфиг nginx
  ansible.builtin.command: nginx -t
  changed_when: false
  listen: Перезагрузить nginx

- name: Перезагрузить nginx
  ansible.builtin.service:
    name: nginx
    state: reloaded
  listen: Перезагрузить nginx
```

Handlers запускаются **в конце play**, а не сразу после задачи, и только если задача вернула `changed`. Один и тот же handler не выполнится дважды, даже если его дёрнули три задачи. `listen` позволяет повесить несколько обработчиков на одну тему — так проверка конфига гарантированно идёт перед reload.

### Теги, лимиты и rolling update

- `tags: [nginx, config]` на задаче, `--tags nginx`, `--skip-tags slow` при запуске;
- `--limit web1` ограничивает хосты, не меняя инвентарь;
- `serial: 1` (ключевое слово play) обновляет хосты по одному; `serial: "25%"` — долями;
- `max_fail_percentage: 0` останавливает rolling, если хоть один хост упал.

`serial` — то, что отличает «обновил всё и уронил сервис» от «обновляю по одному, сервис живёт».

### Vault

```bash
ansible-vault create group_vars/web/vault.yml
# в редакторе: vault_db_password: SuperSecret123
ansible-vault encrypt_string 'SuperSecret123' --name 'vault_db_password'
```

Файл в репозитории выглядит так:

```text
$ANSIBLE_VAULT;1.1;AES256
66386439653236336...
```

Правила: шифруют файл целиком (`vault.yml`); пароль не коммитят, а передают через `--vault-password-file` (права `600` или секрет CI); префикс `vault_` в именах показывает, откуда значение.

Для CI: `ansible-playbook ... --vault-password-file=/run/secrets/vault.pass`. Для локальной работы — `vault_password_file` в `ansible.cfg` или `ANSIBLE_VAULT_PASSWORD_FILE`.

Модули вне ядра ставятся коллекциями: `ansible-galaxy collection install community.docker`, а версии фиксируются в `requirements.yml`, чтобы у всех и в CI были одинаковые модули.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `ansible-galaxy role init roles/web` | создаёт скелет роли |
| `ansible-galaxy collection install community.docker` | ставит коллекцию модулей |
| `ansible-galaxy install -r requirements.yml` | ставит роли и коллекции по манифесту |
| `ansible-vault create <файл>` | создаёт зашифрованный файл |
| `ansible-vault encrypt_string '<значение>' --name '<имя>'` | шифрует одно значение для вставки |
| `ansible-vault view <файл>` | показать расшифрованное содержимое |
| `ansible-playbook ... --tags nginx` | только задачи с тегом |
| `ansible-playbook ... --limit web1` | только указанные хосты |

---

## 4. Лабораторная работа

### Шаг 1. Скелет роли

```bash
cd ~/lab/ansible
~/.venv/ansible/bin/ansible-galaxy role init roles/web
find roles/web -maxdepth 1 -type d | sort
```

**Проверка:** каталоги `defaults`, `handlers`, `tasks`, `templates`, `vars`, `meta`.

### Шаг 2. Значения по умолчанию и задачи

`roles/web/defaults/main.yml`:

```yaml
http_port: 8088
server_name: mysite.local
api_upstream: 127.0.0.1:8080
```

`roles/web/tasks/main.yml`:

```yaml
- name: Установить nginx
  ansible.builtin.apt:
    name: nginx
    state: present
    update_cache: true

- name: Конфиг сайта
  ansible.builtin.template:
    src: site.conf.j2
    dest: /etc/nginx/sites-available/site.conf
    owner: root
    mode: "0644"
  notify: Перезагрузить nginx

- name: Включить сайт
  ansible.builtin.file:
    src: /etc/nginx/sites-available/site.conf
    dest: /etc/nginx/sites-enabled/site.conf
    state: link
  notify: Перезагрузить nginx

- name: Запустить nginx
  ansible.builtin.service:
    name: nginx
    state: started
    enabled: true
```

### Шаг 3. Шаблон Jinja2

`roles/web/templates/site.conf.j2`:

```jinja
server {
    listen {{ http_port }};
    server_name {{ server_name | default('localhost') }};

    location / {
        root /var/www/html;
        index index.html;
    }

{% if api_upstream is defined %}
    location /api/ {
        proxy_pass http://{{ api_upstream }};
        proxy_set_header Host $host;
    }
{% endif %}
}
```

**Проверка:** после прогона `sudo cat /etc/nginx/sites-available/site.conf` — подставлены порт, имя и блок `location /api/`.

### Шаг 4. Handlers с проверкой конфига

`roles/web/handlers/main.yml` — как в §2: сначала `nginx -t` с `changed_when: false`, затем reload, оба на `listen`. Меняйте `http_port` в `defaults` и прогоняйте playbook: в выводе появится `RUNNING HANDLER`.

**Проверка:** `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8089/` — 200.

### Шаг 5. Playbook и идемпотентность

`site-role.yml`:

```yaml
---
- name: Веб-сервер
  hosts: web
  become: true
  roles:
    - role: web
      vars:
        http_port: 8089
```

```bash
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site-role.yml
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site-role.yml
```

**Проверка:** первый прогон `changed>0`, второй — `changed=0` и ни одного `RUNNING HANDLER`.

### Шаг 6. Vault

```bash
mkdir -p group_vars/web
echo 'devpass' > ~/.ansible-vault.pass && chmod 600 ~/.ansible-vault.pass
~/.venv/ansible/bin/ansible-vault create \
  --vault-password-file ~/.ansible-vault.pass group_vars/web/vault.yml
# в редакторе: vault_db_password: SuperSecret123
head -1 group_vars/web/vault.yml
```

Добавьте в шаблон строку:

```jinja
# db_password={{ vault_db_password | default('unset') }}
```

```bash
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site-role.yml \
  --vault-password-file ~/.ansible-vault.pass
sudo grep -c 'db_password=SuperSecret123' /etc/nginx/sites-available/site.conf
```

**Проверка:** в репозитории файл начинается с `$ANSIBLE_VAULT;1.1;AES256`, в конфиге на хосте — расшифрованное значение. Заодно проверьте `--tags` (фильтр задач) и `--limit` (фильтр хостов).

---

## 5. Частые ошибки новичков

1. **Всё в один `site.yml`.** Роль не выделена — переиспользовать нечего, диффы огромные.
2. **Секреты в `group_vars` открытым текстом.** Vault существует именно для этого.
3. **Пароль Vault в репозитории.** Тогда шифрование не даёт ничего.
4. **Шифрование отдельных значений в обычных vars.** Работает, но `vault.yml` целиком читается и ревьюится проще.
5. **`notify` на задачу, которая всегда `changed`.** Handler срабатывает каждый прогон и перезапускает сервис зря.
6. **Handler без `listen` и порядка.** Проверка конфига может оказаться после reload.
7. **`{{ var }}` без `default` для необязательной переменной.** Прогон падает на undefined.
8. **Коллекция не зафиксирована в `requirements.yml`.** На другом хосте другой мажор — другой синтаксис модуля.

---

## 6. Сломай и почини

### Поломка 1: Vault не расшифровывается

```bash
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site-role.yml
```

**Симптом:** `ERROR! Attempting to decrypt but no vault secrets found` или `Decryption failed (no vault secrets were found that could decrypt)`.

**Разбор:** файл зашифрован, но пароля у Ansible нет: не передан `--vault-password-file`, не задан `ANSIBLE_VAULT_PASSWORD_FILE`, либо пароль другой (файл перешифровали).

**Лечение:** передать пароль явно (`--vault-password-file ~/.ansible-vault.pass`) или прописать его в `ansible.cfg`. Если пароль утерян — `rekey` не поможет: файл нужно пересоздать и перешифровать новым. **Вывод:** пароль Vault хранится отдельно от репозитория и резервируется.

### Поломка 2: undefined variable в шаблоне

В шаблоне написано `{{ vault_db_pass }}`, а переменная называется `vault_db_password`.

**Симптом:** `AnsibleUndefinedVariable: 'vault_db_pass' is undefined`, задача `Конфиг сайта` падает, handler не срабатывает.

**Разбор:** Jinja2 не угадывает имена. Ошибка видна в момент рендера шаблона, то есть уже на хосте, после того как остальные задачи выполнены.

**Лечение:** исправить имя или дать `default`:

```jinja
# db_password={{ vault_db_password | default('unset') }}
```

**Проверка:** `--check --diff` показывает ожидаемый рендер до реального прогона. Привычка запускать `--syntax-check` ловит опечатки в YAML, но не в Jinja2 — для шаблонов нужен именно dry run.

---

## 7. Контрольные вопросы

<details><summary>1. Зачем роль, если есть playbook?</summary>

Роль упаковывает задачи, шаблоны и обработчики в переиспользуемый блок с параметрами по умолчанию; её можно подключать в разных play и проектах.
</details>

<details><summary>2. Чем `defaults` отличается от `vars`?</summary>

`defaults` имеет низший приоритет и легко переопределяется, `vars` — почти высший. Всё, что меняется между окружениями, идёт в `defaults`.
</details>

<details><summary>3. Когда запускаются handlers?</summary>

В конце play и только если уведомившая задача вернула `changed`. Один handler выполняется не более одного раза.
</details>

<details><summary>4. Зачем `listen` у handler?</summary>

Позволяет повесить несколько обработчиков на одну тему и задать порядок: проверка конфига перед reload.
</details>

<details><summary>5. Что делает `serial`?</summary>

Разбивает play на партии: хосты обновляются по одному или долями. Нужен, чтобы сервис оставался доступным.
</details>

<details><summary>6. Что шифрует `ansible-vault`?</summary>

Файл целиком алгоритмом AES256. Пароль хранится отдельно и передаётся через файл или переменную окружения.
</details>

<details><summary>7. Почему пароль Vault нельзя коммитить?</summary>

Тогда любой, у кого есть доступ к репозиторию, расшифрует секреты. Ключ живёт вне Git — в файле с правами `600` или в секрете CI.
</details>

<details><summary>8. Как проверить шаблон, не применяя его?</summary>

`ansible-playbook --check --diff` рендерит шаблон и показывает дифф, не записывая файл.
</details>

<details><summary>9. Зачем `requirements.yml`?</summary>

Фиксирует версии ролей и коллекций, чтобы у всех и в CI были одинаковые модули.
</details>

<details><summary>10. Что будет, если handler уведомлён, но play упал раньше?</summary>

Handler не выполнится: он запускается в конце play. Поэтому проверку конфига имеет смысл делать задачей, а не только handler'ом.
</details>

---

## 8. Критерий готовности

- [ ] Создал роль через `ansible-galaxy role init`, объяснил назначение каталогов.
- [ ] Вынес параметры в `defaults`, переопределил их из play.
- [ ] Написал Jinja2-шаблон с фильтром `default` и условием `{% if %}`.
- [ ] Настроил handler с `listen`: сначала `nginx -t`, потом reload.
- [ ] Второй прогон даёт `changed=0` и не запускает handlers.
- [ ] Зашифровал `vault.yml` и использовал значение через `--vault-password-file`.
- [ ] Воспроизвёл ошибку расшифровки и объяснил, где хранится пароль Vault.
- [ ] Записал в `notes/08-iac/ansible-role.md` структуру роли и порядок handlers.

**Дальше:** [Проект модуля `infra-as-code`](project.md).
