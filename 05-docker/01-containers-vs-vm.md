# 5.1. Контейнеры и виртуальные машины

**5 часов · урок, после которого контейнер становится процессом, а не «маленькой VM»**

---

## 1. Зачем это

Почти все ошибки новичка с Docker растут из одной картинки: «контейнер — это маленькая виртуальная машина». Отсюда «как зайти и поставить туда пакет», «почему `systemctl` не работает» и удивление, что `uname -a` внутри показывает ядро хоста.

На самом деле контейнер — обычный процесс Linux, которому ядро показало урезанную картину мира: свою ФС, свои интерфейсы, свой список процессов, свои лимиты. Второй ОС внутри нет. Это объясняет и скорость запуска, и размер образа, и вред «доставить пакет в работающий контейнер».

На собеседовании это первый вопрос по Docker, а сразу за ним — про namespaces и cgroups; в М9 эти же cgroups станут `requests`/`limits`.

---

## 2. Теоретический базис

### Гипервизор и контейнер

Гипервизор (VirtualBox, KVM) эмулирует компьютер: виртуальные CPU, память, диск, сеть, а внутри — **своё ядро** с драйверами и загрузчиком. Поэтому у VM свой `systemd`, свой `dmesg`, запуск десятки секунд, образ гигабайты, процессы хоста не видны. Ваша учебная VM — ровно этот случай.

Контейнер — процесс на **общем ядре**. Ядру хватает четырёх механизмов:

| Механизм | Что даёт | Чего не даёт |
|---|---|---|
| namespaces | изоляцию видимости: процессы, сеть, монтирования, hostname, UID | не ограничивает потребление |
| cgroups | учёт и лимиты CPU, памяти, I/O, числа процессов | не изолирует видимость |
| capabilities, seccomp | урезание прав и системных вызовов | не про ресурсы |
| overlayfs | свою ФС из слоёв образа | не про ядро |

### Namespaces

| Namespace | Флаг `unshare` | Что изолирует | Где смотреть |
|---|---|---|---|
| pid | `--pid` | номера процессов, первый получает PID 1 | `lsns -t pid` |
| net | `--net` | интерфейсы, маршруты, порты, iptables | `ip a` внутри |
| mnt | `--mount` | монтирования и корень ФС | `mount` |
| uts | `--uts` | hostname и domainname | `hostname` |
| ipc | `--ipc` | очереди сообщений, общая память | `ipcs` |
| user | `--user` | соответствие UID внутри и снаружи | `/proc/self/uid_map` |
| cgroup | `--cgroup` | видимость иерархии cgroups | `/proc/self/cgroup` |

### cgroups v2

В Ubuntu 24.04 по умолчанию единая иерархия: все контроллеры в одном дереве `/sys/fs/cgroup`.

```bash
stat -fc %T /sys/fs/cgroup     # cgroup2fs — значит v2
docker info | grep -i cgroup   # Cgroup Version: 2
```

Важны четыре файла:

| Файл | Смысл | Флаг Docker |
|---|---|---|
| `memory.max` | жёсткий лимит памяти в байтах | `--memory 256m` |
| `memory.events` | счётчики `oom`, `oom_kill` | видно как `OOMKilled` |
| `cpu.max` | «квота период»: `50000 100000` = 0.5 CPU | `--cpus 0.5` |
| `pids.max` | максимум процессов и потоков | `--pids-limit 100` |

Лимит действует на cgroup: OOM-killer выбирает жертву внутри группы, а `cpu.max` — квота, а не выделенное ядро.

### OCI, containerd, runc

1. **OCI image-spec** — формат образа: манифест, конфиг, слои tar+gzip, digest.
2. **OCI runtime-spec** — формат запуска: `config.json` с namespaces, cgroups, capabilities, argv.
3. **runc** — runtime: `clone()` с флагами namespaces, cgroups, `pivot_root`, `execve`. Затем runc **завершается**, процесс живёт сам.
4. **containerd** — демон жизненного цикла: тянет образы, распаковывает слои, запускает runc через `containerd-shim`, который остаётся родителем контейнера.
5. **dockerd** — API, сети, volumes, сборка. Вызывает containerd, а не наоборот.

Цепочка `docker run`: CLI → dockerd → containerd → shim → runc → приложение. `docker` — обёртка, а не рантайм; Podman в 5.9 работает без демона.

### Слои и copy-on-write

Образ — read-only слои в overlay2, сверху при запуске тонкий записываемый слой: запись копирует файл из нижнего слоя и меняет копию. Удалили контейнер — слой исчез, отсюда volumes в 5.5.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker info` | dockerd отдаёт состояние: драйвер хранилища, `Cgroup Version`, счётчики |
| `docker run --rm -it ubuntu:24.04 bash` | overlay-монтирование, клонирование namespaces, cgroup, затем `execve("/bin/bash")` |
| `docker run -d -p 8080:80 nginx:1.27-alpine` | без TTY; `-p` добавляет DNAT-правило хоста на порт контейнера |
| `docker inspect <id>` | JSON: `State.Pid`, `HostConfig.Memory`, `NetworkSettings.IPAddress` |
| `docker inspect -f '{{.State.Pid}}' <id>` | только PID на хосте — ключ к проверкам через `/proc` |
| `lsns -p <pid>` | namespace-файлы процесса: типы, inode, число процессов |
| `unshare --pid --fork --mount-proc bash` | новые PID- и mount-namespace с перемонтированным `/proc` |
| `cat /proc/<pid>/cgroup` | cgroup процесса: `docker/<id>` или `system.slice/docker-<id>.scope` |
| `cat /sys/fs/cgroup/<путь>/memory.max` | фактический лимит в байтах; `max` — без лимита |
| `ctr -n moby containers list` | контейнеры на уровне containerd |
| `docker stats --no-stream` | чтение cgroup-счётчиков: CPU, память, сеть, I/O |

---

## 4. Лабораторная работа

Всё в Ubuntu Server 24.04 внутри VirtualBox; снаружи смотрим через проброс `127.0.0.1:8080 → 80`.

### Шаг 1. Docker из официального репозитория

`docker.io` из apt и `snap` отстают и ломают пути к плагинам:

```bash
sudo apt update && sudo apt install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
  sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

**Проверка:** `docker version` показывает Client и Server, `docker compose version` — v2.

### Шаг 2. Группа `docker` и её цена

```bash
sudo usermod -aG docker "$USER"
newgrp docker
docker run --rm hello-world
```

`newgrp` нужен, иначе в сессии останется старая группа. Риск: членство в группе `docker` эквивалентно root:

```bash
docker run --rm -v /:/host -it alpine chroot /host id
```

**Проверка:** вывод `uid=0(root)` без пароля `sudo`. Поэтому группа — только доверенным, а в 5.9 будет rootless.

### Шаг 3. Ядро общее

```bash
uname -r
docker run --rm alpine uname -r
docker run --rm alpine cat /etc/os-release | head -2
```

**Проверка:** версии ядра совпадают, а `/etc/os-release` — от Alpine: ядро от VM, файлы от образа.

### Шаг 4. Namespaces живого контейнера

```bash
docker run -d --name ns-demo nginx:1.27-alpine
PID=$(docker inspect -f '{{.State.Pid}}' ns-demo)
sudo lsns -p "$PID"
sudo readlink /proc/$PID/ns/pid /proc/$PID/ns/net
sudo cat /proc/$PID/cgroup
```

**Проверка:** в `lsns` есть `pid`, `net`, `mnt`, `uts`, `ipc`, `cgroup`; inode PID-namespace отличается от `readlink /proc/self/ns/pid`; cgroup — `docker/<id>`.

### Шаг 5. Лимиты в cgroups v2

```bash
docker run -d --name limited --cpus 0.5 --memory 128m --pids-limit 50 alpine sleep 3600
CID=$(docker inspect -f '{{.Id}}' limited)
sudo cat /sys/fs/cgroup/system.slice/docker-$CID.scope/memory.max
sudo cat /sys/fs/cgroup/system.slice/docker-$CID.scope/cpu.max
sudo cat /sys/fs/cgroup/system.slice/docker-$CID.scope/pids.max
```

**Проверка:** `134217728`, `50000 100000`, `50` — те же числа, что в М9 станут `limits.memory` и `limits.cpu`. Если путь не совпал: `cat /proc/$(docker inspect -f '{{.State.Pid}}' limited)/cgroup`.

### Шаг 6. Уборка

```bash
docker rm -f ns-demo limited
docker ps -a
```

---

## 5. Частые ошибки новичков

1. **`docker.io` из apt или `snap`.** Пути к compose-плагину другие — половина команд курса не совпадёт.
2. **Нет `newgrp` после `usermod -aG docker`.** `permission denied ... docker.sock` — старая группа в сессии, а не сломанный Docker.
3. **Вера в безопасность группы `docker`.** Один `-v /:/host` даёт root на хосте без пароля.
4. **`docker exec apt install`.** Меняется только записываемый слой: пересоздали контейнер — пакет исчез.
5. **Ожидание `systemctl`.** Нет systemd, PID 1 занят приложением: контейнер запускает один процесс, а не ОС.
6. **`-p 8080:80` наоборот.** Первое число — порт хоста; перепутали — снаружи пусто.
7. **`--memory` как «резерв».** Это жёсткий лимит: превысили — OOM, код 137, `OOMKilled: true`.
8. **Правка `/etc/resolv.conf` или `sysctl` внутри.** Приходит с хоста и ядра, теряется при пересоздании.
9. **Мусор «на потом».** `docker ps -a` растёт, `docker system df` показывает гигабайты.

---

## 6. Сломай и почини

### Поломка 1: namespace есть, а `ps` показывает хост

```bash
unshare --pid --fork bash -c 'echo "мой PID: $$"; ps -e | head -5'
```

**Симптом:** PID новый, но `ps -e` печатает процессы хоста, включая systemd.

**Разбор:** namespace изменил нумерацию, но `/proc` остался хостовым, а `ps` читает именно его.

**Лечение:**

```bash
unshare --pid --fork --mount-proc bash -c 'ps -e'
```

**Проверка:** видно два-три процесса. Ровно это Docker делает при старте контейнера — потому `docker exec ps` видит только своё.

### Поломка 2: контейнер убит с кодом 137

```bash
docker run -d --name oom --memory 64m python:3.12-slim sleep 300
docker exec oom python -c 'bytearray(200*1024*1024)'
docker inspect -f '{{.State.ExitCode}} {{.State.OOMKilled}}' oom
```

**Симптом:** код `137`, в логах пусто или `Killed`.

**Разбор:** 137 = 128 + 9 (SIGKILL). Память ограничена 64 МиБ, процесс попросил 200 МиБ, ядро вызвало OOM-killer внутри cgroup. Подтверждение — `OOMKilled=true` и `oom_kill 1` в `memory.events`.

**Лечение:** поднять лимит (`--memory 512m`) или уменьшить потребление; реальную цифру показывает `docker stats` под нагрузкой.

**Вывод:** 137 — всегда «убили снаружи»: OOM или `docker stop`, истёкший по таймауту. Смотреть `OOMKilled`, `memory.events`, `docker events`.

---

## 7. Контрольные вопросы

<details><summary>1. Что общего и что разного у контейнера и VM?</summary>

Общее — иллюзия отдельной системы. Разное — у VM своё ядро и виртуальное железо, у контейнера ядро общее, а изоляцию дают namespaces и cgroups.
</details>

<details><summary>2. За что отвечают namespaces, а за что cgroups?</summary>

Namespaces изолируют видимость: процессы, интерфейсы, монтирования, UID. Cgroups считают и ограничивают потребление: CPU, память, I/O, число процессов.
</details>

<details><summary>3. Почему `ps` в новом PID-namespace показывает процессы хоста?</summary>

`ps` читает `/proc`, а procfs осталась от хоста. Нужно перемонтировать её (`--mount-proc`).
</details>

<details><summary>4. Чем `memory.max` отличается от `memory.high`?</summary>

`memory.max` — жёсткий лимит, превышение ведёт к OOM-kill. `memory.high` — мягкий порог: ядро давит на группу, заставляя освобождать память.
</details>

<details><summary>5. Что делает runc и почему он завершается?</summary>

Клонирует процесс с namespaces, настраивает cgroups, делает `pivot_root` и `execve` приложения. Дальше он не нужен: процесс живёт сам под присмотром shim.
</details>

<details><summary>6. Зачем containerd, если есть dockerd?</summary>

Docker Engine — API, сети, volumes, сборка. containerd — жизненный цикл контейнеров и образов; его же использует Kubernetes, поэтому слои обновляются независимо.
</details>

<details><summary>7. Где записываемый слой и что с ним при `docker rm`?</summary>

В `/var/lib/docker/overlay2` отдельной директорией поверх read-only слоёв. При удалении контейнера он стирается целиком — файлы внутри исчезают.
</details>

<details><summary>8. Почему `--memory` не лечит утечку памяти?</summary>

Лимит лишь задаёт границу, за которой ядро убивает процесс. При утечке контейнер дойдёт до неё и будет перезапускаться по кругу.
</details>

<details><summary>9. Как отличить OOM от `docker stop` по коду 137?</summary>

Оба дают 137 = 128 + 9. Если `OOMKilled: true` — это OOM. Если false — `docker stop` истёк по таймауту, и демон добил процесс.
</details>

<details><summary>10. Почему группа `docker` опасна?</summary>

Демон работает от root, поэтому член группы монтирует корень хоста в контейнер и получает root без пароля — бессрочный `sudo` без аудита.
</details>

---

## 8. Критерий готовности

- [ ] Docker из официального репозитория; `docker version` и `docker compose version` без `sudo`.
- [ ] Объяснил разницу VM и контейнера, не используя слово «легче».
- [ ] Показал, что ядро внутри контейнера — ядро хоста.
- [ ] Перечислил шесть нужных namespaces и проверил их через `lsns -p`.
- [ ] Сопоставил `memory.max`, `cpu.max`, `pids.max` с флагами.
- [ ] Воспроизвёл 137 и нашёл `OOMKilled` в `docker inspect`.
- [ ] Починил поломку с `/proc` через `--mount-proc`.
- [ ] Объяснил цепочку dockerd → containerd → shim → runc → процесс.

**Дальше:** [5.2. Образы, слои и кэш сборки](02-images-layers.md).
