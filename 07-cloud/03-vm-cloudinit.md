# 7.3. VM, образы, диски и cloud-init

**8 часов · сервер, который собирается сам и восстанавливается из снапшота**

---

## 1. Зачем это

Виртуальная машина в облаке — тот же Ubuntu, что в М1, но с тремя отличиями: её создаёт API за минуту, её диск можно снять и развернуть заново, а первичную настройку пишут в файле, а не руками. Отсюда требование, которое отличает инженера: после пересоздания VM стенд поднимается без вас.

cloud-init — этот файл. В нём пользователи, ключи, пакеты, файлы и команды первого запуска. Один раз написали — любая новая VM сразу с ключом, nginx и приложением.

Снапшот — страховка и способ клонировать стенд. Но у него есть цена и подвох: снимок работающего приложения может быть неконсистентным, а снимок диска не заменяет бэкап базы.

---

## 2. Теоретический базис

### Платформа, образ, диск

VM создаётся из платформы `standard-v3` с числом vCPU, памятью и долей ядра (`core-fraction` 20/50/100%). Доля 20% дешевле, но гарантирует пятую часть ядра: для стенда нормально, для прода нет. `preemptible` VM дешевле в разы, но её могут остановить в любой момент — для тестов да, для базы нет.

Образ — шаблон загрузочного диска. Публичные лежат в каталоге `standard-images`: `image-family=ubuntu-2404-lts` — «последняя версия линейки», `image-id` — конкретный снимок. Для воспроизводимости фиксируйте id, для учебного стенда хватает family. Свой образ собирают из диска: настроили VM, остановили, сделали образ.

| Тип диска | Когда | Особенность |
|---|---|---|
| `network-hdd` | редко используемые данные | дешевле, медленнее |
| `network-ssd` | ОС и базы | быстрее, дороже |
| `network-ssd-nonreplicated` | максимум IOPS | дороже, меньше гарантий |

Загрузочный диск создаётся вместе с VM (`--create-boot-disk`). Второй диск создают отдельно: он **не удаляется** вместе с VM, если не включено автоудаление.

Снапшот — снимок диска на момент времени; из него делают новый диск или VM. Снапшот региональный: в другой регион не перенести, в другую зону региона — можно. Хранится и тарифицируется, пока не удалите.

### Метаданные и cloud-init

Метаданные — пары ключ-значение, которые VM читает при старте. Главные: `ssh-keys` (ключи и логины), `user-data` (cloud-config), `serial-port-enable=1` (серийная консоль), `enable-oslogin` (вход через OS Login). Внутри VM они видны по адресу `169.254.169.254`.

Файл cloud-config начинается со строки `#cloud-config` — без неё cloud-init его проигнорирует:

```yaml
#cloud-config
users:
  - name: app
    groups: sudo
    shell: /bin/bash
    sudo: ["ALL=(ALL) NOPASSWD:ALL"]
    ssh_authorized_keys:
      - ssh-ed25519 AAAA... user@host
package_update: true
packages: [nginx, curl]
write_files:
  - path: /var/www/html/index.html
    content: "hello from cloud-init\n"
runcmd:
  - systemctl enable --now nginx
```

Порядок: пользователи и ключи → пакеты → файлы → `runcmd`. Выполняется **один раз** на инстанс: правка `user-data` не перезапустит его на существующей VM. Ошибка в YAML не останавливает загрузку — VM просто поднимется «пустой», и это главная ловушка.

Диагностика: `cloud-init status --long`, `/var/log/cloud-init-output.log`, `/var/lib/cloud/`.

---

## 3. Команды и синтаксис

| Команда / флаг | Что делает | Зачем |
|---|---|---|
| `yc compute image list --folder-id standard-images` | публичные образы | найти family и id |
| `yc compute instance create --name <n> --zone <z>` | создать VM | основной ресурс урока |
| `--create-boot-disk image-folder-id=standard-images,image-family=ubuntu-2404-lts,size=20` | загрузочный диск из образа | ОС |
| `--network-interface subnet-name=...,nat-ip-version=ipv4` | сеть и публичный IP | доступ по SSH |
| `--metadata-from-file user-data=cloud-init.yaml` | передать cloud-config | первичная настройка |
| `--ssh-key ~/.ssh/id_ed25519.pub` | добавить ключ | вход без пароля |
| `yc compute instance get --name <n> --format yaml` | состояние и адреса | диагностика |
| `yc compute instance stop/start <n>` | остановка/запуск | смена IP, снапшот |
| `yc compute snapshot create --name <s> --instance-name <n>` | снимок дисков | откат и клон |
| `yc compute instance create --create-boot-disk snapshot-id=<s>` | VM из снапшота | восстановление |
| `yc compute instance add-metadata --name <n> --metadata k=v` | метаданные | ключи, серийная консоль |
| `yc compute instance connect-to-serial-port --name <n>` | серийная консоль | спасение доступа |

---

## 4. Лабораторная работа

> **Перед лабораторной.** VM, диски, снапшоты и публичный IP платные. Грант/free tier рассчитан на часы, а не сутки: после лабы всё гасим. Если облака нет: опишите VM и снапшот в Terraform, прогоните `terraform validate` и `terraform plan`, а cloud-config проверьте через `cloud-init schema --config-file cloud-init.yaml` на локальной VM из М0.

### Шаг 1. cloud-config

```bash
mkdir -p ~/lab/vm && cd ~/lab/vm
cat > cloud-init.yaml <<'EOF'
#cloud-config
users:
  - name: app
    groups: sudo
    shell: /bin/bash
    sudo: ["ALL=(ALL) NOPASSWD:ALL"]
    ssh_authorized_keys:
      - <ваш публичный ключ одной строкой>
package_update: true
packages: [nginx, curl]
write_files:
  - path: /var/www/html/index.html
    content: "hello from cloud-init\n"
runcmd:
  - systemctl enable --now nginx
EOF
```

**Проверка:** первая строка — ровно `#cloud-config`.

### Шаг 2. VM с cloud-init

```bash
yc compute instance create --name app-vm --zone ru-central1-a \
  --network-interface subnet-name=app-a,nat-ip-version=ipv4,security-group-ids=<web-sg> \
  --create-boot-disk image-folder-id=standard-images,image-family=ubuntu-2404-lts,size=20 \
  --metadata-from-file user-data=cloud-init.yaml
yc compute instance get --name app-vm --format yaml | grep -A3 network_interface
```

**Проверка:** статус `RUNNING`, публичный адрес есть.

### Шаг 3. Проверить cloud-init

```bash
ssh app@<публичный-ip>
cloud-init status --long
curl -s localhost
sudo tail -20 /var/log/cloud-init-output.log
```

**Проверка:** `status: done`, `curl` отдаёт `hello from cloud-init`, в логе нет `Traceback`.

### Шаг 4. Снапшот и клон

```bash
ssh app@<ip> 'sudo systemctl stop nginx'      # для консистентности
yc compute snapshot create --name app-snap --instance-name app-vm
yc compute instance create --name clone-vm --zone ru-central1-a \
  --network-interface subnet-name=app-a,nat-ip-version=ipv4,security-group-ids=<web-sg> \
  --create-boot-disk snapshot-id=<id-снапшота>,size=20 \
  --ssh-key ~/.ssh/id_ed25519.pub
```

**Проверка:** `clone-vm` поднимается, `curl localhost` отдаёт ту же страницу.

### Шаг 5. Второй диск переживает VM

```bash
yc compute disk create --name data-disk --size 10 --zone ru-central1-a --type network-ssd
yc compute instance attach-disk app-vm --disk-name data-disk
ssh app@<ip> 'lsblk'
```

**Проверка:** в `lsblk` второй диск. Удалите `app-vm` — `yc compute disk list` всё ещё показывает `data-disk`.

### Шаг 6. Остановка меняет IP

```bash
yc compute instance stop --name clone-vm
yc compute instance start --name clone-vm
yc compute instance get --name clone-vm --format yaml | grep address
```

**Проверка:** публичный IP другой. Для DNS нужен статический адрес (`yc vpc address create`), а не «запишем текущий».

### Шаг 7. Уборка

```bash
yc compute instance delete --name clone-vm
yc compute snapshot delete --name app-snap
yc compute disk delete --name data-disk
yc compute instance list
```

**Проверка:** VM и снапшотов нет, диск удалён отдельно — он не ушёл вместе с VM.

---

## 5. Частые ошибки новичков

1. **Нет `#cloud-config` в первой строке.** cloud-init молча игнорирует файл, VM поднимается пустой.
2. **Табы в YAML.** YAML их запрещает; конфиг не парсится, ошибка видна только в логе.
3. **Ключ с `\n` в одну строку.** `ssh-keys` ломается, вход не работает.
4. **Логин `ubuntu` вместо `app`.** Образ создаёт своего пользователя; логин должен совпадать с cloud-config.
5. **Ждут, что правка `user-data` применится к живой VM.** cloud-init выполняется один раз.
6. **Снапшот работающей базы.** Файлы неконсистентны; перед снимком останавливают приложение или делают дамп.
7. **Удалили VM — потеряли диск.** Второй диск остаётся, загрузочный уходит; проверяйте, где данные.
8. **Динамический IP в DNS.** После `stop/start` запись указывает в пустоту.
9. **`preemptible` под базу.** VM останавливают, база простаивает.
10. **Правило 22 забыли в SG.** VM работает, SSH — timeout (см. 7.2).

---

## 6. Сломай и почини

### Поломка 1: cloud-init «не сработал»

```bash
sed -i '1s/^#cloud-config$/# cloud config/' cloud-init.yaml
yc compute instance create --name broken-vm --zone ru-central1-a \
  --network-interface subnet-name=app-a,nat-ip-version=ipv4,security-group-ids=<web-sg> \
  --create-boot-disk image-folder-id=standard-images,image-family=ubuntu-2404-lts,size=20 \
  --metadata-from-file user-data=cloud-init.yaml --ssh-key ~/.ssh/id_ed25519.pub
```

**Симптом:** VM поднялась, SSH работает, но nginx нет, пользователя `app` нет, `curl localhost` — отказ.

**Разбор:** cloud-init не распознал формат. В `/var/log/cloud-init-output.log` пусто, `cloud-init status` — `done`: скрипт просто нечего было выполнять.

**Лечение:** вернуть заголовок и пересоздать VM — на существующей cloud-init не перезапустится.

```bash
sed -i '1s/^# cloud config$/#cloud-config/' cloud-init.yaml
yc compute instance delete --name broken-vm
```

**Вывод:** «VM есть, настроек нет» — это cloud-init. Первым делом `cloud-init status --long` и первая строка файла.

### Поломка 2: клон из снапшота «не тот»

**Симптом:** `clone-vm` поднялась, но nginx не отвечает, в `index.html` старая версия.

**Разбор:** снимок сделан до записи файла или с другого диска. Снапшот — момент времени, а не «последняя версия».

**Лечение:** проверить, что снято, и пересоздать снимок после `sync` и остановки сервиса.

```bash
ssh app@<ip> 'sudo sync && sudo systemctl stop nginx'
yc compute snapshot create --name app-snap-v2 --instance-name app-vm
```

**Вывод:** перед снапшотом останавливайте пишущие сервисы, а для баз делайте дамп: снапшот диска не гарантирует целостность.

---

## 7. Контрольные вопросы

<details><summary>1. Чем образ-семейство отличается от образа по id?</summary>

Family — «последняя версия линейки», id — конкретный снимок. Для воспроизводимости фиксируют id.
</details>

<details><summary>2. Что делает cloud-init и когда запускается?</summary>

Настраивает VM при первом старте по `user-data`. На существующей VM повторно не запускается.
</details>

<details><summary>3. Почему без `#cloud-config` ничего не работает?</summary>

Первая строка задаёт формат; без неё cloud-init молча пропускает файл.
</details>

<details><summary>4. Где смотреть ошибки cloud-init?</summary>

`cloud-init status --long`, `/var/log/cloud-init-output.log`, `/var/lib/cloud/instance/`.
</details>

<details><summary>5. Чем снапшот отличается от образа?</summary>

Снапшот — состояние конкретного диска для отката или клона. Образ — подготовленный шаблон для новых VM.
</details>

<details><summary>6. Почему после `stop/start` изменился IP?</summary>

Публичный адрес по умолчанию динамический; для постоянного нужен статический.
</details>

<details><summary>7. Куда пропал второй диск после удаления VM?</summary>

Никуда: отдельный диск не удаляется вместе с VM, а загрузочный уходит с ней.
</details>

<details><summary>8. Зачем останавливать приложение перед снапшотом?</summary>

Чтобы файлы были согласованы, иначе клон получит «полузаписанное» состояние.
</details>

<details><summary>9. Что такое `core-fraction`?</summary>

Гарантированная доля vCPU: 20% дешевле, но производительность ниже; для прода — 100%.
</details>

<details><summary>10. Как попасть на VM, если SSH закрыт?</summary>

Серийная консоль: `serial-port-enable=1` в метаданных и `yc compute instance connect-to-serial-port`.
</details>

---

## 8. Критерий готовности

- [ ] Написал cloud-config и объяснил каждую секцию.
- [ ] Создал VM через `yc` с `--metadata-from-file` и `--ssh-key`.
- [ ] Проверил `cloud-init status --long` и лог, нашёл ошибку при её наличии.
- [ ] Вошёл под пользователем из cloud-config, а не под дефолтным.
- [ ] Снял снапшот и поднял клон, проверил содержимое.
- [ ] Создал второй диск и показал, что он пережил удаление VM.
- [ ] Показал смену публичного IP после `stop/start`.
- [ ] Объяснил, почему снапшот работающей базы — плохой бэкап.
- [ ] Снёс VM, снапшоты и диски, проверил списки.

### Погасить ресурсы

Платные: VM, диски, снапшоты, публичный IP. Удалите VM, затем снапшоты и отдельные диски: они не уходят автоматически. Проверка: `yc compute instance list`, `yc compute disk list`, `yc compute snapshot list` пусты. Если стенд нужен дальше, `yc compute instance stop` снимет плату за CPU и RAM, но диски продолжат тарифицироваться.

**Дальше:** [7.4. Managed Kubernetes](04-managed-k8s.md).
