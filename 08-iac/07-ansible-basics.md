# 8.7. Ansible: agentless, inventory и playbook

**8 часов · вторая половина IaC: Terraform создаёт сервер, Ansible его настраивает**

---

## 1. Зачем это

Terraform создал контейнер или VM — но пустую. Поставить nginx, завести пользователя, положить конфиг, включить firewall он не умеет: это не провижининг, а конфигурация. Можно, конечно, дописать `user_data` с bash-скриптом, но такой скрипт не идемпотентен и не переиспользуется.

Ansible закрывает эту часть: описал желаемое состояние сервера в YAML — получил его по SSH, без установки агента на целевой хост. Второй прогон ничего не меняет, потому что модули проверяют состояние, а не выполняют команды слепо.

На собеседовании это звучит так: «чем Ansible отличается от Terraform», «что такое идемпотентность», «почему `shell` — плохая идея». Вопросы почти обязательные для junior DevOps.

---

## 2. Теоретический базис

### Agentless и push-модель

Ansible работает с вашей машины и ходит на целевые хосты по SSH. На целевом хосте нужен только Python 3 и SSH — ни демона, ни базы, ни сертификатов. Отсюда «agentless»: нет агента, нечего обновлять, нечему падать.

Обратная сторона: Ansible должен **дотянуться** до хоста (маршрут, ключ, права), а на хосте должен быть Python подходящей версии. Обе проблемы видны в первой же ошибке `UNREACHABLE`.

### Инвентарь

Инвентарь — список хостов и групп, `INI` или `YAML`.

```ini
[web]
vm ansible_connection=local ansible_python_interpreter=/usr/bin/python3

[web:vars]
http_port=8088
```

- `[web]` — группа, `all` и `ungrouped` есть всегда;
- параметры хоста задаются прямо в строке (`ansible_host`, `ansible_user`, `ansible_port`, `ansible_connection`);
- `group_vars/<группа>.yml` и `host_vars/<хост>.yml` — переменные отдельными файлами, это стандарт, а не самодеятельность.

`ansible_connection=local` — не «пойти на localhost по SSH», а работать в текущей системе без SSH вообще. Для лаборатории на одной VM это правильный режим; `localhost` без параметра пойдёт по SSH к самому себе и упрётся в ключи.

### Playbook, play, task

```yaml
---
- name: Настроить локальную VM как веб-сервер
  hosts: web
  become: true
  tasks:
    - name: Установить nginx
      ansible.builtin.apt:
        name: nginx
        state: present
        update_cache: true
```

- **playbook** — файл YAML со списком play;
- **play** — «на каких хостах» (`hosts`) и «с какими правами» (`become`);
- **task** — вызов модуля с параметрами. `name` пишется всегда: по нему вы поймёте вывод.

Модули — это готовые операции: `apt`, `copy`, `template`, `service`, `user`, `lineinfile`, `ufw`. `ansible-doc apt` показывает все параметры без интернета.

### Идемпотентность

Модуль сначала читает состояние, потом решает, нужно ли действие. `apt: name=nginx state=present` на уже установленном nginx даст `ok`, а не `changed`. Это и есть идемпотентность: повторный прогон не меняет систему.

Проблема в том, что `command` и `shell` идемпотентными не являются: Ansible не знает, что делает ваша команда. Поэтому:

```yaml
- name: Создать каталог (правильно)
  ansible.builtin.file:
    path: /opt/app
    state: directory
    mode: "0755"

- name: Создать файл один раз (обходной путь)
  ansible.builtin.command: /usr/local/bin/init-db
  args:
    creates: /var/lib/app/db.initialized
```

`creates` говорит: «если файл есть — не запускай». `changed_when` и `failed_when` правят оценку результата для команд, у которых нет своего состояния.

### Проверка: `--check` и `--diff`

`--check` (dry run) показывает, что было бы сделано, ничего не меняя. `--diff` показывает **содержимое** изменений, то есть разницу в файлах. По отдельности они малополезны: `--check` без `--diff` говорит «файл изменится», но не говорит как.

Важно: не все модули поддерживают check-режим (особенно `command`/`shell`). Такой модуль либо пропускается (`skipped`), либо честно предупреждает, что проверка невозможна.

### Вывод и коды

`PLAY RECAP` — сводка по каждому хосту: `ok`, `changed`, `unreachable`, `failed`, `skipped`. Идеальный повторный прогон: `changed=0`, `failed=0`. Ненулевой код возврата `ansible-playbook` — сигнал для CI.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `ansible --version` | версия ядра и путь к конфигу |
| `ansible-inventory -i inventory.ini --list` | показывает инвентарь и переменные так, как их видит Ansible |
| `ansible all -i inventory.ini -m ping` | проверка связи и Python на хостах |
| `ansible-playbook -i inventory.ini site.yml` | прогон playbook |
| `ansible-playbook ... --check --diff` | dry run с показом диффа файлов |
| `ansible-playbook ... --limit vm` | только указанные хосты |
| `ansible-playbook ... --syntax-check` | проверка YAML и структуры без запуска |
| `ansible-playbook ... -vvv` | подробный лог: какие модули и с какими аргументами |
| `ansible-doc apt` | документация модуля офлайн |
| `ansible-galaxy collection install community.docker` | установка коллекции модулей |

---

## 4. Лабораторная работа

### Шаг 1. Установка Ansible 2.17+

В Ubuntu 24.04 `apt` даёт `ansible-core` 2.16, а нам нужна 2.17+. Ставим в отдельное окружение:

```bash
sudo apt update && sudo apt install -y python3-venv
python3 -m venv ~/.venv/ansible
~/.venv/ansible/bin/pip install --upgrade pip "ansible-core~=2.17.0"
~/.venv/ansible/bin/ansible --version
```

**Проверка:** `ansible [core 2.17.x]`. Дальше вызываем полным путём `~/.venv/ansible/bin/ansible-playbook` или активируем окружение.

### Шаг 2. Инвентарь и проверка связи

```bash
mkdir -p ~/lab/ansible && cd ~/lab/ansible
cat > inventory.ini <<'EOF'
[web]
vm ansible_connection=local ansible_python_interpreter=/usr/bin/python3

[web:vars]
http_port=8088
EOF
~/.venv/ansible/bin/ansible-inventory -i inventory.ini --list
~/.venv/ansible/bin/ansible all -i inventory.ini -m ping
```

**Проверка:** `ping` возвращает `pong` с `"changed": false`. Обратите внимание на `ansible_python_interpreter=/usr/bin/python3`: интерпретатор venv не видит системный модуль `python3-apt`, и модуль `apt` упадёт.

### Шаг 3. Первый playbook

`site.yml`:

```yaml
---
- name: Настроить VM как веб-сервер
  hosts: web
  become: true
  tasks:
    - name: Установить nginx
      ansible.builtin.apt:
        name: nginx
        state: present
        update_cache: true

    - name: Положить index.html
      ansible.builtin.copy:
        dest: /var/www/html/index.html
        content: "port={{ http_port }} host={{ inventory_hostname }}\n"
        owner: www-data
        mode: "0644"

    - name: Включить и запустить nginx
      ansible.builtin.service:
        name: nginx
        state: started
        enabled: true
```

```bash
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml
```

**Проверка:** `changed=3` (или больше, если apt обновил кэш), `failed=0`. `curl -s http://127.0.0.1:80/` отдаёт строку с портом и именем хоста.

### Шаг 4. Проверить идемпотентность

```bash
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml
```

**Проверка:** `changed=0`. Если снова `changed`, значит какая-то задача не идемпотентна — ищите её по выводу.

### Шаг 5. Dry run с диффом

```bash
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml --check --diff
echo "test" | sudo tee /var/www/html/index.html > /dev/null
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml --check --diff
```

**Проверка:** второй запуск показывает `--- before` / `+++ after` с разницей содержимого файла. Это и есть `--diff`: видно, что именно изменится.

### Шаг 6. Восстановить и снять счётчики

```bash
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml
~/.venv/ansible/bin/ansible-playbook -i inventory.ini site.yml --limit vm
```

**Проверка:** после восстановления `changed=1`, затем `changed=0`. `--limit` не влияет на результат, только на список хостов.

---

## 5. Частые ошибки новичков

1. **`shell` вместо модуля.** Не идемпотентно: `changed` каждый прогон, файлы перезаписываются.
2. **`apt` без `update_cache: true`.** На свежей VM индекс пуст — установка падает.
3. **`become` забыт.** `Permission denied` на `/etc` или `/var/www`.
4. **`--check` без `--diff`.** Видно «изменится», но не видно что именно.
5. **`localhost` вместо `ansible_connection=local`.** Ansible пойдёт по SSH к себе и упрётся в ключи.
6. **Интерпретатор venv на целевом хосте.** `Failed to import the required Python library (apt)` — нужен системный `python3`.
7. **Правка инвентаря вместо `--limit`.** Забыли вернуть — и playbook пошёл на все хосты.
8. **Пароли в `-e`.** Значение остаётся в истории shell; для этого есть Vault (8.8).
9. **`state: latest` «чтобы обновлялось».** Неожиданные апгрейды ломают совместимость.
10. **Задачи-«простыни» без `name`.** В выводе `TASK [command]` — непонятно, что упало.

---

## 6. Сломай и почини

### Поломка 1: неидемпотентная задача

```yaml
    - name: Записать дату в файл
      ansible.builtin.shell: date > /tmp/stamp.txt
```

**Симптом:** каждый прогон `changed=1`, хотя ничего осмысленного не меняется. В CI это значит «всегда есть изменения», и настоящий дрейф теряется в шуме.

**Разбор:** `shell` не имеет состояния и всегда считается изменившим систему. Ansible не анализирует, что делает команда.

**Лечение:** заменить на модуль, который умеет проверять состояние, или ограничить выполнение:

```yaml
    - name: Создать файл один раз
      ansible.builtin.command: date
      args:
        creates: /tmp/stamp.txt
```

**Проверка:** второй прогон — `changed=0`.

### Поломка 2: become без прав

```bash
sudo sed -i 's/^%sudo.*/%sudo ALL=(ALL) NOPASSWD: ALL/' /etc/sudoers 2>/dev/null
sudo visudo -c
```

Проще и безопаснее — проверить на копии: уберите `NOPASSWD` у своей группы (только на учебной VM!) и запустите playbook.

**Симптом:** `FAILED! => {"msg": "Missing sudo password"}` или `sudo: a password is required`.

**Разбор:** `become: true` использует `sudo`, а sudo требует пароль. В интерактивном режиме Ansible спросит его с `-K`, в CI спрашивать некого.

**Лечение:** `ansible-playbook ... -K` для ручного прогона или отдельный пользователь с `NOPASSWD` на конкретные команды для автоматизации. Давать `ALL=(ALL) NOPASSWD: ALL` в проде — плохая идея.

---

## 7. Контрольные вопросы

<details><summary>1. Чем Ansible отличается от Terraform?</summary>

Terraform создаёт и удаляет инфраструктуру (провижининг) и хранит state. Ansible настраивает уже существующие хосты и state не ведёт: каждый прогон читает фактическое состояние.
</details>

<details><summary>2. Что значит agentless?</summary>

На целевом хосте нет агента Ansible: управление идёт по SSH, нужен только Python 3.
</details>

<details><summary>3. Что такое идемпотентность в Ansible?</summary>

Повторный прогон не меняет систему: модуль читает состояние и выполняет действие только при расхождении.
</details>

<details><summary>4. Почему `shell` не идемпотентен?</summary>

Ansible не знает, что делает команда, поэтому всегда считает задачу изменившей систему.
</details>

<details><summary>5. Чем `--check` отличается от `--diff`?</summary>

`--check` показывает, какие задачи изменили бы систему; `--diff` показывает содержимое изменений в файлах.
</details>

<details><summary>6. Зачем `ansible_python_interpreter`?</summary>

Указывает, каким Python пользоваться на целевом хосте. Для модулей `apt`/`ufw` нужен системный Python с их библиотеками.
</details>

<details><summary>7. Что такое группа в инвентаре?</summary>

Именованный набор хостов, к которому можно применять play и переменные через `group_vars`.
</details>

<details><summary>8. Что означает `unreachable` в выводе?</summary>

Ansible не смог подключиться: неверный адрес, порт, ключ или пользователь. Это не ошибка задачи, а ошибка связи.
</details>

<details><summary>9. Зачем `--limit`?</summary>

Ограничить прогон частью хостов, не редактируя инвентарь. Удобно для отладки на одном сервере.
</details>

<details><summary>10. Что в `PLAY RECAP` считается нормой для повторного прогона?</summary>

`changed=0`, `failed=0`, `unreachable=0`. Любой `changed` — повод разобраться, какая задача неидемпотентна.
</details>

---

## 8. Критерий готовности

- [ ] Поставил `ansible-core` 2.17+ в venv, `ansible --version` подтверждает.
- [ ] Написал инвентарь с группой и параметром `ansible_connection=local`.
- [ ] `ansible -m ping` возвращает `pong`.
- [ ] Playbook ставит nginx, кладёт файл и включает сервис.
- [ ] Второй прогон даёт `changed=0` — идемпотентность доказана.
- [ ] Показал `--check --diff` на изменённом файле.
- [ ] Воспроизвёл неидемпотентность `shell` и починил через `args: creates`.
- [ ] Объяснил, зачем на цели системный `python3`, а не venv.
- [ ] Записал в `notes/08-iac/ansible-basics.md` разбор `PLAY RECAP` своих прогонов.

**Дальше:** [8.8. Роли, шаблоны, handlers и Vault](08-ansible-roles-vault.md).
