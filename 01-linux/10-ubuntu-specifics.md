# 1.10. Ubuntu-специфика: netplan, ufw, man, vim

**5 часов · последний урок М1: то, что отличается от «просто Linux»**

---

## 1. Зачем это

В сети полно инструкций для CentOS, Debian и старых версий Ubuntu. Вы будете пробовать их на 24.04 —
и половина не сработает: `ifconfig` устарел, `iptables`-правила «исчезают», `/etc/resolv.conf`
перезаписывается, а конфиг сети лежит в YAML.

Это не «мелочи»: на собеседовании и на работе вы будете настраивать статический IP, включать firewall
и искать, почему после reboot пропал DNS. Знать, **где** в Ubuntu что лежит и **как** это применяется, —
такой же обязательный навык, как `ls`.

---

## 2. Теоретический базис

### `netplan`: сеть как код

В Ubuntu сеть описывается YAML-файлами в `/etc/netplan/`. `netplan` — генератор: он читает YAML
и создаёт конфигурацию для одного из «рендереров»:

- `networkd` (`systemd-networkd`) — на сервере, по умолчанию;
- `NetworkManager` — на десктопе (Wi-Fi, VPN, переключение).

Файл `01-netcfg.yaml` (имя любое, важен порядок) выглядит так:

```yaml
network:
  version: 2
  ethernets:
    enp0s8:
      dhcp4: false
      addresses:
        - 192.168.56.10/24
      routes:
        - to: default
          via: 192.168.56.1
      nameservers:
        addresses: [1.1.1.1, 8.8.8.8]
```

Правила, которые ломают чаще всего:

1. **YAML не терпит табов** — только пробелы, отступы по 2.
2. **Права на файл** — `600` (иначе предупреждение «Permissions are too open»).
3. Применяется командой **`sudo netplan apply`**, проверяется — **`sudo netplan try`** (даёт 120 секунд
   и откатывает сам, если вы не подтвердите; спасение при настройке сети по SSH).
4. `netplan generate` — только сгенерировать конфиги рендерера, без применения.

### `systemd-resolved`

Локальный резолвер: слушает `127.0.0.53:53`, кэширует, ходит к DNS, полученным от DHCP/`netplan`.
`/etc/resolv.conf` — симлинк на его конфиг, поэтому правка руками бессмысленна.

| Команда | Что делает |
|---|---|
| `resolvectl status` | DNS по интерфейсам, DNSSEC, статистика |
| `resolvectl query <имя>` | резолв с указанием источника |
| `resolvectl flush-caches` | сброс кэша |
| `resolvectl dns <iface> <ip>` | DNS для интерфейса (временно) |
| `resolvectl revert <iface>` | вернуть как было |

Для диагностики по-прежнему лучше `dig` (прямой запрос, без локальной логики).

### `ufw`: firewall для людей

`ufw` («uncomplicated firewall») — надстройка над `nftables`, которая знает про приложения
и умеет «разрешить 22/tcp» одной командой.

Основы:

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp          # ДО enable!
sudo ufw allow 8080/tcp
sudo ufw enable
sudo ufw status verbose
sudo ufw delete allow 8080/tcp
```

Правила хранятся в `/etc/ufw/` и применяются при старте. `ufw` и «сырые» правила `nftables` —
не смешивать: `ufw reload` перезапишет свои таблицы.

**Осторожно:** `ufw enable` без заранее разрешённого SSH отрежет вас от сервера. Всегда:

```bash
sudo ufw allow 22/tcp && sudo ufw enable
```

### `man`, `tealdeer` и как искать ответы

- `man <команда>` — полное руководство; разделы: 1 (команды), 5 (форматы файлов), 8 (администрирование).
- `man -k <слово>` (он же `apropos`) — поиск по описаниям.
- `whatis <команда>` — одна строка.
- `tldr`/`tealdeer` — практические примеры вместо полного текста. В Ubuntu пакет `tldr` сломан,
  ставим `tealdeer`:

```bash
sudo apt install -y tealdeer
tldr --update
tldr tar
```

`tldr` — самый быстрый способ вспомнить синтаксис `tar`/`rsync`/`ss` без гугления.

### `vim` — минимум для сервера

| Режим | Как попасть | Зачем |
|---|---|---|
| Normal | `Esc` | команды (удаление, переходы, поиск) |
| Insert | `i`, `a`, `o` | набор текста |
| Command | `:` из Normal | сохранение, выход, замены |
| Visual | `v` | выделение |

Полезное за пределами `:wq`:

| Команда | Что делает |
|---|---|
| `:%s/old/new/g` | заменить во всём файле |
| `:%s/old/new/gc` | с подтверждением |
| `/текст`, `n`, `N` | поиск, следующий, предыдущий |
| `:set nu` / `:set nonu` | номера строк |
| `dd`, `yy`, `p` | вырезать строку, скопировать, вставить |
| `u`, `Ctrl+r` | отменить, повторить |
| `:w !sudo tee %` | сохранить файл, который открыт без sudo (спасение) |
| `:q!` | выйти без сохранения |

### Пакеты: apt и особенности 24.04

- Списки репозиториев в 24.04 — в новом формате deb822 (`/etc/apt/sources.list.d/ubuntu.sources`),
  а не одной строкой в `sources.list`. Смотреть: `cat /etc/apt/sources.list.d/ubuntu.sources`.
- `unattended-upgrades` — автоматические обновления безопасности; проверка:
  `systemctl status unattended-upgrades`, `apt-config dump APT::Periodic`.
- `snap` — пакеты с автообновлением; в проде часто избегают (неожиданные обновления), но в Ubuntu
  есть системные снапы. Для учёбы достаточно знать, что `snap list` их показывает.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `ls /etc/netplan/` | файлы конфигурации сети |
| `sudo netplan generate` | только сгенерировать конфиги |
| `sudo netplan try` | применить с автоматическим откатом (120 с) |
| `sudo netplan apply` | применить |
| `sudo chmod 600 /etc/netplan/*.yaml` | убрать предупреждение о правах |
| `networkctl status` | состояние интерфейсов у networkd |
| `resolvectl status` / `query` / `flush-caches` / `dns` / `revert` | DNS |
| `sudo ufw status verbose` | текущие правила и политики |
| `sudo ufw allow 22/tcp` / `delete allow ...` | добавить/удалить |
| `sudo ufw app list` | профили приложений (OpenSSH, Nginx Full) |
| `sudo ufw logging on` | логировать (смотреть в `/var/log/ufw.log`) |
| `sudo tail -f /var/log/ufw.log` | что блокируется (диагностика) |
| `tldr <команда>` | примеры |
| `man -k <слово>` | поиск по man-страницам |
| `vim -R file` | открыть только для чтения (безопасно) |

---

## 4. Лабораторная работа

Снапшот `before-1.10`. Работаем по SSH, но консоль VM держим открытой — на случай, если сеть
или firewall отрежут доступ.

### Шаг 1. Статический IP на host-only (по `netplan`)

```bash
ls /etc/netplan/
cat /etc/netplan/*.yaml
ip -4 a show enp0s8
```

Создадим отдельный файл (порядок применения — по имени, префикс `60-` даёт приоритет):

```bash
sudo tee /etc/netplan/60-hostonly.yaml > /dev/null <<'EOF'
network:
  version: 2
  ethernets:
    enp0s8:
      dhcp4: false
      addresses:
        - 192.168.56.10/24
      nameservers:
        addresses: [1.1.1.1, 8.8.8.8]
EOF
sudo chmod 600 /etc/netplan/60-hostonly.yaml

sudo netplan generate      # проверка синтаксиса
sudo netplan try           # 120 секунд на подтверждение
```

Если всё хорошо — нажмите Enter (подтвердить). Если доступ потерян — ничего не нажимайте,
через 2 минуты настройки откатятся сами.

```bash
ip -4 a show enp0s8
ip r
resolvectl status | head
```

Проверка с хоста: `ping 192.168.56.10`.

### Шаг 2. Ошибка в YAML — как это выглядит

```bash
sudo cp /etc/netplan/60-hostonly.yaml /tmp/60-hostonly.yaml.bak
sudo sed -i 's/^  version: 2/   version: 2/' /etc/netplan/60-hostonly.yaml   # лишний пробел
sudo netplan generate
```

Ожидаемо: сообщение об ошибке с номером строки (`Invalid YAML`, `expected <block end>`), сеть
не изменилась. Восстановите:

```bash
sudo cp /tmp/60-hostonly.yaml.bak /etc/netplan/60-hostonly.yaml
sudo netplan apply
```

**Вывод:** `netplan generate` — бесплатная проверка. Всегда делать перед `apply`.

### Шаг 3. DNS через netplan

```bash
resolvectl status | grep -A3 "enp0s8"
sudo sed -i 's/addresses: \[1.1.1.1, 8.8.8.8\]/addresses: [9.9.9.9, 1.1.1.1]/' /etc/netplan/60-hostonly.yaml
sudo netplan apply
resolvectl status | grep -A3 "enp0s8"
dig +short example.com
```

Убедитесь, что DNS действительно поменялся и резолв работает.

### Шаг 4. `ufw`: включаем без потери SSH

```bash
sudo ufw status
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp            # ОБЯЗАТЕЛЬНО до enable
sudo ufw enable                  # подтвердить 'y'
sudo ufw status verbose
```

Проверка (в **новом** терминале): `ssh dev 'echo still here'`.

Добавим порт и проверим:

```bash
nohup python3 -m http.server 8080 > /tmp/http8080.log 2>&1 &
sudo ufw allow 8080/tcp
sudo ufw status numbered
curl -s -o /dev/null -w "%{http_code}\n" http://192.168.56.10:8080/
```

Удалим правило по номеру и проверим, что доступ пропал:

```bash
sudo ufw status numbered
sudo ufw delete allow 8080/tcp      # или delete <номер>
curl -m 3 -s -o /dev/null -w "%{http_code}\n" http://192.168.56.10:8080/ || echo "заблокировано"
```

Логи блокировок:

```bash
sudo ufw logging on
tail -5 /var/log/ufw.log
```

**Страховка на будущее:** если меняете правила на удалённом сервере — включайте
`sudo systemd-run --on-active=5min --unit=ufw-rollback ufw --force disable`.

### Шаг 5. `tealdeer` и `man`

```bash
sudo apt install -y tealdeer
tldr --update
tldr tar
tldr ss
man -k 'disk usage' | head
man 5 fstab | head -40
```

Тренировка: не гугля, ответьте на «как распаковать .tar.gz в другой каталог» через `tldr tar`.

### Шаг 6. `vim`: три приёма, которые нужны на сервере

```bash
cp /etc/nginx/nginx.conf ~/lab/nginx.conf
vim ~/lab/nginx.conf
```

1. **Замена во всём файле:** `:%s/worker_connections 768/worker_connections 1024/g`, затем `:wq`.
2. **Поиск:** `/include`, переход `n`, вернуться `N`.
3. **Правка файла без sudo** (частый случай):

```bash
vim /etc/systemd/system/monitor.service     # открыли обычным пользователем
# при сохранении :w — E45: 'readonly' option is set
# спасение:
# :w !sudo tee %   → затем :q!
```

Проверьте, что файл сохранился: `systemctl cat monitor | head`.

### Шаг 7. Автообновления безопасности

```bash
systemctl status unattended-upgrades --no-pager
apt-config dump APT::Periodic | head
ls /var/log/unattended-upgrades/ 2>/dev/null | head
```

Понимание: `unattended-upgrades` ставит обновления безопасности сам. На сервере это хорошо
(меньше уязвимостей), но нужно знать, что пакеты могут обновиться без вашего участия — и иногда
требуется перезагрузка (`/var/run/reboot-required`).

---

## 5. Частые ошибки новичков

1. **Табы в YAML `netplan`.** Файл не парсится, сеть не применяется. Только пробелы.
2. **Забыть `netplan apply`** после правки и удивляться, что ничего не изменилось.
3. **Права `644` на файл netplan.** Предупреждение «Permissions are too open» и риск утечки настроек;
   нужно `600`.
4. **`ufw enable` без `allow 22`.** Потеря SSH; спасение — консоль VM.
5. **`ufw` вместе с ручными `nftables`-правилами.** Правила конфликтуют/исчезают после `ufw reload`.
6. **Правка `/etc/resolv.conf`.** Перезапишется; менять через `netplan`/`resolvectl`.
7. **`ifconfig`/`netstat`/`route`.** Устарели и могут отсутствовать (`net-tools`); использовать
   `ip`, `ss`, `ip route`.
8. **`iptables -F` «для очистки»** на сервере с Docker.** Снесёт правила Docker (NAT, порты) — контейнеры
   потеряют сеть. Docker управляет своими цепочками; смотреть `nft list ruleset`.
9. **Ставить snap в прод без понимания автообновлений.** Обновление может прийти в неудачный момент.
10. **Игнорировать консоль VM при настройке сети/firewall.** Всегда держите второй канал доступа —
    это правило №1 удалённой работы.

---

## 6. Сломай и почини

### Поломка 1: firewall отрезал доступ

1. Страховка: `sudo systemd-run --on-active=3min --unit=ufw-rollback ufw --force disable`
2. Ломаем: `sudo ufw --force reset` (сбрасывает правила), затем `sudo ufw default deny incoming`,
   `sudo ufw --force enable`.
3. Проверьте из нового терминала: `ssh dev` — соединение висит/отказ.

**Спасение** (консоль VM):

```bash
sudo ufw allow 22/tcp
sudo ufw status verbose
# или дождаться таймера, или:
sudo ufw --force disable
```

**Вывод:** firewall меняется «снаружи внутрь»: сначала разрешить доступ, потом включать. И всегда
страховочный таймер.

### Поломка 2: сеть не поднялась после `netplan apply`

1. Испортите YAML так, чтобы `netplan generate` проходил, но адрес был неверным:
   например, `addresses: [192.168.56.999/24]`.
2. `sudo netplan generate` → ошибка валидации; `sudo netplan apply` → предупреждение, интерфейс без адреса.

**Спасение:**

```bash
ip -4 a show enp0s8                 # адреса нет
sudo cp /tmp/60-hostonly.yaml.bak /etc/netplan/60-hostonly.yaml
sudo netplan apply
ip -4 a show enp0s8
```

Если совсем нет доступа — консоль VM: `sudo netplan apply` после правки, либо `ip addr add`
вручную, чтобы вернуть связь, а потом чинить конфиг.

**Вывод:** `netplan try` + снапшот + консоль VM — три уровня страховки, и они нужны одновременно.

---

## 7. Контрольные вопросы

<details><summary>1. Где в Ubuntu 24.04 настраивается сеть и почему не в `/etc/network/interfaces`?</summary>

`netplan`: YAML-файлы в `/etc/netplan/`, применяются `netplan apply`. `/etc/network/interfaces` —
старый формат (ifupdown), в 24.04 не используется по умолчанию.
</details>

<details><summary>2. Что делает `netplan try` и почему это важно?</summary>

Применяет конфигурацию и ждёт подтверждения 120 секунд; если не подтвердить — откатывает.
Спасение при настройке сети по SSH: неверная конфигурация не отрежет вас навсегда.
</details>

<details><summary>3. Почему `/etc/resolv.conf` нельзя править руками?</summary>

Это управляемый файл (симлинк на конфиг systemd-resolved); изменения перезапишутся. Менять DNS —
через `netplan` (постоянно) или `resolvectl` (временно).
</details>

<details><summary>4. Какие три шага перед `ufw enable` на удалённом сервере?</summary>

1) Разрешить SSH (`ufw allow 22/tcp`); 2) включить страховочный таймер отката
(`systemd-run --on-active=5min ... ufw --force disable`); 3) держать открытой консоль/второй канал.
</details>

<details><summary>5. Чем `ufw` отличается от `nftables` и можно ли их смешивать?</summary>

`ufw` — надстройка, генерирующая правила nftables. Смешивать не стоит: `ufw reload` перезапишет
свои таблицы, ручные правила могут исчезнуть или конфликтовать.
</details>

<details><summary>6. Почему `iptables -F` на сервере с Docker — плохая идея?</summary>

Docker создаёт свои цепочки (NAT, FORWARD) для портов и сети контейнеров. Очистка ломает доступ
к контейнерам и их сеть. Смотреть/менять через `nft list ruleset` и понимать, что там.
</details>

<details><summary>7. Чем `tldr`/`tealdeer` лучше `man`?</summary>

`man` — полное руководство (нужно для деталей), `tldr` — 5–7 практических примеров на команду
(нужно, чтобы быстро вспомнить синтаксис). В работе используются оба.
</details>

<details><summary>8. Как сохранить файл в vim, открытый без sudo?</summary>

`:w !sudo tee %` — записать содержимое буфера в файл через `tee` от root, затем `:q!`.
</details>

<details><summary>9. Что делать, если после `netplan apply` пропала сеть?</summary>

Через консоль VM: проверить `ip a`, вернуть конфиг из бэкапа, `netplan apply`. При необходимости
временно поднять адрес вручную (`ip addr add`), чтобы восстановить доступ.
</details>

<details><summary>10. Зачем нужен `unattended-upgrades` и что нужно помнить?</summary>

Автоматически ставит обновления безопасности. Помнить: обновления происходят без вас, иногда нужна
перезагрузка (`/var/run/reboot-required`), и в продакшене нужен контроль/окна.
</details>

<details><summary>11. Почему в 24.04 `ifconfig` «не работает»?</summary>

Пакет `net-tools` (с `ifconfig`, `netstat`, `route`) не установлен по умолчанию и считается устаревшим.
Используйте `ip`, `ss`, `ip route`.
</details>

<details><summary>12. Где посмотреть, что именно заблокировал `ufw`?</summary>

Включить логи: `sudo ufw logging on`, затем смотреть `/var/log/ufw.log` (`tail -f`). Там видно
отброшенные пакеты: интерфейс, порт, направление.
</details>

---

## 8. Критерий готовности

- [ ] Настроил статический IP через `netplan` и проверил доступ по нему.
- [ ] Проверил конфиг через `netplan generate` и применил через `netplan try`.
- [ ] Поменял DNS через `netplan`, увидел изменение в `resolvectl status`.
- [ ] Включил `ufw` без потери SSH, добавил/удалил правило, посмотрел логи.
- [ ] Понимаю, чем `ufw`/`nftables`/`iptables` отличаются и почему их не смешивают.
- [ ] Пользуясь `tldr`, вспоминаю синтаксис `tar`/`ss` без гугления.
- [ ] Умею `vim`: замена во всём файле, поиск, `:w !sudo tee %`.
- [ ] Восстановил доступ после поломки firewall и после неверного netplan.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [вопросы модуля М1](questions.md) → [чек-лист гейта](checklist.md) → проект и переход к М2.
