# 5.9. Rootless-контейнеры и Podman

**5 часов · контейнеры без демона от root: что это даёт и чем приходится платить**

---

## 1. Зачем это

До сих пор демон Docker работал от root, а вы — в группе `docker`, то есть фактически с root-правами без пароля. Для учебной VM это нормально; для сервера — нет: любая уязвимость в приложении становится root-доступом на хосте.

Rootless-режим убирает это: контейнеры запускает обычный пользователь, а «root внутри» — это не хост-root, а UID из диапазона, выделенного в `/etc/subuid`. Podman делает то же без демона вообще: каждый контейнер — дочерний процесс вашего CLI. Именно Podman и rootless-Docker всё чаще встречаются в вакансиях, а в Kubernetes аналог идеи — `securityContext.runAsNonRoot` и user namespaces.

На собеседовании спрашивают: «почему группа `docker` опасна», «что такое user namespace», «как работает `/etc/subuid`», «почему в rootless не открыть порт 80».

---

## 2. Теоретический базис

### Что значит rootless

Обычный Docker: демон `dockerd` работает от root и создаёт контейнеры с настоящим UID 0 на хосте (внутри namespace, но с полными правами на монтирования и сеть).

Rootless: и демон, и контейнеры работают от вашего пользователя. Внутри контейнера процесс считает себя root, но ядро подменяет UID через **user namespace**:

```text
в контейнере:  uid 0     → на хосте: 100000
               uid 1000  → на хосте: 101000
```

Диапазон задан в `/etc/subuid` и `/etc/subgid`:

```text
ivan:100000:65536
```

То есть пользователю `ivan` выделено 65536 UID начиная с 100000. Утилиты `newuidmap`/`newgidmap` (пакет `uidmap`) переносят это в `/proc/<pid>/uid_map`. Проверка:

```bash
podman unshare cat /proc/self/uid_map
# 0  100000  1
# 1  100001  65535
```

Если в `/etc/subuid` нет записи — rootless не запустится, и это первая причина ошибок в лабе.

### Что ломается без root

| Возможность | Root | Rootless | Обход |
|---|---|---|---|
| порт < 1024 на хосте | да | нет | порт 8080 или `ip_unprivileged_port_start` |
| `--privileged`, смена caps | да | нет | нужен root |
| veth и bridge | да | нет | pasta/slirp4netns в user space |
| монтирование NFS | да | ограниченно | заранее смонтировать на хосте |
| overlayfs | да | часто нужен fuse-overlayfs | `fuse-overlayfs` или `--storage-driver` |
| cgroup-лимиты | да | нужна делегация | `systemd` user slice |

Порты — самая частая боль: `-p 80:80` в rootless падает с `permission denied`, потому что bind на привилегированный порт требует `CAP_NET_BIND_SERVICE`. Решения: слушать 8080, либо `sudo sysctl net.ipv4.ip_unprivileged_port_start=80` (осторожно, это для всей системы).

### Podman вместо Docker

Podman — контейнерный движок без демона: `podman run` форкается, создаёт контейнер и остаётся его родителем. Отсюда:

- нет `dockerd` и сокета — нечего защищать группой `docker`;
- каждый пользователь работает со своим хранилищем (`~/.local/share/containers`);
- `podman` CLI совместим с `docker` для основных команд, но не идентичен;
- есть `pods` (группа контейнеров с общим network namespace) — прообраз Pod в Kubernetes;
- `podman generate systemd` или quadlet превращают контейнер в user-юнит systemd;
- `podman unshare` запускает команду внутри user namespace — так чинят права на томах.

Родственник — `buildah` (сборка без демона) и `skopeo` (работа с registry без скачивания).

### Хранилище и права

Файлы, созданные «root» в контейнере, на хосте принадлежат `100000:100000`. Поэтому:

- `ls -l` на томе показывает UID без имени — это нормально;
- ваш пользователь не может прочитать эти файлы без `podman unshare`;
- при монтировании каталога хоста внутрь контейнера UID совпадают только если каталог принадлежит вашему UID (или используется `--userns=keep-id`).

`podman unshare chown -R 0:0 ./data` меняет владельца «глазами контейнера», не трогая реальные права хоста.

### Ограничения, о которых надо знать

Ограничения: нет `--privileged`, привилегированных портов и части монтирований; сеть через pasta медленнее; fuse-overlayfs добавляет накладные.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `grep "$USER" /etc/subuid /etc/subgid` | показывает выделенный диапазон UID/GID для rootless |
| `podman unshare cat /proc/self/uid_map` | запускает процесс в user namespace и печатает карту |
| `podman unshare chown -R 0:0 ./data` | меняет владельца файлов «как root контейнера» |
| `podman run --rm alpine id` | показывает `uid=0(root)`, хотя на хосте это 100000 |
| `podman run -p 8080:80 nginx` | pasta/slirp4netns пробрасывает порт 8080 на хосте |
| `podman run --userns=keep-id -v "$PWD":/app image` | сохраняет ваш UID внутри контейнера — файлы не станут «чужими» |
| `sudo sysctl net.ipv4.ip_unprivileged_port_start=80` | разрешает непривилегированным процессам слушать порт 80 |
| `dockerd-rootless-setuptool.sh install` | настраивает rootless Docker и его сокет |

---

## 4. Лабораторная работа

```bash
sudo apt update && sudo apt install -y podman uidmap
podman --version
```

### Шаг 1. Диапазон UID

```bash
grep "$USER" /etc/subuid /etc/subgid
podman info --format '{{json .Host.IDMappings}}'
```

**Проверка:** строка вида `ivan:100000:65536` и карта `container: 0 → host: 100000`. Если записи нет — `sudo usermod --add-subuids 100000-165535 --add-subgids 100000-165535 "$USER"` и перелогин.

### Шаг 2. Root внутри — не root снаружи

```bash
podman run --rm alpine id
podman run --rm -v "$PWD":/work alpine sh -c 'echo test > /work/inside.txt; ls -ln /work'
ls -ln inside.txt
podman unshare cat /proc/self/uid_map
```

**Проверка:** внутри `uid=0(root)`, на хосте файл принадлежит `100000:100000`, а не вам. Это и есть маппинг.

### Шаг 3. Права на каталог и `keep-id`

```bash
podman run --rm -v "$PWD":/work --userns=keep-id alpine \
  sh -c 'id; echo ok > /work/keepid.txt'
ls -ln keepid.txt
```

**Проверка:** внутри `uid=1000`, на хосте файл принадлежит вам — `keep-id` сохраняет соответствие.

### Шаг 4. Порт 8080 работает, 80 — нет

```bash
podman run -d --name web -p 8080:80 nginx:1.27-alpine
sleep 2 && curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/
podman rm -f web
podman run -d --name web80 -p 80:80 nginx:1.27-alpine; echo "код: $?"
```

**Проверка:** первый запуск отдаёт `200`, второй — `permission denied` (или ошибку проброса порта): привилегированный порт недоступен без `CAP_NET_BIND_SERVICE`.

### Шаг 5. Разрешить привилегированный порт и проверить

```bash
sudo sysctl -w net.ipv4.ip_unprivileged_port_start=80
podman run -d --name web80 -p 80:80 nginx:1.27-alpine
sleep 2 && curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1/
sudo sysctl -w net.ipv4.ip_unprivileged_port_start=1024
podman rm -f web80
```

**Проверка:** после изменения sysctl `200`. Затем верните значение обратно.

### Шаг 6. Контейнер как user-юнит

```bash
podman run -d --name svc -p 8081:80 nginx:1.27-alpine
mkdir -p ~/.config/systemd/user
podman generate systemd --new --name svc --files
mv container-svc.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now container-svc
loginctl enable-linger "$USER"
systemctl --user status container-svc --no-pager | head -5
```

**Проверка:** юнит активен, контейнер работает после `systemctl --user restart`; `enable-linger` нужен, чтобы он пережил выход из SSH.

### Шаг 7. Уборка

```bash
systemctl --user disable --now container-svc
rm -f ~/.config/systemd/user/container-svc.service
podman rm -f svc; podman rmi nginx:1.27-alpine
```

---

## 5. Частые ошибки новичков

1. **Нет записи в `/etc/subuid`.** Rootless не стартует; ошибка выглядит как «cannot set up namespace», а причина — в одной строке конфига.
2. **`-p 80:80` в rootless.** `permission denied`: привилегированный порт требует capability, которой у пользователя нет.
3. **`sudo podman`.** Запуск через sudo возвращает root-хранилище и обнуляет весь смысл rootless; часто ещё и «контейнер не виден» без sudo.
4. **Ожидание `--privileged`.** В rootless он невозможен: нет прав на монтирования и смену capabilities.
5. **Тома с UID 100000.** Файлы «принадлежат никому»; лечится `podman unshare chown` или `--userns=keep-id`, а не `chmod 777`.
6. **Общее хранилище с Docker.** `~/.local/share/containers` и `/var/lib/docker` — разные места; образы не видны друг другу.
7. **fuse-overlayfs и скорость.** Сборка и запуск медленнее; не делайте вывод «Podman тормозит» по одному прогону.
8. **Забытый `enable-linger`.** User-юнит умирает при выходе из сессии, и «сервис пропал» после закрытия SSH.
9. **Ожидание полной совместимости CLI.** Часть флагов Docker не поддерживается; проверяйте `podman run --help`.

---

## 6. Сломай и почини

### Поломка 1: порт 80 в rootless

```bash
podman run -d --name p80 -p 80:80 nginx:1.27-alpine
podman logs p80 2>/dev/null | tail -3
```

**Симптом:** `Error: rootlessport cannot expose privileged port 80` или `bind: permission denied`.

**Разбор:** rootless-процесс не имеет `CAP_NET_BIND_SERVICE`, а порт 80 меньше 1024. Это ограничение ядра.

**Лечение:** публиковать 8080 (`-p 8080:80`) — правильный вариант; либо `sudo sysctl net.ipv4.ip_unprivileged_port_start=80`; либо `setcap cap_net_bind_service=+ep` на бинарнике (для приложения, не для контейнера).

**Проверка:** `curl 127.0.0.1:8080` — `200`, `podman port p80` показывает проброс.

### Поломка 2: файлы «принадлежат 100000»

```bash
mkdir -p shared && podman run --rm -v "$PWD/shared":/data alpine sh -c 'echo x > /data/a; mkdir /data/sub'
ls -ln shared
cat shared/a
```

**Симптом:** `ls` показывает `100000 100000`, а `cat` — `Permission denied` для вашего пользователя.

**Разбор:** процесс в контейнере писал от UID 0, который снаружи отображён в 100000. Для хоста это чужой пользователь, поэтому чтение запрещено (файл создан с `0644`, но владелец — не вы).

**Лечение:** `podman unshare chown -R "$(id -u)" shared` (владелец станет вашим) или запускать с `--userns=keep-id`, чтобы внутри был ваш UID. `chmod 777` — не решение.

**Проверка:** `ls -ln shared` показывает ваш UID, `cat shared/a` работает.

---

## 7. Контрольные вопросы

<details><summary>1. Что такое rootless-контейнер?</summary>

Контейнер, запущенный непривилегированным пользователем. Внутри процесс считает себя root, но ядро отображает UID через user namespace.
</details>

<details><summary>2. Зачем `/etc/subuid` и `/etc/subgid`?</summary>

Они выделяют пользователю диапазон UID/GID для маппинга. Без записи rootless не сможет создать user namespace и запустить контейнер.
</details>

<details><summary>3. Почему в rootless не открыть порт 80?</summary>

Порт меньше 1024 требует `CAP_NET_BIND_SERVICE`, которой у непривилегированного процесса нет. Помогает порт 8080 или sysctl `ip_unprivileged_port_start`.
</details>

<details><summary>4. Чем Podman отличается от Docker?</summary>

Podman работает без демона: контейнер — дочерний процесс CLI. Docker использует `dockerd` и сокет. CLI в основном совместим, но не идентичен.
</details>

<details><summary>5. Что делает `podman unshare`?</summary>

Запускает команду в user namespace с той же картой UID, что у контейнера. Так можно менять владельца файлов «глазами контейнера».
</details>

<details><summary>6. Зачем `--userns=keep-id`?</summary>

Сохраняет ваш UID внутри контейнера: файлы в смонтированном каталоге остаются вашими, а не 100000. Удобно для разработки.
</details>

<details><summary>7. Почему группа `docker` эквивалентна root?</summary>

Демон работает от root и монтирует то, что попросят. `-v /:/host` даёт доступ ко всей ФС хоста без пароля и аудита.
</details>

<details><summary>8. Зачем `loginctl enable-linger`?</summary>

Разрешает user-юнитам systemd работать после выхода из сессии. Без него контейнер-сервис остановится вместе с SSH-сессией.
</details>

<details><summary>9. Какие ограничения у rootless?</summary>

Нет `--privileged` и привилегированных портов; часть монтирований недоступна; сеть идёт через pasta.
</details>

<details><summary>10. Где rootless хранит образы?</summary>

В `~/.local/share/containers/storage`, а не в `/var/lib/docker`. Поэтому образы Docker и Podman не видны друг другу.
</details>

---

## 8. Критерий готовности

- [ ] Показал запись в `/etc/subuid` и карту `uid_map`.
- [ ] Запустил контейнер в Podman и увидел `uid=0` внутри при UID 100000 снаружи.
- [ ] Объяснил, почему файл на хосте принадлежит 100000, и починил через `podman unshare`.
- [ ] Воспроизвёл отказ на порту 80 и открыл 8080.
- [ ] Проверил `--userns=keep-id` и разницу владельцев.
- [ ] Сделал из контейнера user-юнит systemd и включил linger.
- [ ] Объяснил три ограничения rootless и их обход.
- [ ] Сформулировал, почему в проде группа `docker` — плохая идея.

**Дальше:** [5.10. Безопасность образа и рантайма](10-security.md).
