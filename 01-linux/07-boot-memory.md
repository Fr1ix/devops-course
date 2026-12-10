# 1.7. Загрузка, ядро, память, cgroups

**6 часов · урок, который объясняет OOMKilled в Kubernetes**

---

## 1. Зачем это

Три вещи ломаются на любом сервере чаще всего: не грузится, кончается память, «всё тормозит».
Все три — про ядро, память и контрольные группы.

И именно этот урок делает понятным то, что в М9 будет выглядеть магией: под убит с кодом `137`,
`OOMKilled`, `requests/limits`. Это не «Kubernetes так решил» — это **cgroups**, с которыми вы сейчас
поработаете руками.

Плюс практический навык: `sysctl` — как менять параметры ядра так, чтобы они пережили перезагрузку.

---

## 2. Теоретический базис

### Путь загрузки

```
UEFI/BIOS
  → загрузчик (GRUB)         ← здесь можно выбрать ядро и режим восстановления
    → ядро (vmlinuz) + initramfs   ← минимальная ФС с драйверами
      → systemd (PID 1)      ← монтирует ФС, поднимает юниты
        → default target (multi-user.target)
```

Каждый этап — потенциальная точка отказа:

| Этап | Симптом | Куда смотреть |
|---|---|---|
| UEFI/BIOS | «no bootable device» | настройки VM/диска |
| GRUB | меню не появляется / `grub rescue>` | `ls /boot`, `grub-install` (тяжёлый случай) |
| ядро/initramfs | паника, «unable to mount root fs» | параметры ядра, `fstab` (см. 1.6) |
| systemd | `emergency mode`, «failed to mount» | `journalctl -b`, `systemctl --failed` |

`journalctl -b` — журнал текущей загрузки, `-b -1` — предыдущей. Это первое, что смотрят при
«сервер перезагрузился и что-то не так».

`systemd-analyze blame` показывает, кто тормозил загрузку; `systemd-analyze critical-chain` — цепочку
зависимостей.

### Ядро и его параметры

- `/proc/cmdline` — с какими параметрами загрузилось ядро.
- `/proc/sys/...` — «живые» параметры ядра (через них работает `sysctl`).
- `/etc/sysctl.d/*.conf` — постоянные настройки; применяются `sysctl --system`.
- `sysctl -w key=value` — изменить **сейчас** (после перезагрузки пропадёт).
- `/etc/default/grub` + `update-grub` — параметры загрузки (например, `ipv6.disable=1`).

Параметры, которые полезно знать:

| Параметр | Что делает | Зачем |
|---|---|---|
| `vm.swappiness` | насколько охотно ядро уходит в swap (0–100) | на серверах часто снижают (10–30) |
| `net.ipv4.ip_forward` | маршрутизация между интерфейсами | нужен для VPN, NAT, K8s |
| `fs.inotify.max_user_watches` | лимит наблюдения за файлами | «too many open files» у редакторов/сборок |
| `kernel.pid_max` | максимум PID | при утечке зомби |
| `net.core.somaxconn` | длина очереди accept | высоконагруженные сервисы |

### Память: `free` и что такое `available`

```
              total        used        free      shared  buff/cache   available
Mem:           7942        1832         412          18        5698        5905
Swap:          1024           0        1024
```

- **free** — совсем не занятая память. Маленькое значение — это **нормально**: Linux использует
  свободную память под кэш.
- **buff/cache** — кэш файлов и буферы; освобождается по требованию.
- **available** — сколько реально можно выделить новым процессам (free + освобождаемый кэш).
  **Смотреть надо на `available`.**

`free` vs `VSZ/RSS`:

- **VSZ** (virtual) — сколько адресного пространства зарезервировано; часто огромное и бесполезное.
- **RSS** (resident) — сколько физической памяти реально занято. `ps -o rss,vsz,cmd`.

### OOM killer

Когда память кончается (и swap не спасает), ядро выбирает жертву по `oom_score` и убивает её:

```
Out of memory: Killed process 12345 (python3) total-vm:..., anon-rss:..., oom_score_adj:0
```

Приоритет можно подкрутить: `/proc/<pid>/oom_score_adj` от −1000 (никогда) до +1000 (первым).

Код возврата убитого процесса — **137** (128 + 9). Тот же код вы увидите в контейнере.

### cgroups v2 — то, что стоит за limits

**cgroup** (control group) — группа процессов, для которой ядро считает и ограничивает ресурсы:
память, CPU, I/O, число PID. В cgroups v2 иерархия **единая**, смонтирована в `/sys/fs/cgroup`.

systemd создаёт cgroup для каждого юнита: `/sys/fs/cgroup/system.slice/monitor.service/`.

| Файл | Что означает |
|---|---|
| `memory.max` | лимит памяти (аналог `limits.memory` в K8s) |
| `memory.current` | текущее потребление |
| `cpu.max` | квота CPU («200000 100000» = 2 ядра) |
| `pids.max` | лимит процессов |

**Связь с Docker/Kubernetes:** `docker run --memory=256m` и `resources.limits.memory: 256Mi`
не создают ничего нового — они пишут в `memory.max` cgroup. Когда лимит превышен — OOM killer
убивает процесс внутри группы → `OOMKilled`, код 137.

**Ключевое следствие, которое спрашивают на собеседовании:** лимит в cgroup **сильнее swap**.
Если контейнеру дали 256 МБ, а он хочет 300 — его убьют, даже если на хосте терабайт swap.

### Load average

Среднее число процессов в состоянии **R (running) + D (uninterruptible)** за 1/5/15 минут.
Сравнивать надо с числом ядер (`nproc`): LA 4 на 4 ядрах — загрузка 100%; LA 8 — очередь.

Высокий LA при низком CPU = процессы ждут I/O (`D`), а не процессор. Это разные диагнозы и разные
лечения.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `journalctl -b -1` | журнал предыдущей загрузки |
| `journalctl -k` / `dmesg -T` | сообщения ядра с временем |
| `systemd-analyze` / `blame` / `critical-chain` | время загрузки и виновники |
| `cat /proc/cmdline` | параметры ядра при загрузке |
| `sysctl -a` / `sysctl vm.swappiness` | текущие значения |
| `sudo sysctl -w vm.swappiness=10` | изменить сейчас |
| `echo 'vm.swappiness=10' \| sudo tee /etc/sysctl.d/99-custom.conf && sudo sysctl --system` | навсегда |
| `free -h` / `free -m -s 2` | память (следить за `available`) |
| `cat /proc/meminfo` | детально: MemAvailable, Cached, SwapCached, Dirty |
| `ps -eo pid,rss,vsz,cmd --sort=-rss \| head` | кто ест память (RSS) |
| `ps -o pid,rss,cmd -p <PID>` | один процесс |
| `vmstat 1` | r/b (очередь и I/O-wait), si/so (swap), wa |
| `uptime` / `nproc` | LA и число ядер |
| `systemd-cgtop` | потребление по cgroup (как top, но по группам) |
| `systemd-run --scope -p MemoryMax=150M --unit=memtest <cmd>` | запустить в cgroup с лимитом |
| `cat /sys/fs/cgroup/system.slice/<unit>/memory.max` | лимит группы |
| `cat /proc/<PID>/oom_score` | «приоритет» на убийство |
| `lsmod` / `modprobe <module>` | модули ядра |
| `timedatectl` | время, часовой пояс, синхронизация |

---

## 4. Лабораторная работа

### Шаг 1. Разобрать собственную загрузку

```bash
journalctl -b -n 20 --no-pager
journalctl -b -p err --no-pager | head
systemd-analyze
systemd-analyze blame | head -10
systemd-analyze critical-chain | head -15
cat /proc/cmdline
ls -lh /boot
```

Найдите: сколько заняла загрузка, какие юниты тормозили, какие параметры ядро получило.
Попробуйте `journalctl -b -1` — если загрузка была одна, журнала может не быть (persistent journal
из 1.5 решает).

### Шаг 2. `sysctl`: сейчас и навсегда

```bash
sysctl vm.swappiness
sudo sysctl -w vm.swappiness=10
sysctl vm.swappiness            # 10

# а теперь «навсегда»
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-course.conf
sudo sysctl --system
sudo reboot
sysctl vm.swappiness            # снова 10 — значит применилось
```

Проверка того, что вы поняли разницу: `sysctl -w` живёт до перезагрузки, файл в `/etc/sysctl.d/` — постоянно.

### Шаг 3. Кэш — это не «утечка»

```bash
free -h
dd if=/dev/zero of=~/lab/cache-test bs=1M count=500 status=none
cat ~/lab/cache-test > /dev/null
free -h
rm -f ~/lab/cache-test
free -h
```

После чтения `buff/cache` вырастет, `free` упадёт, а `available` останется большим.
`available` — это то, на что надо смотреть.

### Шаг 4. OOM внутри cgroup (главная лаба)

```bash
# 1. Сколько есть памяти
free -h

# 2. Запускаем процесс с лимитом 150 МБ, который просит больше
sudo systemd-run --scope -p MemoryMax=150M --unit=memtest \
  python3 -c "
import time
a = []
while True:
    a.append(bytearray(10*1024*1024))
    time.sleep(0.05)
"

echo "exit code: $?"
```

Ожидаемо: процесс убит, `137`, в `dmesg` — `Out of memory: Killed process ... (python3)`.

```bash
sudo journalctl -k -n 20 --no-pager | grep -i -A2 oom
cat /sys/fs/cgroup/system.slice/memtest.scope/memory.max 2>/dev/null || true
systemd-cgtop -n 1 | head
```

Разберите: какой лимит был, сколько просил процесс, кто принял решение.

**Повторите с лимитом побольше** (например, `MemoryMax=1G`) и убедитесь, что процесс живёт дольше —
лимит, а не физическая память, определяет момент убийства.

### Шаг 5. Load average и число ядер

```bash
nproc
uptime
for i in $(seq 1 $(nproc)); do yes > /dev/null & done
sleep 3
uptime
top -bn1 | head -5
kill %1 %2 %3 %4 2>/dev/null || pkill yes
sleep 1
uptime
```

Сравните LA с `nproc`: когда процессов-«едаков» столько же, сколько ядер, LA ≈ количеству ядер.

### Шаг 6. cgroups: посмотреть на своём сервисе

```bash
systemctl show monitor -p MainPID
ls /sys/fs/cgroup/system.slice/monitor.service/
cat /sys/fs/cgroup/system.slice/monitor.service/memory.current
cat /sys/fs/cgroup/system.slice/monitor.service/memory.max    # max = без лимита
systemd-cgtop -n 1
```

Добавьте лимит своему сервису через drop-in (по аналогии с 1.5):

```bash
sudo systemctl edit monitor
# [Service]
# MemoryMax=100M
sudo systemctl daemon-reload && sudo systemctl restart monitor
cat /sys/fs/cgroup/system.slice/monitor.service/memory.max
```

Это ровно то, что делает `docker run --memory` и `limits.memory` в Kubernetes.

---

## 5. Частые ошибки новичков

1. **Смотреть на `free` вместо `available`.** «Память кончилась!» — при `available` 5 ГБ. Кэш — это хорошо.
2. **`echo 3 > /proc/sys/vm/drop_caches` на проде.** Обнуляет кэш → всё начинает читаться с диска →
   производительность падает. Только для тестов и отладки.
3. **`sysctl -w` и ожидание, что сохранится.** Нужен файл в `/etc/sysctl.d/`.
4. **Убивать «жирный» процесс вместо причины.** OOM — симптом: либо утечка, либо лимит мал, либо
   запрос тяжёлый. Убийство вернёт сервис на 10 минут.
5. **Считать `137` в контейнере «ошибкой приложения».** Это OOM или SIGKILL, и смотреть надо лимиты.
6. **Думать, что swap спасёт контейнер.** Лимит cgroup сильнее swap.
7. **Путать VSZ и RSS.** VSZ — зарезервированное адресное пространство, RSS — реальная память.
8. **Сравнивать LA с 1 ядром на 8-ядерной машине.** LA 4 на 8 ядрах — это 50%, а не «всё встало».
9. **Менять параметры ядра без понимания.** `vm.overcommit_memory`, `net.ipv4.tcp_*` — легко сделать хуже;
   меняем по одному, с записью в журнал и понятным откатом.
10. **Забыть про `-b -1`.** «Сервер перезагрузился ночью» — смотреть журнал предыдущей загрузки,
    а не текущей.

---

## 6. Сломай и почини

### Поломка 1: OOM, который маскируется под «зависание»

1. Запустите `memtest` с лимитом 150 МБ (шаг 4).
2. Пока он работает, откройте второй терминал: `free -h`, `systemd-cgtop -n 1`.
3. Дождитесь убийства и посмотрите `journalctl -k`.

**Разбор:** процесс не «завис», его убили. Признаки: код 137, `OOMKilled` в `docker inspect`, запись
в `dmesg`. Лечение — не «перезапустить и забыть», а понять: утечка, слишком маленький лимит или
некорректный запрос.

### Поломка 2: память «есть», а сервис падает

```bash
# лимит 100 МБ, процессу нужно больше
sudo systemd-run --scope -p MemoryMax=100M --unit=tiny python3 -c "
a = bytearray(200*1024*1024)
print('allocated')
"
```

`free -h` показывает гигабайты свободных, а процесс убит.

**Разбор:** это лучший ответ на вопрос «почему под убит, если на ноде полно памяти».
Причина — не физическая память, а `memory.max` cgroup. Смотреть: лимит в манифесте/юните,
`memory.current`, `oom_score_adj`.

**Вывод:** у ресурсов два независимых ограничителя — ядро (физическая память) и cgroup (лимит).
Понимание этой разницы — то, что отличает «читал про Kubernetes» от «работал».

---

## 7. Контрольные вопросы

<details><summary>1. Почему `free` маленький — это нормально?</summary>

Linux использует свободную память под page cache, чтобы ускорить чтение. Кэш освобождается
по требованию, поэтому ориентироваться надо на `available`, а не `free`.
</details>

<details><summary>2. Что означает `available`?</summary>

Сколько памяти можно выделить новым процессам без свопинга: свободная + освобождаемая часть кэша.
</details>

<details><summary>3. Что такое OOM killer и как он выбирает жертву?</summary>

Механизм ядра, убивающий процесс при исчерпании памяти. Выбирает по `oom_score` (зависит от
потребления и `oom_score_adj`), логирует в `dmesg`. Код возврата жертвы — 137.
</details>

<details><summary>4. Что такое cgroup и при чём здесь Docker/Kubernetes?</summary>

Группа процессов с учётом и лимитами ресурсов (память, CPU, pid). `docker --memory` и
`resources.limits` пишут в `memory.max` cgroup; превышение → OOM внутри группы → `OOMKilled`.
</details>

<details><summary>5. В контейнере 256 МБ лимит, приложение просит 400 МБ. Что будет?</summary>

Процесс будет убит OOM killer-ом внутри cgroup, даже если на хосте есть свободная память и swap.
Код 137, статус `OOMKilled`.
</details>

<details><summary>6. Что такое load average и как его интерпретировать?</summary>

Среднее число процессов в R и D за 1/5/15 минут. Сравнивать с `nproc`: LA ≈ числу ядер — полная
загрузка; LA выше — очередь. Высокий LA при низком CPU указывает на I/O (D-состояния).
</details>

<details><summary>7. Чем RSS отличается от VSZ?</summary>

RSS — резидентная память (реально занятые страницы), VSZ — виртуальное адресное пространство
(зарезервировано, часто не используется). Смотреть надо RSS.
</details>

<details><summary>8. Где меняются параметры ядра постоянно?</summary>

`/etc/sysctl.d/*.conf`, применяются `sysctl --system`. Параметры загрузки ядра — `/etc/default/grub`
+ `update-grub`. `sysctl -w` меняет только до перезагрузки.
</details>

<details><summary>9. Как посмотреть журнал предыдущей загрузки?</summary>

`journalctl -b -1`. Требует persistent-журнала (`/var/log/journal`), иначе журнал теряется при ребуте.
</details>

<details><summary>10. Почему `swappiness=60` на сервере часто снижают?</summary>

При 60 ядро охотно вытесняет страницы в swap, что на сервере даёт лишние задержки. Снижение
до 10–30 заставляет держать горячие данные в памяти; но при нехватке памяти swap всё равно используется.
</details>

<details><summary>11. Что делает `systemd-run --scope -p MemoryMax=...`?</summary>

Запускает команду в отдельной cgroup с заданным лимитом памяти — удобный способ воспроизвести
поведение контейнера с лимитом, не поднимая Docker.
</details>

<details><summary>12. Как связаны `MemoryMax` в systemd и `limits.memory` в Kubernetes?</summary>

Это одно и то же: kubelet создаёт cgroup для контейнера и пишет лимит в `memory.max`.
Разница только в том, кто управляет cgroup — systemd или kubelet.
</details>

---

## 8. Критерий готовности

- [ ] Разбираю свою загрузку: `systemd-analyze blame`, `critical-chain`, `journalctl -b`.
- [ ] Меняю параметр ядра временно и постоянно, проверяю после перезагрузки.
- [ ] Объясняю `free`/`available` и почему кэш — не утечка.
- [ ] Воспроизвёл OOM в cgroup с лимитом 150 МБ и нашёл запись в `dmesg`.
- [ ] Понимаю, что код 137 = SIGKILL/OOM и как связаны лимиты cgroup с Kubernetes.
- [ ] Измерил LA под нагрузкой и сравнил с `nproc`.
- [ ] Посмотрел `memory.max` своего сервиса и задал лимит через drop-in.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [1.8. Сеть в Linux: ip, ss, nftables, DNS](08-linux-network.md).
